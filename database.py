
import json
import time
import random
from gspread.utils import numericise_all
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


def retry_read(operation):
    # Retry reads only: never automatically replay a write.
    for attempt in range(4):
        try:
            return operation()
        except gspread.exceptions.APIError as exc:
            if exc.response.status_code != 429 or attempt == 3:
                raise
            time.sleep(min(32, 2 ** attempt * 4 + random.random()))


@st.cache_resource(ttl=60, show_spinner=False)
def worksheet_index():
    return {ws.title: ws for ws in retry_read(
        lambda: connect_database().worksheets()
    )}


def get_worksheet(sheet_name):
    sheets = worksheet_index()
    if sheet_name not in sheets:
        worksheet_index.clear()
        sheets = worksheet_index()
    if sheet_name not in sheets:
        raise ValueError(f"Worksheet not found: {sheet_name}")
    return sheets[sheet_name]


def read_sheet_values(sheet_names):
    names = tuple(sheet_names)
    if not names or len(set(names)) != len(names):
        raise ValueError("Invalid sheet list.")
    ranges = ["'" + name.replace("'", "''") + "'" for name in names]
    response = retry_read(lambda: connect_database().values_batch_get(
        ranges, params={"valueRenderOption": "UNFORMATTED_VALUE"}
    ))
    values = response.get("valueRanges", [])
    if len(values) != len(names):
        raise ValueError("Incomplete batch response.")
    return {name: item.get("values", []) for name, item in zip(names, values)}


def values_to_records(values, sheet_name):
    if not values:
        return []
    headers = values[0]
    if len(set(headers)) != len(headers) or any(not h for h in headers):
        raise ValueError(f"Invalid headers in {sheet_name}")
    records = []
    for row in values[1:]:
        if len(row) > len(headers):
            raise ValueError(f"Unexpected columns in {sheet_name}")
        padded = row + [""] * (len(headers) - len(row))
        records.append(dict(zip(headers, numericise_all(padded))))
    return records


def read_master_batch_fresh(sheet_names):
    return {name: values_to_records(values, name)
            for name, values in read_sheet_values(sheet_names).items()}


@st.cache_data(ttl=30, show_spinner=False)
def read_master_batch(sheet_names):
    return read_master_batch_fresh(sheet_names)


@st.cache_data(ttl=30, show_spinner=False)
def read_master_data(sheet_name):
    return read_master_batch_fresh((sheet_name,))[sheet_name]


def clear_database_cache():
    read_master_data.clear()
    read_master_batch.clear()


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

        worksheet = get_worksheet(sheet_name)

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

    clear_database_cache()
    return record_id

# ==========================================
# PRODUCTION CORRECTION DATABASE
# ==========================================

