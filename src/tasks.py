from __future__ import annotations

import hashlib
import json
import logging
import os
import sqlite3
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

ACTIVE_STATUSES = ("pending", "submitting", "running", "unknown")
logger = logging.getLogger(__name__)


@dataclass(slots=True)
class TaskRecord:
    id: str
    kind: str
    provider: str
    status: str = "pending"
    created_at: float = field(default_factory=time.time)
    file_ids: list[str] = field(default_factory=list)
    provider_task_id: str | None = None
    error: str | None = None
    prompt: str | None = None
    params: str | None = None
    instance_url: str | None = None
    updated_at: float | None = None
    vibe_dag_id: str | None = None
    executor: str | None = None
    service: str | None = None


@dataclass(slots=True)
class StoredFile:
    id: str
    path: Path
    filename: str
    media_type: str


class OutputFile(Protocol):
    """Task completion needs only the output location and persisted metadata."""

    filename: str
    path: Path
    media_type: str


def request_fingerprint(kind: str, provider: str, payload: dict[str, Any]) -> str:
    canonical = json.dumps(
        {"kind": kind, "provider": provider, "payload": payload},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def clear_deletion_journal_path(state_db: Path) -> Path:
    """一键清除在 SQLite 之外保存输出路径，避免数据库先被删除后失去重试依据。"""
    return Path(f"{state_db}.clear-pending.json")


def _journal_root(value: Any, journal: Path) -> Path:
    if not isinstance(value, str) or not value:
        raise ValueError(f"无效的一键清除 output_dir：{journal}")
    root = Path(value)
    if not root.is_absolute() or ".." in root.parts:
        raise ValueError(f"一键清除 output_dir 必须是不含 .. 的绝对路径：{journal}")
    try:
        return root.resolve(strict=False)
    except (OSError, RuntimeError, ValueError) as exc:
        raise ValueError(f"无效的一键清除 output_dir：{journal}") from exc


def _journal_paths(raw_paths: Any, root: Path, journal: Path) -> list[Path]:
    if not isinstance(raw_paths, list):
        raise ValueError(f"无效的一键清除删除路径列表：{journal}")
    paths: list[Path] = []
    for item in raw_paths:
        if not isinstance(item, str) or not item:
            raise ValueError(f"一键清除记录包含空路径或非字符串路径：{journal}")
        path = Path(item)
        if not path.is_absolute() or ".." in path.parts:
            raise ValueError(f"一键清除记录包含相对路径或 ..：{item}")
        try:
            resolved = path.resolve(strict=False)
        except (OSError, RuntimeError, ValueError) as exc:
            raise ValueError(f"一键清除记录路径无效：{item}") from exc
        if resolved == root or resolved.parent != root or not resolved.is_relative_to(root):
            raise ValueError(f"一键清除路径不是 output_dir 的直接子文件：{item}")
        paths.append(resolved)
    return list(dict.fromkeys(paths))


def load_clear_journal(state_db: Path, output_dir: Path | None = None) -> list[Path]:
    """读取并校验一键清除的精确删除清单。

    v2 清单内嵌 output_dir。未传 output_dir 时，只把该字段用于结构校验；
    它可能已被篡改。需要识别 root 篡改时，调用方必须显式传入可信的
    output_dir，此时记录值必须与其一致。v1 没有 root，只有显式传入
    output_dir 且全部路径通过直接子文件校验时才接受。
    """
    path = clear_deletion_journal_path(state_db)
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    if not isinstance(payload, dict):
        raise ValueError(f"无效的一键清除删除记录：{path}")
    version = payload.get("version")
    if type(version) is not int or version not in (1, 2):
        raise ValueError(f"无效的一键清除删除记录版本：{path}")

    if version == 1:
        if output_dir is None:
            raise ValueError(f"v1 一键清除记录必须显式提供 output_dir 才能迁移：{path}")
        root = _journal_root(str(output_dir), path)
    else:
        if "output_dir" in payload:
            root = _journal_root(payload.get("output_dir"), path)
            if "root" in payload and _journal_root(payload.get("root"), path) != root:
                raise ValueError(f"一键清除 output_dir 与 root 不一致：{path}")
        else:
            root = _journal_root(payload.get("root"), path)
        if output_dir is not None and root != _journal_root(str(output_dir), path):
            raise ValueError(f"一键清除 output_dir 与可信目录不一致：{path}")
    return _journal_paths(payload.get("paths"), root, path)


def save_clear_journal(
    state_db: Path, paths: list[Path], output_dir: Path | None = None
) -> None:
    """原子更新 v2 精确路径清单；空列表表示全部路径已处理。

    未传 output_dir 时，非空清单的所有路径必须具有同一直接父目录，并以该
    目录作为 root。传入 output_dir 时，所有路径必须是其直接子文件。
    """
    journal = clear_deletion_journal_path(state_db)
    items = list(paths)
    if not items:
        try:
            journal.unlink()
        except FileNotFoundError:
            pass
        return

    raw_paths = [str(path) for path in items]
    if output_dir is None:
        parents: set[Path] = set()
        for item in raw_paths:
            path = Path(item)
            if not path.is_absolute() or ".." in path.parts:
                raise ValueError(f"一键清除记录包含相对路径或 ..：{item}")
            try:
                parents.add(path.resolve(strict=False).parent)
            except (OSError, RuntimeError, ValueError) as exc:
                raise ValueError(f"一键清除记录路径无效：{item}") from exc
        if len(parents) != 1:
            raise ValueError("无法从多个直接父目录推断一键清除 output_dir")
        root = next(iter(parents))
    else:
        root = _journal_root(str(output_dir), journal)

    unique = _journal_paths(raw_paths, root, journal)
    journal.parent.mkdir(parents=True, exist_ok=True)
    temporary = journal.with_name(f".{journal.name}.{uuid.uuid4().hex}.tmp")
    try:
        with temporary.open("w", encoding="utf-8") as handle:
            json.dump(
                {
                    "version": 2,
                    "output_dir": str(root),
                    "paths": [str(path) for path in unique],
                },
                handle,
                ensure_ascii=False,
                indent=2,
            )
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, journal)
    finally:
        try:
            temporary.unlink()
        except OSError:
            pass


