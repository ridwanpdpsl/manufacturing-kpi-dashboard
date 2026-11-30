
import streamlit as st

from database import (
    check_connection,
    read_master_data,
    save_test_record
)


def show_connection_test():

    st.header("PDPSOLO Database Connection")

    st.caption("Google Sheets Database Integration Test")

    # READ TEST
    st.subheader("1. Database Read Test")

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

            with st.expander("Available Worksheets"):
                for sheet in result["worksheets"]:
                    st.write(f"OK - {sheet}")

        else:
            st.error("Database connection failed.")

    st.divider()

    # WRITE TEST
    st.subheader("2. Database Write Test")

    st.info(
        "Test data will only be saved "
        "to TEST_CONNECTION."
    )

    try:
        machines = read_master_data("MASTER_MACHINE")

        machine_ids = [
            str(row["machine_id"])
            for row in machines
            if row.get("machine_id")
        ]

    except Exception:
        st.error("Unable to load machine master data.")
        return

    if not machine_ids:
        st.warning("No registered machines found.")
        return

    with st.form("database_write_test"):

        machine_id = st.selectbox(
            "Machine ID",
            machine_ids
        )

        col1, col2 = st.columns(2)

        good_output = col1.number_input(
            "Good Output (pcs)",
            min_value=0,
            value=10000,
            step=1
        )

        reject_output = col2.number_input(
            "Reject Output (pcs)",
            min_value=0,
            value=100,
            step=1
        )

        submitted = st.form_submit_button(
            "Test Save to Database"
        )

    if submitted:

        try:
            with st.spinner("Saving test data..."):

                test_id = save_test_record(
                    machine_id,
                    good_output,
                    reject_output
                )

            st.success("Test data saved successfully!")

            st.write("Test ID:", test_id)

            st.metric(
                "Total Output",
                good_output + reject_output
            )

        except Exception:
            st.error(
                "Write test failed. Check TEST_CONNECTION "
                "and spreadsheet permissions before retrying."
            )
