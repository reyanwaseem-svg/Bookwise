import streamlit as st
import pandas as pd
from datetime import datetime

st.set_page_config(page_title="BookWise", page_icon="📅")
st.title("📅 BookWise - Appointment Booking")

# ---------- DATA STORAGE ----------
if "professionals" not in st.session_state:
    st.session_state.professionals = [
        {"name": "Dr. Ali", "category": "Doctor"},
        {"name": "Dr. Sana", "category": "Doctor"},
        {"name": "Pilot Ahmed", "category": "Pilot"},
        {"name": "Sir Bilal", "category": "Teacher"},
    ]

if "services" not in st.session_state:
    st.session_state.services = [
        {"professional": "Dr. Ali", "service": "General Checkup", "price": 500},
        {"professional": "Dr. Sana", "service": "Eye Checkup", "price": 800},
        {"professional": "Pilot Ahmed", "service": "Flying Lesson", "price": 5000},
        {"professional": "Sir Bilal", "service": "Math Class", "price": 1000},
    ]

if "bookings" not in st.session_state:
    st.session_state.bookings = []

if "categories" not in st.session_state:
    st.session_state.categories = ["Doctor", "Pilot", "Teacher", "Barber", "Lawyer", "Other"]

# ---------- SIDEBAR - MENU ----------
menu = st.sidebar.radio("Go To:", ["📋 Book Appointment", "🔐 Admin Panel / Back-End"])

# ==================================================
# 1. FRONT-END - FOR CLIENT
# ==================================================
if menu == "📋 Book Appointment":
    st.header("Book Your Appointment")

    name = st.text_input("Your Name")
    phone = st.text_input("Phone Number")

    # Step 1 - Select Category - Doctor, Pilot, etc.
    category = st.selectbox("Select Category", st.session_state.categories)

    # Step 2 - Select Professional - Filter by Category
    filtered_pros = [p for p in st.session_state.professionals if p["category"] == category]
    if filtered_pros:
        pro_names = [p["name"] for p in filtered_pros]
        professional = st.selectbox("Select Professional", pro_names)
    else:
        st.warning(f"No {category} available yet. Please ask admin to add one.")
        professional = None

    # Step 3 - Select Service - Filter by Professional
    if professional:
        pro_services = [s for s in st.session_state.services if s["professional"] == professional]
        if pro_services:
            service_names = [f"{s['service']} - {s['price']} Rs" for s in pro_services]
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

    # Show bookings to client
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
    st.write("Only Admin can see this.")

    password = st.text_input("Enter Admin Password", type="password")

    if password == "admin123":
        st.success("Welcome Admin!")

        tab1, tab2, tab3, tab4 = st.tabs(["Add Category", "Add Professional", "Add Service", "All Bookings"])

        # TAB 1 - ADD CATEGORY
        with tab1:
            st.subheader("Add New Category")
            st.write("Example: Doctor, Pilot, Teacher, Barber, Lawyer")
            new_category = st.text_input("Category Name")
            if st.button("Add Category"):
                if new_category:
                    if new_category not in st.session_state.categories:
                        st.session_state.categories.append(new_category)
                        st.success(f"{new_category} added!")
                    else:
                        st.error("This category already exists.")
                else:
                    st.error("Write category name first")
            st.write("Current Categories:", st.session_state.categories)

        # TAB 2 - ADD PROFESSIONAL
        with tab2:
            st.subheader("Add New Professional")
            pro_category = st.selectbox("Select Category for Professional", st.session_state.categories)
            new_pro = st.text_input("Professional Name - e.g. Dr. Ahmed, Pilot Ali")
            if st.button("Add Professional"):
                if new_pro:
                    st.session_state.professionals.append({"name": new_pro, "category": pro_category})
                    st.success(f"{new_pro} added in {pro_category}!")
                else:
                    st.error("Write professional name first")

            st.subheader("All Professionals")
            st.table(pd.DataFrame(st.session_state.professionals))

            # Delete Professional
            if st.session_state.professionals:
                pro_to_delete = st.selectbox("Select Professional to Delete", [p["name"] for p in st.session_state.professionals])
                if st.button("Delete Professional"):
                    st.session_state.professionals = [p for p in st.session_state.professionals if p["name"] != pro_to_delete]
                    st.success("Professional deleted!")

        # TAB 3 - ADD SERVICE
        with tab3:
            st.subheader("Add New Service")
            all_pro_names = [p["name"] for p in st.session_state.professionals]
            pro_for_service = st.selectbox("Select Professional for Service", all_pro_names)
            service_name = st.text_input("Service Name - e.g. Dental Checkup, Flying Lesson")
            price = st.number_input("Price in Rs", min_value=0, step=100)

            if st.button("Add Service"):
                if service_name:
                    st.session_state.services.append({"professional": pro_for_service, "service": service_name, "price": price})
                    st.success(f"Service {service_name} added for {pro_for_service}")
                else:
                    st.error("Write service name first")

            st.subheader("All Services")
            st.table(pd.DataFrame(st.session_state.services))

        # TAB 4 - SEE ALL BOOKINGS
        with tab4:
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
