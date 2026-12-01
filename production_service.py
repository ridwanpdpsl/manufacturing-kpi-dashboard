
import math
from database import read_master_data
from auth import has_role


def require_production_access(user):
    if not has_role(user, ["SUPER_ADMIN"]):
        raise PermissionError("Access denied.")


def load_production_masters(user):
    require_production_access(user)

    return {
        "machines": read_master_data("MASTER_MACHINE"),
        "products": read_master_data("MASTER_PRODUCT"),
        "standards": read_master_data("MASTER_STANDARD"),
        "rejects": read_master_data("MASTER_REJECT"),
        "losses": read_master_data("MASTER_LOSSES")
    }


def get_machine_standards(masters, machine_id):
    return [
        row for row in masters["standards"]
        if str(row.get("machine_id", "")).strip()
        == machine_id
    ]


def get_reject_categories(masters, machine_id):
    return [
        row for row in masters["rejects"]
        if str(row.get("machine_id", "")).strip()
        == machine_id
    ]


def calculate_kpi(
    available_min,
    planned_min,
    downtime_min,
    good_output,
    reject_output,
    cycle_time,
    cavity
):
    values = [
        available_min,
        planned_min,
        downtime_min,
        good_output,
        reject_output,
        cycle_time,
        cavity
    ]

    if not all(math.isfinite(v) for v in values):
        raise ValueError("Invalid numeric value.")

    if any(v < 0 for v in values):
        raise ValueError("Values cannot be negative.")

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

    if any(v != int(v) for v in [
        good_output, reject_output, cavity
    ]):
        raise ValueError(
            "Output and cavity must be integers."
        )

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
        warnings.append("Performance exceeds 100%.")

    if oee is not None and oee > 1:
        warnings.append("OEE exceeds 100%.")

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


def get_loss_categories(masters, time_class):
    categories = []

    for row in masters["losses"]:
        source = str(
            row.get("source_system", "")
        ).strip().upper()

        loss_class = str(
            row.get("ho_time_class", "")
        ).strip().upper()

        status = str(
            row.get("status", "")
        ).strip().upper()

        if (
            source == "HO"
            and loss_class == time_class.upper()
            and status in ["DRAFT", "ACTIVE"]
            and row.get("loss_id")
            and row.get("ho_category")
        ):
            categories.append(row)

    return categories


def calculate_production_time(
    available_min,
    planned_losses,
    unplanned_losses
):
    total_planned = sum(planned_losses)
    total_unplanned = sum(unplanned_losses)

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

def get_loss_categories(masters, time_class):

    return [
        row for row in masters["losses"]
        if str(row.get("source_system", "")).strip().upper() == "HO"
        and str(row.get("ho_time_class", "")).strip().upper() == time_class.upper()
        and str(row.get("status", "")).strip().upper() in ("ACTIVE", "DRAFT")
        and str(row.get("loss_id", "")).strip()
        and str(row.get("ho_category", "")).strip()
    ]
