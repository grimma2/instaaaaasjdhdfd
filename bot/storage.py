from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def to_iso(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat()


def from_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


@dataclass
class UserProfile:
    telegram_id: int
    ig_user_id: str
    fb_page_id: str
    access_token: str
    default_caption: str = ""
    ig_username: str = ""


@dataclass
class ScheduleJob:
    id: int
    telegram_id: int
    video_path: str
    file_name: str
    caption: str
    interval_minutes: int
    upload_limit: int | None
    uploads_done: int
    status: str
    next_run_at: str | None
    last_run_at: str | None
    last_error: str
    last_media_id: str
    created_at: str

    @property
    def is_active(self) -> bool:
        return self.status == "active"

    @property
    def limit_label(self) -> str:
        if self.upload_limit is None:
            return "∞"
        return str(self.upload_limit)

    @property
    def progress_label(self) -> str:
        return f"{self.uploads_done}/{self.limit_label}"


class UserStore:
    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    telegram_id INTEGER PRIMARY KEY,
                    ig_user_id TEXT NOT NULL,
                    fb_page_id TEXT NOT NULL DEFAULT '',
                    access_token TEXT NOT NULL,
                    default_caption TEXT NOT NULL DEFAULT '',
                    ig_username TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS jobs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    telegram_id INTEGER NOT NULL,
                    video_path TEXT NOT NULL,
                    file_name TEXT NOT NULL DEFAULT '',
                    caption TEXT NOT NULL DEFAULT '',
                    interval_minutes INTEGER NOT NULL DEFAULT 30,
                    upload_limit INTEGER,
                    uploads_done INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'active',
                    next_run_at TEXT,
                    last_run_at TEXT,
                    last_error TEXT NOT NULL DEFAULT '',
                    last_media_id TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (telegram_id) REFERENCES users(telegram_id)
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_jobs_due ON jobs(status, next_run_at)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_jobs_user ON jobs(telegram_id, status)"
            )
            # Recover jobs interrupted by process restart.
            conn.execute(
                """
                UPDATE jobs
                SET status = 'active'
                WHERE status = 'running'
                """
            )

    def get(self, telegram_id: int) -> UserProfile | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE telegram_id = ?",
                (telegram_id,),
            ).fetchone()
        if row is None:
            return None
        return self._profile_from_row(row)

    @staticmethod
    def _profile_from_row(row: sqlite3.Row) -> UserProfile:
        return UserProfile(
            telegram_id=row["telegram_id"],
            ig_user_id=row["ig_user_id"],
            fb_page_id=row["fb_page_id"],
            access_token=row["access_token"],
            default_caption=row["default_caption"],
            ig_username=row["ig_username"],
        )

    def upsert(
        self,
        telegram_id: int,
        *,
        ig_user_id: str,
        fb_page_id: str,
        access_token: str,
        ig_username: str = "",
        default_caption: str | None = None,
    ) -> UserProfile:
        existing = self.get(telegram_id)
        caption = (
            default_caption
            if default_caption is not None
            else (existing.default_caption if existing else "")
        )
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO users (
                    telegram_id, ig_user_id, fb_page_id, access_token,
                    default_caption, ig_username, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(telegram_id) DO UPDATE SET
                    ig_user_id = excluded.ig_user_id,
                    fb_page_id = excluded.fb_page_id,
                    access_token = excluded.access_token,
                    default_caption = excluded.default_caption,
                    ig_username = excluded.ig_username,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (
                    telegram_id,
                    ig_user_id,
                    fb_page_id,
                    access_token,
                    caption,
                    ig_username,
                ),
            )
        profile = self.get(telegram_id)
        assert profile is not None
        return profile

    def set_caption(self, telegram_id: int, caption: str) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE users
                SET default_caption = ?, updated_at = CURRENT_TIMESTAMP
                WHERE telegram_id = ?
                """,
                (caption, telegram_id),
            )

    def set_username(self, telegram_id: int, ig_username: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                """
                UPDATE users
                SET ig_username = ?, updated_at = CURRENT_TIMESTAMP
                WHERE telegram_id = ?
                """,
                (ig_username, telegram_id),
            )
            return cur.rowcount > 0

    def set_access_token(self, telegram_id: int, access_token: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                """
                UPDATE users
                SET access_token = ?, updated_at = CURRENT_TIMESTAMP
                WHERE telegram_id = ?
                """,
                (access_token, telegram_id),
            )
            return cur.rowcount > 0

    def delete(self, telegram_id: int) -> bool:
        with self._connect() as conn:
            conn.execute("DELETE FROM jobs WHERE telegram_id = ?", (telegram_id,))
            cur = conn.execute("DELETE FROM users WHERE telegram_id = ?", (telegram_id,))
            return cur.rowcount > 0

    @staticmethod
    def _job_from_row(row: sqlite3.Row) -> ScheduleJob:
        return ScheduleJob(
            id=row["id"],
            telegram_id=row["telegram_id"],
            video_path=row["video_path"],
            file_name=row["file_name"],
            caption=row["caption"],
            interval_minutes=row["interval_minutes"],
            upload_limit=row["upload_limit"],
            uploads_done=row["uploads_done"],
            status=row["status"],
            next_run_at=row["next_run_at"],
            last_run_at=row["last_run_at"],
            last_error=row["last_error"] or "",
            last_media_id=row["last_media_id"] or "",
            created_at=row["created_at"],
        )

    def create_job(
        self,
        *,
        telegram_id: int,
        video_path: str,
        file_name: str,
        caption: str,
        interval_minutes: int,
        upload_limit: int | None,
        run_immediately: bool = True,
    ) -> ScheduleJob:
        now = utc_now()
        next_run = now if run_immediately else now + timedelta(minutes=interval_minutes)
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO jobs (
                    telegram_id, video_path, file_name, caption,
                    interval_minutes, upload_limit, uploads_done, status,
                    next_run_at, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, 0, 'active', ?, ?)
                """,
                (
                    telegram_id,
                    video_path,
                    file_name,
                    caption,
                    interval_minutes,
                    upload_limit,
                    to_iso(next_run),
                    to_iso(now),
                ),
            )
            job_id = int(cur.lastrowid)
        job = self.get_job(job_id)
        assert job is not None
        return job

    def get_job(self, job_id: int) -> ScheduleJob | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return self._job_from_row(row) if row else None

    def list_jobs(self, telegram_id: int, *, active_only: bool = False) -> list[ScheduleJob]:
        query = "SELECT * FROM jobs WHERE telegram_id = ?"
        params: list[object] = [telegram_id]
        if active_only:
            query += " AND status = 'active'"
        query += " ORDER BY id DESC"
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [self._job_from_row(row) for row in rows]

    def list_due_jobs(self, now: datetime | None = None) -> list[ScheduleJob]:
        now = now or utc_now()
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM jobs
                WHERE status = 'active'
                  AND next_run_at IS NOT NULL
                  AND next_run_at <= ?
                ORDER BY next_run_at ASC
                """,
                (to_iso(now),),
            ).fetchall()
        return [self._job_from_row(row) for row in rows]

    def claim_job(self, job_id: int, now: datetime | None = None) -> ScheduleJob | None:
        """Mark job as running if still active and due. Prevents double execution."""
        now = now or utc_now()
        with self._connect() as conn:
            cur = conn.execute(
                """
                UPDATE jobs
                SET status = 'running'
                WHERE id = ?
                  AND status = 'active'
                  AND next_run_at IS NOT NULL
                  AND next_run_at <= ?
                """,
                (job_id, to_iso(now)),
            )
            if cur.rowcount == 0:
                return None
        return self.get_job(job_id)

    def mark_job_success(
        self,
        job_id: int,
        *,
        media_id: str,
        interval_minutes: int,
    ) -> ScheduleJob | None:
        job = self.get_job(job_id)
        if job is None:
            return None

        uploads_done = job.uploads_done + 1
        now = utc_now()
        reached_limit = (
            job.upload_limit is not None and uploads_done >= job.upload_limit
        )
        if reached_limit:
            status = "completed"
            next_run = None
        else:
            status = "active"
            next_run = to_iso(now + timedelta(minutes=interval_minutes))

        with self._connect() as conn:
            conn.execute(
                """
                UPDATE jobs
                SET uploads_done = ?,
                    status = ?,
                    next_run_at = ?,
                    last_run_at = ?,
                    last_error = '',
                    last_media_id = ?
                WHERE id = ?
                """,
                (
                    uploads_done,
                    status,
                    next_run,
                    to_iso(now),
                    media_id,
                    job_id,
                ),
            )
        return self.get_job(job_id)

    def mark_job_failure(
        self,
        job_id: int,
        error: str,
        *,
        interval_minutes: int,
        retry: bool = True,
    ) -> ScheduleJob | None:
        now = utc_now()
        next_run = to_iso(now + timedelta(minutes=interval_minutes)) if retry else None
        status = "active" if retry else "failed"
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE jobs
                SET status = ?,
                    next_run_at = ?,
                    last_run_at = ?,
                    last_error = ?
                WHERE id = ?
                """,
                (status, next_run, to_iso(now), error[:1000], job_id),
            )
        return self.get_job(job_id)

    def delete_job(self, job_id: int, telegram_id: int) -> ScheduleJob | None:
        job = self.get_job(job_id)
        if job is None or job.telegram_id != telegram_id:
            return None
        with self._connect() as conn:
            conn.execute("DELETE FROM jobs WHERE id = ? AND telegram_id = ?", (job_id, telegram_id))
        return job

    def update_job_video_path(self, job_id: int, video_path: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE jobs SET video_path = ? WHERE id = ?",
                (video_path, job_id),
            )

    def arm_job_now(self, job_id: int) -> None:
        """Make an active job due immediately (after video file is finalized)."""
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE jobs
                SET status = 'active',
                    next_run_at = ?
                WHERE id = ?
                  AND status IN ('active', 'running')
                """,
                (to_iso(utc_now()), job_id),
            )

    def list_job_video_paths(self, telegram_id: int) -> list[str]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT video_path FROM jobs WHERE telegram_id = ?",
                (telegram_id,),
            ).fetchall()
        return [str(row["video_path"]) for row in rows]

    def count_active_jobs(self, telegram_id: int) -> int:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS c FROM jobs WHERE telegram_id = ? AND status IN ('active', 'running')",
                (telegram_id,),
            ).fetchone()
        return int(row["c"]) if row else 0