def get_correction_headers():

    return {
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


def correction_row_data(record, headers):

    import math

    cells = []

    for header in headers:

        if header not in record:
            raise ValueError(
                f"Missing field: {header}"
            )

        value = record[header]

        if value is None:
            value = ""

        if isinstance(value, bool):

            cell = {"boolValue": value}

        elif isinstance(value, (int, float)):

            if not math.isfinite(value):
                raise ValueError(
                    f"Invalid numeric field: {header}"
                )

            cell = {"numberValue": value}

        else:

            cell = {"stringValue": str(value)}

        cells.append({
            "userEnteredValue": cell
        })

    return {"values": cells}


def parse_correction_rows(values, headers, sheet_name):
    if not values or values[0] != headers:
        raise ValueError(f"Invalid headers in {sheet_name}")
    records = []
    for index, row in enumerate(values[1:], start=1):
        if len(row) > len(headers):
            raise ValueError(f"Unexpected columns in {sheet_name}")
        padded = row + [""] * (len(headers) - len(row))
        records.append((index, dict(zip(headers, padded))))
    return records


def read_correction_rows(worksheet, headers):
    values = retry_read(lambda: worksheet.get_all_values(
        value_render_option="UNFORMATTED_VALUE"))
    return parse_correction_rows(values, headers, worksheet.title)


def read_correction_batch(headers):
    values = read_sheet_values(tuple(headers))
    return {name: parse_correction_rows(values[name], fields, name)
            for name, fields in headers.items()}


def correction_signature(records, headers):

    normalized = []

    for record in records:

        row = []

        for header in headers:

            value = record.get(header, "")

            if value is None:
                value = ""

            row.append(value)

        normalized.append(row)

    return sorted(
        normalized,
        key=lambda row: str(row[0])
    )


def correct_production_batch(
    user,
    production_record,
    reject_records,
    loss_records,
    audit_record,
    expected_before
):

    from auth import has_role

    # ======================================
    # ACCESS CONTROL
    # ======================================

    if not has_role(user, ["SUPER_ADMIN"]):
        raise PermissionError("Access denied.")

    actor = str(
        user.get("email") or ""
    ).strip()

    if not actor:
        raise ValueError("User identity not found.")

    database = connect_database()

    headers = get_correction_headers()

    worksheets = {}
    existing = {}

    record_id = str(
        production_record.get("record_id", "")
    ).strip()

    if not record_id:
        raise ValueError("Missing record ID.")

    # ======================================
    # READ FRESH DATABASE
    # ======================================

    for sheet_name, fields in headers.items():

        worksheet = get_worksheet(sheet_name)

        worksheets[sheet_name] = worksheet

        existing[sheet_name] = (
            read_correction_rows(
                worksheet,
                fields
            )
        )

    # ======================================
    # FIND ORIGINAL PRODUCTION RECORD
    # ======================================

    production_matches = [
        (index, row)
        for index, row in existing["PRODUCTION_LOG"]
        if str(
            row.get("record_id", "")
        ).strip() == record_id
    ]

    if len(production_matches) != 1:

        raise ValueError(
            "Missing or duplicate production record."
        )

    production_index, current_production = (
        production_matches[0]
    )

    if current_production.get("status") != "TEST":

        raise ValueError(
            "Only TEST records can be corrected."
        )

    # ======================================
    # FIND CURRENT DETAIL RECORDS
    # ======================================

    current_rejects = [
        (index, row)
        for index, row in existing["REJECT_LOG"]
        if str(
            row.get("record_id", "")
        ).strip() == record_id
    ]

    current_losses = [
        (index, row)
        for index, row in existing["LOSSES_LOG"]
        if str(
            row.get("record_id", "")
        ).strip() == record_id
    ]

    # ======================================
    # STALE DATA PROTECTION
    # ======================================

    comparisons = [
        (
            "PRODUCTION_LOG",
            [current_production],
            [expected_before["production"]]
        ),
        (
            "REJECT_LOG",
            [row for _, row in current_rejects],
            expected_before["rejects"]
        ),
        (
            "LOSSES_LOG",
            [row for _, row in current_losses],
            expected_before["losses"]
        )
    ]

    for sheet_name, current, expected in comparisons:

        if correction_signature(
            current,
            headers[sheet_name]
        ) != correction_signature(
            expected,
            headers[sheet_name]
        ):

            raise ValueError(
                "Record changed since loading. "
                "Refresh before correcting."
            )

    # ======================================
    # PROTECT IMMUTABLE FIELDS
    # ======================================

    immutable_fields = [
        "record_id",
        "production_date",
        "shift",
        "machine_id",
        "product_id",
        "standard_id",
        "segment_no",
        "status",
        "created_by",
        "created_at"
    ]

    for field in immutable_fields:

        if current_production.get(field) != (
            production_record.get(field)
        ):

            raise ValueError(
                f"Cannot modify {field}."
            )

    # ======================================
    # VALIDATE RECORD STRUCTURE
    # ======================================

    new_records = {
        "PRODUCTION_LOG": [production_record],
        "REJECT_LOG": reject_records,
        "LOSSES_LOG": loss_records,
        "AUDIT_LOG": [audit_record]
    }

    for sheet_name, records in new_records.items():

        for record in records:

            correction_row_data(
                record,
                headers[sheet_name]
            )

            if str(
                record.get("record_id", "")
            ).strip() != record_id:

                raise ValueError(
                    f"Record ID mismatch in {sheet_name}."
                )

    # ======================================
    # VALIDATE DETAIL AND AUDIT IDS
    # ======================================

    for sheet_name, id_field in [
        ("REJECT_LOG", "reject_record_id"),
        ("LOSSES_LOG", "loss_record_id"),
        ("AUDIT_LOG", "audit_id")
    ]:

        used_ids = {
            str(row.get(id_field, "")).strip()
            for _, row in existing[sheet_name]
            if (
                sheet_name == "AUDIT_LOG"
                or str(row.get("record_id", "")).strip()
                != record_id
            )
        }

        for record in new_records[sheet_name]:

            ident = str(
                record.get(id_field, "")
            ).strip()

            if not ident or ident in used_ids:
                raise ValueError(
                    f"Missing or duplicate {id_field}."
                )

            used_ids.add(ident)

    # ======================================
    # VALIDATE CORRECTION AUDIT
    # ======================================

    if audit_record.get("action") != "CORRECT_TEST":

        raise ValueError(
            "Invalid correction audit action."
        )

    if audit_record.get("actor") != actor:

        raise ValueError(
            "Correction actor mismatch."
        )

    if audit_record.get("timestamp") != (
        production_record.get("updated_at")
    ):

        raise ValueError(
            "Correction timestamp mismatch."
        )

    before = json.loads(
        audit_record["before_json"]
    )

    after = json.loads(
        audit_record["after_json"]
    )

    if not isinstance(before, dict) or not isinstance(
        after, dict
    ):
        raise ValueError("Invalid audit snapshot.")

    if before != expected_before:
        raise ValueError("Invalid before snapshot.")

    reason = after.get("correction_reason")

    if not isinstance(reason, str) or not reason.strip():

        raise ValueError(
            "Correction reason is required."
        )

    if (
        after.get("production") != production_record
        or after.get("rejects") != reject_records
        or after.get("losses") != loss_records
    ):

        raise ValueError(
            "Correction snapshot mismatch."
        )

    if not before.get("standard_snapshot") or (
        after.get("standard_snapshot")
        != before.get("standard_snapshot")
    ):

        raise ValueError(
            "Historical standard cannot be modified."
        )

    for field in ("kpi", "time_summary"):

        if not isinstance(after.get(field), dict):
            raise ValueError(
                f"Missing correction {field}."
            )

    # ======================================
    # PREPARE ATOMIC BATCH REQUEST
    # ======================================

    requests = []

    # Update original production row

    requests.append({
        "updateCells": {
            "start": {
                "sheetId": worksheets[
                    "PRODUCTION_LOG"
                ].id,
                "rowIndex": production_index,
                "columnIndex": 0
            },
            "rows": [
                correction_row_data(
                    production_record,
                    headers["PRODUCTION_LOG"]
                )
            ],
            "fields": "userEnteredValue"
        }
    })

    # Replace reject and loss details

    detail_groups = [
        ("REJECT_LOG", current_rejects, reject_records),
        ("LOSSES_LOG", current_losses, loss_records)
    ]

    for sheet_name, old_rows, replacement in detail_groups:

        sheet_id = worksheets[sheet_name].id

        # Delete from bottom to top

        for row_index, _ in sorted(
            old_rows,
            key=lambda item: item[0],
            reverse=True
        ):

            requests.append({
                "deleteDimension": {
                    "range": {
                        "sheetId": sheet_id,
                        "dimension": "ROWS",
                        "startIndex": row_index,
                        "endIndex": row_index + 1
                    }
                }
            })

        # Append corrected details

        if replacement:

            requests.append({
                "appendCells": {
                    "sheetId": sheet_id,
                    "rows": [
                        correction_row_data(
                            record,
                            headers[sheet_name]
                        )
                        for record in replacement
                    ],
                    "fields": "userEnteredValue"
                }
            })

    # Append correction audit

    requests.append({
        "appendCells": {
            "sheetId": worksheets["AUDIT_LOG"].id,
            "rows": [
                correction_row_data(
                    audit_record,
                    headers["AUDIT_LOG"]
                )
            ],
            "fields": "userEnteredValue"
        }
    })

    # ======================================
    # EXECUTE ATOMIC CORRECTION
    # ======================================

    database.batch_update({
        "requests": requests
    })

    # Clear cached database records

    clear_database_cache()

    return record_id
