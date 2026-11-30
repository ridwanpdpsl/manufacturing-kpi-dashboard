
import streamlit as st
from database import check_connection


def show_connection_test():

    st.header("PDPSOLO Database Connection")

    st.caption(
        "Google Sheets Database Integration Test"
    )

    if st.button("Test Database Connection"):

        with st.spinner("Connecting to database..."):
            result = check_connection()

        if result["connected"]:

            st.success("Database connected successfully!")

            col1, col2 = st.columns(2)

            col1.metric(
                "Database Sheets",
                result["total_sheets"]
            )

            col2.metric(
                "Registered Machines",
                result["total_machines"]
            )

            st.subheader("Available Worksheets")

            for sheet in result["worksheets"]:
                st.write(f"OK - {sheet}")

        else:
            st.error("Database connection failed.")

            st.warning(
                "Please check Streamlit Secrets, "
                "Spreadsheet ID and Service Account access."
            )
