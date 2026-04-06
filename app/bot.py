import logging
import re
import time
from dataclasses import dataclass, field

from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import Application, ContextTypes, MessageHandler, filters
from telegram.helpers import escape_markdown

from .config import Config
from .state import ChatState, StateStore
from .tmux import Tmux, TmuxError


LOGGER = logging.getLogger(__name__)


@dataclass
class BotRuntime:
    config: Config
    store: StateStore
    tmux: Tmux
    last_capture_by_chat: dict[int, str] = field(default_factory=dict)

    def session_name_for_chat(self, chat_id: int) -> str:
        cleaned = str(chat_id).replace('-', 'n')
        return f'{self.config.session_name_prefix}{cleaned}'

    def ensure_chat_state(self, chat_id: int) -> ChatState:
        existing = self.store.get_chat(chat_id)
        if existing:
            # tmux server state is ephemeral; recreate session/window if missing after restart
            self.tmux.ensure_session(existing.session_name, self.config.default_window_name)
            if not self.tmux.has_window(existing.session_name, existing.active_window):
                self.tmux.new_window(existing.session_name, existing.active_window)
            return existing

        session = self.session_name_for_chat(chat_id)
        self.tmux.ensure_session(session, self.config.default_window_name)
        state = self.store.upsert_chat(
            chat_id=chat_id,
            session_name=session,
            active_window=self.config.default_window_name,
            locked=self.config.lock_default,
            authed=not bool(self.config.bootstrap_auth_code),
        )
        return state

    def _is_authorized(self, update: Update) -> bool:
        msg = update.effective_message
        chat = update.effective_chat
        user = update.effective_user
        if not msg or not chat or not user:
            return False

        if self.config.allowed_chat_ids and chat.id not in self.config.allowed_chat_ids:
            return False
        if self.config.allowed_user_ids and user.id not in self.config.allowed_user_ids:
            return False
        return True

    async def handle_message(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        msg = update.effective_message
        chat = update.effective_chat
        user = update.effective_user
        if not msg or not chat or not user:
            return

        text = msg.text or ''
        text = self._normalize_input_text(text)
        if not text:
            return

        if not self._is_authorized(update):
            await self._reply(msg, 'Not authorized for this bot.')
            return

        state = self.ensure_chat_state(chat.id)

        if self.config.bootstrap_auth_code and not state.authed:
            if text.startswith(f'{self.config.control_prefix}auth '):
                provided = text.split(' ', 1)[1].strip()
                if provided == self.config.bootstrap_auth_code:
                    state = self.store.set_authed(chat.id, True) or state
                    await self._reply(msg, 'Auth successful. This chat is now trusted.')
                else:
                    await self._reply(msg, 'Auth failed.')
                return
            await self._reply(msg, f'This chat is not initialized. Use {self.config.control_prefix}auth <code>.')
            return

        if text.startswith('\\' + self.config.control_prefix):
            raw = text[1:]
            await self._send_raw(msg, state, raw)
            return

        if text.startswith(self.config.control_prefix):
            await self._handle_control(msg, state, text[len(self.config.control_prefix):].strip())
            return

        await self._send_raw(msg, state, text)

    async def _send_raw(self, msg, state: ChatState, raw_text: str) -> None:
        if state.locked:
            await self._reply(msg, 'Chat is locked. Use ;;unlock first.')
            return

        try:
            if not self.tmux.has_window(state.session_name, state.active_window):
                self.tmux.new_window(state.session_name, state.active_window)
            self.tmux.send_line(state.session_name, state.active_window, raw_text)
            wait_override_ms = None
            raw_head = raw_text.strip().lower()
            if raw_head == 'codex' or raw_head.startswith('codex '):
                wait_override_ms = self.config.codex_start_wait_ms
            output = self._capture_with_wait(
                state.chat_id,
                state.session_name,
                state.active_window,
                wait_override_ms=wait_override_ms,
            )
            await self._reply_code(msg, output)
        except TmuxError as exc:
            LOGGER.exception('Failed raw send')
            await self._reply_code(msg, f'Tmux error:\n{str(exc)[:1800]}')

    def _capture_with_wait(
        self,
        chat_id: int,
        session_name: str,
        window_name: str,
        wait_override_ms: int | None = None,
    ) -> str:
        if self.config.raw_reply_delay_ms > 0:
            time.sleep(self.config.raw_reply_delay_ms / 1000.0)

        previous = self.last_capture_by_chat.get(chat_id, '')
        wait_ms = self.config.raw_max_wait_ms if wait_override_ms is None else max(wait_override_ms, self.config.raw_max_wait_ms)
        deadline = time.time() + (wait_ms / 1000.0)
        poll_interval = self.config.raw_poll_interval_ms / 1000.0
        stable_needed = self.config.raw_stable_polls

        last_seen = ''
        stable_count = 0
        latest = ''

        while True:
            current = self.tmux.capture_tail(session_name, window_name, self.config.raw_reply_lines)
            current = self._clip(current) or '[empty]'

            latest = current
            if current == last_seen:
                stable_count += 1
            else:
                stable_count = 0
                last_seen = current

            if stable_count >= stable_needed:
                break
            if time.time() >= deadline:
                break
            time.sleep(poll_interval)

        self.last_capture_by_chat[chat_id] = latest
        delta = self._line_delta(previous, latest)
        return delta or latest

    def _line_delta(self, before: str, after: str) -> str:
        if not before or before == '[empty]':
            return after
        if not after:
            return ''

        before_lines = before.splitlines()
        after_lines = after.splitlines()
        prefix = 0
        max_prefix = min(len(before_lines), len(after_lines))
        while prefix < max_prefix and before_lines[prefix] == after_lines[prefix]:
            prefix += 1
        added = after_lines[prefix:]
        return '\n'.join(added).strip()

    async def _handle_control(self, msg, state: ChatState, body: str) -> None:
        if not body:
            await self._reply(msg, self._help_text(''))
            return

        parts = body.split()
        cmd = parts[0].lower()
        args = parts[1:]

        if state.locked and cmd not in {'unlock', 'status', 'help', 'auth'}:
            await self._reply(msg, 'Chat is locked. Allowed while locked: ;;unlock, ;;status, ;;help.')
            return

        try:
            if cmd == 'help':
                topic = args[0].lower() if args else ''
                await self._reply(msg, self._help_text(topic))
                return

            if cmd == 'init':
                await self._reply(msg, f'Initialized. Session {state.session_name}, active window {state.active_window}.')
                return

            if cmd == 'new':
                if not args:
                    await self._reply(msg, 'Usage: ;;new <window>')
                    return
                window = self._normalize_window_name(' '.join(args))
                if self.tmux.has_window(state.session_name, window):
                    await self._reply(msg, f'Window {window} already exists.')
                    return
                self.tmux.new_window(state.session_name, window)
                state = self.store.set_active_window(state.chat_id, window) or state
                await self._reply(msg, f'Created and switched to {window}.')
                return

            if cmd == 'list':
                rows = self.tmux.list_windows(state.session_name)
                lines = []
                for idx, name in rows:
                    marker = ' *' if name == state.active_window else ''
                    lines.append(f'{idx}: {name}{marker}')
                await self._reply(msg, 'Windows:\n' + '\n'.join(lines))
                return

            if cmd == 'use':
                if not args:
                    await self._reply(msg, 'Usage: ;;use <window|index>')
                    return
                target = ' '.join(args)
                rows = self.tmux.list_windows(state.session_name)
                chosen: str | None = None
                if re.fullmatch(r'\d+', target):
                    idx = int(target)
                    for row_idx, row_name in rows:
                        if row_idx == idx:
                            chosen = row_name
                            break
                else:
                    target = self._normalize_window_name(target)
                    for _, row_name in rows:
                        if row_name == target:
                            chosen = row_name
                            break
                if not chosen:
                    await self._reply(msg, 'Window not found.')
                    return
                state = self.store.set_active_window(state.chat_id, chosen) or state
                await self._reply(msg, f'Active window: {state.active_window}')
                return

            if cmd == 'tail':
                lines = 40
                if args and re.fullmatch(r'\d+', args[0]):
                    lines = int(args[0])
                lines = max(1, min(lines, self.config.tail_max_lines))
                output = self.tmux.capture_tail(state.session_name, state.active_window, lines)
                output = self._clip(output)
                if not output:
                    output = '[empty]'
                await self._reply_code(msg, output)
                return

            if cmd == 'interrupt':
                count = 1
                if args and re.fullmatch(r'\d+', args[0]):
                    count = max(1, min(10, int(args[0])))
                for _ in range(count):
                    self.tmux.interrupt(state.session_name, state.active_window)
                output = self._capture_with_wait(state.chat_id, state.session_name, state.active_window)
                await self._reply_code(msg, output)
                return

            if cmd == 'esc':
                self.tmux.send_key(state.session_name, state.active_window, 'Escape')
                output = self._capture_with_wait(state.chat_id, state.session_name, state.active_window)
                await self._reply_code(msg, output)
                return

            if cmd == 'enter':
                self.tmux.send_key(state.session_name, state.active_window, 'Enter')
                output = self._capture_with_wait(state.chat_id, state.session_name, state.active_window)
                await self._reply_code(msg, output)
                return

            if cmd == 'key':
                if not args:
                    await self._reply(msg, 'Usage: ;;key <name> [count]. Example: ;;key esc 2')
                    return
                key = self._map_key_alias(args[0])
                count = 1
                if len(args) > 1 and re.fullmatch(r'\d+', args[1]):
                    count = max(1, min(10, int(args[1])))
                for _ in range(count):
                    self.tmux.send_key(state.session_name, state.active_window, key)
                output = self._capture_with_wait(state.chat_id, state.session_name, state.active_window)
                await self._reply_code(msg, output)
                return

            if cmd in {'up', 'down', 'left', 'right', 'tab', 'space', 'backspace', 'home', 'end', 'pgup', 'pgdn'}:
                key = self._map_key_alias(cmd)
                self.tmux.send_key(state.session_name, state.active_window, key)
                output = self._capture_with_wait(state.chat_id, state.session_name, state.active_window)
                await self._reply_code(msg, output)
                return

            if cmd == 'keys':
                if not args:
                    await self._reply(msg, 'Usage: ;;keys <k1,k2,...>. Example: ;;keys esc,down,enter')
                    return
                sequence = self._parse_key_chain(' '.join(args))
                if not sequence:
                    await self._reply(msg, 'No valid keys found in chain.')
                    return
                for key_name in sequence:
                    self.tmux.send_key(state.session_name, state.active_window, self._map_key_alias(key_name))
                output = self._capture_with_wait(state.chat_id, state.session_name, state.active_window)
                await self._reply_code(msg, output)
                return

            if cmd == 'status':
                await self._reply(
                    msg,
                    '\n'.join(
                        [
                            f'chat_id: {state.chat_id}',
                            f'session: {state.session_name}',
                            f'window: {state.active_window}',
                            f'locked: {state.locked}',
                            f'authed: {state.authed}',
                        ]
                    ),
                )
                return

            if cmd == 'whoami':
                user = msg.from_user
                if not user:
                    await self._reply(msg, 'Could not resolve sender info.')
                    return
                lines = [
                    f'user_id: {user.id}',
                    f'chat_id: {state.chat_id}',
                    f'chat_type: {msg.chat.type}',
                ]
                if user.username:
                    lines.append(f'username: @{user.username}')
                if user.full_name:
                    lines.append(f'name: {user.full_name}')
                await self._reply(msg, '\n'.join(lines))
                return

            if cmd == 'lock':
                state = self.store.set_locked(state.chat_id, True) or state
                await self._reply(msg, 'Locked.')
                return

            if cmd == 'unlock':
                state = self.store.set_locked(state.chat_id, False) or state
                await self._reply(msg, 'Unlocked.')
                return

            if cmd == 'auth':
                await self._reply(msg, 'This chat is already authorized.')
                return

            await self._reply(msg, 'Unknown command. Use ;;help.')
        except TmuxError as exc:
            LOGGER.exception('Control command failed')
            await self._reply_code(msg, f'Tmux error:\n{str(exc)[:1800]}')

    async def _reply(self, msg, text: str) -> None:
        await msg.reply_text(
            escape_markdown(text, version=2),
            parse_mode=ParseMode.MARKDOWN_V2,
        )

    async def _reply_code(self, msg, text: str) -> None:
        escaped = escape_markdown(text, version=2, entity_type='pre')
        await msg.reply_text(
            f'```{escaped}```',
            parse_mode=ParseMode.MARKDOWN_V2,
        )

    def _normalize_window_name(self, value: str) -> str:
        sanitized = re.sub(r'[^a-zA-Z0-9_.:-]+', '-', value.strip())
        return sanitized[:64] or self.config.default_window_name

    def _map_key_alias(self, raw: str) -> str:
        key = raw.strip().lower()
        ctrl_match = re.fullmatch(r'(?:c-|ctrl-)([a-z])', key)
        if ctrl_match:
            return f"C-{ctrl_match.group(1)}"

        aliases = {
            'esc': 'Escape',
            'escape': 'Escape',
            'enter': 'Enter',
            'return': 'Enter',
            'tab': 'Tab',
            'space': 'Space',
            'backspace': 'BSpace',
            'delete': 'DC',
            'del': 'DC',
            'up': 'Up',
            'down': 'Down',
            'left': 'Left',
            'right': 'Right',
            'pgup': 'PageUp',
            'pgdn': 'PageDown',
            'home': 'Home',
            'end': 'End',
            'f1': 'F1',
            'f2': 'F2',
            'f3': 'F3',
            'f4': 'F4',
            'f5': 'F5',
            'f6': 'F6',
            'f7': 'F7',
            'f8': 'F8',
            'f9': 'F9',
            'f10': 'F10',
            'f11': 'F11',
            'f12': 'F12',
            'c-c': 'C-c',
            'ctrl-c': 'C-c',
        }
        return aliases.get(key, raw)

    def _parse_key_chain(self, value: str) -> list[str]:
        # Accept comma or space-separated chains, e.g. "esc,down,enter" or "esc down enter".
        raw_parts = re.split(r'[,\s]+', value.strip())
        return [p for p in raw_parts if p]

    def _normalize_input_text(self, text: str) -> str:
        # Normalize common Unicode dash characters (phone smart punctuation).
        # iOS often turns `--` into em dash, so map em dash back to `--`.
        return (
            text.replace('\u2014', '--')  # em dash
            .replace('\u2013', '-')      # en dash
            .replace('\u2212', '-')      # minus sign
        )

    def _clip(self, text: str) -> str:
        if len(text) <= self.config.tail_max_chars:
            return text
        return text[-self.config.tail_max_chars :] + '\n[truncated]'

    def _help_text(self, topic: str) -> str:
        prefix = self.config.control_prefix
        base = (
            'Telegram tmux controller\n'
            f'Messages not starting with {prefix} go directly to terminal input.\n\n'
            'Commands:\n'
            f'- {prefix}help [command|all]\n'
            f'- {prefix}init\n'
            f'- {prefix}new <window>\n'
            f'- {prefix}list\n'
            f'- {prefix}use <window|index>\n'
            f'- {prefix}tail [n]\n'
            f'- {prefix}interrupt [count]\n'
            f'- {prefix}esc\n'
            f'- {prefix}enter\n'
            f'- {prefix}key <name> [count]\n'
            f'- {prefix}keys <k1,k2,...>\n'
            f'- {prefix}up|down|left|right|tab|space|backspace|home|end|pgup|pgdn\n'
            f'- {prefix}status\n'
            f'- {prefix}whoami\n'
            f'- {prefix}lock / {prefix}unlock\n'
            f'- {prefix}auth <code> (only when bootstrap auth is enabled)\n\n'
            'Examples:\n'
            f'- {prefix}new dev\n'
            '- pwd\n'
            '- /mcp\n'
            f'- \\{prefix}literal sends literal {prefix}literal to terminal.'
        )

        if topic in {'new', 'use', 'tail', 'auth', 'whoami', 'key', 'keys'}:
            if topic == 'new':
                return f'{prefix}new <window> creates a window and switches active window.'
            if topic == 'use':
                return f'{prefix}use <window|index> switches active window.'
            if topic == 'tail':
                return f'{prefix}tail [n] returns recent terminal output from active window.'
            if topic == 'auth':
                return f'{prefix}auth <code> is only used before first trust when bootstrap auth is enabled.'
            if topic == 'whoami':
                return f'{prefix}whoami returns sender user_id and current chat_id.'
            if topic == 'key':
                return f'{prefix}key <name> [count] sends a special key (esc, enter, up, down, tab, ctrl-c, f1..f12).'
            if topic == 'keys':
                return f'{prefix}keys <k1,k2,...> sends a key chain, e.g. {prefix}keys esc,down,enter.'
        return base


def build_application(runtime: BotRuntime) -> Application:
    app = Application.builder().token(runtime.config.telegram_bot_token).build()
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, runtime.handle_message))
    app.add_handler(MessageHandler(filters.COMMAND, runtime.handle_message))
    return app
