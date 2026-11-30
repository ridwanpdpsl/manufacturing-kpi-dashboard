
import json
import streamlit as st
import gspread

from google.oauth2.service_account import Credentials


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


def read_master_data(sheet_name):
    worksheet = get_worksheet(sheet_name)
    return worksheet.get_all_records()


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
