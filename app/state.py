import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path


@dataclass
class ChatState:
    chat_id: int
    session_name: str
    active_window: str
    locked: bool
    authed: bool
    updated_at: int


class StateStore:
    def __init__(self, db_path: Path):
        self._db_path = db_path
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                '''
                CREATE TABLE IF NOT EXISTS chats (
                    chat_id INTEGER PRIMARY KEY,
                    session_name TEXT NOT NULL,
                    active_window TEXT NOT NULL,
                    locked INTEGER NOT NULL DEFAULT 0,
                    authed INTEGER NOT NULL DEFAULT 0,
                    updated_at INTEGER NOT NULL
                )
                '''
            )
            conn.commit()

    def get_chat(self, chat_id: int) -> ChatState | None:
        with self._connect() as conn:
            row = conn.execute(
                'SELECT chat_id, session_name, active_window, locked, authed, updated_at FROM chats WHERE chat_id = ?',
                (chat_id,),
            ).fetchone()
        if not row:
            return None
        return ChatState(
            chat_id=row['chat_id'],
            session_name=row['session_name'],
            active_window=row['active_window'],
            locked=bool(row['locked']),
            authed=bool(row['authed']),
            updated_at=row['updated_at'],
        )

    def upsert_chat(
        self,
        chat_id: int,
        session_name: str,
        active_window: str,
        locked: bool,
        authed: bool,
    ) -> ChatState:
        now = int(time.time())
        with self._connect() as conn:
            conn.execute(
                '''
                INSERT INTO chats(chat_id, session_name, active_window, locked, authed, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(chat_id) DO UPDATE SET
                    session_name=excluded.session_name,
                    active_window=excluded.active_window,
                    locked=excluded.locked,
                    authed=excluded.authed,
                    updated_at=excluded.updated_at
                ''',
                (chat_id, session_name, active_window, int(locked), int(authed), now),
            )
            conn.commit()
        return self.get_chat(chat_id)  # type: ignore[return-value]

    def set_active_window(self, chat_id: int, window: str) -> ChatState | None:
        state = self.get_chat(chat_id)
        if not state:
            return None
        return self.upsert_chat(
            chat_id=chat_id,
            session_name=state.session_name,
            active_window=window,
            locked=state.locked,
            authed=state.authed,
        )

    def set_locked(self, chat_id: int, locked: bool) -> ChatState | None:
        state = self.get_chat(chat_id)
        if not state:
            return None
        return self.upsert_chat(
            chat_id=chat_id,
            session_name=state.session_name,
            active_window=state.active_window,
            locked=locked,
            authed=state.authed,
        )

    def set_authed(self, chat_id: int, authed: bool) -> ChatState | None:
        state = self.get_chat(chat_id)
        if not state:
            return None
        return self.upsert_chat(
            chat_id=chat_id,
            session_name=state.session_name,
            active_window=state.active_window,
            locked=state.locked,
            authed=authed,
        )
