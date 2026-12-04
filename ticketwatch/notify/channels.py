"""Delivery channels other than the full-screen alarm: Windows toast, ntfy, Telegram, email."""

from __future__ import annotations

import base64
import smtplib
import subprocess
import sys
import urllib.parse
import urllib.request
from email.message import EmailMessage
from html import escape
from pathlib import Path

from ticketwatch import APP_NAME

AUMID = "TicketWatch.App"


def _post(url: str, data: bytes, headers: dict | None = None) -> None:
    req = urllib.request.Request(url, data=data, headers=headers or {}, method="POST")
    with urllib.request.urlopen(req, timeout=20) as r:
        r.read()


# ---------------------------------------------------------------- Windows toast

def register_app_id(icon: Path | None) -> None:
    """Register TicketWatch's name/icon so toasts say 'TicketWatch', not 'Windows PowerShell'."""
    import winreg as wr

    with wr.CreateKey(wr.HKEY_CURRENT_USER, rf"Software\Classes\AppUserModelId\{AUMID}") as k:
        wr.SetValueEx(k, "DisplayName", 0, wr.REG_SZ, APP_NAME)
        if icon and icon.exists():
            wr.SetValueEx(k, "IconUri", 0, wr.REG_SZ, str(icon))


def toast(title: str, body: str, link: str | None, button: str = "Open") -> None:
    actions = ""
    launch = ""
    if link:
        launch = f' activationType="protocol" launch="{escape(link)}"'
        actions = (f'<actions><action content="{escape(button)}" activationType="protocol" arguments="{escape(link)}"/>'
                   f'<action content="Dismiss" activationType="system" arguments="dismiss"/></actions>')
    lines = "".join(f"<text>{escape(l)}</text>" for l in body.split("\n")[:2])
    scenario = ' scenario="reminder"' if link else ""  # reminder stays on screen; it needs a button
    xml = (f'<toast{launch}{scenario}><visual><binding template="ToastGeneric">'
           f"<text>{escape(title)}</text>{lines}</binding></visual>{actions}"
           f'<audio src="ms-winsoundevent:Notification.Reminder"/></toast>')
    ps = (
        "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null;"
        "[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] > $null;"
        "$x = New-Object Windows.Data.Xml.Dom.XmlDocument;"
        f"$x.LoadXml([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{base64.b64encode(xml.encode()).decode()}')));"
        f"[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('{AUMID}').Show("
        "[Windows.UI.Notifications.ToastNotification]::new($x))"
    )
    encoded = base64.b64encode(ps.encode("utf-16-le")).decode()
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
                       capture_output=True, text=True, timeout=30,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip()[:300] or "toast failed")


# ---------------------------------------------------------------- phone push

def ntfy(settings: dict, title: str, body: str, link: str | None) -> None:
    server = (settings.get("server") or "https://ntfy.sh").rstrip("/")
    headers = {"Title": title.encode("ascii", "ignore").decode() or APP_NAME, "Priority": "high",
               "Tags": "movie_camera"}
    if link:
        headers["Click"] = link
    _post(f"{server}/{urllib.parse.quote(settings['topic'])}", body.encode("utf-8"), headers)


def telegram(settings: dict, title: str, body: str, link: str | None) -> None:
    text = f"🎬 {title}\n\n{body}" + (f"\n\n{link}" if link else "")
    _post(f"https://api.telegram.org/bot{settings['bot_token']}/sendMessage",
          urllib.parse.urlencode({"chat_id": settings["chat_id"], "text": text}).encode())


# ---------------------------------------------------------------- email

def email(settings: dict, title: str, body: str, link: str | None) -> None:
    msg = EmailMessage()
    msg["Subject"] = f"{APP_NAME}: {title}"
    msg["From"] = settings.get("username") or settings["to"]
    msg["To"] = settings["to"]
    msg.set_content(body + (f"\n\nBook: {link}" if link else "") + f"\n\n— {APP_NAME}")
    port = int(settings.get("port") or 587)
    if port == 465:
        server = smtplib.SMTP_SSL(settings["host"], port, timeout=30)
    else:
        server = smtplib.SMTP(settings["host"], port, timeout=30)
        server.starttls()
    with server:
        if settings.get("username"):
            server.login(settings["username"], settings.get("password", ""))
        server.send_message(msg)


if sys.platform != "win32":  # pragma: no cover
    def toast(*_a, **_k):  # noqa: F811
        raise RuntimeError("Windows notifications need Windows")
