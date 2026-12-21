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

DB = "bookings.db"
API_KEY = os.getenv("ANTHROPIC_API_KEY", "")

FIELDS = ["name", "phone", "category", "service", "date", "time", "minutes"]

CATEGORIES = ["Skin Care", "Dentist", "Hair Salon", "Beauty Salon", "Spa", "Barber", "Eye Clinic", "Physiotherapist"]

DOCTORS = {
    "Skin Care": ["Doctor Fatima", "Doctor Ahmed"],
    "Dentist": ["Doctor Ali"],
    "Hair Salon": ["Saleem Barber"],
    "Barber": ["Yahya Barber"],
    "Beauty Salon": ["Zara Salon"],
    "Spa": ["Spa Center"],
    "Eye Clinic": ["Doctor Eye"],
    "Physiotherapist": ["Doctor Physio"]
}

DAYS = ["monday","tuesday","wednesday","thursday","friday","saturday","sunday"]
MONTHS = ["jan","feb","mar","apr","may","jun","jul","aug","sep","oct","nov","dec"]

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

def get_whatsapp_link(phone, message):
    clean_phone = "".join(filter(str.isdigit, phone or ""))
    if clean_phone.startswith("03"):
        clean_phone = "92" + clean_phone[1:]
    elif clean_phone.startswith("3") and len(clean_phone) == 10:
        clean_phone = "92" + clean_phone
    encoded_msg = urllib.parse.quote(message)
    return f"https://wa.me/{clean_phone}?text={encoded_msg}"

def make_whatsapp_message(data):
    return (
        f"Hello {data['name']},\n"
        f"Your appointment is confirmed in ARJ Vertex - Appointment System.\n\n"
        f"Category: {data.get('category','')}\n"
        f"Doctor / Business: {data['service']}\n"
        f"Date: {data['date']}\n"
        f"Time: {data['time']}\n"
        f"Duration: {data['minutes']} minutes\n\n"
        f"Thank you for using ARJ Vertex - Appointment System!"
    )

