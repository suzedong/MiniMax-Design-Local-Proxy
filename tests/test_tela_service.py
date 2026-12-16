from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import proxy_state_support  # noqa: F401

import tela_service


class FakeProcess:
    def __init__(self, pid: int = 4242) -> None:
        self.pid = pid
        self.returncode: int | None = None
        self.terminated = False

    def poll(self) -> int | None:
        return self.returncode

    def terminate(self) -> None:
        self.terminated = True
        self.returncode = 0

    def wait(self, timeout: float | None = None) -> int:
        return 0 if self.returncode is None else self.returncode

    def kill(self) -> None:
        self.terminated = True
        self.returncode = -9


class FakeClock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


def make_studio_root(base: Path, *, gpu_device: int = 0) -> Path:
    root = base / "Tela-H3-Studio"
    bin_dir = root / "bin"
    bin_dir.mkdir(parents=True)
    executable = bin_dir / ("tela.exe" if sys.platform == "win32" else "tela")
    executable.write_text("", encoding="utf-8")
    models = base / "Tela_Models"
    diffusion = models / "diffusion_models"
    diffusion.mkdir(parents=True)
    (diffusion / tela_service.DEFAULT_TELA_CHECKPOINT).write_bytes(b"model")
    (root / "studio_config.json").write_text(
        json.dumps({"models_dir": str(models.resolve()), "gpu_device": gpu_device}),
        encoding="utf-8",
    )
    return root


