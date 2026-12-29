import math
import os
import sqlite3
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal


@dataclass(frozen=True)
class UsageLimits:
    per_minute: int = 5
    per_day: int = 30
    per_conversation: int = 20

    @classmethod
    def from_env(cls) -> "UsageLimits":
        return cls(
            per_minute=_read_positive_int("RATE_LIMIT_PER_MINUTE", cls.per_minute),
            per_day=_read_positive_int("RATE_LIMIT_PER_DAY", cls.per_day),
            per_conversation=_read_positive_int(
                "RATE_LIMIT_PER_CONVERSATION", cls.per_conversation
            ),
        )


@dataclass(frozen=True)
class UsageDecision:
    allowed: bool
    reason: Literal["minute", "day", "conversation"] | None = None
    retry_after: int | None = None


def _read_positive_int(name: str, default: int) -> int:
    try:
        value = int(os.getenv(name, default))
    except ValueError as error:
        raise RuntimeError(f"{name} must be an integer") from error
    if value < 1:
        raise RuntimeError(f"{name} must be greater than 0")
    return value


class UsageLimiter:
    def __init__(
        self,
        db_path: str | Path | None = None,
        limits: UsageLimits | None = None,
        now: Callable[[], float] | None = None,
    ):
        self.db_path = Path(db_path or os.getenv("USAGE_DB_PATH", "data/usage.db"))
        self.limits = limits or UsageLimits.from_env()
        self._now = now or time.time
        self._last_cleanup = 0.0
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connection() as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.execute("PRAGMA busy_timeout = 5000")
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS usage_windows (
                    subject TEXT NOT NULL,
                    window TEXT NOT NULL,
                    window_start INTEGER NOT NULL,
                    count INTEGER NOT NULL,
                    PRIMARY KEY (subject, window, window_start)
                );
                CREATE TABLE IF NOT EXISTS conversation_usage (
                    subject TEXT NOT NULL,
                    conversation_id TEXT NOT NULL,
                    count INTEGER NOT NULL,
                    PRIMARY KEY (subject, conversation_id)
                );
                """
            )

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.db_path, timeout=5, isolation_level=None)
        try:
            connection.execute("PRAGMA busy_timeout = 5000")
            yield connection
        finally:
            connection.close()

    def check_and_record(self, subject: str, conversation_id: str) -> UsageDecision:
        now = self._now()
        minute_start = int(now // 60) * 60
        day_start = int(
            datetime.fromtimestamp(now, timezone.utc)
            .replace(hour=0, minute=0, second=0, microsecond=0)
            .timestamp()
        )
        self._cleanup(now, minute_start, day_start)

        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                minute_count = self._window_count(
                    connection, subject, "minute", minute_start
                )
                if minute_count >= self.limits.per_minute:
                    connection.rollback()
                    return UsageDecision(
                        allowed=False,
                        reason="minute",
                        retry_after=max(1, minute_start + 60 - math.floor(now)),
                    )

                day_count = self._window_count(connection, subject, "day", day_start)
                if day_count >= self.limits.per_day:
                    connection.rollback()
                    return UsageDecision(
                        allowed=False,
                        reason="day",
                        retry_after=max(1, day_start + 86400 - math.floor(now)),
                    )

                row = connection.execute(
                    "SELECT count FROM conversation_usage "
                    "WHERE subject = ? AND conversation_id = ?",
                    (subject, conversation_id),
                ).fetchone()
                if row and row[0] >= self.limits.per_conversation:
                    connection.rollback()
                    return UsageDecision(allowed=False, reason="conversation")

                self._increment_window(connection, subject, "minute", minute_start)
                self._increment_window(connection, subject, "day", day_start)
                connection.execute(
                    """
                    INSERT INTO conversation_usage (subject, conversation_id, count)
                    VALUES (?, ?, 1)
                    ON CONFLICT (subject, conversation_id)
                    DO UPDATE SET count = count + 1
                    """,
                    (subject, conversation_id),
                )
                connection.commit()
                return UsageDecision(allowed=True)
            except Exception:
                connection.rollback()
                raise

    @staticmethod
    def _window_count(
        connection: sqlite3.Connection,
        subject: str,
        window: str,
        window_start: int,
    ) -> int:
        row = connection.execute(
            "SELECT count FROM usage_windows "
            "WHERE subject = ? AND window = ? AND window_start = ?",
            (subject, window, window_start),
        ).fetchone()
        return row[0] if row else 0

    @staticmethod
    def _increment_window(
        connection: sqlite3.Connection,
        subject: str,
        window: str,
        window_start: int,
    ) -> None:
        connection.execute(
            """
            INSERT INTO usage_windows (subject, window, window_start, count)
            VALUES (?, ?, ?, 1)
            ON CONFLICT (subject, window, window_start)
            DO UPDATE SET count = count + 1
            """,
            (subject, window, window_start),
        )

    def _cleanup(self, now: float, minute_start: int, day_start: int) -> None:
        if now - self._last_cleanup < 3600:
            return
        with self._connection() as connection:
            connection.execute(
                "DELETE FROM usage_windows "
                "WHERE (window = 'minute' AND window_start < ?) "
                "OR (window = 'day' AND window_start < ?)",
                (minute_start - 86400, day_start - 31 * 86400),
            )
        self._last_cleanup = now
