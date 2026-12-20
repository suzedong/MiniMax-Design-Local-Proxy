"""Windows 与 macOS Design 网关适配器共享的补丁、备份和启动记录逻辑。

平台模块保留安装识别、进程探测、启动方式和健康身份校验等差异；
网关版本档案及原子写入由 gateway_profiles 维护，备份校验、恢复流程和启动记录格式在此统一实现。
"""

from __future__ import annotations

import hashlib
import json
import os
import stat
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path

import gateway_profiles

PROXY_URL = "http://127.0.0.1:8787"
ORIGINAL = "cloudGateway:{baseUrl:(process.env.CLOUD_GATEWAY_BASE_URL??"
PATCHED = "cloudGateway:{baseUrl:(process.env.HILO_LOCAL_CLOUD_GATEWAY_BASE_URL??process.env.CLOUD_GATEWAY_BASE_URL??"
# 第二个替换点：图片 DAG 内置计费估价归零。网关 price() 对命中该映射的
# capability 直接使用固定估价而不经过本地 calculate-cost 归零；零余额时
# billingWaitReason 返回 BILLING_INSUFFICIENT，任务被拦在 waiting_user，
# 不会进入 DAG 提交与本地代理接管路径。归零后 estimatedCredits=0，
# 余额前置校验不再拦截（currentCredits < 0 恒为假）。
DAG_ESTIMATES_ORIGINAL = (
    'IMAGE_DAG_CREDIT_ESTIMATES={"generate_image:multi_shot":60,'
    '"generate_image:relight":60,"generate_image:storyboard":50}'
)
DAG_ESTIMATES_PATCHED = (
    'IMAGE_DAG_CREDIT_ESTIMATES={"generate_image:multi_shot":0,'
    '"generate_image:relight":0,"generate_image:storyboard":0}'
)
TRANSFORM_CLOUD_GATEWAY_ENV_V1 = gateway_profiles.TRANSFORM_CLOUD_GATEWAY_ENV_V1
TRANSFORM_IDS = gateway_profiles.TRANSFORM_IDS
# 保留 gateway_common.atomic_write 的既有公共导入路径和补丁替换点。
atomic_write = gateway_profiles.atomic_write


class GatewayError(RuntimeError):
    pass


class InstallationNotFound(GatewayError):
    """未找到可识别的客户端安装结构。"""


FILE_CHECKING = "checking"
FILE_CHECK_FAILED = "check_failed"
FILE_NOT_INSTALLED = "not_installed"
FILE_UNSUPPORTED_BUILD = "unsupported_build"
FILE_UNKNOWN = "unknown_file"
FILE_ORIGINAL_READY = "original_ready"
FILE_PATCHED_READY = "patched_ready"
FILE_READY_STATES = frozenset({FILE_ORIGINAL_READY, FILE_PATCHED_READY})

BACKUP_AVAILABLE = "available"
BACKUP_MISSING = "missing"
BACKUP_MISMATCH = "mismatch"
BACKUP_INVALID = "invalid"
BACKUP_NOT_NEEDED = "not_needed"

RESTORE_BLOCKED_UPGRADE = "restore_blocked_upgrade"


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


