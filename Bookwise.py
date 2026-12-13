import streamlit as st
import pandas as pd
from datetime import datetime

st.set_page_config(page_title="BookWise", page_icon="📅")
st.title("📅 BookWise - Appointment Booking")

# ---------- DATA STORAGE ----------
# This is our simple database - it stays in memory
if "doctors" not in st.session_state:
    st.session_state.doctors = ["Dr. Ali", "Dr. Sana"]

if "services" not in st.session_state:
    st.session_state.services = [
        {"doctor": "Dr. Ali", "service": "General Checkup", "price": 500},
        {"doctor": "Dr. Sana", "service": "Eye Checkup", "price": 800},
    ]

if "bookings" not in st.session_state:
    st.session_state.bookings = []

# ---------- SIDEBAR - MENU ----------
menu = st.sidebar.radio("Go To:", ["📋 Book Appointment", "🔐 Admin Panel / Back-End"])

# ==================================================
# 1. FRONT-END - FOR CLIENT
# ==================================================
if menu == "📋 Book Appointment":
    st.header("Book Your Appointment")

    name = st.text_input("Your Name")
    phone = st.text_input("Phone Number")

    # Doctor select
    doctor = st.selectbox("Select Doctor", st.session_state.doctors)

    # Show only services of that doctor
    doctor_services = [s for s in st.session_state.services if s["doctor"] == doctor]
    if doctor_services:
        service_names = [f"{s['service']} - {s['price']} Rs" for s in doctor_services]
        selected_service = st.selectbox("Select Service", service_names)
    else:
        st.warning("No service for this doctor yet.")
        selected_service = None

    date = st.date_input("Select Date")
    time = st.time_input("Select Time")

    if st.button("Book Appointment"):
        if name and phone and selected_service:
            new_booking = {
                "Name": name,
                "Phone": phone,
                "Doctor": doctor,
                "Service": selected_service,
                "Date": str(date),
                "Time": str(time),
                "Status": "Confirmed"
            }
            st.session_state.bookings.append(new_booking)
            st.success(f"Done {name}! Your appointment with {doctor} is booked.")
        else:
            st.error("Please fill Name and Phone.")

    # Show bookings to client
    st.subheader("My Bookings")
    if st.session_state.bookings:
        st.table(pd.DataFrame(st.session_state.bookings))
    else:
        st.info("No bookings yet.")

# ==================================================
# 2. BACK-END - FOR DOCTOR / ADMIN
# ==================================================
else:
    st.header("🔐 Admin Panel - Back-End")
    st.write("Only Doctor / Admin can see this.")

    password = st.text_input("Enter Admin Password", type="password")

    if password == "admin123":
        st.success("Welcome Admin!")

        tab1, tab2, tab3 = st.tabs(["➕ Add Doctor", "➕ Add Service", "📋 All Bookings"])

        # TAB 1 - ADD DOCTOR
        with tab1:
            st.subheader("Add New Doctor")
            new_doctor = st.text_input("Doctor Name")
            if st.button("Add Doctor"):
                if new_doctor:
                    st.session_state.doctors.append(new_doctor)
                    st.success(f"{new_doctor} added!")
                else:
                    st.error("Write doctor name first")

            st.write("Current Doctors:", st.session_state.doctors)

        # TAB 2 - ADD SERVICE
        with tab2:
            st.subheader("Add New Service")
            doc_for_service = st.selectbox("Select Doctor for Service", st.session_state.doctors)
            service_name = st.text_input("Service Name - e.g. Dental Checkup")
            price = st.number_input("Price in Rs", min_value=0, step=100)

            if st.button("Add Service"):
                if service_name:
                    st.session_state.services.append({"doctor": doc_for_service, "service": service_name, "price": price})
                    st.success(f"Service {service_name} added for {doc_for_service}")
                else:
                    st.error("Write service name first")

            st.subheader("All Services")
            st.table(pd.DataFrame(st.session_state.services))

        # TAB 3 - SEE ALL BOOKINGS
        with tab3:
            st.subheader("All Client Bookings")
            if st.session_state.bookings:
                st.table(pd.DataFrame(st.session_state.bookings))
                if st.button("Clear All Bookings"):
                    st.session_state.bookings = []
                    st.success("All bookings cleared")
            else:
                st.info("No bookings yet.")

    elif password == "":
        st.info("Please enter password to open Back-End. Password is: admin123")
    else:
        st.error("Wrong Password!")