def retry_clear_journal(state_db: Path, output_dir: Path | None = None) -> tuple[int, int]:
    """重试一键清除遗留的精确输出路径，不重新扫描或扩大通配符范围。"""
    try:
        paths = load_clear_journal(state_db, output_dir=output_dir)
    except (OSError, ValueError) as exc:
        logger.warning("读取一键清除删除记录失败，未扩大删除范围：%s", exc)
        return 0, 0

    resolved = 0
    failed = 0
    remaining: list[Path] = []
    for path in paths:
        try:
            path.unlink()
        except FileNotFoundError:
            resolved += 1
        except OSError as exc:
            failed += 1
            remaining.append(path)
            logger.warning("一键清除输出文件删除失败，已保留重试记录：%s（%s）", path, exc)
        else:
            resolved += 1

    try:
        save_clear_journal(state_db, remaining, output_dir=output_dir)
    except (OSError, ValueError) as exc:
        # 原子替换失败时旧清单仍完整保留，下次启动可安全重试。
        logger.warning("更新一键清除删除记录失败，原记录继续保留：%s", exc)
    return resolved, failed


class TaskStore:
    def __init__(self, output_dir: Path, state_db: Path):
        self.output_dir = output_dir.resolve()
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.state_db = state_db.resolve()
        self.state_db.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._completion_lock = threading.Lock()
        self._deletion_lock = threading.RLock()
        self._conn = sqlite3.connect(
            self.state_db, check_same_thread=False, isolation_level=None
        )
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA busy_timeout=5000")
            self._conn.execute("PRAGMA foreign_keys=ON")
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS tasks (
                    id TEXT PRIMARY KEY,
                    kind TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    fingerprint TEXT NOT NULL,
                    instance_url TEXT,
                    provider_task_id TEXT,
                    error TEXT,
                    prompt TEXT,
                    params TEXT,
                    vibe_dag_id TEXT
                );
                CREATE UNIQUE INDEX IF NOT EXISTS tasks_active_fingerprint
                    ON tasks(fingerprint)
                    WHERE status IN ('pending', 'submitting', 'running', 'unknown');
                CREATE TABLE IF NOT EXISTS files (
                    id TEXT PRIMARY KEY,
                    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
                    path TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    media_type TEXT NOT NULL,
                    position INTEGER NOT NULL,
                    UNIQUE(task_id, position)
                );
                CREATE TABLE IF NOT EXISTS task_executors (
                    task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
                    executor TEXT NOT NULL,
                    service TEXT
                );
                CREATE TABLE IF NOT EXISTS pending_file_deletions (
                    path TEXT PRIMARY KEY,
                    created_at REAL NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    last_error TEXT
                );
                """
            )
            columns = {
                row[1] for row in self._conn.execute("PRAGMA table_info(tasks)")
            }
            if "prompt" not in columns:
                self._conn.execute("ALTER TABLE tasks ADD COLUMN prompt TEXT")
            if "params" not in columns:
                self._conn.execute("ALTER TABLE tasks ADD COLUMN params TEXT")
            if "vibe_dag_id" not in columns:
                self._conn.execute("ALTER TABLE tasks ADD COLUMN vibe_dag_id TEXT")
            executor_columns = {
                row[1] for row in self._conn.execute("PRAGMA table_info(task_executors)")
            }
            if "service" not in executor_columns:
                self._conn.execute("ALTER TABLE task_executors ADD COLUMN service TEXT")

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def count(self) -> int:
        with self._lock:
            return int(self._conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0])

    def active_count(self) -> int:
        placeholders = ",".join("?" for _ in ACTIVE_STATUSES)
        with self._lock:
            return int(
                self._conn.execute(
                    f"SELECT COUNT(*) FROM tasks WHERE status IN ({placeholders})",
                    ACTIVE_STATUSES,
                ).fetchone()[0]
            )

    def recent(self, limit: int = 10) -> list[TaskRecord]:
        """按更新时间倒序返回最近任务，供控制台查看失败原因。"""
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM tasks ORDER BY updated_at DESC LIMIT ?",
                (max(0, int(limit)),),
            ).fetchall()
            if not rows:
                return []
            task_ids = [row["id"] for row in rows]
            placeholders = ",".join("?" for _ in task_ids)
            files_by_task = {task_id: [] for task_id in task_ids}
            file_rows = self._conn.execute(
                f"SELECT task_id, id FROM files WHERE task_id IN ({placeholders}) "
                "ORDER BY task_id, position",
                task_ids,
            )
            for file_row in file_rows:
                files_by_task[file_row["task_id"]].append(file_row["id"])
            return [
                self._task_from_row(
                    row, self._conn, file_ids=files_by_task[row["id"]]
                )
                for row in rows
            ]

    @staticmethod
    def _task_from_row(
        row: sqlite3.Row,
        conn: sqlite3.Connection,
        file_ids: list[str] | None = None,
    ) -> TaskRecord:
        if file_ids is None:
            file_ids = [
                item[0]
                for item in conn.execute(
                    "SELECT id FROM files WHERE task_id=? ORDER BY position",
                    (row["id"],),
                )
            ]
        executor_row = conn.execute(
            "SELECT executor, service FROM task_executors WHERE task_id=?",
            (row["id"],),
        ).fetchone()
        return TaskRecord(
            id=row["id"],
            kind=row["kind"],
            provider=row["provider"],
            status=row["status"],
            created_at=row["created_at"],
            file_ids=file_ids,
            provider_task_id=row["provider_task_id"],
            error=row["error"],
            prompt=row["prompt"],
            params=row["params"],
            instance_url=row["instance_url"],
            updated_at=row["updated_at"],
            vibe_dag_id=row["vibe_dag_id"],
            executor=executor_row["executor"] if executor_row is not None else None,
            service=executor_row["service"] if executor_row is not None else None,
        )

    def _get(self, task_id: str) -> TaskRecord | None:
        row = self._conn.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        return self._task_from_row(row, self._conn) if row else None

    def get(self, task_id: str) -> TaskRecord | None:
        with self._lock:
            return self._get(task_id)

    def get_file(self, file_id: str) -> StoredFile | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM files WHERE id=?", (file_id,)).fetchone()
        if not row:
            return None
        return StoredFile(
            id=row["id"],
            path=Path(row["path"]),
            filename=row["filename"],
            media_type=row["media_type"],
        )

    def recoverable(self) -> list[TaskRecord]:
        placeholders = ",".join("?" for _ in ACTIVE_STATUSES)
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM tasks WHERE status IN ({placeholders}) ORDER BY created_at",
                ACTIVE_STATUSES,
            ).fetchall()
            return [self._task_from_row(row, self._conn) for row in rows]

    def get_or_create(
        self,
        kind: str,
        provider: str,
        fingerprint: str,
        max_active: int = 0,
        prompt: str | None = None,
        params: str | None = None,
        vibe_dag_id: str | None = None,
    ) -> tuple[TaskRecord | None, bool]:
        task_id = f"comfy_{uuid.uuid4().hex}"
        now = time.time()
        placeholders = ",".join("?" for _ in ACTIVE_STATUSES)
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                row = self._conn.execute(
                    f"SELECT * FROM tasks WHERE fingerprint=? "
                    f"AND status IN ({placeholders}) ORDER BY created_at LIMIT 1",
                    (fingerprint, *ACTIVE_STATUSES),
                ).fetchone()
                if row:
                    task = self._task_from_row(row, self._conn)
                    self._conn.execute("COMMIT")
                    return task, False
                if max_active > 0:
                    active = int(
                        self._conn.execute(
                            f"SELECT COUNT(*) FROM tasks "
                            f"WHERE status IN ({placeholders})",
                            ACTIVE_STATUSES,
                        ).fetchone()[0]
                    )
                    if active >= max_active:
                        self._conn.execute("COMMIT")
                        return None, False
                self._conn.execute(
                    """
                    INSERT INTO tasks(
                        id, kind, provider, status, created_at, updated_at, fingerprint,
                        prompt, params, vibe_dag_id
                    ) VALUES (?, ?, ?, 'pending', ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        task_id, kind, provider, now, now, fingerprint, prompt, params,
                        vibe_dag_id,
                    ),
                )
                self._conn.execute("COMMIT")
            except Exception:
                self._conn.execute("ROLLBACK")
                raise
        return self.get(task_id), True  # type: ignore[return-value]

    def set_instance(self, task_id: str, instance_url: str) -> None:
        self._set_fields(task_id, instance_url=instance_url)

    def mark_submitting(
        self,
        task_id: str,
        *,
        executor: str | None = None,
        service: str | None = None,
    ) -> None:
        if executor is None:
            self._set_fields(task_id, status="submitting", error=None)
            return
        now = time.time()
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                updated = self._conn.execute(
                    """
                    UPDATE tasks
                    SET status='submitting', error=NULL, updated_at=?
                    WHERE id=? AND status IN ('pending', 'submitting', 'running', 'unknown')
                    """,
                    (now, task_id),
                )
                if updated.rowcount == 1:
                    existing = self._conn.execute(
                        "SELECT executor FROM task_executors WHERE task_id=?",
                        (task_id,),
                    ).fetchone()
                    if existing is None or existing["executor"] == executor:
                        self._conn.execute(
                            "INSERT INTO task_executors(task_id, executor, service) "
                            "VALUES(?, ?, ?) "
                            "ON CONFLICT(task_id) DO UPDATE SET "
                            "executor=excluded.executor, service=excluded.service",
                            (task_id, executor, service),
                        )
                self._conn.commit()
            except BaseException:
                self._conn.rollback()
                raise

    def task_executor(self, task_id: str) -> str | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT executor FROM task_executors WHERE task_id=?", (task_id,)
            ).fetchone()
        return row["executor"] if row is not None else None

    def mark_tela_submitting(
        self, task_id: str, instance_url: str, *, service: str | None = None
    ) -> None:
        """原子确认活动任务并记录 tela 执行器，避免取消后仍发出生成请求。"""
        now = time.time()
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                task = self._conn.execute(
                    "SELECT status FROM tasks WHERE id=?", (task_id,)
                ).fetchone()
                if task is None or task["status"] not in ACTIVE_STATUSES:
                    raise RuntimeError("任务已结束，不能提交到 tela")
                executor = self._conn.execute(
                    "SELECT executor FROM task_executors WHERE task_id=?", (task_id,)
                ).fetchone()
                if executor is not None and executor["executor"] != "tela":
                    raise RuntimeError("任务已绑定其他执行器")
                updated = self._conn.execute(
                    """
                    UPDATE tasks
                    SET status='submitting', instance_url=?, error=NULL, updated_at=?
                    WHERE id=? AND status IN ('pending', 'submitting', 'running', 'unknown')
                    """,
                    (instance_url, now, task_id),
                )
                if updated.rowcount != 1:
                    raise RuntimeError("任务状态已变化，不能提交到 tela")
                self._conn.execute(
                    "INSERT INTO task_executors(task_id, executor, service) "
                    "VALUES(?, 'tela', ?) "
                    "ON CONFLICT(task_id) DO UPDATE SET executor='tela', "
                    "service=COALESCE(excluded.service, task_executors.service)",
                    (task_id, service),
                )
                self._conn.commit()
            except BaseException:
                self._conn.rollback()
                raise

    def mark_unknown(self, task_id: str, error: str) -> None:
        self._set_fields(task_id, status="unknown", error=error)

    def mark_retry_submitting(self, task_id: str) -> None:
        self._set_fields(
            task_id,
            status="submitting",
            provider_task_id=None,
            error=None,
        )

    def mark_running(self, task_id: str, prompt_id: str, instance_url: str) -> None:
        with self._lock:
            task = self._get(task_id)
            if task and task.provider_task_id not in (None, prompt_id):
                raise RuntimeError(
                    f"任务 {task_id} 已绑定其他 ComfyUI prompt_id={task.provider_task_id}"
                )
            self._set_fields(
                task_id,
                status="running",
                provider_task_id=prompt_id,
                instance_url=instance_url,
                error=None,
            )

    def _set_fields(self, task_id: str, **fields: Any) -> None:
        allowed = {"status", "instance_url", "provider_task_id", "error"}
        names = [name for name in fields if name in allowed]
        if not names:
            return
        assignments = ", ".join(f"{name}=?" for name in names)
        values = [fields[name] for name in names]
        with self._lock:
            self._conn.execute(
                f"UPDATE tasks SET {assignments}, updated_at=? WHERE id=? "
                "AND status IN ('pending', 'submitting', 'running', 'unknown')",
                (*values, time.time(), task_id),
            )

    def fail(self, task_id: str, error: str) -> None:
        self._set_fields(task_id, status="failed", error=error)

    def _move_completed_files(
        self,
        files: list[OutputFile],
        stored: list[tuple[str, Path, OutputFile, int]],
    ) -> None:
        for position, output in enumerate(files):
            file_id = f"comfy_file_{uuid.uuid4().hex}"
            path = self.output_dir / f"{file_id}{Path(output.filename).suffix.lower()}"
            output.path.replace(path)
            stored.append((file_id, path, output, position))

    def _commit_completion(
        self,
        task_id: str,
        provider_task_id: str,
        stored: list[tuple[str, Path, OutputFile, int]],
    ) -> str | None:
        current = self._get(task_id)
        terminal_status: str | None = None
        if current is None:
            terminal_status = "missing"
        elif current.status in ("success", "failed"):
            terminal_status = current.status
        if terminal_status is not None:
            if self._conn.in_transaction:
                self._conn.execute("ROLLBACK")
            return terminal_status

        self._conn.execute("DELETE FROM files WHERE task_id=?", (task_id,))
        self._conn.executemany(
            """
            INSERT INTO files(id, task_id, path, filename, media_type, position)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    file_id,
                    task_id,
                    str(path),
                    output.filename,
                    output.media_type,
                    position,
                )
                for file_id, path, output, position in stored
            ],
        )
        self._conn.execute(
            """
            UPDATE tasks SET status='success', provider_task_id=?,
                error=NULL, updated_at=? WHERE id=?
            """,
            (provider_task_id, time.time(), task_id),
        )
        self._conn.execute("COMMIT")
        return None

    def complete(
        self, task_id: str, files: list[OutputFile], provider_task_id: str
    ) -> None:
        original_paths = [output.path for output in files]
        with self._deletion_lock:
            with self._completion_lock:
                with self._lock:
                    task = self._get(task_id)
                if not task:
                    self._cleanup_paths(original_paths)
                    raise KeyError(f"任务不存在：{task_id}")
                if task.status == "success":
                    self._cleanup_paths(original_paths)
                    return
                if task.status == "failed":
                    self._cleanup_paths(original_paths)
                    raise RuntimeError(f"任务已经失败，不能重复完成：{task_id}")

                stored: list[tuple[str, Path, OutputFile, int]] = []
                terminal_status: str | None = None
                try:
                    self._move_completed_files(files, stored)
                    with self._lock:
                        self._conn.execute("BEGIN IMMEDIATE")
                        terminal_status = self._commit_completion(
                            task_id, provider_task_id, stored
                        )
                except BaseException:
                    try:
                        self._rollback_transaction()
                    finally:
                        self._cleanup_paths(
                            [*original_paths, *(path for _, path, _, _ in stored)]
                        )
                    raise

                if terminal_status is not None:
                    self._cleanup_paths(
                        [*original_paths, *(path for _, path, _, _ in stored)]
                    )
                    if terminal_status == "missing":
                        raise KeyError(f"任务不存在：{task_id}")
                    if terminal_status == "failed":
                        raise RuntimeError(f"任务已经失败，不能重复完成：{task_id}")
                    return

    def purge_expired(self, cutoff: float) -> tuple[int, int]:
        """删除 updated_at 早于 cutoff 的终态任务及其输出文件。"""
        with self._deletion_lock:
            retry_clear_journal(self.state_db, output_dir=self.output_dir)
            self.retry_pending_deletions()
            with self._completion_lock:
                with self._lock:
                    rows = self._conn.execute(
                        "SELECT id FROM tasks WHERE status IN ('success', 'failed') "
                        "AND updated_at < ?",
                        (cutoff,),
                    ).fetchall()
                    if not rows:
                        return 0, 0
                    task_ids = [row["id"] for row in rows]
                    placeholders = ",".join("?" for _ in task_ids)
                    paths = self._unique_paths(
                        item["path"]
                        for item in self._conn.execute(
                            f"SELECT path FROM files WHERE task_id IN ({placeholders})",
                            task_ids,
                        )
                    )
                try:
                    with self._lock:
                        self._conn.execute("BEGIN IMMEDIATE")
                        # 与任务删除同事务持久化精确路径；提交后即使进程崩溃，
                        # 文件索引消失也不会让这些路径失去重试依据。
                        self._register_pending(paths)
                        self._conn.execute(
                            f"DELETE FROM tasks WHERE id IN ({placeholders})", task_ids
                        )
                        self._conn.execute("COMMIT")
                except BaseException:
                    self._rollback_transaction()
                    raise
            resolved, _ = self._delete_registered_paths(paths)
            return len(task_ids), resolved

    def retry_pending_deletions(self) -> tuple[int, int]:
        """重试此前已登记、但尚未成功删除的精确文件路径。"""
        with self._deletion_lock:
            with self._lock:
                rows = self._conn.execute(
                    "SELECT path FROM pending_file_deletions ORDER BY created_at, path"
                ).fetchall()
            return self._delete_registered_paths([Path(row["path"]) for row in rows])

    def pending_deletion_count(self) -> int:
        with self._lock:
            return int(
                self._conn.execute(
                    "SELECT COUNT(*) FROM pending_file_deletions"
                ).fetchone()[0]
            )

    def cleanup_stale_files(self, remove_orphans: bool = False) -> tuple[int, int]:
        """清理 .part 文件，并按需删除未登记的 comfy_file_* 文件。

        remove_orphans 默认为 False，只统计不删除，避免误删启用 SQLite 前的历史产物。
        """
        with self._lock:
            raw_known = [row["path"] for row in self._conn.execute("SELECT path FROM files")]
            raw_known.extend(
                row["path"]
                for row in self._conn.execute("SELECT path FROM pending_file_deletions")
            )
        known = {Path(raw_path).resolve() for raw_path in raw_known}
        try:
            known.update(
                path.resolve()
                for path in load_clear_journal(self.state_db, output_dir=self.output_dir)
            )
        except (OSError, ValueError) as exc:
            logger.warning("读取一键清除删除记录失败，孤儿统计未包含这些路径：%s", exc)
        parts, _ = self._cleanup_paths(self.output_dir.glob(".*.part"))
        orphans = 0
        if remove_orphans:
            candidates = [
                path
                for path in self.output_dir.glob("comfy_file_*")
                if path.resolve() not in known
            ]
            orphans, _ = self._cleanup_paths(candidates)
        else:
            orphans = sum(
                1
                for path in self.output_dir.glob("comfy_file_*")
                if path.resolve() not in known
            )
        return parts, orphans

    @staticmethod
    def _unique_paths(paths: Any) -> list[Path]:
        return list(dict.fromkeys(Path(path) for path in paths))

    def _register_pending(self, paths: list[Path]) -> None:
        if not paths:
            return
        now = time.time()
        self._conn.executemany(
            """
            INSERT OR IGNORE INTO pending_file_deletions(path, created_at)
            VALUES (?, ?)
            """,
            [(str(path), now) for path in paths],
        )

    def _rollback_transaction(self) -> None:
        with self._lock:
            if self._conn.in_transaction:
                self._conn.execute("ROLLBACK")

    def _resolve_deletion_path(self, path: Path) -> Path:
        if not path.is_absolute():
            raise ValueError("待删路径必须是绝对路径")
        resolved = path.resolve(strict=False)
        if resolved == self.output_dir or not resolved.is_relative_to(self.output_dir):
            raise ValueError("待删路径超出 output_dir")
        return resolved

    def _cleanup_paths(self, paths: Any) -> tuple[int, int]:
        """先持久化精确路径，再逐项删除；单项 OSError 不阻断其余文件。"""
        unique = self._unique_paths(paths)
        if not unique:
            return 0, 0
        with self._deletion_lock:
            try:
                with self._lock:
                    self._conn.execute("BEGIN IMMEDIATE")
                    self._register_pending(unique)
                    self._conn.execute("COMMIT")
            except BaseException:
                self._rollback_transaction()
                raise
            return self._delete_registered_paths(unique)

    def _delete_registered_paths(self, paths: list[Path]) -> tuple[int, int]:
        resolved = 0
        failed = 0
        for path in paths:
            path_key = str(path)
            try:
                normalized = self._resolve_deletion_path(path)
            except (OSError, RuntimeError, ValueError) as exc:
                failed += 1
                logger.warning(
                    "拒绝删除未通过 output_dir 归属校验的路径，数据库记录已保留：%s（%s）",
                    path,
                    exc,
                )
                continue
            try:
                normalized.unlink()
            except FileNotFoundError:
                pass
            except OSError as exc:
                failed += 1
                with self._lock:
                    self._conn.execute(
                        """
                        UPDATE pending_file_deletions
                        SET attempts=attempts + 1, last_error=?
                        WHERE path=?
                        """,
                        (str(exc), path_key),
                    )
                logger.warning("输出文件删除失败，已保留重试记录：%s（%s）", path, exc)
                continue
            resolved += 1
            with self._lock:
                self._conn.execute(
                    "DELETE FROM pending_file_deletions WHERE path=?", (path_key,)
                )
        return resolved, failed
