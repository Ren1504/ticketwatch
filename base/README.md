# BMS New-Theatre Alert

Get a phone notification when BookMyShow:
- **opens booking** for a movie in your city, or
- **adds a new theatre** to the showtimes for the dates you're watching.

## Setup (≈5 min)

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium

copy config.example.toml config.toml   # or: cp config.example.toml config.toml
```

Edit `config.toml`:
1. **url**: the "Book tickets" page for your city (`.../buytickets/...-MT/YYYYMMDD`).
2. **dates** or **days_ahead**: the dates to watch.
3. **Notifications**: the quickest is ntfy. Install the ntfy app, subscribe to a topic name nobody else would guess, and put that name in `topic`. Telegram works too.

```bash
python bms_alert.py --test-notify   # check your phone
python bms_alert.py                 # start watching (Ctrl+C to stop)
```

The first run sends a "Watching…" message listing the theatres it can see now. After that, you only get a message when something new appears.

## Notes
- Python 3.11 or later is needed (it uses `tomllib`).
- Your PC must stay on. For a scheduled run, use `--once` with Windows Task Scheduler or cron.
- If every check says "blocked", set `headless = false`. A visible browser window gets blocked less often.
- Keep `interval_minutes` at 5 or more. This is for personal use, and BookMyShow's terms don't allow automated access. Polling hard is the quickest way to get your IP blocked.
- If BMS changes its page and the theatre list comes back empty, the venue-detection code is in `extract_venues()` / `fetch_page()`.
- `state.json` holds what has been seen so far. Delete it to start fresh.

Tests: `pytest -q`