@dataclass(frozen=True)
class PatchCandidate:
    """从当前安装显式生成的补丁候选；路径仅用于与重新发现的安装比对。"""

    platform: str
    version: str
    build: str
    app: Path
    executable: Path
    gateway: Path
    original_sha256: str
    patched_sha256: str

    def __post_init__(self) -> None:
        for name in ("app", "executable", "gateway"):
            object.__setattr__(self, name, Path(getattr(self, name)))
        # 复用档案的版本、Build、平台和哈希严格校验。
        self.profile()

    def profile(self) -> gateway_profiles.GatewayProfile:
        return gateway_profiles.GatewayProfile(
            platform=self.platform,
            version=self.version,
            build=self.build,
            transform_id=TRANSFORM_CLOUD_GATEWAY_ENV_V1,
            original_sha256=self.original_sha256,
            patched_sha256=self.patched_sha256,
        )

    @property
    def suggested_filename(self) -> str:
        return suggested_patch_filename(self.build)

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": 1,
            "platform": self.platform,
            "version": self.version,
            "build": self.build,
            "app": str(self.app),
            "executable": str(self.executable),
            "gateway": str(self.gateway),
            "original_sha256": self.original_sha256,
            "patched_sha256": self.patched_sha256,
        }

    @classmethod
    def from_dict(cls, document: object) -> PatchCandidate:
        fields = {
            "schema_version", "platform", "version", "build", "app",
            "executable", "gateway", "original_sha256", "patched_sha256",
        }
        if not isinstance(document, dict) or set(document) != fields:
            raise GatewayError("补丁候选 JSON 格式无效或含未知字段。")
        if document.get("schema_version") != 1:
            raise GatewayError("补丁候选 schema_version 必须为 1。")
        try:
            return cls(
                platform=document["platform"],
                version=document["version"],
                build=document["build"],
                app=Path(str(document["app"])),
                executable=Path(str(document["executable"])),
                gateway=Path(str(document["gateway"])),
                original_sha256=document["original_sha256"],
                patched_sha256=document["patched_sha256"],
            )
        except (TypeError, ValueError, gateway_profiles.GatewayProfileError) as exc:
            raise GatewayError(f"补丁候选内容无效：{exc}") from exc


def suggested_patch_filename(build: object) -> str:
    if (
        isinstance(build, str)
        and gateway_profiles.VERSION_FIELD_PATTERN.fullmatch(build)
        and ".." not in build
        and not build.endswith(".")
    ):
        return f"main-{build}-patched.js"
    return "main-patched.js"


def patch_original_bytes(data: bytes) -> tuple[bytes, str, str]:
    """把两个已知原版特征分别替换为补丁特征，并返回补丁数据与双哈希。

    cloud_gateway_env_v1 包含两个替换点：cloudGateway baseUrl 环境变量链
    与 IMAGE_DAG_CREDIT_ESTIMATES 计费估价归零。每个替换点的原版特征
    必须恰好出现一次且对应补丁特征不存在。
    """
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise GatewayError("客户端网关不是有效 UTF-8，拒绝生成补丁。") from exc
    original_count = text.count(ORIGINAL)
    patched_count = text.count(PATCHED)
    dag_original_count = text.count(DAG_ESTIMATES_ORIGINAL)
    dag_patched_count = text.count(DAG_ESTIMATES_PATCHED)
    if (patched_count or dag_patched_count) and (original_count or dag_original_count):
        raise GatewayError("客户端网关同时包含原版和补丁特征，拒绝生成补丁。")
    if patched_count or dag_patched_count:
        raise GatewayError("客户端网关已经包含补丁特征；只能从官方原版生成补丁文件。")
    if original_count != 1:
        raise GatewayError(
            f"客户端网关中的 cloudGateway 原版特征出现 {original_count} 次；要求恰好出现 1 次。"
        )
    if dag_original_count != 1:
        raise GatewayError(
            f"客户端网关中的 DAG 计费估价原版特征出现 {dag_original_count} 次；要求恰好出现 1 次。"
        )
    patched_data = (
        text.replace(ORIGINAL, PATCHED, 1)
        .replace(DAG_ESTIMATES_ORIGINAL, DAG_ESTIMATES_PATCHED, 1)
        .encode("utf-8")
    )
    original_digest = sha256(data)
    patched_digest = sha256(patched_data)
    if original_digest == patched_digest:
        raise GatewayError("补丁前后哈希相同，拒绝继续。")
    return patched_data, original_digest, patched_digest


def make_patch_candidate(
    *,
    platform: str,
    version: str,
    build: str,
    app: Path,
    executable: Path,
    gateway: Path,
    data: bytes,
) -> tuple[PatchCandidate, bytes]:
    patched_data, original_digest, patched_digest = patch_original_bytes(data)
    candidate = PatchCandidate(
        platform=platform,
        version=version,
        build=build,
        app=app,
        executable=executable,
        gateway=gateway,
        original_sha256=original_digest,
        patched_sha256=patched_digest,
    )
    return candidate, patched_data


