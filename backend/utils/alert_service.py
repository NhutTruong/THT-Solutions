"""
Alert service: Email + Telegram.
"""
from __future__ import annotations

import smtplib
from email.mime.text import MIMEText
from typing import Optional

import requests

from backend.config import settings


def _send_email(subject: str, body: str) -> bool:
    if not (settings.SMTP_HOST and settings.ALERT_EMAIL_TO):
        return False
    msg = MIMEText(body, "plain", "utf-8")
    msg["Subject"] = subject
    msg["From"] = settings.ALERT_EMAIL_FROM or settings.SMTP_USER or "alert@reputa.local"
    msg["To"] = settings.ALERT_EMAIL_TO

    server = smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=15)
    try:
        if settings.SMTP_TLS:
            server.starttls()
        if settings.SMTP_USER and settings.SMTP_PASS:
            server.login(settings.SMTP_USER, settings.SMTP_PASS)
        server.send_message(msg)
        return True
    finally:
        server.quit()


def _send_telegram(message: str) -> bool:
    if not (settings.TELEGRAM_BOT_TOKEN and settings.TELEGRAM_CHAT_ID):
        return False
    url = f"https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {"chat_id": settings.TELEGRAM_CHAT_ID, "text": message}
    resp = requests.post(url, json=payload, timeout=15)
    return resp.ok


def send_alert(subject: str, body: str, channel: Optional[str] = None) -> dict:
    """
    channel: "email" | "telegram" | "both" | None (auto)
    """
    channel = (channel or "both").lower()
    results = {"email": False, "telegram": False}

    if channel in {"email", "both"}:
        results["email"] = _send_email(subject, body)
    if channel in {"telegram", "both"}:
        results["telegram"] = _send_telegram(f"{subject}\n\n{body}")
    return results
