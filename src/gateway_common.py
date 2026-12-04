"""Windows 与 macOS Design 网关适配器共享的补丁、备份和启动记录逻辑。

平台模块只保留安装识别、进程探测、启动方式和健康身份校验等差异，
补丁哈希、原子写入、备份校验、恢复流程和启动记录格式在此统一实现。
"""

from __future__ import annotations

import hashlib
import json
import os
import stat
import tempfile
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

PROXY_URL = "http://127.0.0.1:8787"
ORIGINAL = "cloudGateway:{baseUrl:(process.env.CLOUD_GATEWAY_BASE_URL??"
PATCHED = "cloudGateway:{baseUrl:(process.env.HILO_LOCAL_CLOUD_GATEWAY_BASE_URL??process.env.CLOUD_GATEWAY_BASE_URL??"
ORIGINAL_SHA256 = "e2f8e1b259fdc6c4fe563c5539078ae30443e33b12c84111d4461c02b02c1900"
PATCHED_SHA256 = "e0b7a67b7dc0c1837c8bc7ef288d509c32b590deafba59a7f720e5de77d45008"


class GatewayError(RuntimeError):
    pass


@dataclass(frozen=True)
class PatchSpec:
    """一次补丁操作所需的安装身份、哈希和备份元数据。"""

    gateway: Path
    version: str
    build: str
    original_sha256: str
    patched_sha256: str
    manifest: dict[str, object]
    identity_keys: tuple[str, ...]


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def timestamp() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def atomic_write(path: Path, data: bytes, mode: int = 0o600) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, mode)
        os.replace(temporary, path)
    except Exception:
        try:
            os.close(descriptor)
        except OSError:
            pass
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def file_mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def read_gateway(spec: PatchSpec) -> tuple[bytes, str, str]:
    data = spec.gateway.read_bytes()
    digest = sha256(data)
    if digest not in (spec.original_sha256, spec.patched_sha256):
        raise GatewayError(
            f"客户端网关哈希不受支持，拒绝修改：{spec.gateway}\nSHA-256={digest}"
        )
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise GatewayError("客户端网关不是有效 UTF-8，拒绝修改。") from exc
    original_count = text.count(ORIGINAL)
    patched_count = text.count(PATCHED)
    expected_counts = (1, 0) if digest == spec.original_sha256 else (0, 1)
    if (original_count, patched_count) != expected_counts:
        raise GatewayError("客户端网关代码特征不唯一或不符合预期，拒绝修改。")
    return data, text, digest


def backup_paths(version: str, build: str, backup_root: Path) -> tuple[Path, Path]:
    directory = backup_root / f"{version}-{build}"
    return directory / "main.js.original", directory / "manifest.json"


def validate_backup(spec: PatchSpec, backup_root: Path) -> tuple[Path, bytes, dict[str, object]]:
    backup, manifest_path = backup_paths(spec.version, spec.build, backup_root)
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        original = backup.read_bytes()
    except (OSError, ValueError) as exc:
        raise GatewayError(f"原始网关备份或元数据不可读：{backup.parent}") from exc
    if not isinstance(manifest, dict):
        raise GatewayError("原始网关备份元数据格式无效。")
    for key in spec.identity_keys:
        if manifest.get(key) != spec.manifest.get(key):
            raise GatewayError(f"备份元数据与当前客户端不匹配，拒绝使用：{manifest_path}")
    if sha256(original) != spec.original_sha256:
        raise GatewayError(f"原始网关备份哈希校验失败：{backup}")
    return backup, original, manifest


