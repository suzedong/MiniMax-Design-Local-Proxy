"""MiniMax Design 网关的多版本档案、严格校验、本地导入计划与原子持久化。"""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Collection

SCHEMA_VERSION = 1
# 已知转换器注册表。cloud_gateway_env_v1 包含两个替换点：
# 1) cloudGateway baseUrl 环境变量链（HILO_LOCAL_CLOUD_GATEWAY_BASE_URL 优先）；
# 2) IMAGE_DAG_CREDIT_ESTIMATES 计费估价归零（multi_shot/relight/storyboard 60/60/50 → 0），
#    解除零余额下 BILLING_INSUFFICIENT 前置拦截，使任务进入 DAG 提交与本地代理接管路径。
TRANSFORM_CLOUD_GATEWAY_ENV_V1 = "cloud_gateway_env_v1"
TRANSFORM_IDS = frozenset({TRANSFORM_CLOUD_GATEWAY_ENV_V1})
USER_PROFILE_FILENAME = "gateway-profiles.user.json"
PLATFORMS = frozenset({"darwin", "win32"})
PROFILE_FIELDS = frozenset({
    "platform",
    "version",
    "build",
    "transform_id",
    "original_sha256",
    "patched_sha256",
    "override_builtin",
})
SHA256_PATTERN = re.compile(r"^[0-9a-fA-F]{64}$")
IDENTIFIER_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]*$")
VERSION_FIELD_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


class GatewayProfileError(ValueError):
    """档案内容、合并或导入操作无效。"""


class ProfileValidationError(GatewayProfileError):
    """单个档案或 JSON 文档不符合 schema。"""


class ProfileConflictError(GatewayProfileError):
    """档案自然键冲突或存在歧义。"""


class ProfileStoreError(GatewayProfileError):
    """本地档案文件无法读取或现有内容不可合并。"""


class ProfileConfirmationRequired(GatewayProfileError):
    """导入计划包含新增、更新或覆盖，尚未取得确认。"""


class ProfileStoreChanged(GatewayProfileError):
    """生成导入计划后，现有档案文件已被其他操作修改。"""


def _safe_version_field(name: str, value: Any) -> str:
    if not isinstance(value, str) or not value:
        raise ProfileValidationError(f"{name} 必须是非空字符串")
    if (
        not VERSION_FIELD_PATTERN.fullmatch(value)
        or ".." in value
        or value.endswith(".")
    ):
        raise ProfileValidationError(f"{name} 包含不安全的路径字符")
    return value


@dataclass(frozen=True)
class GatewayProfile:
    platform: str
    version: str
    build: str
    transform_id: str
    original_sha256: str
    patched_sha256: str
    override_builtin: bool = False
    source: str = "local"

    def __post_init__(self) -> None:
        if not isinstance(self.platform, str) or self.platform not in PLATFORMS:
            raise ProfileValidationError(f"不支持的平台：{self.platform!r}")
        version = _safe_version_field("version", self.version)
        build = _safe_version_field("build", self.build)
        if not build.startswith(f"{version}."):
            raise ProfileValidationError("version 必须与 build 的版本前缀一致")
        if not isinstance(self.transform_id, str) or not IDENTIFIER_PATTERN.fullmatch(
            self.transform_id
        ):
            raise ProfileValidationError("transform_id 格式无效")
        for name in ("original_sha256", "patched_sha256"):
            value = getattr(self, name)
            if not isinstance(value, str) or not SHA256_PATTERN.fullmatch(value):
                raise ProfileValidationError(f"{name} 必须是 64 位十六进制 SHA-256")
        if not isinstance(self.override_builtin, bool):
            raise ProfileValidationError("override_builtin 必须是布尔值")
        if not isinstance(self.source, str) or self.source not in {
            "builtin",
            "local",
            "local_override",
        }:
            raise ProfileValidationError(f"未知档案来源：{self.source!r}")
        object.__setattr__(self, "version", version)
        object.__setattr__(self, "build", build)
        object.__setattr__(self, "original_sha256", self.original_sha256.lower())
        object.__setattr__(self, "patched_sha256", self.patched_sha256.lower())

    @property
    def key(self) -> tuple[str, str, str]:
        return self.platform, self.build, self.original_sha256

    def equivalent_content(self, other: GatewayProfile) -> bool:
        return all(
            getattr(self, field) == getattr(other, field)
            for field in (
                "platform",
                "version",
                "build",
                "transform_id",
                "original_sha256",
                "patched_sha256",
            )
        )

    def to_document_entry(self) -> dict[str, object]:
        entry: dict[str, object] = {
            "platform": self.platform,
            "version": self.version,
            "build": self.build,
            "transform_id": self.transform_id,
            "original_sha256": self.original_sha256,
            "patched_sha256": self.patched_sha256,
        }
        if self.override_builtin:
            entry["override_builtin"] = True
        return entry


