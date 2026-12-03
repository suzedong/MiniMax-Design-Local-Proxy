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
from typing import Any

from comfy import ComfyFile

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
    fingerprint: str = ""
    instance_url: str | None = None
    updated_at: float | None = None


@dataclass(slots=True)
class StoredFile:
    id: str
    path: Path
    filename: str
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


def load_clear_journal(state_db: Path) -> list[Path]:
    path = clear_deletion_journal_path(state_db)
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    if not isinstance(payload, dict) or payload.get("version") != 1:
        raise ValueError(f"无效的一键清除删除记录：{path}")
    raw_paths = payload.get("paths")
    if not isinstance(raw_paths, list) or not all(
        isinstance(item, str) and item for item in raw_paths
    ):
        raise ValueError(f"无效的一键清除删除路径列表：{path}")
    return list(dict.fromkeys(Path(item) for item in raw_paths))


def save_clear_journal(state_db: Path, paths: list[Path]) -> None:
    """原子更新精确路径清单；空列表表示全部路径已处理。"""
    journal = clear_deletion_journal_path(state_db)
    unique = list(dict.fromkeys(paths))
    if not unique:
        try:
            journal.unlink()
        except FileNotFoundError:
            pass
        return

    journal.parent.mkdir(parents=True, exist_ok=True)
    temporary = journal.with_name(f".{journal.name}.{uuid.uuid4().hex}.tmp")
    try:
        with temporary.open("w", encoding="utf-8") as handle:
            json.dump(
                {"version": 1, "paths": [str(path) for path in unique]},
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


def retry_clear_journal(state_db: Path) -> tuple[int, int]:
    """重试一键清除遗留的精确输出路径，不重新扫描或扩大通配符范围。"""
    try:
        paths = load_clear_journal(state_db)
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
        save_clear_journal(state_db, remaining)
    except OSError as exc:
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
                    prompt TEXT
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
            return [self._task_from_row(row, self._conn) for row in rows]

    @staticmethod
    def _task_from_row(row: sqlite3.Row, conn: sqlite3.Connection) -> TaskRecord:
        file_ids = [
            item[0]
            for item in conn.execute(
                "SELECT id FROM files WHERE task_id=? ORDER BY position", (row["id"],)
            )
        ]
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
            fingerprint=row["fingerprint"],
            instance_url=row["instance_url"],
            updated_at=row["updated_at"],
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
                        id, kind, provider, status, created_at, updated_at, fingerprint, prompt
                    ) VALUES (?, ?, ?, 'pending', ?, ?, ?, ?)
                    """,
                    (task_id, kind, provider, now, now, fingerprint, prompt),
                )
                self._conn.execute("COMMIT")
            except Exception:
                self._conn.execute("ROLLBACK")
                raise
        return self.get(task_id), True  # type: ignore[return-value]

    def set_instance(self, task_id: str, instance_url: str) -> None:
        self._set_fields(task_id, instance_url=instance_url)

    def mark_submitting(self, task_id: str) -> None:
        self._set_fields(task_id, status="submitting", error=None)

    def mark_unknown(self, task_id: str, error: str) -> None:
        self._set_fields(task_id, status="unknown", error=error)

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

    def complete(
        self, task_id: str, files: list[ComfyFile], provider_task_id: str
    ) -> None:
        with self._completion_lock:
            with self._lock:
                task = self._get(task_id)
                if not task:
                    self._cleanup_paths(output.path for output in files)
                    raise KeyError(f"任务不存在：{task_id}")
                if task.status == "success":
                    self._cleanup_paths(output.path for output in files)
                    return
                if task.status == "failed":
                    self._cleanup_paths(output.path for output in files)
                    raise RuntimeError(f"任务已经失败，不能重复完成：{task_id}")

                stored: list[tuple[str, Path, ComfyFile, int]] = []
                try:
                    for position, output in enumerate(files):
                        file_id = f"comfy_file_{uuid.uuid4().hex}"
                        path = self.output_dir / f"{file_id}{Path(output.filename).suffix.lower()}"
                        output.path.replace(path)
                        stored.append((file_id, path, output, position))

                    self._conn.execute("BEGIN IMMEDIATE")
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
                except BaseException:
                    if self._conn.in_transaction:
                        self._conn.execute("ROLLBACK")
                    self._cleanup_paths(output.path for output in files)
                    self._cleanup_paths(path for _, path, _, _ in stored)
                    raise

    def purge_expired(self, cutoff: float) -> tuple[int, int]:
        """删除 updated_at 早于 cutoff 的终态任务及其输出文件。"""
        with self._deletion_lock:
            retry_clear_journal(self.state_db)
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
                    self._conn.execute("BEGIN IMMEDIATE")
                    try:
                        # 与任务删除同事务持久化精确路径；提交后即使进程崩溃，
                        # 文件索引消失也不会让这些路径失去重试依据。
                        self._register_pending(paths)
                        self._conn.execute(
                            f"DELETE FROM tasks WHERE id IN ({placeholders})", task_ids
                        )
                        self._conn.execute("COMMIT")
                    except BaseException:
                        if self._conn.in_transaction:
                            self._conn.execute("ROLLBACK")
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
            known = {
                Path(row["path"]).resolve()
                for row in self._conn.execute("SELECT path FROM files")
            }
            known.update(
                Path(row["path"]).resolve()
                for row in self._conn.execute(
                    "SELECT path FROM pending_file_deletions"
                )
            )
        try:
            known.update(path.resolve() for path in load_clear_journal(self.state_db))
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

    def _cleanup_paths(self, paths: Any) -> tuple[int, int]:
        """先持久化精确路径，再逐项删除；单项 OSError 不阻断其余文件。"""
        unique = self._unique_paths(paths)
        if not unique:
            return 0, 0
        with self._deletion_lock:
            with self._lock:
                self._conn.execute("BEGIN IMMEDIATE")
                try:
                    self._register_pending(unique)
                    self._conn.execute("COMMIT")
                except BaseException:
                    if self._conn.in_transaction:
                        self._conn.execute("ROLLBACK")
                    raise
            return self._delete_registered_paths(unique)

    def _delete_registered_paths(self, paths: list[Path]) -> tuple[int, int]:
        resolved = 0
        failed = 0
        for path in paths:
            path_key = str(path)
            try:
                path.unlink()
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
