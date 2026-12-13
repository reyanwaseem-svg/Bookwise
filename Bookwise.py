import streamlit as st
import pandas as pd
from datetime import datetime

st.set_page_config(page_title="BookWise", page_icon="📅")
st.title("📅 BookWise - Appointment Booking")

# ---------- DATA STORAGE ----------
if "professionals" not in st.session_state:
    st.session_state.professionals = [
        {"name": "Dr. Ali", "category": "Doctor", "phone": "03001234567", "experience": "10 Years", "qualification": "MBBS", "fees": 500, "location": "Lahore", "timing": "10 AM - 5 PM"},
        {"name": "Pilot Ahmed", "category": "Pilot", "phone": "03007654321", "experience": "8 Years", "qualification": "CPL License", "fees": 5000, "location": "Karachi", "timing": "9 AM - 3 PM"},
    ]

if "services" not in st.session_state:
    st.session_state.services = [
        {"professional": "Dr. Ali", "service": "General Checkup", "price": 500, "duration": "30 Min"},
        {"professional": "Pilot Ahmed", "service": "Flying Lesson", "price": 5000, "duration": "60 Min"},
    ]

if "bookings" not in st.session_state:
    st.session_state.bookings = []

if "categories" not in st.session_state:
    st.session_state.categories = ["Doctor", "Pilot", "Teacher", "Barber", "Lawyer", "Other"]

# ---------- SIDEBAR ----------
menu = st.sidebar.radio("Go To:", ["📋 Book Appointment", "🔐 Admin Panel / Back-End"])

# ==================================================
# 1. FRONT-END - FOR CLIENT
# ==================================================
if menu == "📋 Book Appointment":
    st.header("Book Your Appointment")

    # --- CLIENT ALL FIELDS ---
    name = st.text_input("Your Full Name")
    phone = st.text_input("Your Phone Number")
    age = st.text_input("Your Age")
    address = st.text_input("Your Address / City")
    notes = st.text_area("Your Problem / Notes - e.g. Fever, Hair Cut")

    # --- SELECT CATEGORY ---
    category = st.selectbox("Select Category", st.session_state.categories)

    # --- SELECT PROFESSIONAL ---
    filtered_pros = [p for p in st.session_state.professionals if p["category"] == category]
    if filtered_pros:
        pro_names = [p["name"] for p in filtered_pros]
        professional = st.selectbox("Select Professional", pro_names)

        # Show full details of selected professional - All Fields
        selected_pro_data = [p for p in filtered_pros if p["name"] == professional][0]
        st.info(f"📞 Phone: {selected_pro_data['phone']} | 🎓 Qualification: {selected_pro_data['qualification']} | ⭐ Experience: {selected_pro_data['experience']} | 📍 Location: {selected_pro_data['location']} | 🕒 Timing: {selected_pro_data['timing']} | 💰 Fees: {selected_pro_data['fees']} Rs")
    else:
        st.warning(f"No {category} available yet.")
        professional = None
        selected_pro_data = None

    # --- SELECT SERVICE ---
    if professional:
       pro_services = [s for s in st.session_state.services if s.get("professional", s.get("doctor")) == professional]
        if pro_services:
            service_names = [f"{s['service']} - {s['price']} Rs - {s['duration']}" for s in pro_services]
            selected_service = st.selectbox("Select Service", service_names)
        else:
            st.warning("No service for this professional yet.")
            selected_service = None
    else:
        selected_service = None

    date = st.date_input("Select Date")
    time = st.time_input("Select Time")

    if st.button("Book Appointment"):
        if name and phone and professional and selected_service:
            new_booking = {
                "Name": name,
                "Phone": phone,
                "Age": age,
                "Address": address,
                "Notes": notes,
                "Category": category,
                "Professional": professional,
                "Service": selected_service,
                "Date": str(date),
                "Time": str(time),
                "Status": "Confirmed"
            }
            st.session_state.bookings.append(new_booking)
            st.success(f"Done {name}! Your appointment with {professional} is booked.")
        else:
            st.error("Please fill Name and Phone.")

    st.subheader("My Bookings")
    if st.session_state.bookings:
        st.table(pd.DataFrame(st.session_state.bookings))
    else:
        st.info("No bookings yet.")

