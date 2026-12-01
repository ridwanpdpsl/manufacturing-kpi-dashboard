
import streamlit as st

from datetime import datetime
from zoneinfo import ZoneInfo

from production_service import (
    load_production_masters,
    get_machine_standards,
    get_reject_categories,
    get_loss_categories,
    calculate_kpi,
    save_production_record
)


def show_production_entry(user):

    st.title("Production Entry")
    st.caption("PDP SOLO | Shift Production Reporting")

    try:
        masters = load_production_masters(user)

    except Exception:
        st.error("Unable to load production master data.")
        return

    st.warning(
        "TEST MODE: Master data is still DRAFT. "
        "Saved records will have TEST status."
    )

    # =====================================
    # MASTER DATA
    # =====================================

    machines = {
        str(row["machine_id"]).strip(): row
        for row in masters["machines"]
        if row.get("machine_id")
    }

    products = {
        str(row["product_id"]).strip(): row
        for row in masters["products"]
        if row.get("product_id")
    }

    if not machines:
        st.error("Machine master is empty.")
        return

    col1, col2 = st.columns(2)

    with col1:
        production_date = st.date_input(
            "Production Date",
            value=datetime.now(
                ZoneInfo("Asia/Jakarta")
            ).date()
        )

    with col2:
        shift = st.selectbox("Shift", [1, 2, 3])

    machine_id = st.selectbox(
        "Machine",
        list(machines.keys()),
        format_func=lambda x: (
            x + " | " +
            str(machines[x].get("section_proposed", ""))
        )
    )

    standards = get_machine_standards(
        masters, machine_id
    )

    if not standards:
        st.error("No standard found for this machine.")
        return

    standard_ids = [
        str(row["standard_id"])
        for row in standards
    ]

    if len(standard_ids) != len(set(standard_ids)):
        st.error("Duplicate standard ID.")
        return

    standard_map = {
        str(row["standard_id"]): row
        for row in standards
    }

    standard_id = st.selectbox(
        "Product / Standard",
        standard_ids,
        format_func=lambda x: (
            str(products.get(
                str(standard_map[x]["product_id"]),
                {}
            ).get("product_name", "Unknown product"))
            + " | " + x
        )
    )

    standard = standard_map[standard_id]

    product_id = str(standard["product_id"])

    if product_id not in products:
        st.error("Product master not found.")
        return

    try:
        cycle_time = float(standard["ho_ct_s"])
        cavity = float(standard["ho_cavity"])

    except (ValueError, TypeError, KeyError):
        st.error("Invalid HO standard.")
        return

    # =====================================
    # HO STANDARD
    # =====================================

    st.subheader("HO Standard")

    a, b, c = st.columns(3)

    a.metric("Cycle Time", f"{cycle_time} s")
    b.metric("Cavity", f"{cavity:g}")

    oee_target = standard.get("ho_oee_target")

    if isinstance(oee_target, (int, float)):
        target_display = f"{oee_target:.2%}"
    else:
        target_display = str(oee_target or "N/A")

    c.metric("OEE Target", target_display)

    # =====================================
    # PRODUCTION OUTPUT
    # =====================================

    st.divider()
    st.subheader("Production Output")

    segment_no = st.number_input(
        "Segment Number",
        min_value=1,
        value=1,
        step=1
    )

    entry_key = (
        f"{production_date}_{shift}_"
        f"{machine_id}_{standard_id}_{segment_no}"
    )

    available_min = st.number_input(
        "Available Time (min)",
        min_value=0.0,
        value=480.0,
        step=1.0,
        key=f"available_{entry_key}"
    )

    good_output = st.number_input(
        "Good Output (pcs)",
        min_value=0,
        value=0,
        step=1,
        key=f"good_{entry_key}"
    )

    # =====================================
    # DYNAMIC REJECT DETAILS
    # =====================================

    st.divider()
    st.subheader("Reject Details")

    reject_categories = get_reject_categories(
        masters, machine_id
    )

    if not reject_categories:
        st.error("No reject categories found.")
        return

    reject_ids = [
        str(row["reject_id"]).strip()
        for row in reject_categories
    ]

    if len(reject_ids) != len(set(reject_ids)):
        st.error("Duplicate reject ID in MASTER_REJECT.")
        return

    reject_records = []

    for row in reject_categories:

        reject_id = str(row["reject_id"]).strip()
        reject_name = str(row["reject_name"]).strip()

        quantity = st.number_input(
            reject_name,
            min_value=0,
            value=0,
            step=1,
            key=f"reject_{entry_key}_{reject_id}"
        )

        if quantity > 0:
            reject_records.append({
                "reject_id": reject_id,
                "quantity_pcs": quantity
            })

    reject_output = sum(
        row["quantity_pcs"]
        for row in reject_records
    )

    a, b = st.columns(2)

    a.metric("Total Reject", f"{reject_output:,}")

    b.metric(
        "Total Output",
        f"{good_output + reject_output:,}"
    )

    # =====================================
    # DYNAMIC PRODUCTION LOSSES
    # =====================================

    st.divider()
    st.subheader("Production Losses")

    planned_categories = get_loss_categories(
        masters, "PLANNED"
    )

    unplanned_categories = get_loss_categories(
        masters, "UNPLANNED"
    )

    if not planned_categories or not unplanned_categories:
        st.error("HO loss categories are incomplete.")
        return

    all_loss_ids = [
        str(row["loss_id"]).strip()
        for row in planned_categories + unplanned_categories
    ]

    if len(all_loss_ids) != len(set(all_loss_ids)):
        st.error("Duplicate loss ID in MASTER_LOSSES.")
        return

    loss_records = []

    # =====================================
    # PLANNED LOSSES
    # =====================================

    st.markdown("### Planned Losses")

    planned_loss_min = 0.0

    for row in planned_categories:

        loss_id = str(row["loss_id"]).strip()
        loss_name = str(row["ho_category"]).strip()

        duration = st.number_input(
            f"{loss_name} (min)",
            min_value=0.0,
            value=0.0,
            step=1.0,
            key=f"planned_{entry_key}_{loss_id}"
        )

        planned_loss_min += duration

        if duration > 0:
            loss_records.append({
                "ho_loss_id": loss_id,
                "sbl_loss_id": "",
                "duration_min": duration,
                "loss_kind": "PLANNED",
                "notes": ""
            })

    st.metric(
        "Total Planned Losses",
        f"{planned_loss_min:,.2f} min"
    )

    # =====================================
    # UNPLANNED LOSSES
    # =====================================

    st.markdown("### Unplanned Losses")

    downtime_min = 0.0

    for row in unplanned_categories:

        loss_id = str(row["loss_id"]).strip()
        loss_name = str(row["ho_category"]).strip()

        duration = st.number_input(
            f"{loss_name} (min)",
            min_value=0.0,
            value=0.0,
            step=1.0,
            key=f"unplanned_{entry_key}_{loss_id}"
        )

        downtime_min += duration

        if duration > 0:
            loss_records.append({
                "ho_loss_id": loss_id,
                "sbl_loss_id": "",
                "duration_min": duration,
                "loss_kind": "UNPLANNED",
                "notes": ""
            })

    st.metric(
        "Total Unplanned Losses",
        f"{downtime_min:,.2f} min"
    )

    # =====================================
    # TIME CALCULATION
    # =====================================

    planned_min = available_min - planned_loss_min

    running_min = planned_min - downtime_min

    if planned_min < 0:
        st.error(
            "Planned losses exceed available time."
        )
        return

    if running_min < 0:
        st.error(
            "Unplanned losses exceed planned production time."
        )
        return

    st.divider()
    st.subheader("Production Time Summary")

    a, b = st.columns(2)

    a.metric(
        "Available Time",
        f"{available_min:,.2f} min"
    )

    b.metric(
        "Planned Losses",
        f"{planned_loss_min:,.2f} min"
    )

    a, b = st.columns(2)

    a.metric(
        "Planned Production Time",
        f"{planned_min:,.2f} min"
    )

    b.metric(
        "Unplanned Losses",
        f"{downtime_min:,.2f} min"
    )

    st.metric(
        "Running Time",
        f"{running_min:,.2f} min"
    )

    # =====================================
    # KPI CALCULATION
    # =====================================

    st.divider()
    st.subheader("KPI Preview")

    try:
        kpi = calculate_kpi(
            available_min=available_min,
            planned_min=planned_min,
            downtime_min=downtime_min,
            good_output=good_output,
            reject_output=reject_output,
            cycle_time=cycle_time,
            cavity=cavity
        )

    except ValueError as e:
        st.error(str(e))
        return

    def pct(value):
        if value is None:
            return "N/A"
        return f"{value:.2%}"

    a, b, c, d = st.columns(4)

    a.metric(
        "Availability",
        pct(kpi["availability"])
    )

    b.metric(
        "Performance",
        pct(kpi["performance"])
    )

    c.metric(
        "Quality",
        pct(kpi["quality"])
    )

    d.metric(
        "OEE",
        pct(kpi["oee"])
    )

    a, b, c, d = st.columns(4)

    a.metric(
        "Planned Capacity",
        f'{kpi["planned_capacity"]:,.0f}'
    )

    b.metric(
        "Reject Rate",
        pct(kpi["reject_rate"])
    )

    c.metric(
        "Downtime Rate",
        pct(kpi["downtime_rate"])
    )

    d.metric(
        "Utilization",
        pct(kpi["utilization"])
    )

    for warning in kpi["warnings"]:
        st.warning(warning)

    # =====================================
    # SAVE RECORD - TEST MODE
    # =====================================

    st.divider()
    st.subheader("Save Production Record")

    saved_key = f"saved_{entry_key}"
    if saved_key in st.session_state:
        st.success("Record already saved in this session.")
        st.write("Record ID:", st.session_state[saved_key])
        return

    confirmed = st.checkbox(
        "I confirm that the production data is correct.",
        key=f"confirm_{entry_key}"
    )

    if st.button(
        "Save Production Record",
        type="primary",
        disabled=not confirmed or available_min <= 0,
        key=f"save_{entry_key}"
    ):
        try:
            with st.spinner("Saving production record..."):
                result = save_production_record(
                    user=user,
                    production_date=production_date,
                    shift=shift,
                    machine_id=machine_id,
                    product_id=product_id,
                    standard_id=standard_id,
                    segment_no=segment_no,
                    available_min=available_min,
                    good_output=good_output,
                    reject_records=reject_records,
                    loss_records=loss_records
                )
            record_id = (
                result.get("record_id")
                if isinstance(result, dict) else result
            )
            if not record_id:
                st.warning("No Record ID returned. Check database before retrying.")
                return
            st.session_state[saved_key] = str(record_id)
            st.rerun()
        except (ValueError, PermissionError) as e:
            st.error(str(e))
        except Exception:
            st.error("Save could not be confirmed. Check the database before retrying.")

    st.info("TEST mode: verify the saved record in Google Sheets.")
