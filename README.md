<p align="center">
  <img src="docs/logo.png" width="96" alt="TicketWatch logo">
</p>

<h1 align="center">TicketWatch</h1>

<p align="center">
  Get alerted the moment movie bookings open on <b>BookMyShow</b> and <b>District</b>.<br>
  A free Windows app that keeps watching so you don't have to keep refreshing.
</p>

<p align="center">
  <a href="https://github.com/Ren1504/ticketwatch/releases/latest/download/TicketWatch-Setup-1.0.0.exe"><b>⬇ Download TicketWatch 1.0.0 for Windows</b></a>
  &nbsp;·&nbsp;
  <a href="https://github.com/Ren1504/ticketwatch/releases">All releases</a>
</p>

![TicketWatch home screen](docs/screenshots/home.png)

## What it does

Pick a movie, a city and the dates you want. TicketWatch checks BookMyShow and District every few minutes and tells you when:

- **booking opens** for one of your dates,
- **a new theatre** starts selling the movie,
- **a theatre adds another screen** (for example, an IMAX screen opens up),
- **a new showtime** appears.

Alerts come as a **full-screen alarm** with sound that you can't miss, and as a **Windows notification** with a button that opens the booking page.

It checks every language and version of the movie (English, Tamil, Hindi, 3D, IMAX and so on), and you can narrow it down to the theatres, formats, languages and show times you care about.

## Contents

