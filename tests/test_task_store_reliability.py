# ruff: noqa: E402

import json
import sys
import tempfile
import threading
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from comfy import ComfyFile
from tasks import (
    TaskStore,
    clear_deletion_journal_path,
    load_clear_journal,
    retry_clear_journal,
    save_clear_journal,
)


class LockOrderTracker:
    """记录 deletion/completion 获取顺序，并允许同线程重入。"""

    def __init__(self, name: str, local: threading.local, violations: list[str]):
        self.name = name
        self.local = local
        self.violations = violations
        self.lock = threading.RLock()

    def __enter__(self):
        self.lock.acquire()
        held = getattr(self.local, "held", ())
        if self.name == "completion" and "deletion" not in held:
            self.violations.append("completion 在 deletion 之前获取")
        if self.name == "deletion" and "deletion" not in held and (
            "completion" in held or "sqlite" in held
        ):
            self.violations.append("deletion 在 completion/sqlite 之后获取")
        self.local.held = (*held, self.name)
        return self

    def __exit__(self, exc_type, exc, traceback):
        self.local.held = self.local.held[:-1]
        self.lock.release()


class SQLiteLockTracker:
    def __init__(self):
        self.lock = threading.RLock()
        self.local = threading.local()

    @property
    def held(self) -> bool:
        return getattr(self.local, "depth", 0) > 0

    def __enter__(self):
        self.lock.acquire()
        self.local.depth = getattr(self.local, "depth", 0) + 1
        return self

    def __exit__(self, exc_type, exc, traceback):
        self.local.depth -= 1
        self.lock.release()


class FailingConnection:
    def __init__(self, connection):
        self.connection = connection

    def execute(self, sql, parameters=()):
        if "UPDATE tasks SET status='success'" in sql:
            raise RuntimeError("injected complete failure")
        return self.connection.execute(sql, parameters)

    def __getattr__(self, name):
        return getattr(self.connection, name)


class TaskStoreReliabilityTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="h3-task-reliability-")
        self.base = Path(self.temporary.name).resolve()
        self.output_dir = self.base / "output"
        self.output_dir.mkdir()
        self.state_db = self.base / "state.sqlite3"
        self.store = TaskStore(self.output_dir, self.state_db)

    def tearDown(self):
        self.store.close()
        self.temporary.cleanup()

    def new_task(self):
        task, _ = self.store.get_or_create(
            "image", "minimax", f"reliability-{uuid.uuid4().hex}"
        )
        return task

    def new_output(self, name: str = "source.png") -> tuple[ComfyFile, Path]:
        path = self.output_dir / name
        path.write_bytes(b"image")
        return ComfyFile(name, path, "image/png"), path

    def insert_pending(self, path: Path | str) -> None:
        with self.store._lock:
            self.store._conn.execute(
                "INSERT INTO pending_file_deletions(path, created_at) VALUES (?, ?)",
                (str(path), 1.0),
            )

    def pending_paths(self) -> set[str]:
        with self.store._lock:
            rows = self.store._conn.execute(
                "SELECT path FROM pending_file_deletions"
            ).fetchall()
        return {row["path"] for row in rows}

    def write_journal(self, payload) -> Path:
        journal = clear_deletion_journal_path(self.state_db)
        journal.write_text(json.dumps(payload), encoding="utf-8")
        return journal

    def test_db_pending_paths_reject_relative_and_escaping_records(self):
        outside = self.base / "outside.png"
        outside.write_bytes(b"outside")
        other_outside = self.base / "other-outside.png"
        other_outside.write_bytes(b"other")
        traversal = self.output_dir / ".." / "outside.png"
        relative = Path("relative-output.png")
        inside = self.output_dir / "inside.png"
        inside.write_bytes(b"inside")

        invalid = [relative, outside, traversal, other_outside]
        for path in [*invalid, inside]:
            self.insert_pending(path)

        with self.assertLogs("tasks", level="WARNING") as logs:
            resolved, failed = self.store.retry_pending_deletions()

        self.assertEqual((resolved, failed), (1, len(invalid)))
        self.assertFalse(inside.exists())
        self.assertTrue(outside.exists())
        self.assertTrue(other_outside.exists())
        self.assertEqual(self.pending_paths(), {str(path) for path in invalid})
        self.assertEqual(
            sum("拒绝删除未通过 output_dir 归属校验" in line for line in logs.output),
            len(invalid),
        )

        with self.assertLogs("tasks", level="WARNING"):
            resolved, failed = self.store.retry_pending_deletions()
        self.assertEqual((resolved, failed), (0, len(invalid)))
        self.assertTrue(outside.exists())
        self.assertTrue(other_outside.exists())
        self.assertEqual(self.store.pending_deletion_count(), len(invalid))

    def test_journal_rejects_bad_versions_paths_and_root_mismatch(self):
        inside = self.output_dir / "inside.png"
        inside.write_bytes(b"inside")
        outside = self.base / "outside.png"
        outside.write_bytes(b"outside")
        nested = self.output_dir / "subdir" / "inside.png"
        valid_paths = [str(inside)]
        base_payload = {
            "version": 2,
            "output_dir": str(self.output_dir),
            "paths": valid_paths,
        }
        cases = [
            [],
            {**base_payload, "version": 3},
            {**base_payload, "version": "2"},
            {**base_payload, "paths": None},
            {**base_payload, "paths": str(inside)},
            {**base_payload, "paths": [""]},
            {**base_payload, "paths": [1]},
            {**base_payload, "paths": ["relative.png"]},
            {**base_payload, "paths": [str(self.output_dir / ".." / "outside.png")]},
            {**base_payload, "paths": [str(outside)]},
            {**base_payload, "paths": [str(nested)]},
            {**base_payload, "output_dir": str(self.base), "paths": [str(outside)]},
        ]
        for payload in cases:
            with self.subTest(payload=payload):
                self.write_journal(payload)
                with self.assertRaises(ValueError):
                    load_clear_journal(self.state_db, output_dir=self.output_dir)

        journal = self.write_journal(
            {
                "version": 2,
                "output_dir": str(self.output_dir),
                "paths": [str(inside), str(outside)],
            }
        )
        before = journal.read_bytes()
        with self.assertLogs("tasks", level="WARNING"):
            resolved, failed = retry_clear_journal(
                self.state_db, output_dir=self.output_dir
            )
        self.assertEqual((resolved, failed), (0, 0))
        self.assertTrue(inside.exists())
        self.assertTrue(outside.exists())
        self.assertEqual(journal.read_bytes(), before)

    def test_v1_requires_explicit_matching_root_before_migration(self):
        inside = self.output_dir / "legacy.png"
        inside.write_bytes(b"legacy")
        outside = self.base / "legacy-outside.png"
        outside.write_bytes(b"outside")
        self.write_journal({"version": 1, "paths": [str(inside)]})

        with self.assertRaises(ValueError):
            load_clear_journal(self.state_db)
        with self.assertRaises(ValueError):
            load_clear_journal(self.state_db, output_dir=self.base)
        self.assertEqual(
            load_clear_journal(self.state_db, output_dir=self.output_dir), [inside]
        )

        self.write_journal({"version": 1, "paths": [str(outside)]})
        with self.assertRaises(ValueError):
            load_clear_journal(self.state_db, output_dir=self.output_dir)

    def test_v1_retry_migrates_after_successful_deletion(self):
        inside = self.output_dir / "legacy.png"
        inside.write_bytes(b"legacy")
        self.write_journal({"version": 1, "paths": [str(inside)]})

        resolved, failed = retry_clear_journal(
            self.state_db, output_dir=self.output_dir
        )

        self.assertEqual((resolved, failed), (1, 0))
        self.assertFalse(inside.exists())
        self.assertFalse(clear_deletion_journal_path(self.state_db).exists())

    def test_save_v2_infers_root_rejects_mixed_parents_and_clears(self):
        first = self.output_dir / "first.png"
        second = self.output_dir / "second.png"
        outside = self.base / "outside.png"
        save_clear_journal(self.state_db, [first, second])

        journal = clear_deletion_journal_path(self.state_db)
        payload = json.loads(journal.read_text(encoding="utf-8"))
        self.assertEqual(payload["version"], 2)
        self.assertEqual(payload["output_dir"], str(self.output_dir.resolve()))
        self.assertEqual(
            payload["paths"], [str(first.resolve()), str(second.resolve())]
        )
        self.assertEqual(
            load_clear_journal(self.state_db), [first.resolve(), second.resolve()]
        )

        before = journal.read_bytes()
        with self.assertRaises(ValueError):
            save_clear_journal(self.state_db, [first, outside])
        with self.assertRaises(ValueError):
            save_clear_journal(
                self.state_db, [outside], output_dir=self.output_dir
            )
        self.assertEqual(journal.read_bytes(), before)

        save_clear_journal(self.state_db, [])
        self.assertFalse(journal.exists())

    def test_exception_complete_and_purge_follow_lock_order_and_rollback(self):
        local = threading.local()
        violations: list[str] = []
        original_deletion = self.store._deletion_lock
        original_completion = self.store._completion_lock
        self.store._deletion_lock = LockOrderTracker(
            "deletion", local, violations
        )
        self.store._completion_lock = LockOrderTracker(
            "completion", local, violations
        )
        task = self.new_task()
        output, _ = self.new_output()
        failing = FailingConnection(self.store._conn)
        self.store._conn = failing
        try:
            with self.assertRaisesRegex(RuntimeError, "injected complete failure"):
                self.store.complete(task.id, [output], "provider-1")
        finally:
            self.store._conn = failing.connection

        self.assertEqual(violations, [])
        self.assertFalse(self.store._conn.in_transaction)
        self.assertEqual(self.store.get(task.id).status, "pending")
        self.assertEqual(list(self.output_dir.glob("*.png")), [])

        self.store.fail(task.id, "cleanup")
        with self.store._lock:
            self.store._conn.execute(
                "UPDATE tasks SET updated_at=1 WHERE id=?", (task.id,)
            )
        deleted_tasks, _ = self.store.purge_expired(cutoff=2)
        self.assertEqual(deleted_tasks, 1)
        self.assertEqual(violations, [])

        self.store._deletion_lock = original_deletion
        self.store._completion_lock = original_completion

    def test_file_move_and_unlink_run_outside_sqlite_lock(self):
        sqlite_lock = SQLiteLockTracker()
        original_lock = self.store._lock
        self.store._lock = sqlite_lock
        observations: list[tuple[str, bool]] = []
        real_replace = Path.replace
        real_resolve = Path.resolve
        real_unlink = Path.unlink

        def checked_replace(path, target):
            observations.append(("replace", sqlite_lock.held))
            return real_replace(path, target)

        def checked_resolve(path, *args, **kwargs):
            observations.append(("resolve", sqlite_lock.held))
            return real_resolve(path, *args, **kwargs)

        def checked_unlink(path, *args, **kwargs):
            observations.append(("unlink", sqlite_lock.held))
            return real_unlink(path, *args, **kwargs)

        task = self.new_task()
        output, _ = self.new_output()
        try:
            with patch.object(Path, "replace", checked_replace), patch.object(
                Path, "resolve", checked_resolve
            ), patch.object(Path, "unlink", checked_unlink):
                self.store.complete(task.id, [output], "provider-2")
                self.store.get(task.id)
                with self.store._lock:
                    self.store._conn.execute(
                        "UPDATE tasks SET updated_at=1 WHERE id=?", (task.id,)
                    )
                self.store.purge_expired(cutoff=2)
        finally:
            self.store._lock = original_lock

        self.assertIn("replace", {name for name, _ in observations})
        self.assertIn("unlink", {name for name, _ in observations})
        self.assertTrue(observations)
        self.assertEqual(
            [name for name, held in observations if held],
            [],
            f"文件 IO 在 SQLite 锁内执行：{observations}",
        )

    def test_recent_loads_files_in_one_query_and_preserves_order(self):
        statements: list[str] = []
        self.store._conn.set_trace_callback(statements.append)
        try:
            self.assertEqual(self.store.recent(), [])
        finally:
            self.store._conn.set_trace_callback(None)
        self.assertFalse(any("FROM files" in sql for sql in statements))

        tasks = [self.new_task(), self.new_task()]
        expected_file_ids = []
        for index, task in enumerate(tasks):
            outputs = []
            for position in range(2):
                output, _ = self.new_output(f"{task.id}-{position}.png")
                outputs.append(output)
            self.store.complete(task.id, outputs, f"provider-{index}")
            expected_file_ids.append(self.store.get(task.id).file_ids)

        with self.store._lock:
            self.store._conn.execute(
                "UPDATE tasks SET updated_at=200 WHERE id=?", (tasks[0].id,)
            )
            self.store._conn.execute(
                "UPDATE tasks SET updated_at=100 WHERE id=?", (tasks[1].id,)
            )

        statements.clear()
        self.store._conn.set_trace_callback(statements.append)
        try:
            recent = self.store.recent(10)
        finally:
            self.store._conn.set_trace_callback(None)

        self.assertEqual([task.id for task in recent], [tasks[0].id, tasks[1].id])
        self.assertEqual([task.file_ids for task in recent], expected_file_ids)
        file_queries = [sql for sql in statements if "FROM files" in sql]
        self.assertEqual(len(file_queries), 1, statements)
        self.assertIn("task_id IN", file_queries[0])


if __name__ == "__main__":
    unittest.main()
