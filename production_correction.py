
import streamlit as st
import pandas as pd

from auth import has_role

from correction_service import (
    load_correction_source,
    prepare_production_correction
)

from production_history_service import (
    load_category_maps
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

    # ======================================
    # LOAD CATEGORY LABELS
    # ======================================

    try:

        reject_names, loss_names = (
            load_category_maps(user)
        )

    except Exception:

        reject_names = {}
        loss_names = {}

        st.warning(
            "Category names unavailable. "
            "Use category IDs."
        )

    # ======================================
    # PREPARE REJECT EDITOR
    # ======================================

    reject_columns = [
        "reject_id",
        "quantity_pcs",
        "notes"
    ]

    reject_df = pd.DataFrame(
        [
            {
                field: row.get(field, "")
                for field in reject_columns
            }
            for row in snapshot["rejects"]
        ],
        columns=reject_columns
    )

    reject_df = reject_df.astype({
        "reject_id": "string",
        "quantity_pcs": "int64",
        "notes": "string"
    })

    # ======================================
    # PREPARE LOSS EDITOR
    # ======================================

    loss_columns = [
        "ho_loss_id",
        "loss_kind",
        "duration_min",
        "notes"
    ]

    loss_df = pd.DataFrame(
        [
            {
                field: row.get(field, "")
                for field in loss_columns
            }
            for row in snapshot["losses"]
        ],
        columns=loss_columns
    )

    loss_df = loss_df.astype({
        "ho_loss_id": "string",
        "loss_kind": "string",
        "duration_min": "float64",
        "notes": "string"
    })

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

        # ==================================
        # REJECT DETAILS
        # ==================================

        st.markdown("### Reject Details")

        st.caption(
            "Add, edit or remove reject categories."
        )

        with st.expander("Reject Category Reference"):

            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Reject ID": ident,
                            "Category": name
                        }
                        for ident, name
                        in sorted(reject_names.items())
                    ],
                    columns=["Reject ID", "Category"]
                ),
                hide_index=True
            )

        edited_rejects = st.data_editor(
            reject_df,
            num_rows="dynamic",
            hide_index=True,
            use_container_width=True,
            column_config={
                "reject_id":
                    st.column_config.TextColumn(
                        "Reject ID",
                        required=True
                    ),
                "quantity_pcs":
                    st.column_config.NumberColumn(
                        "Quantity (pcs)",
                        min_value=0,
                        step=1,
                        format="%d",
                        required=True
                    ),
                "notes":
                    st.column_config.TextColumn(
                        "Notes"
                    )
            },
            key=f"{form_key}_rejects"
        )

        # ==================================
        # PRODUCTION LOSSES
        # ==================================

        st.markdown("### Production Losses")

        st.caption(
            "Add, edit or remove production losses."
        )

        with st.expander("Loss Category Reference"):

            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Loss ID": ident,
                            "Category": name
                        }
                        for ident, name
                        in sorted(loss_names.items())
                    ],
                    columns=["Loss ID", "Category"]
                ),
                hide_index=True
            )

        edited_losses = st.data_editor(
            loss_df,
            num_rows="dynamic",
            hide_index=True,
            use_container_width=True,
            column_config={
                "ho_loss_id":
                    st.column_config.TextColumn(
                        "HO Loss ID",
                        required=True
                    ),
                "loss_kind":
                    st.column_config.SelectboxColumn(
                        "Loss Kind",
                        options=[
                            "PLANNED",
                            "UNPLANNED"
                        ],
                        required=True
                    ),
                "duration_min":
                    st.column_config.NumberColumn(
                        "Duration (min)",
                        min_value=0.0,
                        step=0.5,
                        required=True
                    ),
                "notes":
                    st.column_config.TextColumn(
                        "Notes"
                    )
            },
            key=f"{form_key}_losses"
        )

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

            reject_records = (
                edited_rejects.astype(object)
                .where(pd.notna(edited_rejects), None)
                .to_dict("records")
            )

            loss_records = (
                edited_losses.astype(object)
                .where(pd.notna(edited_losses), None)
                .to_dict("records")
            )

            for row in reject_records + loss_records:

                if row.get("notes") is None:
                    row["notes"] = ""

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
