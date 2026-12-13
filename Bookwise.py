import csv, json, os, re, sqlite3, urllib.request
import smtplib
from email.mime.text import MIMEText

def send_email(to_email, subject, body):
    try:
        msg = MIMEText(body)
        msg["Subject"] = subject
        msg["From"] = st.secrets["EMAIL_USER"]
        msg["To"] = to_email
        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as s:
            s.login(st.secrets["EMAIL_USER"], st.secrets["EMAIL_PASS"])
            s.send_message(msg)
        return True
    except Exception as e:
        print("Email failed:", e)
        return False
import streamlit as st
import pandas as pd
from datetime import datetime, timedelta
from pathlib import Path

DB = "bookings.db"
API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
FIELDS = ["name", "phone", "service", "date", "time", "minutes"]
DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]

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
        out["date"] = m[1]
    elif m := take(r"\b(\d{1,2})(?:st|nd|rd|th)? (%s)[a-z]*\b" % "|".join(MONTHS)):
        try:
            day = now.replace(month=MONTHS.index(m[2]) + 1, day=int(m[1]))
            if day.date() < now.date():
                day = day.replace(year=day.year + 1)
        except ValueError:
            pass
    elif take(r"\btomorrow\b"):
        day = now + timedelta(1)
    elif take(r"\btoday\b"):
        day = now
    elif m := take(r"\b(?:on |next )?(%s)\b" % "|".join(DAYS)):
        day = now + timedelta((DAYS.index(m[1]) - now.weekday()) % 7 or 7)
    if day:
        out["date"] = day.strftime("%Y-%m-%d")
    if m := take(r"(?:\bfor )?\b(\d+) ?(minutes|mins|min|hours|hour|hr)\b"):
        out["minutes"] = str(int(m[1]) * (60 if m[2].startswith("h") else 1))
    if m := take(r"\+?\d[\d -]{6,}\d"):
        out["phone"] = m[0].strip()
    if m := take(r"(?:\bat )?\b(\d{1,2})(?::(\d\d))? ?(am|pm)\b"):
        hour = int(m[1]) % 12 + (12 if m[3] == "pm" else 0)
        out["time"] = f"{hour:02}:{m[2] or '00'}"
    elif m := take(r"(?:\bat )?\b([01]?\d|2[0-3]):([0-5]\d)\b"):
        out["time"] = f"{int(m[1]):02}:{m[2]}"
    if m := re.search(r"\bfor ([a-z ]+?)\s*(?=[|,.]|$)", t):
        out["service"] = m[1].strip().title()
    if m := re.search(r"\bbook (?:an? appointment for )?([a-z ]+?)\s*(?=\bfor\b|[|,.]|$)", t):
        out["name"] = m[1].strip().title()
    return out

