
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
