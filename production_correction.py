
import streamlit as st
import pandas as pd

from auth import has_role

from correction_service import (
    load_correction_source,
    prepare_production_correction
)

from production_service import (
    load_production_masters,
    get_reject_categories,
    get_loss_categories
)


# ==========================================
# FORMAT HELPERS
# ==========================================

def format_pct(value):

    if value is None:
        return "N/A"

    return f"{float(value):.2%}"


def format_number(value):

    if value is None:
        return "N/A"

    return f"{float(value):,.2f}"


# ==========================================
# KPI COMPARISON
# ==========================================

def show_correction_preview(preview):

    before = preview["before"]
    after = preview["after"]

    old_kpi = before["kpi"]
    new_kpi = after["kpi"]

    st.divider()

    st.subheader("Correction Preview")

    st.success(
        "Correction preview successfully generated. "
        "No database changes have been made."
    )

    a, b, c = st.columns(3)

    a.metric(
        "Original OEE",
        format_pct(old_kpi.get("oee"))
    )

    b.metric(
        "Corrected OEE",
        format_pct(new_kpi.get("oee"))
    )

    old_oee = old_kpi.get("oee")
    new_oee = new_kpi.get("oee")

    if old_oee is not None and new_oee is not None:

        c.metric(
            "OEE Change",
            f"{(new_oee - old_oee) * 100:+.2f} pp"
        )

    rows = []

    time_fields = {
        "available_min": "Available Time (min)",
        "planned_losses": "Planned Losses (min)",
        "planned_min": "Planned Production Time (min)",
        "unplanned_losses": "Unplanned Losses (min)",
        "running_min": "Running Time (min)"
    }

    for field, label in time_fields.items():

        rows.append({
            "Parameter": label,
            "Before": format_number(
                before["time_summary"].get(field)
            ),
            "After": format_number(
                after["time_summary"].get(field)
            )
        })

    rows.append({
        "Parameter": "Good Output (pcs)",
        "Before": format_number(
            before["production"]["good_output_pcs"]
        ),
        "After": format_number(
            after["production"]["good_output_pcs"]
        )
    })

    rows.append({
        "Parameter": "Reject Output (pcs)",
        "Before": format_number(
            sum(
                row["quantity_pcs"]
                for row in before["rejects"]
            )
        ),
        "After": format_number(
            sum(
                row["quantity_pcs"]
                for row in after["rejects"]
            )
        )
    })

    for field, label in {
        "total_output": "Total Output",
        "planned_capacity": "Planned Capacity"
    }.items():

        rows.append({
            "Parameter": label,
            "Before": format_number(
                old_kpi.get(field)
            ),
            "After": format_number(
                new_kpi.get(field)
            )
        })

    kpi_fields = {
        "availability": "Availability",
        "performance": "Performance",
        "quality": "Quality",
        "oee": "OEE",
        "reject_rate": "Reject Rate",
        "downtime_rate": "Downtime Rate",
        "utilization": "Utilization"
    }

    for field, label in kpi_fields.items():

        rows.append({
            "Parameter": label,
            "Before": format_pct(
                old_kpi.get(field)
            ),
            "After": format_pct(
                new_kpi.get(field)
            )
        })

    st.dataframe(
        pd.DataFrame(rows),
        hide_index=True,
        use_container_width=True
    )

    for warning in new_kpi.get("warnings", []):

        st.warning(str(warning))

    st.write(
        "Correction Reason:",
        after["correction_reason"]
    )

    st.write(
        "Proposed Revision:",
        preview["revision"]
    )

    with st.expander("Preview Audit Snapshot"):

        st.write("Before")

        st.json(before)

        st.write("After")

        st.json(after)

    st.button(
        "Save Correction",
        disabled=True,
        key="pc_save_disabled"
    )

    st.info(
        "Saving will be enabled after the audit trail "
        "and historical validation upgrades."
    )


# ==========================================
# MAIN CORRECTION INTERFACE
# ==========================================

