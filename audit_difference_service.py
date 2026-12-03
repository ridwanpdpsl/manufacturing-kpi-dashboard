
from copy import deepcopy
from math import isclose, isfinite


# ==========================================
# CONFIGURATION
# ==========================================

PRODUCTION_FIELDS = (
    "available_min",
    "planned_production_min",
    "good_output_pcs",
)

PROTECTED_FIELDS = (
    "record_id",
    "production_date",
    "shift",
    "machine_id",
    "product_id",
    "standard_id",
    "segment_no",
    "status",
    "created_by",
    "created_at",
)

PERCENTAGE_FIELDS = {
    "availability",
    "performance",
    "quality",
    "oee",
    "reject_rate",
    "downtime_rate",
    "utilization",
}


# ==========================================
# VALUE COMPARISON
# ==========================================

def is_number(value):

    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and isfinite(value)
    )


def values_equal(before, after):

    if is_number(before) and is_number(after):
        return isclose(
            before,
            after,
            rel_tol=0,
            abs_tol=1e-9,
        )

    return (
        type(before) is type(after)
        and before == after
    )


def calculate_delta(before, after, field):

    if not (
        is_number(before)
        and is_number(after)
    ):
        return None, None

    delta = after - before

    if field in PERCENTAGE_FIELDS:
        return delta * 100, "pp"

    return delta, None


def make_change(
    group,
    field,
    before,
    after,
    change_type="MODIFIED",
    category_id=None,
):

    delta, delta_unit = calculate_delta(
        before,
        after,
        field,
    )

    return {
        "group": group,
        "field": field,
        "category_id": category_id,
        "change_type": change_type,
        "before": deepcopy(before),
        "after": deepcopy(after),
        "delta": delta,
        "delta_unit": delta_unit,
    }


# ==========================================
# SNAPSHOT VALIDATION
# ==========================================

def require_snapshot(snapshot):

    if not isinstance(snapshot, dict):
        raise ValueError(
            "Snapshot must be a dictionary."
        )

    required = {
        "production": dict,
        "rejects": list,
        "losses": list,
        "time_summary": dict,
        "kpi": dict,
        "standard_snapshot": dict,
    }

    for field, expected_type in required.items():

        if not isinstance(
            snapshot.get(field),
            expected_type,
        ):
            raise ValueError(
                f"Invalid snapshot field: {field}"
            )

    production = snapshot["production"]

    for field in (
        PRODUCTION_FIELDS + PROTECTED_FIELDS
    ):

        if field not in production:
            raise ValueError(
                f"Missing production field: {field}"
            )


def validate_protected_data(before, after):

    for field in PROTECTED_FIELDS:

        old = before["production"][field]
        new = after["production"][field]

        if not values_equal(old, new):
            raise ValueError(
                f"Protected field changed: {field}"
            )

    if (
        before["standard_snapshot"]
        != after["standard_snapshot"]
    ):
        raise ValueError(
            "Historical standard snapshot changed."
        )


# ==========================================
# DICTIONARY COMPARISON
# ==========================================

def compare_fields(
    before,
    after,
    group,
    fields=None,
):

    changes = []

    if fields is None:
        fields = sorted(
            set(before) | set(after)
        )

    for field in fields:

        old = before.get(field)
        new = after.get(field)

        if field not in before:

            change_type = "ADDED"

        elif field not in after:

            change_type = "REMOVED"

        elif not values_equal(old, new):

            change_type = "MODIFIED"

        else:
            continue

        changes.append(
            make_change(
                group,
                field,
                old,
                new,
                change_type,
            )
        )

    return changes


# ==========================================
# CATEGORY COMPARISON
# ==========================================

def build_category_index(records, id_field):

    index = {}

    for record in records:

        if not isinstance(record, dict):
            raise ValueError(
                "Invalid category record."
            )

        category_id = record.get(id_field)

        if (
            not isinstance(category_id, str)
            or not category_id.strip()
        ):
            raise ValueError(
                f"Missing category ID: {id_field}"
            )

        category_id = category_id.strip()

        if category_id in index:
            raise ValueError(
                f"Duplicate category: {category_id}"
            )

        index[category_id] = record

    return index


def compare_categories(
    before_records,
    after_records,
    id_field,
    value_field,
    group,
    extra_fields=(),
):

    before = build_category_index(
        before_records,
        id_field,
    )

    after = build_category_index(
        after_records,
        id_field,
    )

    changes = []

    category_ids = sorted(
        set(before) | set(after)
    )

    for category_id in category_ids:

        old = before.get(category_id)
        new = after.get(category_id)

        if old is None:

            change = make_change(
                group,
                value_field,
                None,
                new[value_field],
                "ADDED",
                category_id,
            )

            change["after_record"] = deepcopy(new)

            if is_number(new[value_field]):
                change["delta"] = new[value_field]

            changes.append(change)
            continue

        if new is None:

            change = make_change(
                group,
                value_field,
                old[value_field],
                None,
                "REMOVED",
                category_id,
            )

            change["before_record"] = deepcopy(old)

            if is_number(old[value_field]):
                change["delta"] = -old[value_field]

            changes.append(change)
            continue

        fields = (
            value_field,
            "notes",
            *extra_fields,
        )

        for field in fields:

            old_value = old.get(field)
            new_value = new.get(field)

            if field == "notes":
                old_value = old_value or ""
                new_value = new_value or ""

            if values_equal(old_value, new_value):
                continue

            changes.append(
                make_change(
                    group,
                    field,
                    old_value,
                    new_value,
                    "MODIFIED",
                    category_id,
                )
            )

    return changes


