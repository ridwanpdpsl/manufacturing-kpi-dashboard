
import json

from audit_service import validate_snapshot, get_authorized_snapshot

from copy import deepcopy
from datetime import datetime
from zoneinfo import ZoneInfo
from uuid import uuid4

from database import (
    get_worksheet,
    get_correction_headers,
    read_correction_rows,
    correction_signature
)

from production_service import (
    require_production_access,
    validate_number,
    calculate_production_time,
    calculate_kpi,
    load_production_masters,
    get_reject_categories,
    get_loss_categories,
    find_master_record
)


# ==========================================
# CORRECTION ACCESS
# ==========================================

def require_correction_access(user):

    require_production_access(user)

    actor = str(
        user.get("email") or ""
    ).strip()

    if not actor:
        raise ValueError(
            "User identity not found."
        )

    return actor


# ==========================================
# LOAD CORRECTION SOURCE
# ==========================================

def load_correction_source(user, record_id):

    require_correction_access(user)

    record_id = str(record_id).strip()

    if not record_id:
        raise ValueError("Missing record ID.")

    headers = get_correction_headers()

    records = {}

    for sheet_name, fields in headers.items():

        worksheet = get_worksheet(sheet_name)

        rows = read_correction_rows(
            worksheet,
            fields
        )

        records[sheet_name] = [
            row for _, row in rows
            if str(
                row.get("record_id", "")
            ).strip() == record_id
        ]

    if len(records["PRODUCTION_LOG"]) != 1:
        raise ValueError(
            "Missing or duplicate production record."
        )

    production = records["PRODUCTION_LOG"][0]

    if production.get("status") != "TEST":
        raise ValueError(
            "Only TEST records can be corrected."
        )

    chain = get_authorized_snapshot(
        records["AUDIT_LOG"],
        record_id
    )

    snapshot = chain["current_snapshot"]

    comparisons = [
        (
            "PRODUCTION_LOG",
            records["PRODUCTION_LOG"],
            [snapshot["production"]]
        ),
        (
            "REJECT_LOG",
            records["REJECT_LOG"],
            snapshot["rejects"]
        ),
        (
            "LOSSES_LOG",
            records["LOSSES_LOG"],
            snapshot["losses"]
        )
    ]

    for sheet_name, actual, expected in comparisons:

        if correction_signature(
            actual,
            headers[sheet_name]
        ) != correction_signature(
            expected,
            headers[sheet_name]
        ):
            raise ValueError(
                f"Integrity issue in {sheet_name}. "
                "Correction is blocked."
            )

    # Recalculate historical KPI

    planned = []
    unplanned = []

    for row in snapshot["losses"]:

        if row["loss_kind"] == "PLANNED":
            planned.append(row["duration_min"])

        elif row["loss_kind"] == "UNPLANNED":
            unplanned.append(row["duration_min"])

        else:
            raise ValueError(
                "Invalid historical loss classification."
            )

    reject_output = sum(
        validate_number(
            row["quantity_pcs"],
            "Reject quantity",
            integer=True
        )
        for row in snapshot["rejects"]
    )

    time_summary = calculate_production_time(
        production["available_min"],
        planned,
        unplanned
    )

    standard = snapshot["standard_snapshot"]

    kpi = calculate_kpi(
        available_min=production["available_min"],
        planned_min=time_summary["planned_min"],
        downtime_min=time_summary["unplanned_losses"],
        good_output=production["good_output_pcs"],
        reject_output=reject_output,
        cycle_time=standard["cycle_time"],
        cavity=standard["cavity"]
    )

    if (
        production["planned_production_min"]
        != time_summary["planned_min"]
        or snapshot["time_summary"] != time_summary
        or snapshot["kpi"] != kpi
    ):
        raise ValueError(
            "Historical KPI validation failed."
        )

    return {
        "production": production,
        "rejects": records["REJECT_LOG"],
        "losses": records["LOSSES_LOG"],
        "audits": records["AUDIT_LOG"],
        "original_snapshot": chain["original_snapshot"],
        "current_snapshot": snapshot,
        "revision": chain["revision"],
        "latest_audit_id": chain["latest_audit_id"]
    }


# ==========================================
# PREPARE CORRECTION
# ==========================================