def _builtin(
    platform: str,
    version: str,
    build: str,
    original_sha256: str,
    patched_sha256: str,
) -> GatewayProfile:
    return GatewayProfile(
        platform=platform,
        version=version,
        build=build,
        transform_id=TRANSFORM_CLOUD_GATEWAY_ENV_V1,
        original_sha256=original_sha256,
        patched_sha256=patched_sha256,
        source="builtin",
    )


# 已核验记录只增不删；同一 Build 的不同原始文件由 original_sha256 区分。
# cloud_gateway_env_v1 自 2026-12-20 起包含两个替换点（cloudGateway 环境变量链 +
# IMAGE_DAG_CREDIT_ESTIMATES 计费估价归零），patched_sha256 为双补丁结果；
# 单补丁时期的历史 patched_sha256 不再匹配任何文件，旧档案需按新哈希重建。
BUILTIN_PROFILES: tuple[GatewayProfile, ...] = (
    _builtin(
        "darwin",
        "4.0.18",
        "4.0.18.174",
        "39c21f67579c8aab7e43e585a6fd9e9b402735a6ecaa6db9ef4f1a370c3118f8",
        "6a3699732e64798c407cf12f8e0817f4f321a338986c1e1622ccba9640e62b31",
    ),
    _builtin(
        "darwin",
        "4.0.19",
        "4.0.19.176",
        "e2f8e1b259fdc6c4fe563c5539078ae30443e33b12c84111d4461c02b02c1900",
        "4e6ead6b5388226a08518445cae9bb1d0de009d1038daf427375e2d4b3236d20",
    ),
    _builtin(
        "darwin",
        "4.0.20",
        "4.0.20.178",
        "d4ae9c6620334945e42193b63416b27336465c335922a5c935e29293585dae2d",
        "02c21966307fd15dffca121699389638b63be82b5e65ef826930ce6e81a81041",
    ),
    _builtin(
        "win32",
        "4.0.18",
        "4.0.18.174",
        "39c21f67579c8aab7e43e585a6fd9e9b402735a6ecaa6db9ef4f1a370c3118f8",
        "6a3699732e64798c407cf12f8e0817f4f321a338986c1e1622ccba9640e62b31",
    ),
    _builtin(
        "win32",
        "4.0.19",
        "4.0.19.176",
        "e2f8e1b259fdc6c4fe563c5539078ae30443e33b12c84111d4461c02b02c1900",
        "4e6ead6b5388226a08518445cae9bb1d0de009d1038daf427375e2d4b3236d20",
    ),
    _builtin(
        "win32",
        "4.0.20",
        "4.0.20.178",
        "d4ae9c6620334945e42193b63416b27336465c335922a5c935e29293585dae2d",
        "02c21966307fd15dffca121699389638b63be82b5e65ef826930ce6e81a81041",
    ),
)


def _transform_ids(known_transform_ids: Collection[str] | None) -> Collection[str]:
    if known_transform_ids is not None:
        return known_transform_ids
    return TRANSFORM_IDS