def category_options(rows, id_field, name_field):
    options = {}
    seen = set()
    for row in rows:
        ident = str(row.get(id_field) or "").strip()
        name = str(row.get(name_field) or "").strip()
        if not ident or not name or ident in seen:
            raise ValueError("Invalid or duplicate master category ID.")
        seen.add(ident)
        options[f"{ident} - {name}"] = ident
    if not options:
        raise ValueError("No eligible master categories found.")
    return options


def category_frame(rows, options, id_field, amount_field):
    labels = {ident: label for label, ident in options.items()}
    data = []
    for row in rows:
        ident = str(row.get(id_field) or "").strip()
        if ident not in labels:
            raise ValueError(f"Historical category {ident} is no longer eligible. Correction blocked.")
        data.append({"category": labels[ident], amount_field: row[amount_field],
                     "notes": str(row.get("notes") or "")})
    return pd.DataFrame(data, columns=["category", amount_field, "notes"]).astype({
        "category": "string", amount_field: "Int64" if amount_field == "quantity_pcs" else "float64",
        "notes": "string"})


def category_editor(frame, options, amount_field, key):
    integer = amount_field == "quantity_pcs"
    return st.data_editor(
        frame, num_rows="dynamic", hide_index=True, use_container_width=True,
        column_config={
            "category": st.column_config.SelectboxColumn(
                "Category", options=list(options), required=True, width="large"),
            amount_field: st.column_config.NumberColumn(
                "Quantity (pcs)" if integer else "Duration (min)",
                min_value=0 if integer else 0.0, step=1 if integer else 0.5,
                required=True),
            "notes": st.column_config.TextColumn("Notes")}, key=key)


def normalize_categories(frame, options, id_field, amount_field, loss_kind=None):
    records = []
    seen = set()
    for row in frame.astype(object).where(pd.notna(frame), None).to_dict("records"):
        label = row.get("category")
        if label not in options:
            raise ValueError("Select a valid category for every row.")
        ident = options[label]
        if ident in seen:
            raise ValueError(f"Duplicate category: {ident}")
        seen.add(ident)
        if row.get(amount_field) is None:
            raise ValueError(f"Missing quantity or duration for {ident}.")
        record = {id_field: ident, amount_field: row[amount_field], "notes": row.get("notes") or ""}
        if loss_kind is not None:
            record["loss_kind"] = loss_kind
        records.append(record)
    return records