def same_path(left: Path, right: Path) -> bool:
    try:
        return os.path.samefile(left, right)
    except OSError:
        return os.path.normcase(os.path.realpath(left)) == os.path.normcase(
            os.path.realpath(right)
        )


def export_patch_file(
    output_path: Path,
    data: bytes,
    candidate: PatchCandidate,
) -> Path:
    output_path = output_path.expanduser()
    if same_path(output_path, candidate.gateway):
        raise GatewayError("导出路径不能是当前安装的网关文件。")
    if output_path.exists() and output_path.is_dir():
        raise GatewayError(f"导出路径是目录：{output_path}")
    mode = file_mode(output_path) if output_path.exists() else 0o600
    atomic_write(output_path, data, mode)
    try:
        written = output_path.read_bytes()
    except OSError as exc:
        raise GatewayError(f"补丁文件已写入但无法回读校验：{output_path}：{exc}") from exc
    if sha256(written) != candidate.patched_sha256:
        raise GatewayError(f"补丁文件回读哈希与候选不一致：{output_path}")
    return output_path


def ensure_candidate_current(
    candidate: PatchCandidate,
    *,
    platform: str,
    version: str,
    build: str,
    app: Path,
    executable: Path,
    gateway: Path,
) -> None:
    """替换前重新发现安装，并完整复核候选身份和当前原版内容。"""
    actual_identity = {
        "platform": platform,
        "version": version,
        "build": build,
    }
    expected_identity = {
        "platform": candidate.platform,
        "version": candidate.version,
        "build": candidate.build,
    }
    if actual_identity != expected_identity:
        raise GatewayError(
            "当前客户端版本或 Build 已变化，请重新准备替换。"
            f"候选={expected_identity}，当前={actual_identity}"
        )
    for name, actual in (("App", app), ("可执行文件", executable), ("网关", gateway)):
        expected = getattr(candidate, {"App": "app", "可执行文件": "executable", "网关": "gateway"}[name])
        if not same_path(expected, actual):
            raise GatewayError(f"当前{name}路径与候选不一致，请重新准备替换。")
    try:
        data = gateway.read_bytes()
    except OSError as exc:
        raise GatewayError(f"无法重新读取当前网关：{gateway}：{exc}") from exc
    _, original_digest, patched_digest = patch_original_bytes(data)
    if (
        original_digest != candidate.original_sha256
        or patched_digest != candidate.patched_sha256
    ):
        raise GatewayError("当前网关内容或补丁结果已变化，请重新准备替换。")


@dataclass(frozen=True)
class BackupInspection:
    state: str
    error: str | None = None
    backup: Path | None = None
    original: bytes | None = None
    manifest: dict[str, object] | None = None


@dataclass(frozen=True)
class GatewayStatus:
    """平台无关的网关检测结果；profile 仅供进程内执行前复核。"""

    platform: str
    version: str | None
    build: str | None
    file_state: str
    backup_state: str = BACKUP_MISSING
    profile_source: str | None = None
    transform_id: str | None = None
    errors: tuple[str, ...] = ()
    profile: gateway_profiles.GatewayProfile | None = field(
        default=None, repr=False, compare=False
    )
    gateway_path: Path | None = field(default=None, repr=False, compare=False)
    gateway_size: int | None = field(default=None, repr=False, compare=False)
    gateway_mtime_ns: int | None = field(default=None, repr=False, compare=False)

    def matches_file(
        self,
        *,
        platform: str,
        gateway: Path,
        version: str,
        build: str,
        file_stat: os.stat_result,
    ) -> bool:
        return (
            self.platform == platform
            and self.gateway_path == gateway
            and self.version == version
            and self.build == build
            and self.gateway_size == file_stat.st_size
            and self.gateway_mtime_ns == file_stat.st_mtime_ns
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": 1,
            "platform": self.platform,
            "version": self.version,
            "build": self.build,
            "file_state": self.file_state,
            "profile_source": self.profile_source,
            "transform_id": self.transform_id,
            "backup_state": self.backup_state,
            "errors": list(self.errors),
        }

    @property
    def can_launch(self) -> bool:
        return self.file_state in FILE_READY_STATES

    @property
    def can_restore(self) -> bool:
        return self.file_state == FILE_PATCHED_READY and self.backup_state == BACKUP_AVAILABLE

    def require_file_ready(self, action: str) -> None:
        if self.file_state not in FILE_READY_STATES or self.profile is None:
            detail = "\n".join(self.errors) or f"文件状态为 {self.file_state}"
            raise GatewayError(f"{action}前复核未通过，拒绝执行：\n{detail}")