def _check_transform(
    profile: GatewayProfile, known_transform_ids: Collection[str]
) -> None:
    if profile.transform_id not in known_transform_ids:
        raise ProfileValidationError(
            f"transform_id {profile.transform_id!r} 未在当前版本注册"
        )


def parse_profile_document(
    document: object,
    *,
    known_transform_ids: Collection[str] | None = None,
) -> tuple[GatewayProfile, ...]:
    """严格解析 schema v1；未知字段、重复自然键和未知转换器均拒绝。"""
    transforms = _transform_ids(known_transform_ids)
    if not isinstance(document, dict):
        raise ProfileValidationError("档案 JSON 顶层必须是对象")
    unknown_top_level = set(document) - {"schema_version", "profiles"}
    if unknown_top_level:
        raise ProfileValidationError(
            f"档案 JSON 含未知顶层字段：{', '.join(sorted(map(str, unknown_top_level)))}"
        )
    schema_version = document.get("schema_version")
    if (
        not isinstance(schema_version, int)
        or isinstance(schema_version, bool)
        or schema_version != SCHEMA_VERSION
    ):
        raise ProfileValidationError(f"schema_version 必须为 {SCHEMA_VERSION}")
    entries = document.get("profiles")
    if not isinstance(entries, list):
        raise ProfileValidationError("profiles 必须是数组")

    parsed: list[GatewayProfile] = []
    seen: dict[tuple[str, str, str], int] = {}
    for index, entry in enumerate(entries):
        location = f"profiles[{index}]"
        if not isinstance(entry, dict):
            raise ProfileValidationError(f"{location} 必须是对象")
        unknown_fields = set(entry) - PROFILE_FIELDS
        if unknown_fields:
            raise ProfileValidationError(
                f"{location} 含未知字段：{', '.join(sorted(map(str, unknown_fields)))}"
            )
        missing = PROFILE_FIELDS - {"override_builtin"} - set(entry)
        if missing:
            raise ProfileValidationError(
                f"{location} 缺少字段：{', '.join(sorted(missing))}"
            )
        try:
            profile = GatewayProfile(
                platform=entry["platform"],
                version=entry["version"],
                build=entry["build"],
                transform_id=entry["transform_id"],
                original_sha256=entry["original_sha256"],
                patched_sha256=entry["patched_sha256"],
                override_builtin=entry.get("override_builtin", False),
            )
            _check_transform(profile, transforms)
        except GatewayProfileError as exc:
            raise ProfileValidationError(f"{location} 无效：{exc}") from exc
        if profile.key in seen:
            raise ProfileValidationError(
                f"{location} 与 profiles[{seen[profile.key]}] 的自然键重复："
                f"platform={profile.platform}, build={profile.build}, "
                f"original_sha256={profile.original_sha256}"
            )
        seen[profile.key] = index
        parsed.append(profile)
    return tuple(parsed)


def parse_profile_bytes(
    data: bytes,
    *,
    known_transform_ids: Collection[str] | None = None,
) -> tuple[GatewayProfile, ...]:
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ProfileValidationError("档案 JSON 必须使用 UTF-8 编码") from exc
    try:
        document = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ProfileValidationError(
            f"档案 JSON 解析失败（第 {exc.lineno} 行第 {exc.colno} 列）：{exc.msg}"
        ) from exc
    return parse_profile_document(document, known_transform_ids=known_transform_ids)


def load_local_profiles(
    path: Path,
    *,
    known_transform_ids: Collection[str] | None = None,
) -> tuple[GatewayProfile, ...]:
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        return ()
    except OSError as exc:
        raise ProfileStoreError(f"无法读取本地网关档案 {path}：{exc}") from exc
    try:
        return parse_profile_bytes(data, known_transform_ids=known_transform_ids)
    except GatewayProfileError as exc:
        raise ProfileStoreError(f"本地网关档案 {path} 无效：{exc}") from exc


