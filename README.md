# Telegram tmux Controller (MVP)

One Telegram group maps to one tmux session. Messages that do not start with the control prefix are sent directly to the active tmux window.

## Features

- Group-level tmux session mapping (`chat_id -> session_name`)
- Control commands with configurable prefix (`;;` by default)
- SQLite persistence for active window, lock state, auth state
- Optional bootstrap auth (`;;auth <code>`)
- Dockerized deployment with restart policy

## Command Set

- `;;help [command|all]`
- `;;init`
- `;;new <window>`
- `;;list`
- `;;use <window|index>`
- `;;tail [n]`
- `;;interrupt`
- `;;status`
- `;;lock`
- `;;unlock`
- `;;auth <code>` (only when `BOOTSTRAP_AUTH_CODE` is set)

Any message not starting with `;;` is passed to tmux as terminal input. To send a literal `;;...` line, escape it as `\;;...`.

## Local Run

1. Copy env file:

```bash
cp .env.example .env
```

2. Fill required env vars:

- `TELEGRAM_BOT_TOKEN`
- `ALLOWED_CHAT_IDS` and/or `ALLOWED_USER_IDS`

3. Run with Docker Compose:

```bash
docker compose up -d --build
```

4. Check logs:

```bash
docker compose logs -f
```

## Droplet Notes

- Recommended: install Tailscale on host OS (not inside this container).
- Add bot to each Telegram group you want to map.
- First message can be `;;init`, then `;;new main` if needed.

## Security Notes

- Keep bot token and API keys in env only.
- Use allowlists (`ALLOWED_CHAT_IDS` / `ALLOWED_USER_IDS`).
- Optionally set `BOOTSTRAP_AUTH_CODE` for first-trust handshake.
