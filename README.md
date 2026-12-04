# TicketWatch

A Windows desktop app that watches BookMyShow and District for movie bookings and alerts you when:

- booking opens for a date,
- a new theatre starts selling,
- a theatre opens another screen,
- a new showtime appears.

Alerts can be a full-screen alarm, a Windows notification, a phone push (ntfy or Telegram) or an email. You choose which alert goes where in **Notifications**.

## Install

Run `TicketWatch-Setup-<version>.exe`. It installs for your user only (no admin prompt) into `%LOCALAPPDATA%\Programs\TicketWatch` and adds Start menu and desktop shortcuts. Installing a newer version over an old one closes the running app first and keeps your watches and settings. Uninstall from **Settings > Apps**; your settings in `%APPDATA%\TicketWatch` are left in place.

Requires Windows 10/11 with Microsoft Edge.

### Build the installer

Needs Inno Setup 6 (`winget install JRSoftware.InnoSetup`).

```
.venv\Scripts\pip install -e . pyinstaller
powershell -ExecutionPolicy Bypass -File packaging\build.ps1
```

This writes `dist\TicketWatch\` (the app) and `dist\TicketWatch-Setup-<version>.exe` (the installer). The version comes from `ticketwatch/__init__.py`.

## Run from source

Requires Windows 10/11 with Microsoft Edge and Python 3.11+.

```
python -m venv .venv
.venv\Scripts\pip install -e .
.venv\Scripts\ticketwatch.exe
```

The `pip install -e .` step is required. Without it, the app only starts from inside this folder, and `pythonw` hides the error.

TicketWatch runs in the tray. Closing the window keeps it watching; use **Quit** in the tray menu to stop it.

Options:

- `--minimized`: start in the tray. This is how it starts with Windows.
- `--check-once`: run one check of every watch and exit.
- `--debug`: write verbose logs.

Settings and history are stored in `%APPDATA%\TicketWatch`. To use a different folder, set `TICKETWATCH_HOME`.

## Tests

```
.venv\Scripts\pip install pytest
.venv\Scripts\python -m pytest
```

`base/` holds the original single-movie watcher that this app grew from.
