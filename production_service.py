
import math
import json

from datetime import datetime, date
from zoneinfo import ZoneInfo
from uuid import uuid4

from database import (
    read_master_data,
    get_worksheet,
    save_production_batch
)

from auth import has_role

from shared_category_service import (
    get_machine_reject_categories,
    get_global_loss_categories
)


# ==========================================
# ACCESS CONTROL
# ==========================================

def require_production_access(user):

    if not has_role(user, ["SUPER_ADMIN"]):
        raise PermissionError("Access denied.")


# ==========================================
# MASTER DATA
# ==========================================

def is_valid_status(row):

    status = str(
        row.get("status", "")
    ).strip().upper()

    return status in ("ACTIVE", "DRAFT")



def load_production_masters(user, fresh=False):

    require_production_access(user)

    sheet_names = {
        "machines": "MASTER_MACHINE",
        "machine_groups": "MASTER_MACHINE_GROUP",
        "products": "MASTER_PRODUCT",
        "standards": "MASTER_STANDARD",
        "rejects": "MASTER_REJECT",
        "reject_groups": "MASTER_REJECT_GROUP",
        "losses": "MASTER_LOSSES"
    }

    masters = {}

    for key, sheet_name in sheet_names.items():

        if fresh:

            rows = get_worksheet(
                sheet_name
            ).get_all_records(
                value_render_option="UNFORMATTED_VALUE"
            )

        else:

            rows = read_master_data(sheet_name)

        masters[key] = [
            row for row in rows
            if is_valid_status(row)
        ]

    return masters


    require_production_access(user)

    sheet_names = {
        "machines": "MASTER_MACHINE",
        "products": "MASTER_PRODUCT",
        "standards": "MASTER_STANDARD",
        "rejects": "MASTER_REJECT",
        "losses": "MASTER_LOSSES"
    }

    masters = {}

    for key, sheet_name in sheet_names.items():

        if fresh:

            rows = get_worksheet(
                sheet_name
            ).get_all_records(
                value_render_option="UNFORMATTED_VALUE"
            )

        else:

            rows = read_master_data(sheet_name)

        masters[key] = [
            row for row in rows
            if is_valid_status(row)
        ]

    return masters


def get_machine_standards(masters, machine_id):

    return [
        row for row in masters["standards"]
        if str(row.get("machine_id", "")).strip()
        == str(machine_id).strip()
        and is_valid_status(row)
    ]



def get_reject_categories(masters, machine_id):

    return get_machine_reject_categories(
        masters,
        machine_id
    )



def get_loss_categories(masters, time_class):

    return get_global_loss_categories(
        masters,
        time_class
    )


# ==========================================
# NUMERIC VALIDATION
# ==========================================

def validate_number(value, name, integer=False):

    if isinstance(value, bool):
        raise ValueError(f"Invalid {name}.")

    try:
        number = float(value)

    except (ValueError, TypeError, OverflowError):
        raise ValueError(f"Invalid {name}.")

    if not math.isfinite(number):
        raise ValueError(f"Invalid {name}.")

    if number < 0:
        raise ValueError(
            f"{name} cannot be negative."
        )

    if integer:

        if number != int(number):
            raise ValueError(
                f"{name} must be an integer."
            )

        return int(number)

    return number


# ==========================================
# PRODUCTION TIME CALCULATION
# ==========================================

def calculate_production_time(
    available_min,
    planned_losses,
    unplanned_losses
):

    available_min = validate_number(
        available_min,
        "Available time"
    )

    total_planned = sum(
        validate_number(v, "Planned loss")
        for v in planned_losses
    )

    total_unplanned = sum(
        validate_number(v, "Unplanned loss")
        for v in unplanned_losses
    )

    planned_min = available_min - total_planned

    running_min = planned_min - total_unplanned

    if planned_min < 0:

        raise ValueError(
            "Planned losses exceed available time."
        )

    if running_min < 0:

        raise ValueError(
            "Unplanned losses exceed planned time."
        )

    return {
        "available_min": available_min,
        "planned_min": planned_min,
        "running_min": running_min,
        "planned_losses": total_planned,
        "unplanned_losses": total_unplanned
    }


# ==========================================
# KPI CALCULATION
# ==========================================

