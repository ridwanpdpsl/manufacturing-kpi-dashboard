
import json
from collections import defaultdict

from database import read_master_data
from auth import has_role


def require_history_access(user):

    if not has_role(user, ["SUPER_ADMIN"]):
        raise PermissionError("Access denied.")


def group_by_record_id(rows):

    grouped = defaultdict(list)

    for row in rows:

        record_id = str(
            row.get("record_id", "")
        ).strip()

        if record_id:
            grouped[record_id].append(row)

    return grouped


def get_creation_snapshot(audit_rows):

    creation_rows = [
        row for row in audit_rows
        if str(
            row.get("action", "")
        ).strip().upper() in (
            "CREATE",
            "CREATE_TEST"
        )
    ]

    if len(creation_rows) != 1:
        return {}

    try:

        snapshot = json.loads(
            creation_rows[0].get("after_json", "")
        )

        if not isinstance(snapshot, dict):
            return {}

        return snapshot

    except (ValueError, TypeError):
        return {}


def load_production_history(user):

    require_history_access(user)

    production_rows = read_master_data(
        "PRODUCTION_LOG"
    )

    reject_rows = read_master_data(
        "REJECT_LOG"
    )

    loss_rows = read_master_data(
        "LOSSES_LOG"
    )

    audit_rows = read_master_data(
        "AUDIT_LOG"
    )

    reject_map = group_by_record_id(
        reject_rows
    )

    loss_map = group_by_record_id(
        loss_rows
    )

    audit_map = group_by_record_id(
        audit_rows
    )

    history = []

    for production in production_rows:

        record_id = str(
            production.get("record_id", "")
        ).strip()

        if not record_id:
            continue

        rejects = reject_map.get(
            record_id, []
        )

        losses = loss_map.get(
            record_id, []
        )

        audits = audit_map.get(
            record_id, []
        )

        snapshot = get_creation_snapshot(
            audits
        )

        if snapshot.get(
            "production", {}
        ).get("record_id") != record_id:

            snapshot = {}

        history.append({

            "production": production,

            "rejects": rejects,

            "losses": losses,

            "audits": audits,

            "time_summary": snapshot.get(
                "time_summary", {}
            ),

            "kpi": snapshot.get(
                "kpi", {}
            ),

            "standard_snapshot": snapshot.get(
                "standard_snapshot", {}
            ),

            "snapshot_available": bool(
                snapshot
            )

        })

    history.sort(

        key=lambda row: str(
            row["production"].get(
                "created_at", ""
            )
        ),

        reverse=True

    )

    return history


def get_production_record(user, record_id):

    history = load_production_history(
        user
    )

    matches = [

        row for row in history

        if str(
            row["production"].get(
                "record_id", ""
            )
        ).strip() == str(record_id).strip()

    ]

    if len(matches) > 1:
        raise ValueError(
            "Duplicate record ID detected."
        )

    if matches:
        return matches[0]

    return None
