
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


def save_test_record(
    machine_id,
    good_output,
    reject_output
):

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


# ==========================================
# PRODUCTION DATABASE
# ==========================================

def save_production_batch(
    production_record,
    reject_records,
    loss_records,
    audit_record
):

    database = connect_database()

    expected_headers = {

        "PRODUCTION_LOG": [
            "record_id",
            "production_date",
            "shift",
            "machine_id",
            "product_id",
            "standard_id",
            "segment_no",
            "available_min",
            "planned_production_min",
            "good_output_pcs",
            "status",
            "created_by",
            "created_at",
            "updated_at"
        ],

        "REJECT_LOG": [
            "reject_record_id",
            "record_id",
            "reject_id",
            "quantity_pcs",
            "notes"
        ],

        "LOSSES_LOG": [
            "loss_record_id",
            "record_id",
            "sbl_loss_id",
            "ho_loss_id",
            "duration_min",
            "loss_kind",
            "notes"
        ],

        "AUDIT_LOG": [
            "audit_id",
            "record_id",
            "action",
            "actor",
            "timestamp",
            "before_json",
            "after_json"
        ]
    }

    records = {
        "PRODUCTION_LOG": [production_record],
        "REJECT_LOG": reject_records,
        "LOSSES_LOG": loss_records,
        "AUDIT_LOG": [audit_record]
    }

    worksheets = {}

    # ======================================
    # VALIDATE SHEET HEADERS
    # ======================================

    for sheet_name, headers in expected_headers.items():

        worksheet = database.worksheet(sheet_name)

        actual_headers = worksheet.row_values(1)

        if actual_headers != headers:
            raise ValueError(
                f"Invalid headers in {sheet_name}"
            )

        worksheets[sheet_name] = worksheet

    # ======================================
    # VALIDATE RECORD STRUCTURE
    # ======================================

    record_id = str(
        production_record.get("record_id", "")
    ).strip()

    if not record_id:
        raise ValueError("Missing production record ID.")

    for sheet_name, sheet_records in records.items():

        for record in sheet_records:

            missing = [
                header
                for header in expected_headers[sheet_name]
                if header not in record
            ]

            if missing:
                raise ValueError(
                    f"Missing fields in {sheet_name}: "
                    + ", ".join(missing)
                )

            if str(record["record_id"]).strip() != record_id:
                raise ValueError(
                    f"Record ID mismatch in {sheet_name}"
                )

    # ======================================
    # DUPLICATE VALIDATION
    # ======================================

    existing_records = worksheets[
        "PRODUCTION_LOG"
    ].get_all_records()

    duplicate_fields = [
        "production_date",
        "shift",
        "machine_id",
        "segment_no"
    ]

    for row in existing_records:

        if str(row.get("record_id", "")).strip() == record_id:
            raise ValueError("Duplicate record ID.")

        if all(
            str(row.get(field, "")).strip()
            == str(
                production_record.get(field, "")
            ).strip()
            for field in duplicate_fields
        ):
            raise ValueError(
                "Duplicate production record."
            )

    # ======================================
    # PREPARE BATCH REQUEST
    # ======================================

    requests = []

    for sheet_name, sheet_records in records.items():

        if not sheet_records:
            continue

        headers = expected_headers[sheet_name]

        rows = []

        for record in sheet_records:

            cells = []

            for header in headers:

                value = record.get(header, "")

                if value is None:
                    value = ""

                if isinstance(value, bool):

                    cell = {
                        "boolValue": value
                    }

                elif isinstance(value, (int, float)):

                    cell = {
                        "numberValue": value
                    }

                else:

                    cell = {
                        "stringValue": str(value)
                    }

                cells.append({
                    "userEnteredValue": cell
                })

            rows.append({
                "values": cells
            })

        requests.append({
            "appendCells": {
                "sheetId": worksheets[sheet_name].id,
                "rows": rows,
                "fields": "userEnteredValue"
            }
        })

    # ======================================
    # EXECUTE DATABASE TRANSACTION
    # ======================================

    database.batch_update({
        "requests": requests
    })

    return record_id