class GatewayStatusResolver:
    """按平台、版本/Build、当前哈希和备份 manifest 生成统一状态。"""

    def __init__(
        self,
        *,
        platform: str,
        registry: gateway_profiles.ProfileRegistry,
        backup_root: Path,
        identity_keys: tuple[str, ...],
        manifest_base: dict[str, object],
    ) -> None:
        self.platform = platform
        self.registry = registry
        self.backup_root = backup_root
        self.identity_keys = identity_keys
        self.manifest_base = manifest_base

    def _manifest(
        self,
        version: str,
        build: str,
        profile: gateway_profiles.GatewayProfile,
        *,
        created_at: bool = False,
    ) -> dict[str, object]:
        manifest = dict(self.manifest_base)
        manifest.update({
            "version": version,
            "build": build,
            "original_sha256": profile.original_sha256,
            "patched_sha256": profile.patched_sha256,
        })
        if created_at:
            manifest["created_at"] = timestamp()
        return manifest

    def patch_spec(
        self,
        gateway: Path,
        version: str,
        build: str,
        profile: gateway_profiles.GatewayProfile,
    ) -> PatchSpec:
        return PatchSpec(
            gateway=gateway,
            version=version,
            build=build,
            original_sha256=profile.original_sha256,
            patched_sha256=profile.patched_sha256,
            manifest=self._manifest(version, build, profile, created_at=True),
            identity_keys=self.identity_keys,
        )

    def resolve_file(self, gateway: Path, version: str, build: str) -> GatewayStatus:
        errors: list[str] = []
        if self.registry.local_error:
            errors.append(f"本地档案未生效：{self.registry.local_error}")
        if not isinstance(version, str) or not version or not isinstance(build, str) or not build:
            errors.append("客户端版本或 Build 读取失败，拒绝继续。")
            return GatewayStatus(
                self.platform, version or None, build or None, FILE_CHECK_FAILED, errors=tuple(errors)
            )
        if not self.registry.supports(self.platform, version, build):
            errors.append(
                f"当前 Build 没有可用网关档案：version={version!r}, build={build!r}；"
                f"可用档案：{self.registry.supported_versions_text(self.platform)}。"
            )
            return GatewayStatus(
                self.platform, version, build, FILE_UNSUPPORTED_BUILD, errors=tuple(errors)
            )
        try:
            digest = sha256(gateway.read_bytes())
        except OSError as exc:
            errors.append(f"无法读取客户端网关：{gateway}：{exc}")
            return GatewayStatus(
                self.platform, version, build, FILE_CHECK_FAILED, errors=tuple(errors)
            )
        try:
            profile = self.registry.match_digest(
                self.platform, build, digest, version=version
            )
        except gateway_profiles.ProfileConflictError as exc:
            errors.append(str(exc))
            return GatewayStatus(
                self.platform, version, build, FILE_CHECK_FAILED, errors=tuple(errors)
            )
        if profile is None:
            errors.append(
                "客户端网关哈希不受支持，拒绝修改："
                f"{gateway}\nSHA-256={digest}"
            )
            return GatewayStatus(
                self.platform, version, build, FILE_UNKNOWN, errors=tuple(errors)
            )
        if profile.transform_id not in TRANSFORM_IDS:
            errors.append(f"网关转换 {profile.transform_id!r} 未注册，拒绝修改。")
            return GatewayStatus(
                self.platform, version, build, FILE_CHECK_FAILED, errors=tuple(errors)
            )
        is_original = digest == profile.original_sha256
        is_patched = digest == profile.patched_sha256
        if is_original == is_patched:
            errors.append(
                f"当前哈希同时匹配原版和补丁版，无法确定文件状态：{digest}"
            )
            return GatewayStatus(
                self.platform, version, build, FILE_CHECK_FAILED, errors=tuple(errors)
            )
        return GatewayStatus(
            platform=self.platform,
            version=version,
            build=build,
            file_state=FILE_ORIGINAL_READY if is_original else FILE_PATCHED_READY,
            profile_source=profile.source,
            transform_id=profile.transform_id,
            errors=tuple(errors),
            profile=profile,
        )

    def resolve(
        self,
        gateway: Path,
        version: str,
        build: str,
        cached: GatewayStatus | None = None,
    ) -> GatewayStatus:
        try:
            file_stat = gateway.stat()
        except OSError:
            file_stat = None
        if (
            cached is not None
            and file_stat is not None
            and cached.matches_file(
                platform=self.platform,
                gateway=gateway,
                version=version,
                build=build,
                file_stat=file_stat,
            )
        ):
            return cached
        status = self._resolve_uncached(gateway, version, build)
        if file_stat is None:
            return status
        return replace(
            status,
            gateway_path=gateway,
            gateway_size=file_stat.st_size,
            gateway_mtime_ns=file_stat.st_mtime_ns,
        )

    def _resolve_uncached(self, gateway: Path, version: str, build: str) -> GatewayStatus:
        status = self.resolve_file(gateway, version, build)
        if status.file_state == FILE_ORIGINAL_READY:
            return replace(status, backup_state=BACKUP_NOT_NEEDED)
        if status.file_state != FILE_PATCHED_READY or status.profile is None:
            return status
        spec = self.patch_spec(gateway, version, build, status.profile)
        inspection = inspect_backup(spec, self.backup_root)
        errors = status.errors
        if inspection.error and inspection.state in {BACKUP_MISMATCH, BACKUP_INVALID}:
            errors = errors + (inspection.error,)
        return replace(status, backup_state=inspection.state, errors=errors)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def timestamp() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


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
    dag_original_count = text.count(DAG_ESTIMATES_ORIGINAL)
    dag_patched_count = text.count(DAG_ESTIMATES_PATCHED)
    if digest == spec.original_sha256:
        expected_counts = (1, 0, 1, 0)
    else:
        expected_counts = (0, 1, 0, 1)
    if (original_count, patched_count, dag_original_count, dag_patched_count) != expected_counts:
        raise GatewayError("客户端网关代码特征不唯一或不符合预期，拒绝修改。")
    return data, text, digest