def merge_local_profiles(
    local_profiles: tuple[GatewayProfile, ...] | list[GatewayProfile],
    *,
    builtin_profiles: tuple[GatewayProfile, ...] = BUILTIN_PROFILES,
    known_transform_ids: Collection[str] | None = None,
) -> tuple[GatewayProfile, ...]:
    """把整份本地档案合并到内置档案；任一冲突都会拒绝整份本地档案。"""
    transforms = _transform_ids(known_transform_ids)
    builtin_by_key = {profile.key: profile for profile in builtin_profiles}
    if len(builtin_by_key) != len(builtin_profiles):
        raise ProfileConflictError("内置网关档案存在重复自然键")
    effective = dict(builtin_by_key)
    seen_local: set[tuple[str, str, str]] = set()

    for profile in local_profiles:
        _check_transform(profile, transforms)
        if profile.key in seen_local:
            raise ProfileConflictError(f"本地档案存在重复自然键：{profile.key}")
        seen_local.add(profile.key)
        builtin = builtin_by_key.get(profile.key)
        if builtin is None:
            if profile.override_builtin:
                raise ProfileConflictError(
                    "override_builtin 只能用于已存在的同键内置档案："
                    f"platform={profile.platform}, build={profile.build}, "
                    f"original_sha256={profile.original_sha256}"
                )
            effective[profile.key] = replace(profile, source="local")
            continue
        if profile.equivalent_content(builtin):
            # 与内置记录完全相同的导入是幂等重复项，不覆盖内置来源。
            continue
        if not profile.override_builtin:
            raise ProfileConflictError(
                "本地档案与内置档案冲突且未声明 override_builtin："
                f"platform={profile.platform}, build={profile.build}, "
                f"original_sha256={profile.original_sha256}"
            )
        effective[profile.key] = replace(profile, source="local_override")
    return tuple(sorted(effective.values(), key=lambda item: item.key))


@dataclass(frozen=True)
class ProfileRegistry:
    profiles: tuple[GatewayProfile, ...]
    local_profiles: tuple[GatewayProfile, ...] = ()
    local_error: str | None = None
    path: Path | None = None
    local_digest: str | None = None

    def for_build(self, platform: str, build: str) -> tuple[GatewayProfile, ...]:
        return tuple(
            profile
            for profile in self.profiles
            if profile.platform == platform and profile.build == build
        )

    def supports(self, platform: str, version: str, build: str) -> bool:
        return any(
            profile.version == version and profile.build == build
            for profile in self.for_build(platform, build)
        )

    def supported_versions_text(self, platform: str) -> str:
        versions = sorted({
            f"{profile.version}（{profile.build}）"
            for profile in self.profiles
            if profile.platform == platform
        })
        return "、".join(versions) if versions else "无可用档案"

    def match_digest(
        self,
        platform: str,
        build: str,
        digest: str,
        *,
        version: str | None = None,
    ) -> GatewayProfile | None:
        candidates = self.for_build(platform, build)
        if version is not None:
            candidates = tuple(profile for profile in candidates if profile.version == version)
        originals = [
            profile for profile in candidates if profile.original_sha256 == digest
        ]
        if len(originals) > 1:
            raise ProfileConflictError(
                f"当前原始哈希匹配多个档案：platform={platform}, build={build}, "
                f"sha256={digest}"
            )
        patched = [profile for profile in candidates if profile.patched_sha256 == digest]
        if len(patched) > 1:
            raise ProfileConflictError(
                f"当前补丁哈希匹配多个档案，拒绝任选备份：platform={platform}, "
                f"build={build}, sha256={digest}"
            )
        if originals and patched:
            raise ProfileConflictError(
                f"当前哈希同时匹配原版和补丁档案，无法确定状态：platform={platform}, "
                f"build={build}, sha256={digest}"
            )
        if originals:
            return originals[0]
        return patched[0] if patched else None


