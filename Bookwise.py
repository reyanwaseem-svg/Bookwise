import os
import re
import json
import sqlite3
import urllib.request
import urllib.parse
import smtplib

from email.mime.text import MIMEText
from datetime import datetime, timedelta

import streamlit as st
import pandas as pd

# ---------------- CONFIGURATION ----------------

DB = "bookings.db"

API_KEY = os.getenv("ANTHROPIC_API_KEY", "")

FIELDS = ["name", "phone", "category", "service", "date", "time", "minutes"]

CATEGORIES = ["Skin Care", "Dentist", "Hair Salon", "Beauty Salon", "Spa", "Barber", "Eye Clinic", "Physiotherapist"]

DOCTORS = {
    "Skin Care": ["Doctor Zaida", "Doctor Ahmed"],
    "Dentist": ["Doctor Ali"],
    "Hair Salon": ["Reyan Barber"],
    "Barber": ["Reyan Barber"],
    "Beauty Salon": ["Sana Salon"],
    "Spa": ["Spa Center"],
    "Eye Clinic": ["Doctor Eye"],
    "Physiotherapist": ["Doctor Physio"]
}

CATEGORIES = ["Skin Care", "Dentist", "Hair Salon", "Beauty Salon", "Spa", "Barber", "Eye Clinic", "Physiotherapist"]

DOCTORS = {
    "Skin Care": ["Doctor Mustafa", "Doctor Ahmed"],
    "Dentist": ["Doctor Ali"],
    "Hair Salon": ["Murtaza Barber"],
    "Barber": ["Subhan Barber"],
    "Beauty Salon": ["Fatima Salon"],
    "Spa": ["Spa Center"],
    "Eye Clinic": ["Doctor Eye"],
    "Physiotherapist": ["Doctor Physio"]
}

DAYS = [
    "monday", "tuesday", "wednesday", "thursday",
    "friday", "saturday", "sunday"
]

MONTHS = [
    "jan", "feb", "mar", "apr", "may", "jun",
    "jul", "aug", "sep", "oct", "nov", "dec"
]

# ---------------- EMAIL SETTINGS ----------------

def get_secret(key, default=""):
    try:
        return st.secrets.get(key, default)
    except Exception:
        return default

def send_email(to_email, subject, body):
    email_user = get_secret("EMAIL_USER")
    email_pass = get_secret("EMAIL_PASS")

    if not email_user or not email_pass or not to_email:
        return False

    try:
        msg = MIMEText(body)
        msg["Subject"] = subject
        msg["From"] = email_user
        msg["To"] = to_email

        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
            server.login(email_user, email_pass)
            server.send_message(msg)

        return True

    except Exception as e:
        print("Email failed:", e)
        return False

# ---------------- NEW: WHATSAPP SETTINGS - STEP 3 ----------------
# YAHAN ADD KIYA HAI - 1

def get_whatsapp_link(phone, message):
    """
    Creates a free WhatsApp link: https://wa.me/923001234567?text=...
    No paid API needed. Clicking opens WhatsApp with message ready.
    """
    # Remove spaces, -, + from phone
    clean_phone = "".join(filter(str.isdigit, phone or ""))

    # Convert Pakistani format 0300... -> 92300...
    if clean_phone.startswith("03"):
        clean_phone = "92" + clean_phone[1:]
    elif clean_phone.startswith("3") and len(clean_phone) == 10:
        clean_phone = "92" + clean_phone

    encoded_msg = urllib.parse.quote(message)
    return f"https://wa.me/{clean_phone}?text={encoded_msg}"

def make_whatsapp_message(data):
    """Make the message that will be sent on WhatsApp"""
    return (
        f"Hello {data['name']},\n"
        f"Your appointment is confirmed in ARJ Vertex - Appointment System.\n\n"
        f"Service: {data['service']}\n"
        f"Date: {data['date']}\n"
        f"Time: {data['time']}\n"
        f"Duration: {data['minutes']} minutes\n\n"
        f"Thank you for using ARJ Vertex - Appointment System!"
    )

# ---------------- OFFLINE SMART FILL ----------------

