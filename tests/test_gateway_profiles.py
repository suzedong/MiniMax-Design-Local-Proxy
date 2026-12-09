import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import gateway_common  # noqa: E402
import gateway_profiles as profiles  # noqa: E402


def sha(label: str) -> str:
    return hashlib.sha256(label.encode("utf-8")).hexdigest()


def make_profile(
    *,
    platform: str = "win32",
    version: str = "4.0.20",
    build: str = "4.0.20.178",
    original: str = "original-a",
    patched: str = "patched-a",
    override_builtin: bool = False,
) -> profiles.GatewayProfile:
    return profiles.GatewayProfile(
        platform=platform,
        version=version,
        build=build,
        transform_id=gateway_common.TRANSFORM_CLOUD_GATEWAY_ENV_V1,
        original_sha256=sha(original),
        patched_sha256=sha(patched),
        override_builtin=override_builtin,
    )


def document(*entries: profiles.GatewayProfile) -> dict[str, object]:
    return {
        "schema_version": 1,
        "profiles": [entry.to_document_entry() for entry in entries],
    }


class GatewayProfileTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="gateway-profiles-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.path = self.root / "gateway-profiles.user.json"

    def write_json(self, value: object) -> None:
        self.path.write_text(json.dumps(value), encoding="utf-8")

    def test_builtin_registry_preserves_migrated_versions(self) -> None:
        keys = {profile.key for profile in profiles.BUILTIN_PROFILES}
        self.assertEqual(
            keys,
            {
                (
                    "darwin",
                    "4.0.18.174",
                    "39c21f67579c8aab7e43e585a6fd9e9b402735a6ecaa6db9ef4f1a370c3118f8",
                ),
                (
                    "darwin",
                    "4.0.19.176",
                    "e2f8e1b259fdc6c4fe563c5539078ae30443e33b12c84111d4461c02b02c1900",
                ),
                (
                    "darwin",
                    "4.0.20.178",
                    "d4ae9c6620334945e42193b63416b27336465c335922a5c935e29293585dae2d",
                ),
                (
                    "win32",
                    "4.0.18.174",
                    "39c21f67579c8aab7e43e585a6fd9e9b402735a6ecaa6db9ef4f1a370c3118f8",
                ),
                (
                    "win32",
                    "4.0.19.176",
                    "e2f8e1b259fdc6c4fe563c5539078ae30443e33b12c84111d4461c02b02c1900",
                ),
                (
                    "win32",
                    "4.0.20.178",
                    "d4ae9c6620334945e42193b63416b27336465c335922a5c935e29293585dae2d",
                ),
            },
        )
        self.assertEqual(len(keys), len(profiles.BUILTIN_PROFILES))
        macos_4020 = next(
            item
            for item in profiles.BUILTIN_PROFILES
            if item.platform == "darwin" and item.build == "4.0.20.178"
        )
        self.assertEqual(
            macos_4020.patched_sha256,
            "49e0e14c54d300a56ece02a075e735d329c2827d2e8de156643659c034aad9b1",
        )
        self.assertTrue(all(profile.source == "builtin" for profile in profiles.BUILTIN_PROFILES))

    def test_parse_normalizes_hashes_and_rejects_invalid_documents(self) -> None:
        profile = make_profile()
        raw = profile.to_document_entry()
        raw["original_sha256"] = profile.original_sha256.upper()
        parsed = profiles.parse_profile_document({"schema_version": 1, "profiles": [raw]})
        self.assertEqual(parsed[0].original_sha256, profile.original_sha256)

        invalid_documents = {
            "top-level unknown field": {**document(profile), "scripts": []},
            "schema bool": {"schema_version": True, "profiles": []},
            "schema newer": {"schema_version": 2, "profiles": []},
            "profiles object": {"schema_version": 1, "profiles": {}},
            "entry unknown field": {
                "schema_version": 1,
                "profiles": [{**profile.to_document_entry(), "patch_url": "https://x"}],
            },
            "missing field": {
                "schema_version": 1,
                "profiles": [{
                    key: value
                    for key, value in profile.to_document_entry().items()
                    if key != "patched_sha256"
                }],
            },
            "invalid platform type": {
                "schema_version": 1,
                "profiles": [{**profile.to_document_entry(), "platform": []}],
            },
            "invalid override type": {
                "schema_version": 1,
                "profiles": [{**profile.to_document_entry(), "override_builtin": "true"}],
            },
            "invalid hash": {
                "schema_version": 1,
                "profiles": [{
                    **profile.to_document_entry(),
                    "original_sha256": "not-a-hash",
                }],
            },
            "version mismatch": {
                "schema_version": 1,
                "profiles": [{**profile.to_document_entry(), "version": "4.0.19"}],
            },
            "unsafe build": {
                "schema_version": 1,
                "profiles": [{**profile.to_document_entry(), "build": "../4.0.20.178"}],
            },
            "unknown transform": {
                "schema_version": 1,
                "profiles": [{
                    **profile.to_document_entry(),
                    "transform_id": "arbitrary_command",
                }],
            },
            "duplicate natural key": document(profile, profile),
        }
        for name, value in invalid_documents.items():
            with self.subTest(name=name):
                with self.assertRaises(profiles.ProfileValidationError):
                    profiles.parse_profile_document(value)

    def test_merge_appends_same_build_variants_and_enforces_override(self) -> None:
        first = make_profile(original="variant-a", patched="patched-a")
        second = make_profile(original="variant-b", patched="patched-b")
        merged = profiles.merge_local_profiles([first, second])
        registry = profiles.ProfileRegistry(merged)
        self.assertEqual(
            registry.match_digest("win32", first.build, first.original_sha256),
            first,
        )
        self.assertEqual(
            registry.match_digest("win32", second.build, second.original_sha256),
            second,
        )

        builtin = next(
            profile
            for profile in profiles.BUILTIN_PROFILES
            if profile.platform == "win32" and profile.version == "4.0.20"
        )
        conflicting = profiles.replace(builtin, patched_sha256=sha("different-patch"))
        with self.assertRaisesRegex(profiles.ProfileConflictError, "override_builtin"):
            profiles.merge_local_profiles([first, conflicting])

        overridden = profiles.replace(conflicting, override_builtin=True)
        merged = profiles.merge_local_profiles([overridden])
        effective = next(profile for profile in merged if profile.key == builtin.key)
        self.assertEqual(effective.patched_sha256, sha("different-patch"))
        self.assertEqual(effective.source, "local_override")

        illegal_override = make_profile(
            original="new-variant", override_builtin=True
        )
        with self.assertRaisesRegex(profiles.ProfileConflictError, "只能用于"):
            profiles.merge_local_profiles([illegal_override])

        duplicate = profiles.replace(builtin, source="local")
        self.assertEqual(profiles.merge_local_profiles([duplicate]), profiles.BUILTIN_PROFILES)

    def test_invalid_local_file_disables_only_local_profiles(self) -> None:
        self.write_json({"schema_version": 1, "profiles": [{"unknown": True}]})
        registry = profiles.load_registry(self.path)
        self.assertIsNotNone(registry.local_error)
        self.assertIn("未知字段", registry.local_error)
        self.assertEqual(registry.profiles, profiles.BUILTIN_PROFILES)

        builtin = next(iter(profiles.BUILTIN_PROFILES))
        conflict = profiles.replace(builtin, patched_sha256=sha("conflict"))
        self.write_json(document(conflict))
        registry = profiles.load_registry(self.path)
        self.assertIn("override_builtin", registry.local_error)
        self.assertEqual(registry.profiles, profiles.BUILTIN_PROFILES)

    def test_match_digest_rejects_patched_ambiguity(self) -> None:
        first = make_profile(original="one", patched="shared")
        second = make_profile(original="two", patched="shared")
        registry = profiles.ProfileRegistry((first, second))
        with self.assertRaisesRegex(profiles.ProfileConflictError, "匹配多个"):
            registry.match_digest("win32", first.build, first.patched_sha256)
        self.assertIsNone(
            registry.match_digest("win32", first.build, sha("unknown"))
        )

    def test_import_plan_requires_confirmation_for_add_and_update(self) -> None:
        added = make_profile(original="imported", patched="imported-patch")
        plan = profiles.plan_import_document(self.path, document(added))
        self.assertEqual(plan.changes[0].action, "add")
        self.assertTrue(plan.requires_confirmation)
        self.assertFalse(self.path.exists())
        with self.assertRaises(profiles.ProfileConfirmationRequired):
            profiles.commit_import_plan(plan)
        self.assertFalse(self.path.exists())
        self.assertTrue(profiles.commit_import_plan(plan, confirmed=True))
        self.assertEqual(
            profiles.load_local_profiles(self.path)[0].original_sha256,
            added.original_sha256,
        )

        updated = make_profile(original="imported", patched="new-patch")
        update_plan = profiles.plan_import_document(self.path, document(updated))
        self.assertEqual(update_plan.changes[0].action, "update")
        self.assertEqual(update_plan.changes[0].previous, added)
        self.assertTrue(update_plan.requires_confirmation)
        self.assertEqual(
            profiles.load_local_profiles(self.path)[0].patched_sha256,
            added.patched_sha256,
        )
        self.assertTrue(profiles.commit_import_plan(update_plan, confirmed=True))
        self.assertEqual(
            profiles.load_local_profiles(self.path)[0].patched_sha256,
            sha("new-patch"),
        )

    def test_import_builtin_override_requires_explicit_flag(self) -> None:
        builtin = next(
            profile
            for profile in profiles.BUILTIN_PROFILES
            if profile.platform == "darwin" and profile.version == "4.0.19"
        )
        changed = profiles.replace(builtin, patched_sha256=sha("override"))
        with self.assertRaisesRegex(profiles.ProfileConflictError, "override_builtin=true"):
            profiles.plan_import_document(self.path, document(changed))

        override = profiles.replace(changed, override_builtin=True)
        plan = profiles.plan_import_document(self.path, document(override))
        self.assertEqual(plan.changes[0].action, "override_builtin")
        self.assertEqual(plan.changes[0].previous, builtin)
        profiles.commit_import_plan(plan, confirmed=True)
        registry = profiles.load_registry(self.path)
        effective = next(profile for profile in registry.profiles if profile.key == builtin.key)
        self.assertEqual(effective.patched_sha256, sha("override"))
        self.assertEqual(effective.source, "local_override")

    def test_duplicate_builtin_import_is_idempotent(self) -> None:
        builtin = next(iter(profiles.BUILTIN_PROFILES))
        plan = profiles.plan_import_document(self.path, document(builtin))
        self.assertEqual(plan.changes[0].action, "unchanged")
        self.assertFalse(plan.requires_confirmation)
        self.assertFalse(plan.has_changes)
        self.assertFalse(profiles.commit_import_plan(plan, confirmed=True))
        self.assertFalse(self.path.exists())

    def test_automatic_profile_add_then_unchanged(self) -> None:
        candidate = make_profile(
            version="4.0.22",
            build="4.0.22.999",
            original="future-original",
            patched="future-patched",
        )
        plan = profiles.plan_automatic_profile(self.path, candidate)
        self.assertEqual([change.action for change in plan.changes], ["add"])
        self.assertFalse(plan.resulting_local[0].override_builtin)
        self.assertTrue(profiles.commit_import_plan(plan, confirmed=True))

        registry = profiles.load_registry(self.path)
        self.assertEqual(
            registry.match_digest(
                candidate.platform,
                candidate.build,
                candidate.original_sha256,
                version=candidate.version,
            ),
            candidate,
        )
        unchanged = profiles.plan_automatic_profile(self.path, candidate)
        self.assertEqual([change.action for change in unchanged.changes], ["unchanged"])
        self.assertFalse(profiles.commit_import_plan(unchanged, confirmed=True))

    def test_automatic_profile_rejects_update_and_invalid_store(self) -> None:
        candidate = make_profile(original="stable-original", patched="new-patched")
        existing = make_profile(original="stable-original", patched="old-patched")
        self.write_json(document(existing))
        original_bytes = self.path.read_bytes()
        with self.assertRaisesRegex(profiles.ProfileConflictError, "不会自动更新"):
            profiles.plan_automatic_profile(self.path, candidate)
        self.assertEqual(self.path.read_bytes(), original_bytes)

        self.path.write_text("{broken json", encoding="utf-8")
        invalid_bytes = self.path.read_bytes()
        with self.assertRaisesRegex(profiles.ProfileStoreError, "未尝试自动合并"):
            profiles.plan_automatic_profile(self.path, candidate)
        self.assertEqual(self.path.read_bytes(), invalid_bytes)

    def test_automatic_profile_rejects_patched_digest_conflict(self) -> None:
        candidate = make_profile(
            version="4.0.22",
            build="4.0.22.999",
            original="future-original",
            patched="shared-patched",
        )
        other = make_profile(
            version="4.0.22",
            build="4.0.22.999",
            original="other-original",
            patched="shared-patched",
        )
        self.write_json(document(other))
        with self.assertRaisesRegex(profiles.ProfileConflictError, "匹配多个档案"):
            profiles.plan_automatic_profile(self.path, candidate)

    def test_invalid_existing_file_requires_explicit_replacement(self) -> None:
        self.path.write_text("{broken json", encoding="utf-8")
        incoming = make_profile(original="replacement")
        with self.assertRaisesRegex(profiles.ProfileStoreError, "选择替换"):
            profiles.plan_import_document(self.path, document(incoming))

        plan = profiles.plan_import_document(
            self.path, document(incoming), replace_invalid=True
        )
        self.assertTrue(plan.replace_invalid)
        self.assertIn("JSON 解析失败", plan.existing_invalid_error)
        self.assertTrue(plan.requires_confirmation)
        profiles.commit_import_plan(plan, confirmed=True)
        self.assertEqual(profiles.load_local_profiles(self.path), (incoming,))

    def test_commit_rejects_file_changed_after_preview(self) -> None:
        plan = profiles.plan_import_document(
            self.path, document(make_profile(original="planned"))
        )
        self.path.write_text('{"schema_version":1}', encoding="utf-8")
        with self.assertRaises(profiles.ProfileStoreChanged):
            profiles.commit_import_plan(plan, confirmed=True)
        self.assertEqual(self.path.read_text(encoding="utf-8"), '{"schema_version":1}')


    def test_registry_keeps_parseable_local_entries_after_merge_error(self) -> None:
        broken_bytes = b"{broken json"
        self.path.write_bytes(broken_bytes)
        registry = profiles.load_registry(self.path)
        self.assertEqual(registry.local_profiles, ())
        self.assertEqual(registry.local_digest, profiles._bytes_digest(broken_bytes))

        builtin = next(iter(profiles.BUILTIN_PROFILES))
        conflict = profiles.replace(builtin, patched_sha256=sha("conflict"))
        self.write_json(document(conflict))
        registry = profiles.load_registry(self.path)
        self.assertIsNotNone(registry.local_error)
        self.assertEqual([entry.key for entry in registry.local_profiles], [conflict.key])
        self.assertEqual(registry.local_digest, profiles._bytes_digest(self.path.read_bytes()))

    def test_remove_local_addition_requires_confirmation(self) -> None:
        added = make_profile(original="removable", patched="removable-patch")
        self.write_json(document(added))
        registry = profiles.load_registry(self.path)
        plan = profiles.plan_remove_local_profile(
            self.path, added.key, expected_digest=registry.local_digest
        )
        self.assertEqual(plan.removed.original_sha256, added.original_sha256)
        self.assertEqual(plan.resulting_local, ())
        with self.assertRaises(profiles.ProfileConfirmationRequired):
            profiles.commit_removal_plan(plan)
        self.assertEqual(profiles.load_local_profiles(self.path), (added,))

        profiles.commit_removal_plan(plan, confirmed=True)
        self.assertEqual(profiles.load_local_profiles(self.path), ())
        registry = profiles.load_registry(self.path)
        self.assertIsNone(
            registry.match_digest("win32", added.build, added.original_sha256)
        )

    def test_remove_local_override_restores_builtin(self) -> None:
        builtin = next(
            profile
            for profile in profiles.BUILTIN_PROFILES
            if profile.platform == "win32" and profile.version == "4.0.20"
        )
        override = profiles.replace(
            builtin,
            patched_sha256=sha("temporary-override"),
            override_builtin=True,
        )
        self.write_json(document(override))
        registry = profiles.load_registry(self.path)
        self.assertEqual(
            next(profile for profile in registry.profiles if profile.key == builtin.key).source,
            "local_override",
        )

        plan = profiles.plan_remove_local_profile(
            self.path, builtin.key, expected_digest=registry.local_digest
        )
        profiles.commit_removal_plan(plan, confirmed=True)
        restored = profiles.load_registry(self.path)
        effective = next(profile for profile in restored.profiles if profile.key == builtin.key)
        self.assertEqual(effective, builtin)
        self.assertEqual(effective.source, "builtin")

    def test_remove_rejects_stale_digest_missing_entry_and_changed_file(self) -> None:
        added = make_profile(original="planned-removal")
        self.write_json(document(added))
        registry = profiles.load_registry(self.path)
        plan = profiles.plan_remove_local_profile(
            self.path, added.key, expected_digest=registry.local_digest
        )

        changed = make_profile(original="external-change")
        self.write_json(document(added, changed))
        with self.assertRaises(profiles.ProfileStoreChanged):
            profiles.commit_removal_plan(plan, confirmed=True)
        self.assertEqual(len(profiles.load_local_profiles(self.path)), 2)

        current_digest = profiles._bytes_digest(self.path.read_bytes())
        with self.assertRaises(profiles.ProfileStoreChanged):
            profiles.plan_remove_local_profile(
                self.path, added.key, expected_digest=registry.local_digest
            )
        with self.assertRaisesRegex(profiles.ProfileStoreError, "不存在"):
            profiles.plan_remove_local_profile(
                self.path,
                ("win32", added.build, sha("missing")),
                expected_digest=current_digest,
            )
        with self.assertRaises(profiles.ProfileValidationError):
            profiles.plan_remove_local_profile(
                self.path,
                ("win32", added.build),  # type: ignore[arg-type]
                expected_digest=current_digest,
            )

    def test_remove_keeps_builtin_and_blocks_invalid_remaining_set(self) -> None:
        builtin = next(iter(profiles.BUILTIN_PROFILES))
        added = make_profile(original="valid-entry")
        conflict = profiles.replace(builtin, patched_sha256=sha("conflict"))
        self.write_json(document(added, conflict))
        registry = profiles.load_registry(self.path)
        self.assertIsNotNone(registry.local_error)

        with self.assertRaisesRegex(profiles.ProfileStoreError, "仍无法通过校验"):
            profiles.plan_remove_local_profile(
                self.path, added.key, expected_digest=registry.local_digest
            )
        self.assertEqual(len(profiles.load_local_profiles(self.path)), 2)

        conflict_plan = profiles.plan_remove_local_profile(
            self.path, conflict.key, expected_digest=registry.local_digest
        )
        profiles.commit_removal_plan(conflict_plan, confirmed=True)
        restored = profiles.load_registry(self.path)
        self.assertIsNone(restored.local_error)
        self.assertEqual([entry.key for entry in restored.local_profiles], [added.key])

        with self.assertRaisesRegex(profiles.ProfileStoreError, "不存在"):
            profiles.plan_remove_local_profile(
                self.path,
                builtin.key,
                expected_digest=restored.local_digest,
            )

        missing_path = self.root / "missing.json"
        with self.assertRaisesRegex(profiles.ProfileStoreError, "不存在"):
            profiles.plan_remove_local_profile(
                missing_path, builtin.key, expected_digest=None
            )


if __name__ == "__main__":
    unittest.main()
