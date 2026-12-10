from __future__ import annotations

import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def load_source_module(name: str, relative_path: str):
    path = ROOT / relative_path
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


app_version = load_source_module("app_version", "src/app_version.py")
smoke_frozen = load_source_module("smoke_frozen", "scripts/smoke_frozen.py")


class VersionAndPackagingTests(unittest.TestCase):
    def test_version_is_semantic_and_shared(self):
        self.assertRegex(app_version.APP_VERSION, r"^\d+\.\d+\.\d+$")
        self.assertEqual(app_version.PROJECT_VERSION, app_version.APP_VERSION)

    def test_spec_reads_version_from_single_source(self):
        spec = (ROOT / "packaging" / "MiniMaxDesignLocalProxy.spec").read_text(
            encoding="utf-8"
        )
        self.assertIn("from app_version import APP_VERSION, PROJECT_VERSION", spec)
        self.assertIn('StringStruct("FileVersion", APP_VERSION)', spec)
        self.assertIn('StringStruct("ProductVersion", PROJECT_VERSION)', spec)
        self.assertIn("version=windows_version", spec)
        self.assertIn('"CFBundleShortVersionString": APP_VERSION', spec)
        self.assertIn('"CFBundleVersion": PROJECT_VERSION', spec)


class DependencyAndWorkflowTests(unittest.TestCase):
    @staticmethod
    def requirement_lines(path: Path) -> list[str]:
        lines = []
        for raw_line in path.read_text(encoding="utf-8").splitlines():
            line = raw_line.split("#", 1)[0].strip()
            if line and not line.startswith("-r"):
                lines.append(line)
        return lines

    def test_release_lock_pins_runtime_and_transitive_dependencies(self):
        lines = self.requirement_lines(ROOT / "requirements.lock")
        self.assertTrue(lines)
        for line in lines:
            self.assertRegex(
                line, r"^[A-Za-z0-9_.-]+==[^;\s]+(?:;\s*.+)?$"
            )
        names = {line.split("==", 1)[0].lower() for line in lines}
        self.assertTrue(
            {"fastapi", "httpx", "pydantic", "starlette", "uvicorn", "pyside6"}
            <= names
        )
        self.assertNotIn("pyinstaller", names)

    def test_release_lock_excludes_known_python311_only_versions(self):
        versions = {}
        for line in self.requirement_lines(ROOT / "requirements.lock"):
            name, requirement = line.split("==", 1)
            versions[name.lower()] = requirement.split(";", 1)[0].strip()

        known_python311_only = {
            "fastapi": "0.165.0",
            "starlette": "1.10.0",
            "uvicorn": "0.55.0",
        }
        for name, version in known_python311_only.items():
            self.assertNotEqual(versions[name], version, name)

        self.assertIn(
            'exceptiongroup==1.3.2; python_full_version < "3.11"',
            self.requirement_lines(ROOT / "requirements.lock"),
        )
        self.assertIn(
            'tomli==2.5.0; python_full_version < "3.11"',
            self.requirement_lines(ROOT / "requirements.lock"),
        )

    def test_build_requirements_are_separate_and_cross_platform(self):
        build = (ROOT / "requirements-build.txt").read_text(encoding="utf-8")
        self.assertIn("-r requirements.lock", build)
        self.assertRegex(build, r"(?m)^pyinstaller==[^;\s]+$")
        self.assertRegex(build, r"(?m)^pefile==[^;\s]+; sys_platform == \"win32\"$")
        self.assertRegex(
            build, r"(?m)^pywin32-ctypes==[^;\s]+; sys_platform == \"win32\"$"
        )
        self.assertRegex(build, r"(?m)^macholib==[^;\s]+; sys_platform == \"darwin\"$")

        build_input = (ROOT / "requirements-build.in").read_text(encoding="utf-8")
        self.assertIn("pyinstaller", build_input)
        self.assertNotIn("pyinstaller", (ROOT / "requirements.lock").read_text().lower())

    def test_ci_covers_both_desktop_platforms(self):
        workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn("windows-latest", workflow)
        self.assertIn("macos-latest", workflow)
        self.assertIn("requirements-dev.lock", workflow)
        self.assertIn("python scripts/check_quality.py", workflow)

    def test_manual_release_workflow_builds_and_smokes_frozen_app(self):
        workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn("workflow_dispatch:", workflow)
        self.assertIn("requirements-build.txt", workflow)
        self.assertIn("packaging/MiniMaxDesignLocalProxy.spec", workflow)
        self.assertIn("scripts/smoke_frozen.py", workflow)
        self.assertIn("windows-latest", workflow)
        self.assertIn("macos-latest", workflow)

    def test_gitignore_covers_config_and_profile_write_residue(self):
        ignored = set(
            (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
        )
        expected = {
            "/config.user.yaml.invalid-*",
            "/.config.user.yaml.*",
            "/gateway-profiles.user.json.invalid-*",
            "/.gateway-profiles.user.json.*",
            "design-gateway-backup/",
            ".ruff_cache/",
        }
        self.assertTrue(expected <= ignored)


class SmokeConfigTests(unittest.TestCase):
    def test_temporary_config_uses_absolute_templates_and_local_services(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            temporary_root = Path(temporary_directory)
            source_root = temporary_root / "source"
            (source_root / "workflows").mkdir(parents=True)
            (source_root / "config.yaml").write_text(
                "server:\n  host: 0.0.0.0\n"
                "workflows:\n  local:\n    template: workflows/example.json\n",
                encoding="utf-8",
            )
            (source_root / "workflows" / "example.json").write_text(
                "{}", encoding="utf-8"
            )
            data_dir = temporary_root / "data"

            config, relatives = smoke_frozen.make_smoke_config(
                source_root, data_dir, 9123
            )

            self.assertEqual(relatives, {"workflows/example.json"})
            self.assertEqual(config["server"]["host"], "127.0.0.1")
            self.assertEqual(config["server"]["port"], 9123)
            self.assertEqual(
                config["comfyui"]["base_urls"], ["http://127.0.0.1:9"]
            )
            self.assertEqual(config["cloud"]["base_url"], "http://127.0.0.1:9")
            self.assertEqual(config["storage"]["state_db"], str(data_dir / "state.sqlite3"))
            template = Path(config["workflows"]["local"]["template"])
            self.assertTrue(template.is_absolute())
            self.assertTrue(template.is_file())

    def test_smoke_environment_uses_temporary_paths_and_no_managed_logs(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            data_dir = Path(temporary_directory)
            with patch.dict(
                os.environ, {"H3_PROXY_MANAGED_LOGS": "1"}, clear=False
            ):
                environment = smoke_frozen.smoke_environment(
                    data_dir / "config.json",
                    data_dir / "config.user.yaml",
                    data_dir,
                )
            self.assertNotIn("H3_PROXY_MANAGED_LOGS", environment)
            self.assertEqual(environment["H3_PROXY_DATA_DIR"], str(data_dir))
            self.assertEqual(environment["QT_QPA_PLATFORM"], "offscreen")


if __name__ == "__main__":
    unittest.main()