def parse_offline(text, now=None):

    now = now or datetime.now()
    t = " " + text.lower() + " "

    out = {"minutes": "30"}

    def take(pattern):
        nonlocal t
        m = re.search(pattern, t)

        if m:
            t = t[:m.start()] + " | " + t[m.end():]

        return m

    day = None

    # Date: YYYY-MM-DD
    if m := take(r"\b(\d{4}-\d\d-\d\d)\b"):
        try:
            datetime.strptime(m[1], "%Y-%m-%d")
            out["date"] = m[1]
        except ValueError:
            pass

    # Date: 15 December
    elif m := take(
        r"\b(\d{1,2})(?:st|nd|rd|th)?\s+("
        + "|".join(MONTHS) + r")[a-z]*\b"
    ):
        try:
            day = now.replace(
                month=MONTHS.index(m[2]) + 1,
                day=int(m[1])
            )

            if day.date() < now.date():
                day = day.replace(year=day.year + 1)

        except ValueError:
            pass

    elif take(r"\btomorrow\b"):
        day = now + timedelta(days=1)

    elif take(r"\btoday\b"):
        day = now

    elif m := take(
        r"\b(?:on |next )?(" + "|".join(DAYS) + r")\b"
    ):
        day = now + timedelta(
            (DAYS.index(m[1]) - now.weekday()) % 7 or 7
        )

    if day:
        out["date"] = day.strftime("%Y-%m-%d")

    # Duration
    if m := take(
        r"(?:\bfor )?\b(\d+)\s?"
        r"(minutes|mins|min|hours|hour|hr)\b"
    ):
        out["minutes"] = str(
            int(m[1]) * (60 if m[2].startswith("h") else 1)
        )

    # Phone number
    if m := take(r"\+?\d[\d -]{6,}\d"):
        out["phone"] = m[0].strip()

    # Time: 3pm or 3:30pm
    if m := take(
        r"(?:\bat )?\b(\d{1,2})(?::(\d\d))?\s?(am|pm)\b"
    ):
        hour = int(m[1]) % 12

        if m[3] == "pm":
            hour += 12

        out["time"] = f"{hour:02}:{m[2] or '00'}"

    # Time: 15:30
    elif m := take(
        r"(?:\bat )?\b([01]?\d|2[0-3]):([0-5]\d)\b"
    ):
        out["time"] = f"{int(m[1]):02}:{m[2]}"

    # Service
    if m := re.search(
        r"\bfor ([a-z ]+?)\s*(?=[|,.]|$)", t
    ):
        out["service"] = m[1].strip().title()

    # Customer name
    if m := re.search(
        r"\bbook (?:an? appointment for )?"
        r"([a-z ]+?)\s*(?=\bfor\b|[|,.]|$)", t
    ):
        out["name"] = m[1].strip().title()

    return out

# ---------------- AI SMART FILL ----------------

def parse_ai(text):

    prompt = (
        f"Today is {datetime.now():%A %Y-%m-%d}. "
        "Extract appointment booking details from the text. "
        "Reply with valid JSON only. Use these keys: "
        "name, phone, service, date (YYYY-MM-DD), "
        "time (HH:MM in 24-hour format), minutes. "
        "Use empty strings for missing information.\n"
        f"Text: {text}"
    )

    body = {
        "model": "claude-haiku-4-5",
        "max_tokens": 300,
        "messages": [
            {"role": "user", "content": prompt}
        ]
    }

    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages",
        json.dumps(body).encode(),
        {
            "x-api-key": API_KEY,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json"
        }
    )

    with urllib.request.urlopen(req, timeout=15) as response:
        result = json.load(response)

    reply = "".join(
        item.get("text", "")
        for item in result.get("content", [])
    )

    data = json.loads(reply)

    return {
        key: str(data.get(key, ""))
        for key in FIELDS
    }

# ---------------- DATABASE ----------------

def get_db():

    db = sqlite3.connect(
        DB,
        check_same_thread=False
    )

    db.execute("""
        CREATE TABLE IF NOT EXISTS b (
            id INTEGER PRIMARY KEY,
            name TEXT,
            phone TEXT,
            service TEXT,
            date TEXT,
            time TEXT,
            minutes INTEGER
        )
    """)

    return db

