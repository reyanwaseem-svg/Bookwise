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
st.subheader("✨ Smart Fill")
request_text = st.text_input(
    "Type a booking request",
    placeholder="Book Ali for haircut tomorrow at 3pm"
)

if st.button("✨ Smart Fill"):
    if not request_text.strip():
        st.warning("Please enter a booking request.")
    else:
        try:
            extracted = parse_ai(request_text) if API_KEY else parse_offline(request_text)
            st.success("Details extracted. Please check them.")
        except Exception as exc:
            extracted = parse_offline(request_text)
            st.warning(f"AI unavailable; offline Smart Fill was used. ({exc})")

        for field in FIELDS:
            if extracted.get(field):
                st.session_state[f"field_{field}"] = extracted[field]
        st.rerun()

st.subheader("📝 Booking Details")
columns = st.columns(3)
for index, field in enumerate(FIELDS):
    with columns[index % 3]:
        st.text_input(field.title(), key=f"field_{field}")

if st.button("✅ Book Appointment", type="primary", use_container_width=True):
    booking_data = {
        field: st.session_state.get(f"field_{field}", "")
        for field in FIELDS
    }
    try:
        add_booking(db, booking_data)
        st.success("Appointment booked successfully!")

        email_body = (
            "New Booking Details\n\n"
            f"Name: {booking_data['name']}\n"
            f"Phone: {booking_data['phone']}\n"
            f"Service: {booking_data['service']}\n"
            f"Date: {booking_data['date']}\n"
            f"Time: {booking_data['time']}\n"
            f"Duration: {booking_data['minutes']} minutes"
        )
        sent, email_message = send_email(
            get_secret("CLIENT_EMAIL"),
            "New Booking - BookWise",
            email_body
        )
        if sent:
            st.success("Email notification sent.")
        else:
            st.warning(f"Booking saved, but email was not sent: {email_message}")

        # Reset on the next run, before Streamlit creates the widgets again.
        st.session_state["reset_booking_fields"] = True
        st.rerun()

    except ValueError as exc:
        st.error(str(exc))
    except Exception as exc:
        st.error(f"Booking error: {exc}")

st.subheader("🔎 Search and Export")
search_col, export_col = st.columns([2, 1])
with search_col:
    search_text = st.text_input("Search by name, phone, or date")

rows = get_rows(db, search_text)
df = pd.DataFrame(rows, columns=["id"] + FIELDS)

with export_col:
    csv_data = df.to_csv(index=False).encode("utf-8-sig")
    st.download_button(
        "⬇️ Export CSV", data=csv_data, file_name="bookings.csv",
        mime="text/csv", use_container_width=True
    )

st.subheader(f"📋 All Bookings ({len(rows)})")
if rows:
    st.dataframe(df, use_container_width=True, hide_index=True)
    labels = {
        row[0]: f"{row[0]} - {row[1]} | {row[3]} {row[4]} ({row[5]} min)"
        for row in rows
    }
    selected_id = st.selectbox(
        "Select a booking to cancel",
        options=list(labels.keys()),
        format_func=lambda booking_id: labels[booking_id]
    )
    if st.button("❌ Cancel Selected"):
        with db:
            db.execute("DELETE FROM b WHERE id = ?", (selected_id,))
        st.success("Booking cancelled successfully.")
        st.rerun()
else:
    st.info("No bookings yet. Add one above!")

db.close()