# ==================================================
# 2. BACK-END - FOR ADMIN
# ==================================================
else:
    st.header("🔐 Admin Panel - Back-End")
    password = st.text_input("Enter Admin Password", type="password")

    if password == "admin123":
        st.success("Welcome Admin!")
        tab1, tab2, tab3, tab4 = st.tabs(["Add Category", "Add Professional - All Fields", "Add Service", "All Bookings"])

        # TAB 1 - CATEGORY
        with tab1:
            st.subheader("Add New Category")
            new_category = st.text_input("Category Name - e.g. Doctor, Pilot")
            if st.button("Add Category"):
                if new_category:
                    if new_category not in st.session_state.categories:
                        st.session_state.categories.append(new_category)
                        st.success(f"{new_category} added!")
                    else:
                        st.error("Already exists.")
                else:
                    st.error("Write category name first")
            st.write("Current Categories:", st.session_state.categories)

        # TAB 2 - PROFESSIONAL - ALL FIELDS
        with tab2:
            st.subheader("Add New Professional - All Fields")
            pro_category = st.selectbox("Category", st.session_state.categories)
            pro_name = st.text_input("Full Name - e.g. Dr. Ahmed")
            pro_phone = st.text_input("Phone Number")
            pro_exp = st.text_input("Experience - e.g. 5 Years")
            pro_qual = st.text_input("Qualification - e.g. MBBS, CPL, MA")
            pro_fees = st.number_input("Fees in Rs", min_value=0, step=100)
            pro_location = st.text_input("Location / City - e.g. Lahore")
            pro_timing = st.text_input("Timing - e.g. 10 AM - 5 PM")

            if st.button("Add Professional"):
                if pro_name:
                    st.session_state.professionals.append({
                        "name": pro_name,
                        "category": pro_category,
                        "phone": pro_phone,
                        "experience": pro_exp,
                        "qualification": pro_qual,
                        "fees": pro_fees,
                        "location": pro_location,
                        "timing": pro_timing
                    })
                    st.success(f"{pro_name} added with all fields!")
                else:
                    st.error("Write professional name first")

            st.subheader("All Professionals - All Fields")
            st.table(pd.DataFrame(st.session_state.professionals))

            if st.session_state.professionals:
                pro_to_delete = st.selectbox("Select Professional to Delete", [p["name"] for p in st.session_state.professionals])
                if st.button("Delete Professional"):
                    st.session_state.professionals = [p for p in st.session_state.professionals if p["name"] != pro_to_delete]
                    st.success("Deleted!")

        # TAB 3 - SERVICE
        with tab3:
            st.subheader("Add New Service")
            all_pro_names = [p["name"] for p in st.session_state.professionals]
            pro_for_service = st.selectbox("Select Professional", all_pro_names)
            service_name = st.text_input("Service Name")
            price = st.number_input("Price in Rs", min_value=0, step=100)
            duration = st.text_input("Duration - e.g. 30 Min, 60 Min")

            if st.button("Add Service"):
                if service_name:
                    st.session_state.services.append({"professional": pro_for_service, "service": service_name, "price": price, "duration": duration})
                    st.success(f"Service {service_name} added!")
                else:
                    st.error("Write service name first")

            st.subheader("All Services")
            st.table(pd.DataFrame(st.session_state.services))

        # TAB 4 - BOOKINGS
        with tab4:
            st.subheader("All Client Bookings - All Fields")
            if st.session_state.bookings:
                st.table(pd.DataFrame(st.session_state.bookings))
                if st.button("Clear All Bookings"):
                    st.session_state.bookings = []
                    st.success("Cleared!")
            else:
                st.info("No bookings yet.")

    elif password == "":
        st.info("Password is: admin123")
    else:
        st.error("Wrong Password!")
