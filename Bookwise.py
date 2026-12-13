import streamlit as st
import re
import json
import sqlite3
import urllib.request
import smtplib
from email.mime.text import MIMEText
from datetime import datetime, timedelta

import pandas as pd
import streamlit as st

DB = "bookings.db"
API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
ANTHROPIC_MODEL = os.getenv("ANTHROPIC_MODEL", "claude-haiku-4-5")
FIELDS = ["name", "phone", "service", "date", "time", "minutes"]
DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]


def get_secret(key, default=""):
    try:
        return st.secrets.get(key, default)
    except Exception:
        return default


def send_email(to_email, subject, body):
    user = get_secret("EMAIL_USER")
    password = get_secret("EMAIL_PASS")
    if not user or not password or not to_email:
        return False, "Email settings are missing."
    try:
        msg = MIMEText(body)
        msg["Subject"] = subject
        msg["From"] = user
        msg["To"] = to_email
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=20) as server:
            server.login(user, password)
            server.send_message(msg)
        return True, "Email sent."
    except Exception as exc:
        return False, str(exc)


def parse_offline(text, now=None):
    now = now or datetime.now()
    remaining = " " + text.lower() + " "
    result = {"minutes": "30"}

    def take(pattern):
        nonlocal remaining
        match = re.search(pattern, remaining, flags=re.IGNORECASE)
        if match:
            remaining = remaining[:match.start()] + " | " + remaining[match.end():]
        return match

    parsed_day = None
    match = take(r"\b(\d{4}-\d{2}-\d{2})\b")
    if match:
        try:
            parsed_day = datetime.strptime(match.group(1), "%Y-%m-%d")
        except ValueError:
            pass

    if parsed_day is None:
        match = take(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(" + "|".join(MONTHS) + r")[a-z]*\b")
        if match:
            try:
                parsed_day = now.replace(month=MONTHS.index(match.group(2)[:3]) + 1, day=int(match.group(1)))
                if parsed_day.date() < now.date():
                    parsed_day = parsed_day.replace(year=parsed_day.year + 1)
            except ValueError:
                parsed_day = None

    if parsed_day is None and take(r"\btomorrow\b"):
        parsed_day = now + timedelta(days=1)
    elif parsed_day is None and take(r"\btoday\b"):
        parsed_day = now

    if parsed_day is None:
        match = take(r"\b(?:next\s+|on\s+)?(" + "|".join(DAYS) + r")\b")
        if match:
            ahead = (DAYS.index(match.group(1).lower()) - now.weekday()) % 7
            parsed_day = now + timedelta(days=ahead or 7)

    if parsed_day:
        result["date"] = parsed_day.strftime("%Y-%m-%d")

    match = take(r"\b(?:for\s+)?(\d+)\s*(minutes|minute|mins|min|hours|hour|hrs|hr)\b")
    if match:
        amount = int(match.group(1))
        result["minutes"] = str(amount * (60 if match.group(2).startswith("h") else 1))

    match = take(r"\+?\d[\d ()-]{6,}\d")
    if match:
