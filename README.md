# Instagram Reels Telegram Bot

## Local run

1. Copy `.env.example` → `.env` and set `BOT_TOKEN` (from [@BotFather](https://t.me/BotFather)).
2. Optional: `ALLOWED_TELEGRAM_IDS=123456789` (your Telegram user id).
3. Install and start:

```bash
py -3 -m pip install -r requirements.txt
py -3 -m bot
```

### Bot usage

1. `/setup` → IG User ID, FB Page ID, Access Token
2. Send mp4 → instant Reel upload
3. Or `/newjob` → mp4 → limit (e.g. `5`) → caption → posts every 30 minutes until limit
4. `/jobs` → list / delete jobs

### CLI (optional, uses IG_* from `.env`)

```bash
py -3 upload_reel.py marik.mp4 -c "caption"
```

## Docker (local / VPS)

```bash
cp .env.example .env   # set BOT_TOKEN
docker compose up -d --build
docker compose logs -f bot
```

Data persists in Docker volume `bot_data` (`bot.db`, `jobs/*.mp4`, temp files).

## Env knobs

| Variable | Default | Meaning |
|----------|---------|---------|
| `JOB_INTERVAL_MINUTES` | `30` | Interval between job uploads |
| `JOB_POLL_SECONDS` | `20` | How often the worker checks due jobs |
| `MAX_ACTIVE_JOBS_PER_USER` | `10` | Cap active jobs per Telegram user |
| `MAX_TELEGRAM_FILE_MB` | `20` | Telegram download limit |

## Notes

- Credentials and jobs are per Telegram user in SQLite (`DATA_DIR/bot.db`).
- Job videos are stored under `DATA_DIR/jobs/`.
- Prefer a long-lived Meta access token.
- Instagram publishing quota is roughly ~50 posts / 24h per IG account.
