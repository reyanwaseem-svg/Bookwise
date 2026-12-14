import os
import re
import json
import sqlite3
import urllib.request
import smtplib

from email.mime.text import MIMEText
from datetime import datetime, timedelta

import streamlit as st
import pandas as pd

# ---------------- CONFIGURATION ----------------

DB = "bookings.db"
API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
FIELDS = ["name", "phone", "service", "date", "time", "minutes"]

DAYS = ["monday","tuesday","wednesday","thursday","friday","saturday","sunday"]
MONTHS = ["jan","feb","mar","apr","may","jun","jul","aug","sep","oct","nov","dec"]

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

# ---------------- AI SMART FILL ----------------
def parse_ai(text):
    prompt = (f"Today is {datetime.now():%A %Y-%m-%d}. Extract appointment booking details from the text. Reply with valid JSON only. Use these keys: name, phone, service, date (YYYY-MM-DD), time (HH:MM in 24-hour format), minutes. Use empty strings for missing information.\nText: {text}")
    body = {"model": "claude-haiku-4-5", "max_tokens": 300, "messages": [{"role": "user", "content": prompt}]}
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", json.dumps(body).encode(), {"x-api-key": API_KEY, "anthropic-version": "2023-06-01", "content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as response:
        result = json.load(response)
    reply = "".join(item.get("text", "") for item in result.get("content", []))
    data = json.loads(reply)
    return {key: str(data.get(key, "")) for key in FIELDS}

# ---------------- DATABASE - UPDATED ----------------
def get_db():
    db = sqlite3.connect(DB, check_same_thread=False)
    db.execute("""
        CREATE TABLE IF NOT EXISTS b (
            id INTEGER PRIMARY KEY, name TEXT, phone TEXT,
            service TEXT, date TEXT, time TEXT, minutes INTEGER
        )
    """)
    # --- NEW: BACKEND PANEL TABLES ---
    db.execute("""
        CREATE TABLE IF NOT EXISTS doctors (
            id INTEGER PRIMARY KEY,
            name TEXT, phone TEXT, speciality TEXT,
            fee TEXT, city TEXT, experience TEXT,
            timing TEXT, status TEXT DEFAULT 'Pending'
        )
    """)
    db.execute("""
        CREATE TABLE IF NOT EXISTS services (
            id INTEGER PRIMARY KEY,
            doctor_id INTEGER, service_name TEXT,
            duration TEXT, price TEXT
        )
    """)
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
        db.execute("INSERT INTO b (name, phone, service, date, time, minutes) VALUES (?, ?, ?, ?, ?, ?)",
                   (data["name"].strip(), data["phone"].strip(), data["service"].strip(), start.strftime("%Y-%m-%d"), start.strftime("%H:%M"), minutes))

def get_rows(db, search=""):
    search_value = f"%{search}%"
    return db.execute("SELECT * FROM b WHERE name LIKE ? OR phone LIKE ? OR date LIKE ? ORDER BY date, time LIMIT 500", (search_value, search_value, search_value)).fetchall()

# ---------------- STREAMLIT APP ----------------
st.set_page_config(page_title="BookWise - AI Appointment Tool", page_icon="📅", layout="wide")
st.title("📅 BookWise - AI Appointment & Booking Tool")
st.caption("AI mode enabled" if API_KEY else "Offline mode - Smart Fill works without AI")
db = get_db()

# --- NEW: BACKEND PANEL NAVIGATION ---
st.sidebar.title("🔐 Backend Panel")
menu = st.sidebar.radio("Go To:", ["📅 Book Appointment", "👨‍⚕️ Doctor / Business Panel", "🛡️ Admin Panel"])

# ============ PAGE 1: BOOK APPOINTMENT (TUMHARA PURANA CODE) ============
if menu == "📅 Book Appointment":
    if "form" not in st.session_state:
        st.session_state.form = {"name": "", "phone": "", "service": "", "date": datetime.now().strftime("%Y-%m-%d"), "time": "10:00", "minutes": "30"}
        for field in FIELDS:
            st.session_state[f"field_{field}"] = st.session_state.form[field]

    # Show only Approved Doctors for booking
    approved = db.execute("SELECT name, speciality, fee, city FROM doctors WHERE status='Approved'").fetchall()
    if approved:
        st.subheader("✅ Available Doctors / Businesses")
        st.dataframe(pd.DataFrame(approved, columns=["Name","Speciality","Fee","City"]), use_container_width=True, hide_index=True)
    else:
        st.info("Abhi koi approved doctor nahi hai. Doctor Panel se add karein.")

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
    cols = st.columns(6)
    for i, field in enumerate(FIELDS):
        with cols[i]:
            st.text_input(field.title(), key=f"field_{field}")

    if st.button("✅ Book Appointment", type="primary"):
        booking_data = {field: st.session_state[f"field_{field}"] for field in FIELDS}
        try:
            add_booking(db, booking_data)
            email_sent = send_email(get_secret("CLIENT_EMAIL"), "New Booking - BookWise", f"New Booking:\n\nName: {booking_data['name']}\nPhone: {booking_data['phone']}\nService: {booking_data['service']}\nDate: {booking_data['date']}\nTime: {booking_data['time']}\nDuration: {booking_data['minutes']} minutes")
            st.success("Appointment booked successfully!")
            if email_sent:
                st.success("Email notification sent.")
            else:
                st.warning("Booking saved, but email notification was not sent.")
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

    col1, col2 = st.columns(2)
    with col1:
        search = st.text_input("🔍 Search bookings", key="search_box")
    with col2:
        rows = get_rows(db, search)
        df = pd.DataFrame(rows, columns=["id"] + FIELDS)
        csv_data = df.to_csv(index=False).encode("utf-8-sig")
        st.download_button("⬇️ Export CSV", csv_data, "bookings.csv", "text/csv", use_container_width=True)
    st.subheader(f"📋 All Bookings ({len(rows)})")
    if rows:
        st.dataframe(df, use_container_width=True, hide_index=True)
        ids = [row[0] for row in rows]
        labels = [f"{row[0]} - {row[1]} | {row[3]} {row[4]} {row[5]}" for row in rows]
        to_delete = st.selectbox("Select booking to cancel", options=ids, format_func=lambda x: labels[ids.index(x)])
        if st.button("❌ Cancel Selected"):
            with db:
                db.execute("DELETE FROM b WHERE id = ?", (to_delete,))
            st.success("Booking cancelled successfully!")
            st.rerun()
    else:
        st.info("No bookings yet. Add one above!")

