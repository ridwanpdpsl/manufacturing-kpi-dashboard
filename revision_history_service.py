
from copy import deepcopy

from audit_service import (
    get_authorized_snapshot,
    parse_snapshot,
)


def build_revision_history(audit_rows, record_id):
    """
    Build revision history from an authorized TEST
    audit chain.

    This function does not read or write Google Sheets.
    Audit rows must remain in physical worksheet order.
    """

    chain = get_authorized_snapshot(
        audit_rows,
        record_id,
    )

    revisions = []
    latest_revision = chain["revision"]

    for index, audit in enumerate(audit_rows):

        after = parse_snapshot(
            audit["after_json"],
            "after",
        )

        before = None

        if index > 0:
            before = parse_snapshot(
                audit["before_json"],
                "before",
            )

        kpi_before = (
            deepcopy(before["kpi"])
            if before is not None
            else None
        )

        kpi_after = deepcopy(after["kpi"])

        reason = (
            "Original production entry"
            if index == 0
            else after["correction_reason"]
        )

        revision = {
            "revision": index,
            "audit_id": audit["audit_id"],
            "record_id": record_id,
            "action": audit["action"],
            "actor": audit["actor"],
            "timestamp": audit["timestamp"],
            "correction_reason": reason,
            "before_snapshot": deepcopy(before),
            "after_snapshot": deepcopy(after),
            "kpi_before": kpi_before,
            "kpi_after": kpi_after,
            "is_latest": index == latest_revision,
        }

        revisions.append(revision)

    return {
        "record_id": record_id,
        "chain_status": "VALID",
        "current_revision": latest_revision,
        "total_revisions": len(revisions),
        "total_corrections": latest_revision,
        "latest_audit_id": chain["latest_audit_id"],
        "original_snapshot": deepcopy(
            chain["original_snapshot"]
        ),
        "current_snapshot": deepcopy(
            chain["current_snapshot"]
        ),
        "revisions": revisions,
    }


def get_revision_detail(history, revision_number):
    """
    Return one revision from a validated history.
    """

    if history.get("chain_status") != "VALID":
        raise ValueError("Audit chain is not valid.")

    if (
        isinstance(revision_number, bool)
        or not isinstance(revision_number, int)
        or revision_number < 0
    ):
        raise ValueError("Invalid revision number.")

    matches = [
        revision
        for revision in history["revisions"]
        if revision["revision"] == revision_number
    ]

    if len(matches) != 1:
        raise ValueError(
            "Revision not found or duplicated."
        )

    return deepcopy(matches[0])


def get_revision_summary(history):
    """
    Build lightweight rows for revision history UI.
    """

    if history.get("chain_status") != "VALID":
        raise ValueError("Audit chain is not valid.")

    rows = []

    for revision in history["revisions"]:

        before = revision["kpi_before"]
        after = revision["kpi_after"]

        oee_before = (
            before.get("oee")
            if before is not None
            else None
        )

        oee_after = after.get("oee")

        oee_delta_pp = None

        if (
            oee_before is not None
            and oee_after is not None
        ):
            oee_delta_pp = (
                oee_after - oee_before
            ) * 100

        rows.append({
            "revision": revision["revision"],
            "audit_id": revision["audit_id"],
            "action": revision["action"],
            "actor": revision["actor"],
            "timestamp": revision["timestamp"],
            "correction_reason": (
                revision["correction_reason"]
            ),
            "oee_before": oee_before,
            "oee_after": oee_after,
            "oee_delta_pp": oee_delta_pp,
            "is_latest": revision["is_latest"],
        })

    return rows
