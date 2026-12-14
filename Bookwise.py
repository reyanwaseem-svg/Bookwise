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

DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]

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
        "messages": [{"role": "user", "content": prompt}]
    }
    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages",
        json.dumps(body).encode(),
        {"x-api-key": API_KEY, "anthropic-version": "2023-06-01", "content-type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=15) as response:
        result = json.load(response)
    reply = "".join(item.get("text", "") for item in result.get("content", []))
    data = json.loads(reply)
    return {key: str(data.get(key, "")) for key in FIELDS}

# ---------------- DATABASE ----------------

def get_db():
    db = sqlite3.connect(DB, check_same_thread=False)

    # BOOKINGS TABLE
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

    # DOCTORS / BUSINESS TABLE
    db.execute("""
        CREATE TABLE IF NOT EXISTS doctors (
            id INTEGER PRIMARY KEY,
            business_type TEXT,
            category TEXT,
            business_name TEXT,
            owner_name TEXT,
            phone TEXT,
            email TEXT,
            qualification TEXT,
            license_no TEXT,
            speciality TEXT,
            fee TEXT,
            city TEXT,
            address TEXT,
            experience TEXT,
            timing TEXT,
            about TEXT,
            status TEXT DEFAULT 'Pending'
        )
    """)

    # AUTOMATIC DATABASE MIGRATION
    doctor_columns = {
        "id": "INTEGER",
        "business_type": "TEXT",
        "category": "TEXT",
        "business_name": "TEXT",
        "owner_name": "TEXT",
        "phone": "TEXT",
        "email": "TEXT",
        "qualification": "TEXT",
        "license_no": "TEXT",
        "speciality": "TEXT",
        "fee": "TEXT",
        "city": "TEXT",
        "address": "TEXT",
        "experience": "TEXT",
        "timing": "TEXT",
        "about": "TEXT",
        "status": "TEXT DEFAULT 'Pending'"
    }

    existing_columns = {
        column[1]
        for column in db.execute("PRAGMA table_info(doctors)").fetchall()
    }

    for column, data_type in doctor_columns.items():
        if column not in existing_columns:
            db.execute(
                f"ALTER TABLE doctors ADD COLUMN {column} {data_type}"
            )

    # Restore IDs if an older table did not have an ID column
    db.execute("""
        UPDATE doctors
        SET id = rowid
        WHERE id IS NULL
    """)

    # SERVICES TABLE
    db.execute("""
        CREATE TABLE IF NOT EXISTS services (
            id INTEGER PRIMARY KEY,
            doctor_id INTEGER,
            service_name TEXT,
            duration TEXT,
            price TEXT
        )
    """)

    db.commit()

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
        db.execute(
            "INSERT INTO b (name, phone, service, date, time, minutes) VALUES (?, ?, ?, ?, ?, ?)",
            (data["name"].strip(), data["phone"].strip(), data["service"].strip(),
             start.strftime("%Y-%m-%d"), start.strftime("%H:%M"), minutes)
        )

def get_rows(db, search=""):
    search_value = f"%{search}%"
    return db.execute(
        "SELECT * FROM b WHERE name LIKE ? OR phone LIKE ? OR date LIKE ? ORDER BY date, time LIMIT 500",
        (search_value, search_value, search_value)
    ).fetchall()

# ---------------- STREAMLIT APP ----------------

st.set_page_config(page_title="BookWise - AI Appointment Tool", page_icon="📅", layout="wide")
st.title("📅 BookWise - AI Appointment & Booking Tool")
st.caption("AI mode enabled" if API_KEY else "Offline mode - Smart Fill works without AI")

db = get_db()

# Sidebar Navigation - Backend Panel
st.sidebar.title("🔐 Backend Panel")
menu = st.sidebar.radio("Go To:", ["📅 Book Appointment", "👨‍⚕️ Doctor / Business Panel", "🛡️ Admin Panel"])

# ============ PAGE 1: BOOK APPOINTMENT ============
if menu == "📅 Book Appointment":
    if "form" not in st.session_state:
        st.session_state.form = {"name": "", "phone": "", "service": "", "date": datetime.now().strftime("%Y-%m-%d"), "time": "10:00", "minutes": "30"}
        for field in FIELDS:
            st.session_state[f"field_{field}"] = st.session_state.form[field]

    approved = db.execute("SELECT business_name, business_type, category, city, fee FROM doctors WHERE status='Approved'").fetchall()
    if approved:
        st.subheader("✅ Available Doctors / Businesses")
        st.dataframe(pd.DataFrame(approved, columns=["Business Name", "Business Type", "Category", "City", "Fee"]), use_container_width=True, hide_index=True)
    else:
        st.info("No approved doctor / business yet. Add from Doctor Panel.")

    st.subheader("✨ Smart Fill")
    request = st.text_input("Type your booking request", placeholder="e.g. Book appointment for Ali for haircut tomorrow at 5pm")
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
            email_sent = send_email(get_secret("CLIENT_EMAIL"), "New Booking - BookWise",
                f"New Booking:\n\nName: {booking_data['name']}\nPhone: {booking_data['phone']}\nService: {booking_data['service']}\nDate: {booking_data['date']}\nTime: {booking_data['time']}\nDuration: {booking_data['minutes']} minutes")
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

# ============ PAGE 2: DOCTOR / BUSINESS PANEL ============
elif menu == "👨‍⚕️ Doctor / Business Panel":
    st.subheader("👨‍⚕️ Doctor / Business - Add Your Details")
    st.info("Doctor / Business Owner can add their complete profile here. It will go to Admin for approval.")

    tab1, tab2 = st.tabs(["➕ Add New Business", "📋 All Businesses"])

    with tab1:
        with st.form("doctor_form", clear_on_submit=True):
            st.markdown("### 🏢 Business Details")

            business_type = st.selectbox("Business Type *", [
                "Select...",
                "Doctor / Clinic",
                "Dentist",
                "Physiotherapist",
                "Hair Salon",
                "Beauty Salon / Spa",
                "Barber Shop",
                "Eye Clinic / Optician",
                "Skin / Dermatologist",
                "Homeopathic / Hakeem",
                "Veterinary Clinic",
                "Lab / Diagnostic",
                "Other Business"
            ])

            category_options = {
                "Doctor / Clinic": ["General Physician", "Cardiologist", "Child Specialist", "Surgeon", "Gynaecologist", "Orthopedic"],
                "Dentist": ["General Dentist", "Orthodontist (Braces)", "Root Canal Specialist", "Implant Specialist", "Kids Dentist"],
                "Physiotherapist": ["Sports Physio", "Back Pain", "Neuro Physio", "General Physio"],
                "Hair Salon": ["Haircut", "Hair Color", "Keratin", "Hair Treatment"],
                "Beauty Salon / Spa": ["Facial", "Manicure / Pedicure", "Waxing", "Massage", "Bridal Makeup"],
                "Barber Shop": ["Haircut", "Beard Trim", "Shave", "Facial"],
                "Eye Clinic / Optician": ["Eye Checkup", "Glasses", "Contact Lens"],
                "Skin / Dermatologist": ["Acne Treatment", "Laser", "Skin Whitening", "Hair Fall"],
                "Homeopathic / Hakeem": ["General", "Skin", "Stomach"],
                "Veterinary Clinic": ["Pet Checkup", "Vaccination", "Pet Grooming"],
                "Lab / Diagnostic": ["Blood Test", "X-Ray", "Ultrasound"],
                "Other Business": ["General Service"]
            }
            category = st.selectbox("Category / Speciality *", category_options.get(business_type, ["General"]))

            business_name = st.text_input("Clinic / Salon / Business Name *", placeholder="e.g. Smile Dental Clinic")
            owner_name = st.text_input("Doctor / Owner Name *", placeholder="e.g. Dr. Ali Khan")
            phone = st.text_input("Phone / WhatsApp *", placeholder="e.g. 0300-1234567")
            email = st.text_input("Email", placeholder="e.g. clinic@gmail.com")

            st.markdown("### 🎓 Professional Details")
            c1, c2 = st.columns(2)
            with c1:
                qualification = st.text_input("Qualification", placeholder="e.g. BDS, MBBS, Diploma")
                license_no = st.text_input("License / Registration No.", placeholder="e.g. PMDC-12345")
            with c2:
                experience = st.text_input("Experience", placeholder="e.g. 5 Years")
                fee = st.text_input("Consultation Fee / Starting Price", placeholder="e.g. 1500")

            speciality = st.text_input("Speciality / Services Offered", placeholder="e.g. Braces, Root Canal, Haircut")

            st.markdown("### 📍 Location & Timing")
            city = st.selectbox("City", ["Lahore", "Karachi", "Islamabad", "Rawalpindi", "Faisalabad", "Multan", "Hyderabad", "Peshawar", "Quetta", "Other"])
            address = st.text_area("Full Address", placeholder="e.g. Main Boulevard, Gulberg, Lahore")
            timing = st.text_input("Available Timing", placeholder="e.g. Mon-Sat 5pm - 9pm")
            about = st.text_area("About / Description", placeholder="Write about your business...")

            submitted = st.form_submit_button("Submit For Approval", type="primary")
            if submitted:
                if business_type == "Select..." or not business_name.strip() or not owner_name.strip() or not phone.strip():
                    st.error("Business Type, Business Name, Owner Name and Phone are required.")
                else:
                    with db:
                        db.execute("""
                            INSERT INTO doctors
                            (business_type, category, business_name, owner_name, phone, email, qualification, license_no, speciality, fee, city, address, experience, timing, about, status)
                            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'Pending')
                        """, (business_type, category, business_name, owner_name, phone, email, qualification, license_no, speciality, fee, city, address, experience, timing, about))
                    st.success("✅ Business Profile submitted! It will show on website after Admin approval.")
                    st.balloons()

    with tab2:
        doctors = db.execute("SELECT business_type, category, business_name, owner_name, phone, city, fee, status FROM doctors ORDER BY id DESC").fetchall()
        if doctors:
            st.dataframe(pd.DataFrame(doctors, columns=["Business Type", "Category", "Business Name", "Owner", "Phone", "City", "Fee", "Status"]), use_container_width=True, hide_index=True)
            st.divider()
            st.subheader("➕ Add Service For Doctor / Business")
            all_docs = db.execute("SELECT id, business_name FROM doctors ORDER BY id DESC").fetchall()
            doc_options = {f"{d[0]} - {d[1]}": d[0] for d in all_docs}
            selected = st.selectbox("Select Business", list(doc_options.keys()))
            s_name = st.text_input("Service Name", placeholder="e.g. Haircut, Checkup")
            s_dur = st.text_input("Duration (minutes)", value="30")
            s_price = st.text_input("Price", placeholder="e.g. 1000")
            if st.button("Add Service"):
                if not s_name.strip():
                    st.error("Please enter service name.")
                else:
                    with db:
                        db.execute("INSERT INTO services (doctor_id, service_name, duration, price) VALUES (?,?,?,?)", (doc_options[selected], s_name, s_dur, s_price))
                    st.success("Service added successfully!")
                    st.rerun()
            services = db.execute("SELECT * FROM services").fetchall()
            if services:
                st.dataframe(pd.DataFrame(services, columns=["ID", "Doctor ID", "Service", "Duration", "Price"]), use_container_width=True, hide_index=True)
        else:
            st.info("No business added yet.")

# ============ PAGE 3: ADMIN PANEL ============
elif menu == "🛡️ Admin Panel":
    st.subheader("🛡️ Admin Panel - Owner")
    st.info("Approve / Reject Doctors and Businesses from here.")

    doctors = db.execute("SELECT * FROM doctors ORDER BY id DESC").fetchall()
    if doctors:
        for d in doctors:
            # d = (0:id, 1:business_type, 2:category, 3:business_name, 4:owner_name, 5:phone, 6:email, 7:qualification, 8:license, 9:speciality, 10:fee, 11:city, 12:address, 13:exp, 14:timing, 15:about, 16:status)
            col1, col2, col3, col4 = st.columns([3, 2, 1, 1])
            with col1:
                st.write(f"**{d[3]}** ({d[1]} - {d[2]}) | Owner: {d[4]} | {d[11]} | Fee: {d[10]} | Status: **{d[16]}**")
            with col2:
                st.write(f"📞 {d[5]} | ⏰ {d[14]}")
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
        st.info("No doctor pending.")

    st.subheader("📊 Total Stats")
    total_doc = db.execute("SELECT COUNT(*) FROM doctors").fetchone()[0]
    total_appr = db.execute("SELECT COUNT(*) FROM doctors WHERE status='Approved'").fetchone()[0]
    total_book = db.execute("SELECT COUNT(*) FROM b").fetchone()[0]
    c1, c2, c3 = st.columns(3)
    c1.metric("Total Businesses", total_doc)
    c2.metric("Approved", total_appr)
    c3.metric("Total Bookings", total_book)