def calculate_kpi(
    available_min,
    planned_min,
    downtime_min,
    good_output,
    reject_output,
    cycle_time,
    cavity
):

    available_min = validate_number(
        available_min, "Available time"
    )

    planned_min = validate_number(
        planned_min, "Planned time"
    )

    downtime_min = validate_number(
        downtime_min, "Downtime"
    )

    good_output = validate_number(
        good_output, "Good output", integer=True
    )

    reject_output = validate_number(
        reject_output, "Reject output", integer=True
    )

    cycle_time = validate_number(
        cycle_time, "Cycle time"
    )

    cavity = validate_number(
        cavity, "Cavity", integer=True
    )

    if planned_min > available_min:

        raise ValueError(
            "Planned time exceeds available time."
        )

    if downtime_min > planned_min:

        raise ValueError(
            "Downtime exceeds planned time."
        )

    if cycle_time <= 0 or cavity <= 0:

        raise ValueError("Invalid HO standard.")

    running_min = planned_min - downtime_min

    total_output = good_output + reject_output

    if running_min == 0 and total_output > 0:

        raise ValueError(
            "Output exists without running time."
        )

    ideal_rate = 60 * cavity / cycle_time

    planned_capacity = planned_min * ideal_rate

    availability = (
        running_min / planned_min
        if planned_min > 0 else None
    )

    performance = (
        total_output / (running_min * ideal_rate)
        if running_min > 0 else None
    )

    quality = (
        good_output / total_output
        if total_output > 0 else None
    )

    oee = (
        good_output / planned_capacity
        if planned_capacity > 0 else None
    )

    reject_rate = (
        reject_output / total_output
        if total_output > 0 else None
    )

    downtime_rate = (
        downtime_min / planned_min
        if planned_min > 0 else None
    )

    utilization = (
        planned_min / available_min
        if available_min > 0 else None
    )

    warnings = []

    if performance is not None and performance > 1:

        warnings.append(
            "Performance exceeds 100%."
        )

    if oee is not None and oee > 1:

        warnings.append(
            "OEE exceeds 100%."
        )

    return {
        "running_min": running_min,
        "total_output": total_output,
        "planned_capacity": planned_capacity,
        "availability": availability,
        "performance": performance,
        "quality": quality,
        "oee": oee,
        "reject_rate": reject_rate,
        "downtime_rate": downtime_rate,
        "utilization": utilization,
        "warnings": warnings
    }


# ==========================================
# MASTER RECORD VALIDATION
# ==========================================

def find_master_record(rows, field, value):

    matches = [
        row for row in rows
        if str(row.get(field, "")).strip()
        == str(value).strip()
    ]

    if len(matches) != 1:

        raise ValueError(
            f"Missing or duplicate {field}: {value}"
        )

    return matches[0]


# ==========================================
# SAVE PRODUCTION RECORD
# ==========================================