class TelaInstallTests(unittest.TestCase):
    def test_resolve_install_derives_command_from_root(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            root = make_studio_root(base)
            install = tela_service.resolve_install(str(root))
            self.assertEqual(install.root_dir, root.resolve())
            self.assertEqual(install.models_dir, (base / "Tela_Models").resolve())
            self.assertEqual(install.checkpoint, tela_service.DEFAULT_TELA_CHECKPOINT)
            self.assertEqual(install.port, tela_service.DEFAULT_TELA_PORT)
            command = install.command()
            self.assertEqual(command[:2], [str(install.executable), "serve"])
            self.assertIn("--models", command)
            self.assertIn(str(install.models_dir), command)
            self.assertIn("--listen", command)
            self.assertIn(f"127.0.0.1:{tela_service.DEFAULT_TELA_PORT}", command)
            self.assertNotIn("--device", command)

    def test_resolve_install_passes_non_default_gpu_device(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            root = make_studio_root(base, gpu_device=1)
            install = tela_service.resolve_install(str(root), port=8766)
            command = install.command()
            self.assertIn("--device", command)
            self.assertEqual(command[command.index("--device") + 1], "1")
            self.assertIn("127.0.0.1:8766", command)

    def test_resolve_install_picks_first_checkpoint_when_preferred_missing(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            root = make_studio_root(base)
            diffusion = base / "Tela_Models" / "diffusion_models"
            (diffusion / tela_service.DEFAULT_TELA_CHECKPOINT).unlink()
            (diffusion / "minimax-h3-image-alt.safetensors").write_bytes(b"alt")
            install = tela_service.resolve_install(str(root))
            self.assertEqual(install.checkpoint, "minimax-h3-image-alt.safetensors")

    def test_resolve_root_dir_errors(self) -> None:
        with self.assertRaisesRegex(tela_service.TelaServiceError, "未配置"):
            tela_service.resolve_root_dir("")
        with self.assertRaisesRegex(tela_service.TelaServiceError, "不存在"):
            tela_service.resolve_root_dir("/definitely/missing/tela-studio")
        with tempfile.TemporaryDirectory() as temp:
            empty = Path(temp)
            with self.assertRaisesRegex(tela_service.TelaServiceError, "tela"):
                tela_service.resolve_install(str(empty))

    def test_resolve_root_dir_auto_uses_environment_override(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = make_studio_root(Path(temp))
            with patch.dict(os.environ, {"H3_TELA_STUDIO_ROOT": str(root)}):
                resolved, text = tela_service.resolve_root_dir("auto")
            self.assertEqual(resolved, root.resolve())
            self.assertEqual(text, str(root.resolve()))

    def test_resolve_install_requires_models_dir(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = make_studio_root(Path(temp))
            (root / "studio_config.json").write_text("{}", encoding="utf-8")
            with self.assertRaisesRegex(tela_service.TelaServiceError, "models_dir"):
                tela_service.resolve_install(str(root))


class TelaServiceTests(unittest.TestCase):
    def make_service(
        self,
        root: Path,
        state_dir: Path,
        *,
        settings: dict | None = None,
        studio_active: bool = False,
        port_in_use: bool = False,
        clock: FakeClock | None = None,
        process: FakeProcess | None = None,
    ):
        clock = clock or FakeClock()
        process = process or FakeProcess()
        calls: list[tuple[list[str], dict]] = []

        def popen_factory(command, **kwargs):
            calls.append((list(command), dict(kwargs)))
            return process

        config = {
            "enabled": True,
            "root_dir": str(root),
            "mode": "on_demand",
            "idle_stop_seconds": 60,
        }
        if settings:
            config.update(settings)
        active = {"value": studio_active}
        service = tela_service.TelaService(
            config,
            state_dir,
            studio_detector=lambda: active["value"],
            popen_factory=popen_factory,
            port_checker=lambda port: port_in_use,
            clock=clock,
            sleep=lambda seconds: None,
        )
        return service, calls, process, clock, active

    def test_unmanaged_service_reports_unconfigured(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            service = tela_service.TelaService({}, Path(temp))
            self.assertFalse(service.managed)
            self.assertEqual(service.enabled, sys.platform == "win32")
            snapshot = service.snapshot()
            self.assertFalse(snapshot["managed"])
            self.assertEqual(snapshot["state"], "unconfigured")
            with self.assertRaisesRegex(tela_service.TelaServiceError, "未配置"):
                service.start()

    def test_on_demand_lifecycle_and_idle_stop(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            root = make_studio_root(base)
            state_dir = base / "data" / "tela"
            service, calls, process, clock, _ = self.make_service(root, state_dir)
            self.assertTrue(service.managed)
            self.assertEqual(service.mode, "on_demand")
            self.assertFalse(service.wanted)

            snapshot = service.start()
            self.assertEqual(snapshot["state"], "starting")
            self.assertEqual(snapshot["pid"], process.pid)
            self.assertEqual(len(calls), 1)
            self.assertEqual(Path(calls[0][0][0]), (root / "bin" / process_name()).resolve())
            self.assertEqual(Path(calls[0][1]["cwd"]), root.resolve())
            self.assertTrue(service.pid_path.is_file())
            self.assertTrue(service.log_path.is_file())

            service.start()
            self.assertEqual(len(calls), 1)

            service.mark_ready()
            self.assertEqual(service.snapshot()["state"], "ready")
            self.assertFalse(service.idle_expired())
            clock.now += 59
            self.assertFalse(service.idle_expired())
            self.assertFalse(service.idle_expired(active_tasks=1))
            clock.now += 2
            self.assertTrue(service.idle_expired())

            stopped = service.stop()
            self.assertEqual(stopped["state"], "stopped")
            self.assertIsNone(stopped["pid"])
            self.assertTrue(process.terminated)
            self.assertFalse(service.pid_path.exists())
            self.assertFalse(service.wanted)

    def test_studio_conflict_blocks_start_and_clear_restores(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            root = make_studio_root(base)
            service, calls, _, _, active = self.make_service(
                root, base / "data", studio_active=True
            )
            with self.assertRaisesRegex(
                tela_service.TelaServiceError, "Tela-H3-Studio"
            ):
                service.start()
            self.assertEqual(calls, [])
            snapshot = service.snapshot()
            self.assertEqual(snapshot["state"], "conflict")
            self.assertTrue(snapshot["studio_active"])
            self.assertIn("Tela-H3-Studio", snapshot["last_error"])

            active["value"] = False
            started = service.start()
            self.assertEqual(started["state"], "starting")
            service.stop(clear_wanted=False, next_state="conflict")
            service.note_studio_conflict()
            self.assertEqual(service.snapshot()["state"], "conflict")
            self.assertTrue(service.snapshot()["studio_active"])
            service.clear_conflict()
            snapshot = service.snapshot()
            self.assertEqual(snapshot["state"], "stopped")
            self.assertFalse(snapshot["studio_active"])

    def test_resident_mode_keeps_wanted_until_explicit_stop(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            root = make_studio_root(base)
            service, _, _, clock, active = self.make_service(
                root, base / "data", settings={"mode": "resident"}
            )
            self.assertTrue(service.wanted)
            service.start()
            service.mark_ready()
            clock.now += 1000
            self.assertFalse(service.idle_expired())
            service.stop(clear_wanted=False, next_state="conflict")
            self.assertTrue(service.wanted)
            self.assertEqual(service.snapshot()["state"], "conflict")
            active["value"] = False
            service.clear_conflict()
            self.assertEqual(service.snapshot()["state"], "stopped")
            self.assertTrue(service.wanted)
            service.stop()
            self.assertFalse(service.wanted)

    def test_set_mode_toggles_resident_wanted(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            root = make_studio_root(base)
            service, _, _, _, _ = self.make_service(root, base / "data")
            service.set_mode("resident")
            self.assertEqual(service.mode, "resident")
            self.assertTrue(service.wanted)
            service.set_mode("on_demand")
            self.assertEqual(service.mode, "on_demand")
            self.assertFalse(service.wanted)
            service.set_mode("bogus")
            self.assertEqual(service.mode, "on_demand")

    def test_port_in_use_reports_actionable_error(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            root = make_studio_root(base)
            service, calls, _, _, _ = self.make_service(
                root, base / "data", port_in_use=True
            )
            with self.assertRaisesRegex(tela_service.TelaServiceError, "8765"):
                service.start()
            self.assertEqual(calls, [])
            snapshot = service.snapshot()
            self.assertEqual(snapshot["state"], "error")
            self.assertIn("外部 tela serve", snapshot["last_error"])

    def test_process_exit_is_reported_as_error(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            root = make_studio_root(base)
            process = FakeProcess(pid=5151)
            service, _, _, _, _ = self.make_service(
                root, base / "data", process=process
            )
            service.start()
            self.assertTrue(service.pid_path.is_file())
            process.returncode = 3
            snapshot = service.snapshot()
            self.assertEqual(snapshot["state"], "error")
            self.assertIsNone(snapshot["pid"])
            self.assertIn("退出码 3", snapshot["last_error"])
            self.assertFalse(service.pid_path.exists())

    def test_start_failure_for_invalid_root_sets_error_state(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            service = tela_service.TelaService(
                {"enabled": True, "root_dir": str(base / "missing")},
                base / "data",
                studio_detector=lambda: False,
            )
            with self.assertRaisesRegex(tela_service.TelaServiceError, "不存在"):
                service.start()
            snapshot = service.snapshot()
            self.assertEqual(snapshot["state"], "error")
            self.assertIn("不存在", snapshot["last_error"])

    def test_startup_cleanup_terminates_only_tela_process(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            root = make_studio_root(base)
            state_dir = base / "data"
            state_dir.mkdir()
            service = tela_service.TelaService(
                {"enabled": True, "root_dir": str(root)}, state_dir
            )
            service.pid_path.write_text(
                json.dumps({"pid": 4242, "root": str(root)}), encoding="utf-8"
            )
            with patch.object(
                tela_service, "_process_image_name", return_value="tela.exe"
            ), patch.object(tela_service, "_terminate_pid") as terminate:
                service.startup_cleanup()
            terminate.assert_called_once_with(4242)
            self.assertFalse(service.pid_path.exists())

            service.pid_path.write_text(
                json.dumps({"pid": 4243, "root": str(root)}), encoding="utf-8"
            )
            with patch.object(
                tela_service, "_process_image_name", return_value="python.exe"
            ), patch.object(tela_service, "_terminate_pid") as terminate:
                service.startup_cleanup()
            terminate.assert_not_called()
            self.assertFalse(service.pid_path.exists())

    def test_startup_cleanup_handles_invalid_pid_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            state_dir = base / "data"
            state_dir.mkdir()
            service = tela_service.TelaService({}, state_dir)
            service.pid_path.write_text("not-json", encoding="utf-8")
            service.startup_cleanup()
            self.assertFalse(service.pid_path.exists())


def process_name() -> str:
    return "tela.exe" if sys.platform == "win32" else "tela"


class StudioDetectionTests(unittest.TestCase):
    def test_detect_studio_active_checks_any_listening_port(self) -> None:
        listening = {17860}

        def accepts(port: int, timeout: float = 0.05) -> bool:
            return port in listening

        with patch.object(tela_service, "_port_accepts", side_effect=accepts):
            self.assertTrue(tela_service.detect_studio_active())
            self.assertTrue(tela_service.detect_studio_active(ports=[17860, 17861]))
            self.assertFalse(tela_service.detect_studio_active(ports=[17861, 17862]))
            listening.clear()
            self.assertFalse(tela_service.detect_studio_active())


if __name__ == "__main__":
    unittest.main()