- [Requirements](#requirements)
- [Install](#install)
- [Create your first watch](#create-your-first-watch)
- [Follow a watch](#follow-a-watch)
- [When something opens](#when-something-opens)
- [Notification settings](#notification-settings)
- [Running in the background](#running-in-the-background)
- [Tips](#tips)
- [Troubleshooting](#troubleshooting)
- [Update or uninstall](#update-or-uninstall)
- [Privacy](#privacy)
- [Coming later](#coming-later)
- [For developers](#for-developers)

## Requirements

- Windows 10 or Windows 11 (64-bit)
- Microsoft Edge (already installed on every Windows 10/11 PC)
- An internet connection

You don't need an account, and you don't need to install anything else.

## Install

1. **Download** [`TicketWatch-Setup-1.0.0.exe`](https://github.com/Ren1504/ticketwatch/releases/latest/download/TicketWatch-Setup-1.0.0.exe) from the [Releases page](https://github.com/Ren1504/ticketwatch/releases).
2. **Run it.** Windows may show a blue **"Windows protected your PC"** box, because the app is new and not signed with a paid certificate. Click **More info**, then **Run anyway**.
3. **Follow the installer.** Leave **Create a desktop shortcut** ticked if you want one, then click **Next** and **Install**.

   ![TicketWatch installer](docs/screenshots/installer.png)

4. Leave **Start TicketWatch now** ticked and click **Finish**.

TicketWatch installs only for your Windows user, so it doesn't ask for an administrator password. You'll find it in the Start menu and, if you chose it, on your desktop.

## Create your first watch

Click **New watch** at the top. A watch is one movie in one city, on the dates you choose.

### 1. Movie, city and dates

Type part of the movie's name and pick it from the list. Both movies that are showing now and upcoming ones appear. If a movie doesn't show up, paste its BookMyShow link instead.

![Searching for a movie](docs/screenshots/new-watch-movie.png)

Then:

- **Tap the dates** you want on the calendar. Tap a date again to remove it. Use the arrows to move between months.
- **Choose your city.**
- **Choose the sites** to check: BookMyShow, District or both. Both is best, because a theatre sometimes opens on one site before the other.

![Picking dates on the calendar](docs/screenshots/new-watch-dates.png)

### 2. Presets (optional)

One click fills in sensible choices, which you can still change:

| Preset | What it watches |
| --- | --- |
| **First day, first show** | One date, any theatre. Alerts the moment booking opens. |
| **Premium formats only** | IMAX, 4DX, ScreenX, PXL and laser screens anywhere in the city. |
| **My favourite theatres** | Only the theatres you've starred. |
| **Weekend evenings** | The coming Saturday and Sunday, shows after 4 PM. |

### 3. Theatres

Leave it on **Any theatre** to hear about every theatre in the city. To watch only some of them, switch to **Only selected**, then tick the theatres you want.

- **Search** by name or area, for example "Velachery".
- **Load theatres showing** lists every theatre already selling the movie for your date.
- **Star** (☆) your regular theatres. Starred theatres are suggested first and used by the **My favourite theatres** preset.

![Choosing theatres](docs/screenshots/new-watch-theatres.png)

### 4. Filters

Narrow alerts down by **format** (IMAX, 4DX, Dolby and so on), **language** and **show time** (morning, afternoon, evening, late night). If you select nothing in a row, everything counts.

### 5. Start watching

The last section shows how each kind of alert will reach you (you can change this in [Notifications](#notification-settings)). Click **Start watching**, and the first check starts straight away.

![Filters and the Start watching button](docs/screenshots/new-watch-filters.png)

## Follow a watch

**Home** shows each of your watches as a ticket. The tear-off stub on the right shows whether booking is open yet and in how many theatres. Use the buttons at the bottom of a ticket to **edit** ✎, **pause** ⏸ or **delete** 🗑 it.

Below your watches, **Recommended shows** picks out premium screens, your favourite theatres, evening shows and shows that still have seats.

Click a watch to see every theatre and showtime it has found, for each date and each site:

![Show details](docs/screenshots/show-detail.png)

- Each showtime is a small ticket. The coloured edge on its left shows how full it is: **green** means seats are available, **amber** means filling fast, **red** means almost full, and a **grey, crossed-out** time is sold out.
- **Open BookMyShow** / **Open District** takes you straight to the booking page.
- **Check now** checks this watch immediately instead of waiting for the next check.

The status at the top right shows what TicketWatch is doing and when the next check is. Use ⟳ to check everything now, or ⏸ to pause all checking.

## When something opens

### Full-screen alarm

The alarm fills your screen, flashes and plays a siren, so you notice it even from across the room. It keeps ringing for up to 5 minutes or until you respond.

- **Open BookMyShow** (or **Open District**) opens the booking page and stops the alarm.
- **Dismiss**, or the **Esc** key, stops it.

![Full-screen alarm](docs/screenshots/alarm.png)

### Windows notification

A normal Windows notification with an **Open** button that goes straight to the booking page. It stays on screen until you dismiss it.

### Alerts page

**Alerts** lists everything TicketWatch has told you, newest first. You can filter it by type, and each alert has a button to open the booking page.

![Alerts page](docs/screenshots/alerts.png)

## Notification settings

Open **Notifications** to choose how each kind of alert reaches you. Changes save automatically.

![Notification settings](docs/screenshots/notifications.png)

- **What you get, and where**: tick which alerts ring the full-screen alarm and which show a Windows notification. By default, a new showtime only shows a notification, and everything else does both.
- **Full-screen alarm**: choose which **monitor** the alarm appears on and which **sound output** it plays through, for example your speakers instead of headphones. Use **Send a test** to try it.
- **Windows notification**: use **Send a test** to check that notifications get through.
- **Watching**:
  - **Check every**: how often to check. 5 minutes is recommended.
  - **Default city**.
  - **Start with Windows**: start TicketWatch in the tray when you sign in.
  - **Keep watching in the tray** when the window is closed.

## Running in the background

- **Closing the window doesn't stop TicketWatch.** It keeps watching from the system tray (the icons by the clock; click **^** if you can't see it).
- **Right-click the tray icon** for **Open TicketWatch**, **Check now**, **Pause watching** and **Quit**.
- The tray icon gets a **red dot** when there's an alert you haven't seen.
- To stop it completely, choose **Quit** from the tray menu.
- TicketWatch starts with Windows by default. You can turn this off in **Notifications → Watching**.

TicketWatch checks the sites with a Microsoft Edge window that it keeps off-screen. You may see an extra Edge entry in Task Manager; that's expected.

## Tips

- **Keep your PC awake.** TicketWatch can't check while the PC is asleep. For a big release, set **Settings → System → Power → Screen and sleep** so the PC doesn't sleep while plugged in.
- **Turn off Do Not Disturb.** Windows hides notifications while Do Not Disturb (Focus) is on. The full-screen alarm still shows.
- **Don't check too often.** Checking more often than every 5 minutes makes the sites more likely to block you.
- **Watch both sites.** Theatres sometimes open on District before BookMyShow, or the other way round.
- **Send a test alarm** before an important release so you know it rings on the right screen and speakers.

## Troubleshooting

**"Windows protected your PC" when I run the installer.**
Click **More info**, then **Run anyway**. Windows shows this for new apps without a paid code-signing certificate.

**I double-click TicketWatch and nothing seems to happen.**
It's probably already running in the tray. Starting it again brings the window to the front. If it doesn't appear, look for the icon in the tray (click **^** by the clock).

**A watch says it can't read the site, or checks keep failing.**
The site may be slow or briefly blocking checks. TicketWatch retries on its own. If it continues, increase **Check every** to 10 minutes. Make sure Microsoft Edge is installed and up to date.

**I'm not getting Windows notifications.**
Use **Send a test** in Notifications. If nothing appears, check that Do Not Disturb is off and that notifications are allowed for TicketWatch in **Settings → System → Notifications**.

**The alarm plays through the wrong speakers or appears on the wrong screen.**
Change **Monitor** and **Sound output** under **Notifications → Full-screen alarm**, then use **Send a test**.

**Something else is wrong.**
The log is in `%APPDATA%\TicketWatch\ticketwatch.log` (paste that into File Explorer's address bar). Please [open an issue](https://github.com/Ren1504/ticketwatch/issues) and attach it.

## Update or uninstall

- **Update:** download the newer installer and run it. It closes TicketWatch, updates it, and keeps your watches and settings.
- **Uninstall:** go to **Settings → Apps → Installed apps**, find **TicketWatch**, and choose **Uninstall**. Your watches and settings stay in `%APPDATA%\TicketWatch` in case you reinstall. Delete that folder too if you want to remove everything.

## Privacy

TicketWatch runs entirely on your PC. It has no account and no server of its own, and it doesn't collect or send any data about you. It only visits BookMyShow and District, just as you would in a browser. Your watches and settings are stored in `%APPDATA%\TicketWatch`.

TicketWatch is an independent project and isn't affiliated with BookMyShow or District. It only tells you when tickets are available; you book them yourself on the site.

## Coming later

- **Phone push notifications** (ntfy and Telegram), so you get alerts away from your PC.
- **Email alerts.**

---

## For developers

TicketWatch is written in Python:

- [pywebview](https://pywebview.flowrl.com/) (Edge WebView2) for the window, with a plain HTML/CSS/JS interface in `ticketwatch/ui/`
- [Playwright](https://playwright.dev/python/) driving Microsoft Edge to read the sites
- [pystray](https://github.com/moses-palmer/pystray) for the tray icon

### Run from source

Requires Python 3.11+.

```
python -m venv .venv
.venv\Scripts\pip install -e .
.venv\Scripts\ticketwatch.exe
```

The `pip install -e .` step is required. Without it, the app only starts from inside this folder, and `pythonw` hides the error.

Options:

- `--minimized`: start in the tray. This is how it starts with Windows.
- `--check-once`: run one check of every watch, print the results and exit.
- `--debug`: open the web inspector.

Settings and history are stored in `%APPDATA%\TicketWatch`. Set `TICKETWATCH_HOME` to use a different folder.

### Tests

```
.venv\Scripts\pip install pytest
.venv\Scripts\python -m pytest
```

### Build the installer

Needs Inno Setup 6 (`winget install JRSoftware.InnoSetup`).

```
.venv\Scripts\pip install -e . pyinstaller
powershell -ExecutionPolicy Bypass -File packaging\build.ps1
```

This writes `dist\TicketWatch\` (the app) and `dist\TicketWatch-Setup-<version>.exe` (the installer). The version comes from `ticketwatch/__init__.py`.

### Project layout

| Path | What's there |
| --- | --- |
| `ticketwatch/app.py` | Entry point: window, tray, browser worker and watcher |
| `ticketwatch/sites/` | Reading BookMyShow and District |
| `ticketwatch/watcher.py`, `diff.py` | Checking on a schedule and spotting what's new |
| `ticketwatch/notify/` | Full-screen alarm sound and Windows notifications (phone push and email are built but switched off until a later version) |
| `ticketwatch/ui/` | The interface |
| `packaging/` | PyInstaller spec, Inno Setup script and build script |
| `base/` | The original single-movie script this app grew from |