def save_production_record(
    user,
    production_date,
    shift,
    machine_id,
    product_id,
    standard_id,
    segment_no,
    available_min,
    good_output,
    reject_records,
    loss_records
):

    require_production_access(user)

    # Read the latest master data before saving

    masters = load_production_masters(
        user,
        fresh=True
    )

    # ======================================
    # VALIDATE PRODUCTION IDENTITY
    # ======================================

    try:

        production_date = date.fromisoformat(
            str(production_date)
        ).isoformat()

    except (ValueError, TypeError):

        raise ValueError("Invalid production date.")

    shift = validate_number(
        shift, "Shift", integer=True
    )

    if shift not in (1, 2, 3):

        raise ValueError("Invalid shift.")

    segment_no = validate_number(
        segment_no,
        "Segment number",
        integer=True
    )

    if segment_no < 1:

        raise ValueError("Invalid segment number.")

    machine_id = str(machine_id).strip()
    product_id = str(product_id).strip()
    standard_id = str(standard_id).strip()

    find_master_record(
        masters["machines"],
        "machine_id",
        machine_id
    )

    find_master_record(
        masters["products"],
        "product_id",
        product_id
    )

    standard = find_master_record(
        masters["standards"],
        "standard_id",
        standard_id
    )

    if str(
        standard.get("machine_id", "")
    ).strip() != machine_id:

        raise ValueError(
            "Standard does not match machine."
        )

    if str(
        standard.get("product_id", "")
    ).strip() != product_id:

        raise ValueError(
            "Standard does not match product."
        )

    cycle_time = validate_number(
        standard.get("ho_ct_s"),
        "HO cycle time"
    )

    cavity = validate_number(
        standard.get("ho_cavity"),
        "HO cavity",
        integer=True
    )

    available_min = validate_number(
        available_min,
        "Available time"
    )

    if available_min <= 0:

        raise ValueError(
            "Available time must be greater than zero."
        )

    good_output = validate_number(
        good_output,
        "Good output",
        integer=True
    )

    # ======================================
    # GENERATE RECORD ID
    # ======================================

    record_id = "PRD-" + uuid4().hex

    timestamp = datetime.now(
        ZoneInfo("Asia/Jakarta")
    ).isoformat(timespec="seconds")

    actor = str(
        user.get("email") or ""
    ).strip()

    if not actor:

        raise ValueError(
            "User identity not found."
        )

    # ======================================
    # VALIDATE REJECT RECORDS
    # ======================================

    valid_rejects = get_reject_categories(
        masters,
        machine_id
    )

    final_rejects = []

    used_reject_ids = set()

    reject_output = 0

    for row in reject_records:

        reject_id = str(
            row.get("reject_id", "")
        ).strip()

        find_master_record(
            valid_rejects,
            "reject_id",
            reject_id
        )

        if reject_id in used_reject_ids:

            raise ValueError(
                f"Duplicate reject category: {reject_id}"
            )

        used_reject_ids.add(reject_id)

        quantity = validate_number(
            row.get("quantity_pcs"),
            "Reject quantity",
            integer=True
        )

        if quantity == 0:
            continue

        reject_output += quantity

        final_rejects.append({
            "reject_record_id": "REJ-" + uuid4().hex,
            "record_id": record_id,
            "reject_id": reject_id,
            "quantity_pcs": quantity,
            "notes": str(row.get("notes", ""))
        })

    # ======================================
    # VALIDATE PRODUCTION LOSSES
    # ======================================

    planned_categories = get_loss_categories(
        masters,
        "PLANNED"
    )

    unplanned_categories = get_loss_categories(
        masters,
        "UNPLANNED"
    )

    final_losses = []

    planned_losses = []

    unplanned_losses = []

    used_loss_ids = set()

    for row in loss_records:

        loss_id = str(
            row.get("ho_loss_id", "")
        ).strip()

        loss_kind = str(
            row.get("loss_kind", "")
        ).strip().upper()

        if loss_id in used_loss_ids:

            raise ValueError(
                f"Duplicate loss category: {loss_id}"
            )

        used_loss_ids.add(loss_id)

        if loss_kind == "PLANNED":

            valid_losses = planned_categories

        elif loss_kind == "UNPLANNED":

            valid_losses = unplanned_categories

        else:

            raise ValueError(
                "Invalid loss classification."
            )

        find_master_record(
            valid_losses,
            "loss_id",
            loss_id
        )

        duration = validate_number(
            row.get("duration_min"),
            "Loss duration"
        )

        if duration == 0:
            continue

        if loss_kind == "PLANNED":

            planned_losses.append(duration)

        else:

            unplanned_losses.append(duration)

        final_losses.append({
            "loss_record_id": "LOS-" + uuid4().hex,
            "record_id": record_id,
            "sbl_loss_id": "",
            "ho_loss_id": loss_id,
            "duration_min": duration,
            "loss_kind": loss_kind,
            "notes": str(row.get("notes", ""))
        })

    # ======================================
    # RECALCULATE PRODUCTION TIME
    # ======================================

    time_summary = calculate_production_time(
        available_min,
        planned_losses,
        unplanned_losses
    )

    planned_min = time_summary["planned_min"]

    downtime_min = time_summary["unplanned_losses"]

    # ======================================
    # RECALCULATE KPI
    # ======================================

    kpi = calculate_kpi(
        available_min=available_min,
        planned_min=planned_min,
        downtime_min=downtime_min,
        good_output=good_output,
        reject_output=reject_output,
        cycle_time=cycle_time,
        cavity=cavity
    )

    # ======================================
    # PREPARE PRODUCTION LOG
    # ======================================

    production_record = {
        "record_id": record_id,
        "production_date": production_date,
        "shift": shift,
        "machine_id": machine_id,
        "product_id": product_id,
        "standard_id": standard_id,
        "segment_no": segment_no,
        "available_min": available_min,
        "planned_production_min": planned_min,
        "good_output_pcs": good_output,
        "status": "TEST",
        "created_by": actor,
        "created_at": timestamp,
        "updated_at": timestamp
    }

    # ======================================
    # PREPARE AUDIT LOG
    # ======================================

    audit_data = {
        "production": production_record,
        "rejects": final_rejects,
        "losses": final_losses,
        "time_summary": time_summary,
        "kpi": kpi,
        "standard_snapshot": {
            "standard_id": standard_id,
            "cycle_time": cycle_time,
            "cavity": cavity,
            "ho_oee_target": standard.get(
                "ho_oee_target"
            )
        }
    }

    audit_record = {
        "audit_id": "AUD-" + uuid4().hex,
        "record_id": record_id,
        "action": "CREATE_TEST",
        "actor": actor,
        "timestamp": timestamp,
        "before_json": "",
        "after_json": json.dumps(
            audit_data,
            ensure_ascii=False,
            default=str,
            allow_nan=False
        )
    }

    # ======================================
    # SAVE TO GOOGLE SHEETS
    # ======================================

    saved_id = save_production_batch(
        production_record=production_record,
        reject_records=final_rejects,
        loss_records=final_losses,
        audit_record=audit_record
    )

    return {
        "record_id": saved_id,
        "status": "TEST",
        "kpi": kpi,
        "time_summary": time_summary
    }