def load_registry(
    path: Path,
    *,
    known_transform_ids: Collection[str] | None = None,
) -> ProfileRegistry:
    """加载有效内置档案；本地文件失败时保留内置并返回具体错误。"""
    transforms = _transform_ids(known_transform_ids)
    existing_bytes: bytes | None = None
    local_profiles: tuple[GatewayProfile, ...] = ()
    try:
        existing_bytes = _optional_file_bytes(path)
        if existing_bytes is not None:
            local_profiles = parse_profile_bytes(
                existing_bytes, known_transform_ids=transforms
            )
        profiles = merge_local_profiles(
            local_profiles, known_transform_ids=transforms
        )
    except GatewayProfileError as exc:
        return ProfileRegistry(
            profiles=BUILTIN_PROFILES,
            local_profiles=local_profiles,
            local_error=str(exc),
            path=path,
            local_digest=_bytes_digest(existing_bytes),
        )
    return ProfileRegistry(
        profiles=profiles,
        local_profiles=local_profiles,
        path=path,
        local_digest=_bytes_digest(existing_bytes),
    )


@dataclass(frozen=True)
class ProfileImportChange:
    action: str
    incoming: GatewayProfile
    previous: GatewayProfile | None = None

    @property
    def key(self) -> tuple[str, str, str]:
        return self.incoming.key


@dataclass(frozen=True)
class ProfileImportPlan:
    path: Path
    changes: tuple[ProfileImportChange, ...]
    resulting_local: tuple[GatewayProfile, ...]
    existing_digest: str | None
    existing_invalid_error: str | None = None
    replace_invalid: bool = False

    @property
    def requires_confirmation(self) -> bool:
        return self.replace_invalid or any(
            change.action in {"add", "update", "override_builtin", "remove_override"}
            for change in self.changes
        )

    @property
    def has_changes(self) -> bool:
        return self.replace_invalid or any(
            change.action != "unchanged" for change in self.changes
        )


@dataclass(frozen=True)
class ProfileRemovalPlan:
    path: Path
    removed: GatewayProfile
    resulting_local: tuple[GatewayProfile, ...]
    existing_digest: str | None