def prepare_production_correction(
    user,
    source,
    available_min,
    good_output,
    reject_records,
    loss_records,
    correction_reason
):

    actor = require_correction_access(user)

    before = deepcopy(
        source["current_snapshot"]
    )

    production = deepcopy(
        before["production"]
    )

    record_id = production["record_id"]

    validate_snapshot(before, record_id)

    reason = str(
        correction_reason or ""
    ).strip()

    if not reason:
        raise ValueError(
            "Correction reason is required."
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

    masters = load_production_masters(
        user,
        fresh=True
    )

    # ======================================
    # VALIDATE REJECTS
    # ======================================

    valid_rejects = get_reject_categories(
        masters,
        production["machine_id"]
    )

    old_rejects = {
        row["reject_id"]: row
        for row in before["rejects"]
    }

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

        old = old_rejects.get(reject_id, {})

        final_rejects.append({
            "reject_record_id": (
                old.get("reject_record_id")
                or "REJ-" + uuid4().hex
            ),
            "record_id": record_id,
            "reject_id": reject_id,
            "quantity_pcs": quantity,
            "notes": str(row.get("notes", ""))
        })

        reject_output += quantity

    # ======================================
    # VALIDATE LOSSES
    # ======================================

    old_losses = {
        row["ho_loss_id"]: row
        for row in before["losses"]
    }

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

        if loss_kind not in (
            "PLANNED",
            "UNPLANNED"
        ):
            raise ValueError(
                "Invalid loss classification."
            )

        if loss_id in used_loss_ids:
            raise ValueError(
                f"Duplicate loss category: {loss_id}"
            )

        used_loss_ids.add(loss_id)

        valid_losses = get_loss_categories(
            masters,
            loss_kind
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

        old = old_losses.get(loss_id, {})

        final_losses.append({
            "loss_record_id": (
                old.get("loss_record_id")
                or "LOS-" + uuid4().hex
            ),
            "record_id": record_id,
            "sbl_loss_id": old.get("sbl_loss_id", ""),
            "ho_loss_id": loss_id,
            "duration_min": duration,
            "loss_kind": loss_kind,
            "notes": str(row.get("notes", ""))
        })

        if loss_kind == "PLANNED":
            planned_losses.append(duration)

        else:
            unplanned_losses.append(duration)

    # ======================================
    # RECALCULATE PRODUCTION TIME
    # ======================================

    time_summary = calculate_production_time(
        available_min,
        planned_losses,
        unplanned_losses
    )

    # ======================================
    # USE HISTORICAL STANDARD
    # ======================================

    standard = deepcopy(
        before["standard_snapshot"]
    )

    kpi = calculate_kpi(
        available_min=available_min,
        planned_min=time_summary["planned_min"],
        downtime_min=time_summary["unplanned_losses"],
        good_output=good_output,
        reject_output=reject_output,
        cycle_time=standard["cycle_time"],
        cavity=standard["cavity"]
    )

    # ======================================
    # PREPARE UPDATED PRODUCTION
    # ======================================

    production.update({
        "available_min": available_min,
        "planned_production_min": (
            time_summary["planned_min"]
        ),
        "good_output_pcs": good_output
    })

    # ======================================
    # PREVENT EMPTY CORRECTION
    # ======================================

    headers = get_correction_headers()

    unchanged = (
        production == before["production"]
        and correction_signature(
            final_rejects,
            headers["REJECT_LOG"]
        ) == correction_signature(
            before["rejects"],
            headers["REJECT_LOG"]
        )
        and correction_signature(
            final_losses,
            headers["LOSSES_LOG"]
        ) == correction_signature(
            before["losses"],
            headers["LOSSES_LOG"]
        )
    )

    if unchanged:
        raise ValueError(
            "No production changes detected."
        )

    timestamp = datetime.now(
        ZoneInfo("Asia/Jakarta")
    ).isoformat(timespec="microseconds")

    production["updated_at"] = timestamp

    # ======================================
    # PREPARE AUDIT SNAPSHOT
    # ======================================

    after = {
        "production": production,
        "rejects": final_rejects,
        "losses": final_losses,
        "time_summary": time_summary,
        "kpi": kpi,
        "standard_snapshot": standard,
        "correction_reason": reason
    }

    audit_record = {
        "audit_id": "AUD-" + uuid4().hex,
        "record_id": record_id,
        "action": "CORRECT_TEST",
        "actor": actor,
        "timestamp": timestamp,
        "before_json": json.dumps(
            before,
            ensure_ascii=False,
            allow_nan=False
        ),
        "after_json": json.dumps(
            after,
            ensure_ascii=False,
            allow_nan=False
        )
    }

    # ======================================
    # RETURN CORRECTION PREVIEW
    # ======================================

    return {
        "record_id": record_id,
        "revision": source["revision"] + 1,
        "expected_audit_id": source["latest_audit_id"],
        "before": before,
        "after": after,
        "production_record": production,
        "reject_records": final_rejects,
        "loss_records": final_losses,
        "audit_record": audit_record,
        "kpi_before": before["kpi"],
        "kpi_after": kpi
    }
