"""AI Appointment and Booking Tool (Python standard library only)."""
import csv, json, os, queue, re, sqlite3, threading, urllib.request
import tkinter as tk
from datetime import datetime, timedelta
from pathlib import Path
from tkinter import ttk, messagebox, filedialog

DB = Path.home() / "bookings.db"
API_KEY = os.getenv("ANTHROPIC_API_KEY", "")  # optional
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
    body = {"model": "claude-haiku-5-5", "max_tokens": 300,
            "messages": [{"role": "user", "content": prompt}]}
    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages", json.dumps(body).encode(),
        {"x-api-key": API_KEY, "anthropic-version": "2023-06-01",
         "content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as r:
        reply = "".join(b.get("text", "") for b in json.load(r)["content"])
    data = json.loads(reply[reply.index("{"):reply.rindex("}") + 1])
    return {k: str(data[k]) for k in FIELDS if data.get(k)}

class Store:
    def __init__(self, path=DB):
        self.db = sqlite3.connect(path)
        self.db.execute("CREATE TABLE IF NOT EXISTS b(id INTEGER PRIMARY KEY, name TEXT,"
                        "phone TEXT, service TEXT, date TEXT, time TEXT, minutes INTEGER)")

    def add(self, d):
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
        for name, date, time, m in self.db.execute("SELECT name,date,time,minutes FROM b"):
            other = datetime.strptime(f"{date} {time}", "%Y-%m-%d %H:%M")
            if start < other + timedelta(minutes=m) and other < end:
                raise ValueError(f"Slot clashes with {name} at {date} {time}.")
        with self.db:
            self.db.execute("INSERT INTO b(name,phone,service,date,time,minutes) VALUES(?,?,?,?,?,?)",
                            (d["name"].strip(), d["phone"], d["service"],
                             f"{start:%Y-%m-%d}", f"{start:%H:%M}", mins))

    def rows(self, search=""):
        s = f"%{search}%"
        return self.db.execute("SELECT * FROM b WHERE name LIKE ? OR phone LIKE ? OR date LIKE ?"
                               " ORDER BY date,time LIMIT 500", (s, s, s)).fetchall()

    def delete(self, row_id):
        with self.db:
            self.db.execute("DELETE FROM b WHERE id=?", (row_id,))

BG, CARD, FG, SHADE = "#1e2235", "#2b3150", "#ffffff", "#0d0f1a"

class Button3D(tk.Canvas):
    def __init__(self, parent, text, command, color="#4f7cff", edge="#2a4bb5"):
        super().__init__(parent, width=140, height=42, bg=parent["bg"], highlightthickness=0, cursor="hand2")
        self.command, self.enabled = command, True
        self.create_rectangle(2, 8, 138, 40, fill=edge, outline=edge)
        self.create_rectangle(2, 2, 138, 34, fill=color, outline=color, tags="face")
        self.create_text(70, 18, text=text, fill=FG, font=("Segoe UI", 10, "bold"), tags="face")
        self.down = False
        self.bind("<ButtonPress-1>", self.press)
        self.bind("<ButtonRelease-1>", self.release)

    def press(self, e):
        if self.enabled:
            self.down = True
            self.move("face", 0, 5)

    def release(self, e):
        if self.down:
            self.down = False
            self.move("face", 0, -5)
            if 0 <= e.x <= 140 and 0 <= e.y <= 42:
                self.command()

    def state(self, flags):
        self.enabled = "disabled" not in flags
        self.config(cursor="hand2" if self.enabled else "watch")

def card(parent):
    shadow = tk.Frame(parent, bg=SHADE)
    shadow.pack(fill="x", padx=12, pady=6)
    face = tk.Frame(shadow, bg=CARD, padx=10, pady=8, highlightthickness=1, highlightbackground="#4a5380")
    face.pack(fill="x", padx=(0, 6), pady=(0, 6))
    return face

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("AI Appointment & Booking Tool")
        self.geometry("900x620")
        self.configure(bg=BG)
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("Treeview", background=CARD, fieldbackground=CARD, foreground=FG, rowheight=28)
        style.configure("Treeview.Heading", background="#4f7cff", foreground=FG, relief="raised")
        self.store, self.results = Store(), queue.Queue()

        def label(parent, text):
            return tk.Label(parent, text=text, bg=CARD, fg=FG)

        def entry(parent, **kw):
            return tk.Entry(parent, relief="sunken", bd=3, font=("Segoe UI", 10), **kw)

        top = card(self)
        label(top, "Type a request, e.g.  book Ali for haircut tomorrow at 3pm").pack(anchor="w")
        self.request = entry(top); self.request.pack(side="left", fill="x", expand=True, ipady=4)
        self.request.bind("<Return>", lambda e: self.fill())
        self.fill_btn = Button3D(top, "Smart Fill", self.fill); self.fill_btn.pack(side="left", padx=(8, 0))

        form = card(self)
        self.vars = {}
        for i, f in enumerate(FIELDS):
            label(form, f.title()).grid(row=0, column=i, sticky="w")
            self.vars[f] = tk.StringVar()
            entry(form, textvariable=self.vars[f], width=12).grid(row=1, column=i, padx=2, sticky="ew")
            form.columnconfigure(i, weight=1)

        bar = card(self)
        for text, cmd, color, edge in [("Book", self.book, "#22a861", "#146c3e"),
                                       ("Cancel Selected", self.cancel, "#e0484d", "#96282c"),
                                       ("Export CSV", self.export, "#8b5cf6", "#5b36ad")]:
            Button3D(bar, text, cmd, color, edge).pack(side="left", padx=(0, 8))
        self.search = tk.StringVar()
        self.search.trace_add("write", lambda *a: self.refresh())
        entry(bar, textvariable=self.search).pack(side="right")
        label(bar, "Search ").pack(side="right")

        cols = ["id"] + FIELDS
        self.table = ttk.Treeview(self, columns=cols, show="headings")
        for c in cols:
            self.table.heading(c, text=c.title()); self.table.column(c, width=50 if c == "id" else 110)
        self.table.pack(fill="both", expand=True, padx=12, pady=8)
        self.status = tk.Label(self, bg=BG, fg=FG, text="AI mode" if API_KEY else "Offline mode"); self.status.pack(anchor="w", padx=10, pady=(0, 6))
        self.refresh()

    def fill(self):
        text = self.request.get().strip()
        if not text:
            return
        self.fill_btn.state(["disabled"])
        self.status.config(text="Reading your request...")
        threading.Thread(target=self.work, args=(text,), daemon=True).start()
        self.after(50, self.poll)

    def work(self, text):  # background thread: never touches the window
        try:
            if API_KEY:
                self.results.put((parse_ai(text), "Filled by AI. Check, then press Book."))
                return
            note = "Filled offline. Check, then press Book."
        except Exception:
            note = "AI unavailable, filled offline. Check, then press Book."
        self.results.put((parse_offline(text), note))

    def poll(self):
        try:
            data, note = self.results.get_nowait()
        except queue.Empty:
            self.after(50, self.poll)
            return
        for f in FIELDS:
            self.vars[f].set(data.get(f, ""))
        self.status.config(text=note)
        self.fill_btn.state(["!disabled"])

    def book(self):
        try:
            self.store.add({f: v.get() for f, v in self.vars.items()})
        except ValueError as e:
            messagebox.showwarning("Cannot book", str(e))
            return
        self.status.config(text="Booked.")
        self.refresh()

    def cancel(self):
        sel = self.table.selection()
        if sel and messagebox.askyesno("Cancel", "Cancel the selected booking(s)?"):
            for item in sel:
                self.store.delete(self.table.item(item)["values"][0])
            self.refresh()

    def export(self):
        path = filedialog.asksaveasfilename(defaultextension=".csv", filetypes=[("CSV", "*.csv")])
        if path:
            with open(path, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f)
                w.writerow(["id"] + FIELDS)
                w.writerows(self.store.rows(self.search.get()))

    def refresh(self):
        self.table.delete(*self.table.get_children())
        for row in self.store.rows(self.search.get()):
            self.table.insert("", "end", values=row)

if __name__ == "__main__":
    App().mainloop()