def parse_offline(text, now=None):
    now = now or datetime.now()
    t = " " + text.lower() + " "
    out = {"minutes": "30", "category": "Skin Care", "service": "Doctor Zaida"}
    def take(pattern):
        nonlocal t
        m = re.search(pattern, t)
        if m:
            t = t[:m.start()] + " | " + t[m.end():]
        return m
    day = None
    if m := take(r"\b(\d{4}-\d\d-\d\d)\b"):
        try:
            datetime.strptime(m[1], "%Y-%m-%d")
            out["date"] = m[1]
        except ValueError:
            pass
    elif m := take(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(" + "|".join(MONTHS) + r")[a-z]*\b"):
        try:
            day = now.replace(month=MONTHS.index(m[2]) + 1, day=int(m[1]))
            if day.date() < now.date():
                day = day.replace(year=day.year + 1)
        except ValueError:
            pass
    elif take(r"\btomorrow\b"):
        day = now + timedelta(days=1)
    elif take(r"\btoday\b"):
        day = now
    elif m := take(r"\b(?:on |next )?(" + "|".join(DAYS) + r")\b"):
        day = now + timedelta((DAYS.index(m[1]) - now.weekday()) % 7 or 7)
    if day:
        out["date"] = day.strftime("%Y-%m-%d")
    if m := take(r"(?:\bfor )?\b(\d+)\s?(minutes|mins|min|hours|hour|hr)\b"):
        out["minutes"] = str(int(m[1]) * (60 if m[2].startswith("h") else 1))
    if m := take(r"\+?\d[\d -]{6,}\d"):
        out["phone"] = m[0].strip()
    if m := take(r"(?:\bat )?\b(\d{1,2})(?::(\d\d))?\s?(am|pm)\b"):
        hour = int(m[1]) % 12
        if m[3] == "pm":
            hour += 12
        out["time"] = f"{hour:02}:{m[2] or '00'}"
    elif m := take(r"(?:\bat )?\b([01]?\d|2[0-3]):([0-5]\d)\b"):
        out["time"] = f"{int(m[1]):02}:{m[2]}"
    if m := re.search(r"\bfor ([a-z ]+?)\s*(?=[|,.]|$)", t):
        out["service"] = m[1].strip().title()
    if m := re.search(r"\bbook (?:an? appointment for )?([a-z ]+?)\s*(?=\bfor\b|[|,.]|$)", t):
        out["name"] = m[1].strip().title()
    return out

def parse_ai(text):
    prompt = (f"Today is {datetime.now():%A %Y-%m-%d}. Extract appointment booking details. Reply with valid JSON only. Keys: name, phone, service, category, date (YYYY-MM-DD), time (HH:MM 24h), minutes. Use empty strings for missing.\nText: {text}")
    body = {"model": "claude-haiku-4-5", "max_tokens": 300, "messages": [{"role": "user", "content": prompt}]}
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", json.dumps(body).encode(), {"x-api-key": API_KEY, "anthropic-version": "2023-06-01", "content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as response:
        result = json.load(response)
    reply = "".join(item.get("text", "") for item in result.get("content", []))
    data = json.loads(reply)
    return {key: str(data.get(key, "")) for key in FIELDS}

def get_db():
    db = sqlite3.connect(DB, check_same_thread=False)
    db.execute("""CREATE TABLE IF NOT EXISTS b (id INTEGER PRIMARY KEY, name TEXT, phone TEXT, category TEXT, service TEXT, date TEXT, time TEXT, minutes INTEGER)""")
    cols = [r[1] for r in db.execute("PRAGMA table_info(b)").fetchall()]
    if "category" not in cols:
        try:
            db.execute("ALTER TABLE b ADD COLUMN category TEXT DEFAULT 'Skin Care'")
            db.commit()
        except Exception:
            pass
    return db

def add_booking(db, data):
    if not data["name"].strip():
        raise ValueError("Please enter the customer name.")
    if not data["service"].strip():
        raise ValueError("Please enter the service.")
    if not data["phone"].strip():
        raise ValueError("Please enter the phone number.")
    try:
        start = datetime.strptime(f"{data['date']} {data['time']}", "%Y-%m-%d %H:%M")
        minutes = int(data["minutes"])
        if minutes <= 0:
            raise ValueError
    except (ValueError, TypeError):
        raise ValueError("Enter a valid date, time and duration.")
    if start < datetime.now():
        raise ValueError("You cannot book a time in the past.")
    end = start + timedelta(minutes=minutes)
    bookings = db.execute("SELECT name, date, time, minutes FROM b").fetchall()
    for name, date, time, duration in bookings:
        other = datetime.strptime(f"{date} {time}", "%Y-%m-%d %H:%M")
        other_end = other + timedelta(minutes=duration)
        if start < other_end and other < end:
            raise ValueError(f"This slot clashes with {name}'s booking at {date} {time}.")
    with db:
        db.execute("""INSERT INTO b (name, phone, category, service, date, time, minutes) VALUES (?, ?, ?, ?, ?, ?, ?)""", (data["name"].strip(), data["phone"].strip(), data.get("category","").strip(), data["service"].strip(), start.strftime("%Y-%m-%d"), start.strftime("%H:%M"), minutes))

def get_rows(db, search=""):
    search_value = f"%{search}%"
    return db.execute("""SELECT id, name, phone, category, service, date, time, minutes FROM b WHERE name LIKE ? OR phone LIKE ? OR date LIKE ? OR service LIKE ? OR category LIKE ? ORDER BY date, time LIMIT 500""", (search_value, search_value, search_value, search_value, search_value)).fetchall()

st.set_page_config(page_title="ARJ Vertex - Appointment System", page_icon="📅", layout="wide")

# ===== ARJ VERTEX LOGO =====
if os.path.exists("logo.jpg"):
    col1, col2, col3 = st.columns([1, 2, 1])
    with col2:
        st.image("logo.jpg", use_container_width=True)
elif os.path.exists("logo.png"):
    col1, col2, col3 = st.columns([1, 2, 1])
    with col2:
        st.image("logo.png", use_container_width=True)
# ===========================

st.title("📅 ARJ Vertex - Appointment System")
st.caption("AI mode enabled" if API_KEY else "Offline mode - Smart Fill works without AI")
db = get_db()

if "form" not in st.session_state:
    st.session_state.form = {"name": "", "phone": "", "category": "Skin Care", "service": "Doctor Zaida", "date": datetime.now().strftime("%Y-%m-%d"), "time": "10:00", "minutes": "30"}
    for field in FIELDS:
        st.session_state[f"field_{field}"] = st.session_state.form[field]

if "last_booking" not in st.session_state:
    st.session_state["last_booking"] = None

st.subheader("✨ Smart Fill")
request = st.text_input("Type your booking request", placeholder="Add your Details")
if st.button("✨ Smart Fill"):
    if request.strip():
        try:
            if API_KEY:
                data = parse_ai(request)
                st.success("AI filled the details. Please check them.")
            else:
                data = parse_offline(request)
                st.info("Details filled using offline mode.")
        except Exception:
            data = parse_offline(request)
            st.warning("AI unavailable. Offline Smart Fill was used.")
        for field in FIELDS:
            if data.get(field):
                st.session_state[f"field_{field}"] = data[field]
        st.rerun()
    else:
        st.warning("Please enter a booking request.")

st.subheader("📝 Booking Details")

c1, c2 = st.columns(2)
with c1:
    st.selectbox("Category", CATEGORIES, key="field_category")
with c2:
    selected_cat = st.session_state.get("field_category", "Skin Care")
    doctors_list = DOCTORS.get(selected_cat, ["Doctor Zaida"])
    st.selectbox("Doctor / Business Name", doctors_list, key="field_service")

cols = st.columns(5)
small_fields = ["name", "phone", "date", "time", "minutes"]
for i, field in enumerate(small_fields):
    with cols[i]:
        st.text_input(field.title(), key=f"field_{field}")

if st.button("✅ Book Appointment", type="primary"):
    booking_data = {field: st.session_state[f"field_{field}"] for field in FIELDS}
    try:
        add_booking(db, booking_data)
        email_sent = send_email(get_secret("CLIENT_EMAIL"), "New Booking - ARJ Vertex - Appointment System", f"New Booking:\nName: {booking_data['name']}\nPhone: {booking_data['phone']}\nCategory: {booking_data['category']}\nDoctor: {booking_data['service']}\nDate: {booking_data['date']}\nTime: {booking_data['time']}\nDuration: {booking_data['minutes']} minutes")
        st.success("Appointment booked successfully!")
        if email_sent:
            st.success("Email notification sent.")
        else:
            st.warning("Booking saved, but email notification was not sent.")
        st.session_state["last_booking"] = booking_data
        for field in FIELDS:
            st.session_state[f"field_{field}"] = ""
        st.session_state["field_category"] = "Skin Care"
        st.session_state["field_service"] = "Doctor Zaida"
        st.session_state["field_date"] = datetime.now().strftime("%Y-%m-%d")
        st.session_state["field_time"] = "10:00"
        st.session_state["field_minutes"] = "30"
        st.rerun()
    except ValueError as e:
        st.error(str(e))
    except Exception as e:
        st.error(f"Booking error: {e}")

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

search = st.text_input("🔍 Search bookings", key="search_box")
rows = get_rows(db, search)
if rows:
    cols_df = ["id"] + FIELDS
    df = pd.DataFrame(rows, columns=cols_df)
else:
    df = pd.DataFrame(columns=["id"] + FIELDS)
csv_data = df.to_csv(index=False).encode("utf-8-sig")
st.download_button("⬇️ Export CSV", csv_data, "bookings.csv", "text/csv", use_container_width=True)

st.subheader(f"📋 All Bookings ({len(rows)})")
if rows:
    st.dataframe(df, use_container_width=True, hide_index=True)
    ids = [row[0] for row in rows]
    labels = [f"{row[0]} - {row[1]} | {row[3]} {row[4]} {row[5]} {row[6]}" for row in rows]
    to_delete = st.selectbox("Select booking to cancel", options=ids, format_func=lambda x: labels[ids.index(x)])
    matched = [r for r in rows if r[0] == to_delete]
    if matched:
        selected_row = matched[0]
        old_data = {"name": selected_row[1], "phone": selected_row[2], "category": selected_row[3], "service": selected_row[4], "date": selected_row[5], "time": selected_row[6], "minutes": str(selected_row[7])}
        old_wa_link = get_whatsapp_link(old_data["phone"], make_whatsapp_message(old_data))
        st.link_button(f"📱 Send WhatsApp to {old_data['name']}", old_wa_link, use_container_width=True)
    if st.button("❌ Cancel Selected"):
        with db:
            db.execute("DELETE FROM b WHERE id = ?", (to_delete,))
        st.success("Booking cancelled successfully!")
        st.rerun()
else:
    st.info("No bookings yet. Add one above!")