def parse_ai(text):
    prompt = (f"Today is {datetime.now():%A %Y-%m-%d}. Extract a booking from the text. "
              "Reply with JSON only, keys: name, phone, service, date (YYYY-MM-DD), "
              f"time (HH:MM, 24h), minutes. Use \"\" if missing.\nText: {text}")
    body = {"model": "claude-haiku-4-5", "max_tokens": 300,
            "messages": [{"role": "user", "content": prompt}]}
    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages", json.dumps(body).encode(),
        {"x-api-key": API_KEY, "anthropic-version": "2023-06-01",
         "content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as r:
        reply = "".join(b.get("text", "") for b in json.load(r)["content"])
    data = json.loads(reply[reply.index("{"):reply.rindex("}") + 1])
    return {k: str(data[k]) for k in FIELDS if data.get(k)}

def get_db():
    db = sqlite3.connect(DB, check_same_thread=False)
    db.execute("CREATE TABLE IF NOT EXISTS b(id INTEGER PRIMARY KEY, name TEXT,"
               "phone TEXT, service TEXT, date TEXT, time TEXT, minutes INTEGER)")
    return db

def add_booking(db, d):
    if not d["name"].strip():
        raise ValueError("Enter the customer name.")
    try:
        start = datetime.strptime(f"{d['date']} {d['time']}", "%Y-%m-%d %H:%M")
        mins = int(d["minutes"])
        assert mins > 0
    except (ValueError, AssertionError):
        raise ValueError("Use date YYYY-MM-DD, time HH:MM and minutes above 0.")
    if start < datetime.now():
        raise ValueError("That time is in the past.")
    end = start + timedelta(minutes=mins)
    for name, date, time, m in db.execute("SELECT name,date,time,minutes FROM b"):
        other = datetime.strptime(f"{date} {time}", "%Y-%m-%d %H:%M")
        if start < other + timedelta(minutes=m) and other < end:
            raise ValueError(f"Slot clashes with {name} at {date} {time}.")
    with db:
        db.execute("INSERT INTO b(name,phone,service,date,time,minutes) VALUES(?,?,?,?,?,?)",
                   (d["name"].strip(), d["phone"], d["service"],
                    f"{start:%Y-%m-%d}", f"{start:%H:%M}", mins))

def get_rows(db, search=""):
    s = f"%{search}%"
    return db.execute("SELECT * FROM b WHERE name LIKE ? OR phone LIKE ? OR date LIKE ?"
                      " ORDER BY date,time LIMIT 500", (s, s, s)).fetchall()

st.set_page_config(page_title="BookWise - AI Appointment Tool", layout="wide")
st.title("📅 BookWise - AI Appointment & Booking Tool")
st.caption("AI mode" if API_KEY else "Offline mode - Smart Fill works without AI")

db = get_db()

if "form" not in st.session_state:
    st.session_state.form = {f: "" for f in FIELDS}
    st.session_state.form["minutes"] = "30"
    st.session_state.form["date"] = datetime.now().strftime("%Y-%m-%d")
    st.session_state.form["time"] = "10:00"

# Smart Fill
st.subheader("✨ Smart Fill")
request = st.text_input("Type a request, e.g. book Ali for haircut tomorrow at 3pm", key="request_input")
if st.button("Smart Fill"):
    if request.strip():
        try:
            if API_KEY:
                data = parse_ai(request)
                st.success("Filled by AI. Check, then press Book.")
            else:
                data = parse_offline(request)
                st.info("Filled offline. Check, then press Book.")
        except Exception:
            data = parse_offline(request)
            st.warning("AI unavailable, filled offline.")
        for f in FIELDS:
            if data.get(f):
                st.session_state.form[f] = data[f]
        st.rerun()

# Form
st.subheader("📝 Booking Details")
cols = st.columns(6)
for i, f in enumerate(FIELDS):
    with cols[i]:
        st.session_state.form[f] = st.text_input(f.title(), value=st.session_state.form.get(f, ""), key=f"field_{f}")

col1, col2, col3 = st.columns(3)
with col1:
    if st.button("✅ Book", type="primary", use_container_width=True):
          
            try:
            add_booking(db, st.session_state.form)
            send_email(st.secrets["CLIENT_EMAIL"], "New Booking - BookWise", f"New Booking: {st.session_state.form['name']} - {st.session_state.form['service']} on {st.session_state.form['date']} at {st.session_state.form['time']}")
            st.success("Booked!")
            st.rerun()
    except ValueError as e:
        st.error(str(e))
with col2:
    search = st.text_input("🔍 Search", value="", key="search_box")
with col3:
    rows = get_rows(db, search)
    df = pd.DataFrame(rows, columns=["id"] + FIELDS)
    csv_data = df.to_csv(index=False).encode("utf-8-sig")
    st.download_button("⬇️ Export CSV", csv_data, "bookings.csv", "text/csv", use_container_width=True)

# Table
st.subheader(f"📋 All Bookings ({len(rows)})")
if rows:
    st.dataframe(df, use_container_width=True, hide_index=True)
    # Cancel
    ids = [r[0] for r in rows]
    labels = [f"{r[0]} - {r[1]} | {r[3]} {r[4]} {r[5]}" for r in rows]
    to_delete = st.selectbox("Select booking to cancel", options=ids, format_func=lambda x: labels[ids.index(x)])
    if st.button("❌ Cancel Selected"):
        with db:
            db.execute("DELETE FROM b WHERE id=?", (to_delete,))
        st.success("Cancelled!")
        st.rerun()
else:
    st.info("No bookings yet. Add one above!")