# ============ PAGE 2: DOCTOR / BUSINESS BACKEND PANEL ============
elif menu == "👨‍⚕️ Doctor / Business Panel":
    st.subheader("👨‍⚕️ Doctor / Business - Add Your Details")
    st.info("Yahan Doctor / Client apni details khud add karega. Details Admin ke paas approval ke liye jayengi.")

    tab1, tab2 = st.tabs(["➕ Add New Doctor / Business", "📋 My Doctors / Services"])

    with tab1:
        with st.form("doctor_form"):
            d_name = st.text_input("Doctor / Business Name *")
            d_phone = st.text_input("Phone *")
            d_spec = st.text_input("Speciality / Service Type *", placeholder="e.g. Dentist, Hair Salon, Physiotherapist")
            d_fee = st.text_input("Fee / Price", placeholder="e.g. 1500")
            d_city = st.text_input("City", placeholder="e.g. Lahore")
            d_exp = st.text_input("Experience", placeholder="e.g. 5 Years")
            d_timing = st.text_input("Available Timing", placeholder="e.g. Mon-Fri 5pm - 9pm")
            submitted = st.form_submit_button("Submit For Approval", type="primary")
            if submitted:
                if not d_name or not d_phone or not d_spec:
                    st.error("Name, Phone aur Speciality zaroori hai.")
                else:
                    with db:
                        db.execute("INSERT INTO doctors (name, phone, speciality, fee, city, experience, timing, status) VALUES (?,?,?,?,?,?,?,'Pending')", (d_name, d_phone, d_spec, d_fee, d_city, d_exp, d_timing))
                    st.success("Details submit ho gayi! Admin approval ke baad aap website pe show honge.")

    with tab2:
        doctors = db.execute("SELECT * FROM doctors ORDER BY id DESC").fetchall()
        if doctors:
            st.dataframe(pd.DataFrame(doctors, columns=["ID","Name","Phone","Speciality","Fee","City","Experience","Timing","Status"]), use_container_width=True, hide_index=True)
            st.divider()
            st.subheader("➕ Add Service For Doctor")
            doc_options = {f"{d[0]} - {d[1]}": d[0] for d in doctors}
            selected = st.selectbox("Select Doctor", list(doc_options.keys()))
            s_name = st.text_input("Service Name", placeholder="e.g. Haircut, Checkup")
            s_dur = st.text_input("Duration (minutes)", value="30")
            s_price = st.text_input("Price", placeholder="e.g. 1000")
            if st.button("Add Service"):
                with db:
                    db.execute("INSERT INTO services (doctor_id, service_name, duration, price) VALUES (?,?,?,?)", (doc_options[selected], s_name, s_dur, s_price))
                st.success("Service add ho gayi!")
                st.rerun()
            services = db.execute("SELECT * FROM services").fetchall()
            if services:
                st.dataframe(pd.DataFrame(services, columns=["ID","Doctor ID","Service","Duration","Price"]), use_container_width=True, hide_index=True)
        else:
            st.info("Abhi koi doctor add nahi hua.")

# ============ PAGE 3: ADMIN PANEL ============
elif menu == "🛡️ Admin Panel":
    st.subheader("🛡️ Admin Panel - Sir / Owner")
    st.info("Yahan se aap Doctor ko Approve / Reject kar sakte hain.")

    doctors = db.execute("SELECT * FROM doctors ORDER BY id DESC").fetchall()
    if doctors:
        for d in doctors:
            col1, col2, col3, col4 = st.columns([3, 2, 1, 1])
            with col1:
                st.write(f"**{d[1]}** - {d[3]} | {d[5]} | Fee: {d[4]} | Status: **{d[8]}**")
            with col2:
                st.write(f"📞 {d[2]} | ⏰ {d[7]}")
            with col3:
                if st.button("✅ Approve", key=f"ap_{d[0]}"):
                    with db:
                        db.execute("UPDATE doctors SET status='Approved' WHERE id=?", (d[0],))
                    st.rerun()
            with col4:
                if st.button("❌ Reject", key=f"rj_{d[0]}"):
                    with db:
                        db.execute("UPDATE doctors SET status='Rejected' WHERE id=?", (d[0],))
                    st.rerun()
            st.divider()
    else:
        st.info("Koi doctor pending nahi hai.")

    st.subheader("📊 Total Stats")
    total_doc = db.execute("SELECT COUNT(*) FROM doctors").fetchone()[0]
    total_appr = db.execute("SELECT COUNT(*) FROM doctors WHERE status='Approved'").fetchone()[0]
    total_book = db.execute("SELECT COUNT(*) FROM b").fetchone()[0]
    c1, c2, c3 = st.columns(3)
    c1.metric("Total Doctors", total_doc)
    c2.metric("Approved Doctors", total_appr)
    c3.metric("Total Bookings", total_book)
