import os
from dataclasses import dataclass
from pathlib import Path


def _parse_int_set(raw: str) -> set[int]:
    if not raw.strip():
        return set()
    values: set[int] = set()
    for part in raw.split(','):
        part = part.strip()
        if not part:
            continue
        values.add(int(part))
    return values


@dataclass(frozen=True)
class Config:
    telegram_bot_token: str
    allowed_chat_ids: set[int]
    allowed_user_ids: set[int]
    control_prefix: str
    state_db_path: Path
    tmux_bin: str
    tail_max_lines: int
    tail_max_chars: int
    default_window_name: str
    session_name_prefix: str
    log_level: str
    tz: str
    bootstrap_auth_code: str
    lock_default: bool
    raw_reply_lines: int
    raw_reply_delay_ms: int
    raw_reply_wait_ms: int
    codex_start_wait_ms: int
    raw_poll_interval_ms: int
    raw_stable_polls: int
    raw_max_wait_ms: int


def load_config() -> Config:
    token = os.getenv('TELEGRAM_BOT_TOKEN', '').strip()
    if not token:
        raise ValueError('TELEGRAM_BOT_TOKEN is required')

    db_path = Path(os.getenv('STATE_DB_PATH', '/var/lib/tg-tmux/state.db')).expanduser()

    return Config(
        telegram_bot_token=token,
        allowed_chat_ids=_parse_int_set(os.getenv('ALLOWED_CHAT_IDS', '').strip()),
        allowed_user_ids=_parse_int_set(os.getenv('ALLOWED_USER_IDS', '').strip()),
        control_prefix=os.getenv('CONTROL_PREFIX', ';;'),
        state_db_path=db_path,
        tmux_bin=os.getenv('TMUX_BIN', 'tmux').strip() or 'tmux',
        tail_max_lines=max(1, int(os.getenv('TAIL_MAX_LINES', '200'))),
        tail_max_chars=max(256, int(os.getenv('TAIL_MAX_CHARS', '3500'))),
        default_window_name=os.getenv('DEFAULT_WINDOW_NAME', 'main').strip() or 'main',
        session_name_prefix=os.getenv('SESSION_NAME_PREFIX', 'tg_').strip() or 'tg_',
        log_level=os.getenv('LOG_LEVEL', 'INFO').strip() or 'INFO',
        tz=os.getenv('TZ', 'UTC').strip() or 'UTC',
        bootstrap_auth_code=os.getenv('BOOTSTRAP_AUTH_CODE', '').strip(),
        lock_default=os.getenv('LOCK_DEFAULT', 'false').strip().lower() in {'1', 'true', 'yes', 'on'},
        raw_reply_lines=max(1, int(os.getenv('RAW_REPLY_LINES', '40'))),
        raw_reply_delay_ms=max(0, int(os.getenv('RAW_REPLY_DELAY_MS', '350'))),
        raw_reply_wait_ms=max(0, int(os.getenv('RAW_REPLY_WAIT_MS', '2000'))),
        codex_start_wait_ms=max(0, int(os.getenv('CODEX_START_WAIT_MS', '8000'))),
        raw_poll_interval_ms=max(100, int(os.getenv('RAW_POLL_INTERVAL_MS', '1000'))),
        raw_stable_polls=max(1, int(os.getenv('RAW_STABLE_POLLS', '2'))),
        raw_max_wait_ms=max(1000, int(os.getenv('RAW_MAX_WAIT_MS', '15000'))),
    )
