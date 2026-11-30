
import json
import streamlit as st
import gspread

from google.oauth2.service_account import Credentials
from datetime import datetime
from zoneinfo import ZoneInfo
from uuid import uuid4


SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets"
]


@st.cache_resource
def connect_database():
    credentials_info = json.loads(
        st.secrets["gcp_service_account"]["credentials_json"]
    )

    credentials = Credentials.from_service_account_info(
        credentials_info,
        scopes=SCOPES
    )

    client = gspread.authorize(credentials)

    spreadsheet_id = st.secrets["database"]["spreadsheet_id"]

    return client.open_by_key(spreadsheet_id)


def get_worksheet(sheet_name):
    database = connect_database()
    return database.worksheet(sheet_name)


@st.cache_data(ttl=30, show_spinner=False)
def read_master_data(sheet_name):
    worksheet = get_worksheet(sheet_name)

    return worksheet.get_all_records(
        value_render_option="UNFORMATTED_VALUE"
    )


def check_connection():
    try:
        database = connect_database()

        worksheets = [
            sheet.title for sheet in database.worksheets()
        ]

        machines = read_master_data("MASTER_MACHINE")

        return {
            "connected": True,
            "total_sheets": len(worksheets),
            "total_machines": len(machines),
            "worksheets": worksheets
        }

    except Exception:
        return {
            "connected": False,
            "message": "Database connection failed."
        }


def save_test_record(machine_id, good_output, reject_output):

    worksheet = get_worksheet("TEST_CONNECTION")

    expected_headers = [
        "test_id",
        "timestamp",
        "machine_id",
        "good_output",
        "reject_output",
        "status"
    ]

    if worksheet.row_values(1) != expected_headers:
        raise ValueError("Invalid test sheet headers")

    machines = read_master_data("MASTER_MACHINE")

    valid_ids = [
        str(row["machine_id"])
        for row in machines
        if row.get("machine_id")
    ]

    if machine_id not in valid_ids:
        raise ValueError("Invalid Machine ID")

    if good_output < 0 or reject_output < 0:
        raise ValueError("Output cannot be negative")

    test_id = "TEST-" + uuid4().hex

    timestamp = datetime.now(
        ZoneInfo("Asia/Jakarta")
    ).strftime("%Y-%m-%d %H:%M:%S")

    record = [
        test_id,
        timestamp,
        machine_id,
        int(good_output),
        int(reject_output),
        "TEST"
    ]

    worksheet.append_row(
        record,
        value_input_option="RAW"
    )

    return test_id