def backup_paths(
    version: str,
    build: str,
    backup_root: Path,
    original_sha256: str | None = None,
) -> tuple[Path, Path]:
    directory = backup_root / f"{version}-{build}"
    if original_sha256 is not None:
        directory = directory / original_sha256
    return directory / "main.js.original", directory / "manifest.json"


def _backup_candidate_exists(paths: tuple[Path, Path]) -> bool:
    return any(path.exists() for path in paths)


def _inspect_backup_candidate(
    spec: PatchSpec, backup: Path, manifest_path: Path
) -> BackupInspection:
    if not backup.exists() and not manifest_path.exists():
        return BackupInspection(
            BACKUP_MISSING,
            f"原始网关备份不存在：{backup.parent}",
            backup=backup,
        )
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        original = backup.read_bytes()
    except (OSError, ValueError) as exc:
        return BackupInspection(
            BACKUP_INVALID,
            f"原始网关备份或元数据不可读：{backup.parent}（{exc}）",
            backup=backup,
        )
    if not isinstance(manifest, dict):
        return BackupInspection(
            BACKUP_INVALID,
            f"原始网关备份元数据格式无效：{manifest_path}",
            backup=backup,
        )
    missing_keys = [key for key in spec.identity_keys if key not in manifest]
    mismatched_keys = [
        key
        for key in spec.identity_keys
        if key in manifest and manifest.get(key) != spec.manifest.get(key)
    ]
    if mismatched_keys:
        return BackupInspection(
            BACKUP_MISMATCH,
            f"备份元数据与当前客户端不匹配，拒绝使用：{manifest_path}",
            backup=backup,
            original=original,
            manifest=manifest,
        )
    if missing_keys:
        return BackupInspection(
            BACKUP_INVALID,
            f"备份元数据缺少必要字段 {', '.join(missing_keys)}：{manifest_path}",
            backup=backup,
            original=original,
            manifest=manifest,
        )
    if sha256(original) != spec.original_sha256:
        return BackupInspection(
            BACKUP_INVALID,
            f"原始网关备份哈希校验失败：{backup}",
            backup=backup,
            original=original,
            manifest=manifest,
        )
    return BackupInspection(
        BACKUP_AVAILABLE,
        backup=backup,
        original=original,
        manifest=manifest,
    )