# ---------------- ADD BOOKING ----------------

def add_booking(db, data):

    if not data["name"].strip():
        raise ValueError("Please enter the customer name.")

    if not data["service"].strip():
        raise ValueError("Please enter the service.")

    if not data["phone"].strip():
        raise ValueError("Please enter the phone number.")

    try:
        start = datetime.strptime(
            f"{data['date']} {data['time']}",
            "%Y-%m-%d %H:%M"
        )

        minutes = int(data["minutes"])

        if minutes <= 0:
            raise ValueError

    except (ValueError, TypeError):
        raise ValueError(
            "Enter a valid date, time and duration."
        )

    if start < datetime.now():
        raise ValueError("You cannot book a time in the past.")

    end = start + timedelta(minutes=minutes)

    bookings = db.execute(
        "SELECT name, date, time, minutes FROM b"
    ).fetchall()

    for name, date, time, duration in bookings:

        other = datetime.strptime(
            f"{date} {time}",
            "%Y-%m-%d %H:%M"
        )

        other_end = other + timedelta(minutes=duration)

        if start < other_end and other < end:
            raise ValueError(
                f"This slot clashes with {name}'s booking "
                f"at {date} {time}."
            )

    with db:
        db.execute("""
            INSERT INTO b
            (name, phone, service, date, time, minutes)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            data["name"].strip(),
            data["phone"].strip(),
            data["service"].strip(),
            start.strftime("%Y-%m-%d"),
            start.strftime("%H:%M"),
            minutes
        ))

# ---------------- GET BOOKINGS ----------------

def get_rows(db, search=""):
    search_value = f"%{search}%"
    return db.execute("""
        SELECT id, name, phone, service, date, time, minutes FROM b
        WHERE name LIKE ?
        OR phone LIKE ?
        OR date LIKE ?
        ORDER BY date, time
        LIMIT 500
    """, (search_value, search_value, search_value)).fetchall()

# ---------------- STREAMLIT APP ----------------

st.set_page_config(
    page_title="ARJ Vertex - Appointment System",
    page_icon="📅",
    layout="wide"
)

st.title("📅 ARJ Vertex - Appointment System")

st.caption(
    "AI mode enabled" if API_KEY
    else "Offline mode - Smart Fill works without AI"
)

db = get_db()

# ---------------- INITIALIZE FORM ----------------

if "form" not in st.session_state:

    st.session_state.form = {
        "name": "",
        "phone": "",
        "service": "",
        "date": datetime.now().strftime("%Y-%m-%d"),
        "time": "10:00",
        "minutes": "30"
    }

    for field in FIELDS:
        st.session_state[f"field_{field}"] = (
            st.session_state.form[field]
        )

# For WhatsApp - to remember last booking after rerun
if "last_booking" not in st.session_state:
    st.session_state["last_booking"] = None

# ---------------- SMART FILL ----------------

st.subheader("✨ Smart Fill")

request = st.text_input(
    "Type your booking request",
    placeholder="Add your Details"
)

if st.button("✨ Smart Fill"):

    if request.strip():

        try:

            if API_KEY:
                data = parse_ai(request)
                st.success("AI filled the details. Please check them.")

            else:
                data = parse_offline(request)
                st.info("Details filled using offline mode.")

        except Exception as e:

            data = parse_offline(request)

            st.warning(
                "AI unavailable. Offline Smart Fill was used."
            )

        for field in FIELDS:

            if data.get(field):
                st.session_state[f"field_{field}"] = data[field]

        st.rerun()

    else:
        st.warning("Please enter a booking request.")

# ---------------- BOOKING FORM ----------------

st.subheader("📝 Booking Details")

cols = st.columns(6)

for i, field in enumerate(FIELDS):

    with cols[i]:

        st.text_input(
            field.title(),
            key=f"field_{field}"
        )

# ---------------- BOOK BUTTON ----------------
# YAHAN ADD KIYA HAI - 2

if st.button("✅ Book Appointment", type="primary"):

    booking_data = {
        field: st.session_state[f"field_{field}"]
        for field in FIELDS
    }

    try:

        add_booking(db, booking_data)

        email_sent = send_email(
            get_secret("CLIENT_EMAIL"),
            "New Booking - ARJ Vertex - Appointment System",
            (
                f"New Booking Details:\n\n"
                f"Name: {booking_data['name']}\n"
                f"Phone: {booking_data['phone']}\n"
                f"Service: {booking_data['service']}\n"
                f"Date: {booking_data['date']}\n"
                f"Time: {booking_data['time']}\n"
                f"Duration: {booking_data['minutes']} minutes"
            )
        )

        st.success("Appointment booked successfully!")

        if email_sent:
            st.success("Email notification sent.")
        else:
            st.warning(
                "Booking saved, but email notification was not sent. "
                "Please check your email settings."
            )

        # --- WHATSAPP: Save this booking to show button after rerun ---
        st.session_state["last_booking"] = booking_data

        for field in FIELDS:
            st.session_state[f"field_{field}"] = ""

        st.session_state["field_date"] = datetime.now().strftime("%Y-%m-%d")
        st.session_state["field_time"] = "10:00"
        st.session_state["field_minutes"] = "30"

        st.rerun()

    except ValueError as e:
        st.error(str(e))

    except Exception as e:
        st.error(f"Booking error: {e}")

# ---------------- NEW: WHATSAPP SECTION AFTER BOOKING ----------------
# YAHAN ADD KIYA HAI - 3

if st.session_state.get("last_booking"):
    lb = st.session_state["last_booking"]
    wa_msg = make_whatsapp_message(lb)
    wa_link = get_whatsapp_link(lb["phone"], wa_msg)

    st.success(f"📱 WhatsApp Ready for {lb['name']} ({lb['phone']})")
    st.code(wa_msg)
    st.link_button("📱 Send on WhatsApp", wa_link, type="primary", use_container_width=True)
    st.caption("Click karo -> WhatsApp khul jayega -> Message pehle se likha hoga -> Bas Send dabao.")
    if st.button("Clear WhatsApp Message"):
        st.session_state["last_booking"] = None
        st.rerun()

# ---------------- SEARCH AND EXPORT ----------------

search = st.text_input(
    "🔍 Search bookings",
    key="search_box"
)

rows = get_rows(db, search)

if rows:
    cols = ["id"] + FIELDS if len(rows[0]) == 7 else FIELDS
    df = pd.DataFrame(rows, columns=cols)
    if "id" not in df.columns:
        df.insert(0, "id", range(1, len(df) + 1))
else:
    df = pd.DataFrame(columns=["id"] + FIELDS)

csv_data = df.to_csv(
    index=False
).encode("utf-8-sig")

st.download_button(
    "⬇️ Export CSV",
    csv_data,
    "bookings.csv",
    "text/csv",
    use_container_width=True
)

# ---------------- BOOKINGS TABLE ----------------

st.subheader(f"📋 All Bookings ({len(rows)})")

if rows:

    st.dataframe(
        df,
        use_container_width=True,
        hide_index=True
    )

    ids = [row[0] for row in rows]

    labels = [
        f"{row[0]} - {row[1]} | {row[3]} {row[4]} {row[5]}"
        for row in rows
    ]

    to_delete = st.selectbox(
        "Select booking to cancel",
        options=ids,
        format_func=lambda x: labels[ids.index(x)]
    )

    matched = [r for r in rows if r[0] == to_delete]
    if matched:
        selected_row = matched[0]
        old_data = {
            "name": selected_row[1],
            "phone": selected_row[2],
            "service": selected_row[3],
            "date": selected_row[4],
            "time": selected_row[5],
            "minutes": str(selected_row[6])
        }
        old_wa_link = get_whatsapp_link(old_data["phone"], make_whatsapp_message(old_data))
        st.link_button(f"📱 Send WhatsApp to {old_data['name']}", old_wa_link, use_container_width=True)

    if st.button("❌ Cancel Selected"):

        with db:
            db.execute(
                "DELETE FROM b WHERE id = ?",
                (to_delete,)
            )

        st.success("Booking cancelled successfully!")
        st.rerun()

else:

    st.info("No bookings yet. Add one above!")