def _optional_file_bytes(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise ProfileStoreError(f"无法读取现有本地网关档案 {path}：{exc}") from exc


def _bytes_digest(data: bytes | None) -> str | None:
    return hashlib.sha256(data).hexdigest() if data is not None else None


def plan_import_document(
    path: Path,
    document: object,
    *,
    replace_invalid: bool = False,
    known_transform_ids: Collection[str] | None = None,
    builtin_profiles: tuple[GatewayProfile, ...] = BUILTIN_PROFILES,
) -> ProfileImportPlan:
    """生成差异计划但不写文件；现有损坏文件只有显式允许替换时才可继续。"""
    transforms = _transform_ids(known_transform_ids)
    incoming = parse_profile_document(document, known_transform_ids=transforms)
    existing_bytes = _optional_file_bytes(path)
    existing_invalid_error: str | None = None
    if existing_bytes is None:
        existing: tuple[GatewayProfile, ...] = ()
    else:
        try:
            existing = parse_profile_bytes(
                existing_bytes, known_transform_ids=transforms
            )
            # 合并校验会检查 override_builtin 是否仍指向现存内置记录。
            merge_local_profiles(
                existing,
                builtin_profiles=builtin_profiles,
                known_transform_ids=transforms,
            )
        except GatewayProfileError as exc:
            existing = ()
            existing_invalid_error = str(exc)
            if not replace_invalid:
                raise ProfileStoreError(
                    f"现有本地网关档案无法解析或合并，未尝试自动合并：{exc}\n"
                    "如确认弃用该文件，可在导入预览中选择替换。"
                ) from exc

    builtin_by_key = {profile.key: profile for profile in builtin_profiles}
    existing_by_key = {profile.key: profile for profile in existing}
    result_by_key = dict(existing_by_key)
    changes: list[ProfileImportChange] = []

    for profile in incoming:
        _check_transform(profile, transforms)
        builtin = builtin_by_key.get(profile.key)
        previous = existing_by_key.get(profile.key)
        if profile.override_builtin and builtin is None:
            raise ProfileConflictError(
                "override_builtin 只能用于已存在的同键内置档案："
                f"platform={profile.platform}, build={profile.build}, "
                f"original_sha256={profile.original_sha256}"
            )
        if builtin is not None and not profile.equivalent_content(builtin):
            if not profile.override_builtin:
                raise ProfileConflictError(
                    f"导入档案与内置记录冲突：{profile.key}；"
                    "如确认覆盖内置转换参数，必须设置 override_builtin=true。"
                )

        if builtin is not None and profile.equivalent_content(builtin):
            if previous is not None and not previous.equivalent_content(builtin):
                changes.append(
                    ProfileImportChange("remove_override", profile, previous)
                )
                result_by_key.pop(profile.key, None)
            else:
                changes.append(ProfileImportChange("unchanged", profile, previous))
            continue

        if previous is not None and previous.equivalent_content(profile):
            changes.append(ProfileImportChange("unchanged", profile, previous))
            continue

        if previous is not None:
            action = "update"
        elif builtin is not None:
            action = "override_builtin"
        else:
            action = "add"
        source = "local_override" if builtin is not None else "local"
        stored = replace(profile, source=source)
        result_by_key[profile.key] = stored
        changes.append(ProfileImportChange(action, stored, previous or builtin))

    resulting_local = tuple(sorted(result_by_key.values(), key=lambda item: item.key))
    return ProfileImportPlan(
        path=path,
        changes=tuple(changes),
        resulting_local=resulting_local,
        existing_digest=_bytes_digest(existing_bytes),
        existing_invalid_error=existing_invalid_error,
        replace_invalid=replace_invalid and existing_invalid_error is not None,
    )


def plan_import_file(
    path: Path,
    import_path: Path,
    *,
    replace_invalid: bool = False,
    known_transform_ids: Collection[str] | None = None,
) -> ProfileImportPlan:
    try:
        data = import_path.read_bytes()
    except OSError as exc:
        raise ProfileStoreError(f"无法读取待导入网关档案 {import_path}：{exc}") from exc
    try:
        document = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ProfileValidationError(f"待导入档案不是有效 UTF-8 JSON：{exc}") from exc
    return plan_import_document(
        path,
        document,
        replace_invalid=replace_invalid,
        known_transform_ids=known_transform_ids,
    )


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


def _write_local_profiles(
    path: Path, resulting_local: tuple[GatewayProfile, ...]
) -> None:
    document = {
        "schema_version": SCHEMA_VERSION,
        "profiles": [profile.to_document_entry() for profile in resulting_local],
    }
    data = (json.dumps(document, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    atomic_write(path, data, 0o600)


def plan_automatic_profile(
    path: Path,
    profile: GatewayProfile,
    *,
    known_transform_ids: Collection[str] | None = None,
    builtin_profiles: tuple[GatewayProfile, ...] = BUILTIN_PROFILES,
) -> ProfileImportPlan:
    """为当前安装自动登记档案；只接受新增或完全一致的幂等条目。"""
    transforms = _transform_ids(known_transform_ids)
    plan = plan_import_document(
        path,
        {
            "schema_version": SCHEMA_VERSION,
            "profiles": [profile.to_document_entry()],
        },
        known_transform_ids=transforms,
        builtin_profiles=builtin_profiles,
    )
    if plan.existing_invalid_error or plan.replace_invalid:
        raise ProfileStoreError("本地档案存储无效，拒绝自动替换；请人工检查或导入。")
    if len(plan.changes) != 1:
        raise ProfileConflictError("自动档案计划必须只包含当前安装的一个条目。")
    change = plan.changes[0]
    if change.action not in {"add", "unchanged"}:
        raise ProfileConflictError(
            f"当前安装要求{change.action}已有档案，控制台不会自动更新或覆盖。"
            "请核对版本和双哈希后，通过档案导入流程人工处理。"
        )
    merged = merge_local_profiles(
        plan.resulting_local,
        known_transform_ids=transforms,
        builtin_profiles=builtin_profiles,
    )
    registry = ProfileRegistry(profiles=merged)
    for digest in (profile.original_sha256, profile.patched_sha256):
        matched = registry.match_digest(
            profile.platform, profile.build, digest, version=profile.version
        )
        if matched is None or not matched.equivalent_content(profile):
            raise ProfileConflictError(
                "自动档案计划存在哈希冲突或匹配结果不一致，拒绝继续；"
                "请人工检查本地档案。"
            )
    return plan


def commit_import_plan(plan: ProfileImportPlan, *, confirmed: bool = False) -> bool:
    """确认后原子写入；返回是否实际变更，重复档案不会重写文件。"""
    if plan.requires_confirmation and not confirmed:
        raise ProfileConfirmationRequired("该导入包含变更，必须在预览后明确确认")
    current_digest = _bytes_digest(_optional_file_bytes(plan.path))
    if current_digest != plan.existing_digest:
        raise ProfileStoreChanged("现有本地网关档案在预览后已发生变化，请重新预览")
    if not plan.has_changes:
        return False
    _write_local_profiles(plan.path, plan.resulting_local)
    return True


def plan_remove_local_profile(
    path: Path,
    key: tuple[str, str, str],
    *,
    expected_digest: str | None,
    known_transform_ids: Collection[str] | None = None,
) -> ProfileRemovalPlan:
    """为本地条目生成删除计划；键和文件摘要必须与设置页目录一致。"""
    if (
        not isinstance(key, (tuple, list))
        or len(key) != 3
        or not all(isinstance(part, str) for part in key)
    ):
        raise ProfileValidationError("待删除档案的自然键无效")
    normalized_key = (key[0], key[1], key[2])
    transforms = _transform_ids(known_transform_ids)
    existing_bytes = _optional_file_bytes(path)
    current_digest = _bytes_digest(existing_bytes)
    if current_digest != expected_digest:
        raise ProfileStoreChanged("本地网关档案在刷新后已发生变化，请重新刷新后再删除")
    if existing_bytes is None:
        raise ProfileStoreError("本地网关档案不存在，请刷新目录")
    existing = parse_profile_bytes(existing_bytes, known_transform_ids=transforms)
    matches = [profile for profile in existing if profile.key == normalized_key]
    if not matches:
        raise ProfileStoreError("该本地档案条目不存在或已变化，请刷新目录")
    removed = matches[0]
    resulting_local = tuple(
        profile for profile in existing if profile.key != normalized_key
    )
    try:
        merge_local_profiles(resulting_local, known_transform_ids=transforms)
    except GatewayProfileError as exc:
        raise ProfileStoreError(
            "删除后剩余本地档案仍无法通过校验，未写入；请使用完整档案替换："
            f"{exc}"
        ) from exc
    return ProfileRemovalPlan(
        path=path,
        removed=removed,
        resulting_local=resulting_local,
        existing_digest=current_digest,
    )


def commit_removal_plan(
    plan: ProfileRemovalPlan, *, confirmed: bool = False
) -> None:
    """确认删除后再次比较摘要并原子写入剩余档案。"""
    if not confirmed:
        raise ProfileConfirmationRequired("删除本地档案条目必须明确确认")
    current_digest = _bytes_digest(_optional_file_bytes(plan.path))
    if current_digest != plan.existing_digest:
        raise ProfileStoreChanged("本地网关档案在确认后已发生变化，请重新刷新后再删除")
    _write_local_profiles(plan.path, plan.resulting_local)