def show_production_correction(user, selected):

    if not has_role(user, ["SUPER_ADMIN"]):
        return

    production = selected["production"]

    record_id = str(
        production.get("record_id", "")
    )

    st.divider()

    st.subheader("Production Correction")

    st.caption(
        "SUPER_ADMIN | TEST records only | Preview mode"
    )

    if production.get("status") != "TEST":

        st.info(
            "Only TEST records can be corrected."
        )

        return

    # ======================================
    # OPEN CORRECTION FORM
    # ======================================

    prefix = f"pc_{record_id}"

    if not st.checkbox(
        "Edit / Correct Production",
        key=f"{prefix}_open"
    ):

        return

    # ======================================
    # LOAD FRESH SOURCE
    # ======================================

    try:

        source = load_correction_source(
            user,
            record_id
        )

    except Exception as exc:

        st.error(
            f"Correction blocked: {exc}"
        )

        return

    snapshot = source["current_snapshot"]

    production = snapshot["production"]

    standard = snapshot["standard_snapshot"]

    st.success(
        "Production source and audit chain validated."
    )

    st.caption(
        f"Current Revision: {source['revision']}"
    )

    # ======================================
    # READ ONLY IDENTITY
    # ======================================

    st.markdown(
        "### Production Identity — Read Only"
    )

    identity = {
        "Record ID": record_id,
        "Production Date": production["production_date"],
        "Machine": production["machine_id"],
        "Product": production["product_id"],
        "Shift": production["shift"],
        "Standard ID": production["standard_id"],
        "Segment": production["segment_no"],
        "Status": production["status"],
        "Historical Cycle Time": standard["cycle_time"],
        "Historical Cavity": standard["cavity"]
    }

    st.dataframe(
        pd.DataFrame([
            {
                "Parameter": label,
                "Value": str(value)
            }
            for label, value in identity.items()
        ]),
        hide_index=True,
        use_container_width=True
    )

    # Load eligible categories through the production service.
    try:
        masters = load_production_masters(user)
        reject_options = category_options(
            get_reject_categories(masters, production["machine_id"]),
            "reject_id", "reject_name")
        planned_options = category_options(
            get_loss_categories(masters, "PLANNED"), "loss_id", "ho_category")
        unplanned_options = category_options(
            get_loss_categories(masters, "UNPLANNED"), "loss_id", "ho_category")
        if set(planned_options.values()) & set(unplanned_options.values()):
            raise ValueError("Loss ID appears in both classifications.")
        if any(row.get("loss_kind") not in ("PLANNED", "UNPLANNED") for row in snapshot["losses"]):
            raise ValueError("Invalid historical loss classification.")
        reject_df = category_frame(snapshot["rejects"], reject_options, "reject_id", "quantity_pcs")
        planned_df = category_frame(
            [row for row in snapshot["losses"] if row["loss_kind"] == "PLANNED"],
            planned_options, "ho_loss_id", "duration_min")
        unplanned_df = category_frame(
            [row for row in snapshot["losses"] if row["loss_kind"] == "UNPLANNED"],
            unplanned_options, "ho_loss_id", "duration_min")
    except Exception as exc:
        st.error(f"Correction categories unavailable: {exc}")
        return

    # ======================================
    # CORRECTION FORM
    # ======================================

    form_key = (
        f"{prefix}_{source['latest_audit_id']}"
    )

    with st.form(key=form_key):

        st.markdown("### Editable Production Data")

        a, b = st.columns(2)

        with a:

            available_min = st.number_input(
                "Available Time (min)",
                min_value=0.0,
                value=float(
                    production["available_min"]
                ),
                step=1.0
            )

        with b:

            good_output = st.number_input(
                "Good Output (pcs)",
                min_value=0,
                value=int(
                    production["good_output_pcs"]
                ),
                step=1
            )

        st.markdown("### Reject Details")
        st.caption("Select a category for this machine. Add or remove rows as needed.")
        edited_rejects = category_editor(reject_df, reject_options, "quantity_pcs", f"{form_key}_reject_dropdown")

        st.markdown("### Planned Losses")
        edited_planned = category_editor(planned_df, planned_options, "duration_min", f"{form_key}_planned_dropdown")

        st.markdown("### Unplanned Losses")
        edited_unplanned = category_editor(unplanned_df, unplanned_options, "duration_min", f"{form_key}_unplanned_dropdown")

        # ==================================
        # CORRECTION REASON
        # ==================================

        st.markdown("### Correction Reason")

        reason = st.text_area(
            "Reason for correction *",
            placeholder=(
                "Explain why the production "
                "record needs correction."
            ),
            max_chars=1000
        )

        submitted = st.form_submit_button(
            "Preview Correction",
            use_container_width=True
        )

    # ======================================
    # PREVIEW ONLY — NO DATABASE WRITE
    # ======================================

    if submitted:

        try:

            reject_records = normalize_categories(edited_rejects, reject_options, "reject_id", "quantity_pcs")
            loss_records = normalize_categories(edited_planned, planned_options, "ho_loss_id", "duration_min", "PLANNED")
            loss_records += normalize_categories(edited_unplanned, unplanned_options, "ho_loss_id", "duration_min", "UNPLANNED")

            preview = prepare_production_correction(
                user=user,
                source=source,
                available_min=available_min,
                good_output=good_output,
                reject_records=reject_records,
                loss_records=loss_records,
                correction_reason=reason
            )

            show_correction_preview(preview)

        except Exception as exc:

            st.error(
                f"Unable to preview correction: {exc}"
            )

    st.caption(
        "Uncheck Edit / Correct Production "
        "to close the correction form."
    )