def inspect_backup(spec: PatchSpec, backup_root: Path) -> BackupInspection:
    """只读检查当前哈希子目录和旧版平铺位置，不扫描其他 Build 或哈希。"""

    hashed_backup, hashed_manifest = backup_paths(
        spec.version, spec.build, backup_root, spec.original_sha256
    )
    if _backup_candidate_exists((hashed_backup, hashed_manifest)):
        return _inspect_backup_candidate(spec, hashed_backup, hashed_manifest)

    legacy_backup, legacy_manifest = backup_paths(
        spec.version, spec.build, backup_root
    )
    if _backup_candidate_exists((legacy_backup, legacy_manifest)):
        return _inspect_backup_candidate(spec, legacy_backup, legacy_manifest)

    return BackupInspection(
        BACKUP_MISSING,
        "原始网关备份不存在："
        f"哈希目录 {hashed_backup.parent}；旧版平铺目录 {legacy_backup.parent}",
        backup=hashed_backup,
    )


def _is_other_legacy_variant(
    spec: PatchSpec, inspection: BackupInspection, legacy_backup: Path
) -> bool:
    """旧平铺只有在完整、有效且明确属于同 Build 的另一原版哈希时才不阻止新子目录。"""

    manifest = inspection.manifest
    if (
        inspection.state != BACKUP_MISMATCH
        or inspection.backup != legacy_backup
        or inspection.original is None
        or not isinstance(manifest, dict)
        or any(key not in manifest for key in spec.identity_keys)
    ):
        return False
    other_hash = manifest.get("original_sha256")
    if (
        not isinstance(other_hash, str)
        or other_hash == spec.original_sha256
        or len(other_hash) != 64
        or any(character not in "0123456789abcdef" for character in other_hash)
        or sha256(inspection.original) != other_hash
    ):
        return False
    variant_keys = {"original_sha256", "patched_sha256"}
    return all(
        manifest.get(key) == spec.manifest.get(key)
        for key in spec.identity_keys
        if key not in variant_keys
    )


def validate_backup(spec: PatchSpec, backup_root: Path) -> tuple[Path, bytes, dict[str, object]]:
    inspection = inspect_backup(spec, backup_root)
    if (
        inspection.state != BACKUP_AVAILABLE
        or inspection.backup is None
        or inspection.original is None
        or inspection.manifest is None
    ):
        raise GatewayError(inspection.error or "原始网关备份不可用，拒绝恢复。")
    return inspection.backup, inspection.original, inspection.manifest


def ensure_backup(spec: PatchSpec, backup_root: Path, original: bytes) -> Path:
    backup, manifest_path = backup_paths(
        spec.version, spec.build, backup_root, spec.original_sha256
    )
    if _backup_candidate_exists((backup, manifest_path)):
        validate_backup(spec, backup_root)
        return backup

    legacy_backup, legacy_manifest = backup_paths(
        spec.version, spec.build, backup_root
    )
    if _backup_candidate_exists((legacy_backup, legacy_manifest)):
        legacy_inspection = _inspect_backup_candidate(
            spec, legacy_backup, legacy_manifest
        )
        if legacy_inspection.state == BACKUP_AVAILABLE:
            assert legacy_inspection.backup is not None
            return legacy_inspection.backup
        if not _is_other_legacy_variant(spec, legacy_inspection, legacy_backup):
            raise GatewayError(
                legacy_inspection.error or "原始网关备份不可用，拒绝覆盖。"
            )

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


