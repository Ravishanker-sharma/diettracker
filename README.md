# DietTracker

Telegram-only diet/exercise tracker. Users interact solely via Telegram; a small Flask
site is for admin use only (manage users, AI prompt/model, view logs).

## Architecture

- **bot/main.py** — Telegram bot (polling). Sends the daily prompt at 21:00 IST, a
  reminder at 22:00 IST to anyone who hasn't responded, ingests free-text replies,
  calls the AI, stores + returns the result.
- **admin/app.py** — Flask admin site (users, entries, settings). Login-protected with
  a single admin username/password from `.env` — no per-Telegram-user login needed.
- **db/** — SQLAlchemy models + `schema.sql`. Three tables: `users`, `entries`, `settings`.
- Both processes talk to the same PostgreSQL DB and can run/restart independently.

## Schema

- `users` — telegram_id, name, is_active
- `entries` — one row per user per day; `status` moves
  `pending → reminded → responded → processed`; holds raw message + AI response
- `settings` — key/value: `ai_model`, `ai_api_base`, `ai_api_key`, `ai_prompt_template`,
  `prompt_hour_ist`/`minute`, `reminder_hour_ist`/`minute`

## Termux setup

```bash
pkg update && pkg upgrade
pkg install python postgresql libpq clang git

# start postgres
initdb $PREFIX/var/lib/postgresql   # first time only
pg_ctl -D $PREFIX/var/lib/postgresql start
createuser -P diettracker           # set a password, matches .env DB_PASSWORD
createdb -O diettracker diettracker

cd diettracker
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

`requirements.txt` installs `psycopg[c]`, which compiles against the `libpq`/`clang`
packages installed above (no prebuilt-wheel issues like `psycopg[binary]` has on
Termux/ARM). If it still fails for any reason, fall back to the pure-Python driver:

```bash
pip uninstall psycopg
pip install psycopg   # pure-python, slower but always works, still needs libpq installed
```

```bash
cp .env.example .env
# edit .env: TELEGRAM_BOT_TOKEN, DB_PASSWORD, ADMIN_USERNAME/PASSWORD

psql -U diettracker -d diettracker -f db/schema.sql
```

## Running

Two independent long-running processes, each in their own `tmux` session so they
survive you closing the Termux app:

```bash
tmux new -s bot -d './run_bot.sh'
tmux new -s admin -d './run_admin.sh'
```

Reattach any time with `tmux attach -t bot` / `tmux attach -t admin`.

### Auto-start on phone reboot

Install the **Termux:Boot** app (F-Droid/Play), then create
`~/.termux/boot/start-diettracker.sh`:

```bash
#!/data/data/com.termux/files/usr/bin/bash
termux-wake-lock
pg_ctl -D $PREFIX/var/lib/postgresql start
cd ~/diettracker
tmux new -s bot -d './run_bot.sh'
tmux new -s admin -d './run_admin.sh'
```

`chmod +x` it. `termux-wake-lock` keeps Android from killing the process to save battery.

## Admin site

Visit `http://<phone-ip>:8080` from a device on the same network (or set up Tailscale
for remote access). Log in with the `ADMIN_USERNAME`/`ADMIN_PASSWORD` from `.env`.

- **Users** — add/deactivate manually (users can also self-register with `/start`)
- **Settings** — edit AI model, API base URL, API key, and the prompt template live;
  changing reminder times requires restarting the bot process
- **Entries** — read-only log of everything captured + the AI output sent back

## Notes / things to decide later

- `ai_api_base` defaults to an OpenAI-compatible chat-completions endpoint — any
  provider (or local proxy like litellm/ollama) that speaks that format works by just
  changing the URL/model/key in Settings, no code change.
- Reminder/prompt hour changes in Settings only take effect after a bot restart
  (times are loaded once at startup); wire up a `/reload` admin action later if needed.
- Bot token and DB credentials stay in `.env`, not the DB, since editing them from the
  admin site would require exposing secrets in a web form.