def split_losses(records):

    planned = []
    unplanned = []

    build_category_index(
        records,
        "ho_loss_id",
    )

    for record in records:

        kind = record.get("loss_kind")

        if kind == "PLANNED":
            planned.append(record)

        elif kind == "UNPLANNED":
            unplanned.append(record)

        else:
            raise ValueError(
                f"Invalid loss classification: {kind}"
            )

    return planned, unplanned


# ==========================================
# MAIN DIFFERENCE ENGINE
# ==========================================

def compare_snapshots(before, after):

    require_snapshot(after)

    # Creation revision has no previous snapshot.
    if before is None:

        return {
            "comparison_status": "CREATION",
            "record_id": (
                after["production"]["record_id"]
            ),
            "total_changes": 0,
            "added": 0,
            "modified": 0,
            "removed": 0,
            "changes": [],
            "oee_before": None,
            "oee_after": after["kpi"].get("oee"),
            "oee_delta_pp": None,
        }

    require_snapshot(before)

    validate_protected_data(
        before,
        after,
    )

    changes = []

    # Production data
    changes.extend(
        compare_fields(
            before["production"],
            after["production"],
            "PRODUCTION",
            PRODUCTION_FIELDS,
        )
    )

    # Reject categories
    changes.extend(
        compare_categories(
            before["rejects"],
            after["rejects"],
            "reject_id",
            "quantity_pcs",
            "REJECT",
            ("reject_record_id",),
        )
    )

    # Split planned and unplanned losses
    before_planned, before_unplanned = (
        split_losses(before["losses"])
    )

    after_planned, after_unplanned = (
        split_losses(after["losses"])
    )

    # Planned losses
    changes.extend(
        compare_categories(
            before_planned,
            after_planned,
            "ho_loss_id",
            "duration_min",
            "PLANNED_LOSS",
            ("loss_record_id", "sbl_loss_id"),
        )
    )

    # Unplanned losses
    changes.extend(
        compare_categories(
            before_unplanned,
            after_unplanned,
            "ho_loss_id",
            "duration_min",
            "UNPLANNED_LOSS",
            ("loss_record_id", "sbl_loss_id"),
        )
    )

    # Time summary
    changes.extend(
        compare_fields(
            before["time_summary"],
            after["time_summary"],
            "TIME_SUMMARY",
        )
    )

    # KPI comparison
    changes.extend(
        compare_fields(
            before["kpi"],
            after["kpi"],
            "KPI",
        )
    )

    # Change counters
    added = sum(
        item["change_type"] == "ADDED"
        for item in changes
    )

    modified = sum(
        item["change_type"] == "MODIFIED"
        for item in changes
    )

    removed = sum(
        item["change_type"] == "REMOVED"
        for item in changes
    )

    oee_before = before["kpi"].get("oee")
    oee_after = after["kpi"].get("oee")

    oee_delta, _ = calculate_delta(
        oee_before,
        oee_after,
        "oee",
    )

    return {
        "comparison_status": (
            "CHANGED" if changes else "UNCHANGED"
        ),
        "record_id": (
            after["production"]["record_id"]
        ),
        "total_changes": len(changes),
        "added": added,
        "modified": modified,
        "removed": removed,
        "changes": changes,
        "oee_before": oee_before,
        "oee_after": oee_after,
        "oee_delta_pp": oee_delta,
    }


# ==========================================
# REVISION INTEGRATION
# ==========================================

def compare_revision(revision):

    if not isinstance(revision, dict):
        raise ValueError(
            "Invalid revision."
        )

    if "before_snapshot" not in revision:
        raise ValueError(
            "Before snapshot is missing."
        )

    if "after_snapshot" not in revision:
        raise ValueError(
            "After snapshot is missing."
        )

    revision_number = revision.get("revision")

    if (
        isinstance(revision_number, bool)
        or not isinstance(revision_number, int)
        or revision_number < 0
    ):
        raise ValueError(
            "Invalid revision number."
        )

    before = revision["before_snapshot"]
    after = revision["after_snapshot"]

    if revision_number == 0:

        if before is not None:
            raise ValueError(
                "Creation cannot have a before snapshot."
            )

    elif before is None:

        raise ValueError(
            "Correction requires a before snapshot."
        )

    result = compare_snapshots(
        before,
        after,
    )

    if result["record_id"] != revision.get(
        "record_id"
    ):
        raise ValueError(
            "Revision record ID mismatch."
        )

    result.update({
        "revision": revision_number,
        "audit_id": revision.get("audit_id"),
        "action": revision.get("action"),
        "actor": revision.get("actor"),
        "timestamp": revision.get("timestamp"),
        "correction_reason": revision.get(
            "correction_reason"
        ),
    })

    return result


# ==========================================
# FILTER DIFFERENCES
# ==========================================

def filter_changes(
    difference,
    group=None,
    change_type=None,
):

    changes = difference.get("changes", [])

    if group is not None:

        changes = [
            item for item in changes
            if item["group"] == group
        ]

    if change_type is not None:

        changes = [
            item for item in changes
            if item["change_type"] == change_type
        ]

    return deepcopy(changes)