def apply_patch(
    spec: PatchSpec,
    backup_root: Path,
    *,
    require_backup_for_patched: bool = True,
    revalidate: Callable[[], object] | None = None,
) -> bool:
    original, text, digest = read_gateway(spec)
    if digest == spec.patched_sha256:
        if require_backup_for_patched:
            validate_backup(spec, backup_root)
        return False

    patched = (
        text.replace(ORIGINAL, PATCHED, 1)
        .replace(DAG_ESTIMATES_ORIGINAL, DAG_ESTIMATES_PATCHED, 1)
        .encode("utf-8")
    )
    if sha256(patched) != spec.patched_sha256:
        raise GatewayError("补丁结果哈希与已核验版本不一致，拒绝写入。")
    backup = ensure_backup(spec, backup_root, original)
    mode = file_mode(spec.gateway)
    if spec.gateway.read_bytes() != original:
        raise GatewayError("客户端网关在备份期间发生变化，拒绝覆盖。")
    if revalidate is not None:
        revalidate()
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


def restore(
    spec: PatchSpec,
    backup_root: Path,
    *,
    revalidate: Callable[[], object] | None = None,
) -> bool:
    current, _, digest = read_gateway(spec)
    if digest == spec.original_sha256:
        return False
    backup, original, _ = validate_backup(spec, backup_root)
    mode = file_mode(spec.gateway)
    if spec.gateway.read_bytes() != current:
        raise GatewayError("客户端网关在恢复前发生变化，拒绝覆盖。")
    if revalidate is not None:
        revalidate()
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


def _pending_restore_identity(record: dict[str, object]) -> tuple[str, str] | None:
    pending = record.get("pending_restore")
    if not isinstance(pending, dict):
        return None
    version = pending.get("version")
    build = pending.get("build")
    if not isinstance(version, str) or not version or not isinstance(build, str) or not build:
        return None
    return version, build


def launch_record_restore_warning(record: dict[str, object] | None) -> str | None:
    if not isinstance(record, dict) or record.get("restore_state") != RESTORE_BLOCKED_UPGRADE:
        return None
    block = record.get("restore_block")
    if not isinstance(block, dict):
        block = {}
    expected_version = block.get("expected_version") or "未知"
    expected_build = block.get("expected_build") or "未知"
    current_version = block.get("current_version") or "未知"
    current_build = block.get("current_build") or "未知"
    return (
        "检测到 MiniMax Design 已升级：启动记录对应 "
        f"版本 {expected_version} / Build {expected_build}，当前为 "
        f"版本 {current_version} / Build {current_build}。"
        "已阻断旧版本自动恢复，启动记录和旧备份均已保留，不会跨 Build 覆盖当前安装。"
    )


def reconcile_launch_record_restore(
    record: dict[str, object],
    *,
    current_version: str | None,
    current_build: str | None,
) -> tuple[dict[str, object], bool]:
    """在旧启动记录上持久标记升级阻断，不删除进程身份或备份信息。"""
    if record.get("restore_state") == RESTORE_BLOCKED_UPGRADE:
        return record, False
    expected = _pending_restore_identity(record)
    if expected is None or not current_version or not current_build:
        return record, False
    expected_version, expected_build = expected
    if expected_version == current_version and expected_build == current_build:
        return record, False
    updated = dict(record)
    updated["restore_state"] = RESTORE_BLOCKED_UPGRADE
    updated["restore_block"] = {
        "reason": "client_upgraded",
        "expected_version": expected_version,
        "expected_build": expected_build,
        "current_version": current_version,
        "current_build": current_build,
    }
    return updated, True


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