def ensure_backup(spec: PatchSpec, backup_root: Path, original: bytes) -> Path:
    backup, manifest_path = backup_paths(spec.version, spec.build, backup_root)
    if backup.exists() or manifest_path.exists():
        validate_backup(spec, backup_root)
        return backup
    atomic_write(backup, original)
    try:
        atomic_write(
            manifest_path,
            (json.dumps(spec.manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
        )
    except Exception:
        backup.unlink(missing_ok=True)
        manifest_path.unlink(missing_ok=True)
        raise
    validate_backup(spec, backup_root)
    return backup


def apply_patch(spec: PatchSpec, backup_root: Path) -> bool:
    original, text, digest = read_gateway(spec)
    if digest == spec.patched_sha256:
        validate_backup(spec, backup_root)
        return False

    patched = text.replace(ORIGINAL, PATCHED, 1).encode("utf-8")
    if sha256(patched) != spec.patched_sha256:
        raise GatewayError("补丁结果哈希与已核验版本不一致，拒绝写入。")
    backup = ensure_backup(spec, backup_root, original)
    mode = file_mode(spec.gateway)
    if spec.gateway.read_bytes() != original:
        raise GatewayError("客户端网关在备份期间发生变化，拒绝覆盖。")
    try:
        atomic_write(spec.gateway, patched, mode)
        written, _, written_digest = read_gateway(spec)
        if written_digest != spec.patched_sha256 or written != patched:
            raise GatewayError("补丁写入后回读校验失败。")
        if file_mode(spec.gateway) != mode:
            raise GatewayError("补丁写入后文件权限校验失败。")
    except Exception as exc:
        try:
            was_modified = spec.gateway.read_bytes() != original
            if was_modified:
                atomic_write(spec.gateway, original, mode)
                restored = spec.gateway.read_bytes()
                if restored != original or sha256(restored) != spec.original_sha256:
                    raise GatewayError("回滚后的网关哈希或代码特征不一致。")
                if file_mode(spec.gateway) != mode:
                    raise GatewayError("回滚后的文件权限不一致。")
        except Exception as rollback_error:
            raise GatewayError(
                f"补丁写入失败且自动回滚失败：{rollback_error}；原始备份：{backup}"
            ) from exc
        outcome = "已回滚原始文件" if was_modified else "原始文件未改变"
        raise GatewayError(f"补丁写入失败，{outcome}：{exc}") from exc
    return True


def restore(spec: PatchSpec, backup_root: Path) -> bool:
    current, _, digest = read_gateway(spec)
    backup, original, _ = validate_backup(spec, backup_root)
    if digest == spec.original_sha256:
        return False
    mode = file_mode(spec.gateway)
    if spec.gateway.read_bytes() != current:
        raise GatewayError("客户端网关在恢复前发生变化，拒绝覆盖。")
    try:
        atomic_write(spec.gateway, original, mode)
        restored, _, restored_digest = read_gateway(spec)
        if restored_digest != spec.original_sha256 or restored != original:
            raise GatewayError("恢复后的网关哈希或代码特征不一致。")
        if file_mode(spec.gateway) != mode:
            raise GatewayError("恢复后的文件权限不一致。")
    except Exception as exc:
        raise GatewayError(
            f"恢复写入或回读复核失败；原始备份仍保留在：{backup}：{exc}"
        ) from exc
    return True


def launch_record(
    *,
    pid: int,
    token: str,
    platform: str,
    launch_source: str,
    started_at: str | None = None,
    extra: dict[str, object] | None = None,
) -> dict[str, object]:
    record: dict[str, object] = {
        "pid": pid,
        "started_at": started_at or timestamp(),
        "process_start_token": token,
        "proxy_url": PROXY_URL,
        "platform": platform,
        "launch_source": launch_source,
    }
    if extra:
        record.update(extra)
    return record


def write_launch_record(record_path: Path, record: dict[str, object]) -> None:
    atomic_write(record_path, json.dumps(record, ensure_ascii=False).encode("utf-8"))


def read_proxy_health(timeout: float = 3.0, *, hint: str = "") -> dict:
    try:
        with urllib.request.urlopen(f"{PROXY_URL}/__proxy/health", timeout=timeout) as response:
            health = json.load(response)
    except Exception as exc:
        raise GatewayError(
            f"本地代理未响应：{PROXY_URL}/__proxy/health。{hint}"
        ) from exc
    if not isinstance(health, dict) or health.get("status") != "ok":
        raise GatewayError("本地代理健康检查异常。")
    return health
