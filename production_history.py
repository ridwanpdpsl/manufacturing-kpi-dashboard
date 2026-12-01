
import streamlit as st
import pandas as pd

from production_history_service import (
    load_production_history
)

from database import read_master_data
from auth import has_role


def fmt_number(value):

    try:
        return f"{float(value):,.0f}"

    except (ValueError, TypeError):
        return "N/A"


def fmt_pct(value):

    try:
        return f"{float(value):.2%}"

    except (ValueError, TypeError):
        return "N/A"


def fmt_minutes(value):

    try:
        return f"{float(value):,.2f} min"

    except (ValueError, TypeError):
        return "N/A"


def show_production_history(user):

    if not has_role(user, ["SUPER_ADMIN"]):
        st.error("Access denied.")
        return

    st.title("Production History")

    st.caption(
        "PDP SOLO | Historical Production Records"
    )

    if st.button("Refresh Data"):
        read_master_data.clear()

    try:

        history = load_production_history(user)

    except Exception:

        st.error(
            "Unable to load production history."
        )

        return

    if not history:

        st.info("No production records found.")

        return

    st.info(
        "READ ONLY MODE: Production records "
        "cannot be edited from this page."
    )

    # =====================================
    # BUILD PRODUCTION TABLE
    # =====================================

    table_rows = []

    for item in history:

        production = item["production"]
        kpi = item["kpi"]

        table_rows.append({

            "Record ID": production.get("record_id"),

            "Date": production.get("production_date"),

            "Shift": production.get("shift"),

            "Machine": production.get("machine_id"),

            "Product": production.get("product_id"),

            "Standard": production.get("standard_id"),

            "Segment": production.get("segment_no"),

            "Good Output": production.get(
                "good_output_pcs"
            ),

            "Reject": sum(
                float(row["quantity_pcs"])
                for row in item["rejects"]
            ),

            "Total Output": kpi.get(
                "total_output"
            ),

            "OEE": kpi.get("oee"),

            "Status": production.get("status")

        })

    df = pd.DataFrame(table_rows)

    numeric_columns = [

        "Good Output",
        "Reject",
        "Total Output",
        "OEE"

    ]

    for column in numeric_columns:

        df[column] = pd.to_numeric(
            df[column],
            errors="coerce"
        )

    # =====================================
    # FILTER AND SEARCH
    # =====================================

    st.subheader("Filter & Search")

    df["Date"] = pd.to_datetime(
        df["Date"],
        errors="coerce"
    )

    if df["Date"].isna().any():
        st.error("Invalid production date detected.")
        return

    df["Date"] = df["Date"].dt.normalize()

    min_date = df["Date"].min().date()
    max_date = df["Date"].max().date()

    machine_options = sorted(
        df["Machine"].dropna().unique().tolist()
    )

    product_options = sorted(
        df["Product"].dropna().unique().tolist()
    )

    shift_options = sorted(
        df["Shift"].dropna().unique().tolist()
    )

    status_options = sorted(
        df["Status"].dropna().unique().tolist()
    )

    if st.button("Reset Filters"):

        for key in [
            "ph_start_date",
            "ph_end_date",
            "ph_machine",
            "ph_product",
            "ph_shift",
            "ph_status",
            "ph_search"
        ]:
            st.session_state.pop(key, None)

        st.rerun()

    a, b = st.columns(2)

    with a:

        start_date = st.date_input(
            "Start Date",
            value=min_date,
            key="ph_start_date"
        )

    with b:

        end_date = st.date_input(
            "End Date",
            value=max_date,
            key="ph_end_date"
        )

    if start_date > end_date:

        st.error(
            "Start date cannot exceed end date."
        )

        return

    a, b = st.columns(2)

    with a:

        selected_machines = st.multiselect(
            "Machine",
            machine_options,
            default=machine_options,
            key="ph_machine"
        )

    with b:

        selected_products = st.multiselect(
            "Product",
            product_options,
            default=product_options,
            key="ph_product"
        )

    a, b = st.columns(2)

    with a:

        selected_shifts = st.multiselect(
            "Shift",
            shift_options,
            default=shift_options,
            key="ph_shift"
        )

    with b:

        selected_status = st.multiselect(
            "Status",
            status_options,
            default=status_options,
            key="ph_status"
        )

    search = st.text_input(
        "Search Record",
        placeholder=(
            "Machine, product, standard or record ID"
        ),
        key="ph_search"
    ).strip()

    total_loaded = len(df)

    df = df[
        (df["Date"] >= pd.Timestamp(start_date))
        & (df["Date"] <= pd.Timestamp(end_date))
        & df["Machine"].isin(selected_machines)
        & df["Product"].isin(selected_products)
        & df["Shift"].isin(selected_shifts)
        & df["Status"].isin(selected_status)
    ].copy()

    if search:

        search_columns = [
            "Record ID",
            "Machine",
            "Product",
            "Standard"
        ]

        search_mask = pd.Series(
            False,
            index=df.index
        )

        for column in search_columns:

            search_mask |= (
                df[column]
                .astype(str)
                .str.contains(
                    search,
                    case=False,
                    regex=False,
                    na=False
                )
            )

        df = df[search_mask].copy()

    df = df.sort_values(
        by="Date",
        ascending=False
    )

    df["Date"] = df["Date"].dt.strftime(
        "%Y-%m-%d"
    )

    st.caption(
        f"Showing {len(df)} of "
        f"{total_loaded} production records."
    )

    if df.empty:

        st.warning(
            "No records match the selected filters."
        )

        return

    filtered_ids = set(
        df["Record ID"].astype(str)
    )

    history = [
        item for item in history
        if str(
            item["production"]["record_id"]
        ) in filtered_ids
    ]

    st.divider()
  
    # =====================================
    # SUMMARY
    # =====================================

    a, b, c, d = st.columns(4)

    a.metric(
        "Total Records",
        len(df)
    )

    b.metric(
        "Good Output",
        fmt_number(
            df["Good Output"].sum(min_count=1)
        )
    )

    c.metric(
        "Total Reject",
        fmt_number(
            df["Reject"].sum(min_count=1)
        )
    )

    d.metric(
        "Total Output",
        fmt_number(
            df["Total Output"].sum(min_count=1)
        )
    )

    st.caption(
        "Summary is based on filtered records. "
        "TEST records are included when selected."
    )

    st.divider()

    # =====================================
    # PRODUCTION RECORDS
    # =====================================

    st.subheader("Production Records")

    st.dataframe(

        df.drop(columns=["Record ID"]),

        hide_index=True,

        use_container_width=True,

        column_config={

            "OEE": st.column_config.NumberColumn(
                "OEE",
                format="percent"
            ),

            "Good Output":
                st.column_config.NumberColumn(
                    format="%d"
                ),

            "Reject":
                st.column_config.NumberColumn(
                    format="%d"
                ),

            "Total Output":
                st.column_config.NumberColumn(
                    format="%d"
                )

        }

    )

    st.download_button(

        "Download Production History",

        data=df.to_csv(
            index=False
        ).encode("utf-8-sig"),

        file_name="production_history.csv",

        mime="text/csv"

    )

    st.divider()

    # =====================================
    # SELECT RECORD
    # =====================================

    st.subheader("Production Record Details")

    record_ids = [

        str(item["production"]["record_id"])

        for item in history

    ]

    if len(record_ids) != len(set(record_ids)):

        st.error("Duplicate record ID detected.")

        return

    record_map = {

        str(item["production"]["record_id"]): item

        for item in history

    }

    def record_label(record_id):

        row = record_map[record_id]["production"]

        return (

            f'{row.get("production_date")} | '

            f'{row.get("machine_id")} | '

            f'Shift {row.get("shift")} | '

            f'Segment {row.get("segment_no")}'

        )

    selected_id = st.selectbox(

        "Select Production Record",

        record_ids,

        format_func=record_label

    )

    selected = record_map[selected_id]

    production = selected["production"]

    kpi = selected["kpi"]

    time_summary = selected["time_summary"]

    standard = selected["standard_snapshot"]

    st.caption(f"Record ID: {selected_id}")

    a, b, c, d = st.columns(4)

    a.metric(
        "Machine",
        production.get("machine_id", "N/A")
    )

    b.metric(
        "Product",
        production.get("product_id", "N/A")
    )

    c.metric(
        "Shift",
        production.get("shift", "N/A")
    )

    d.metric(
        "Status",
        production.get("status", "N/A")
    )

    # =====================================
    # STANDARD SNAPSHOT
    # =====================================

    st.divider()

    st.subheader("Historical Standard")

    if not selected["snapshot_available"]:

        st.warning(
            "Historical snapshot is unavailable. "
            "Current master standards will not "
            "be used to replace historical data."
        )

    a, b, c = st.columns(3)

    cycle_time = standard.get("cycle_time")

    a.metric(

        "Cycle Time",

        f"{cycle_time} s"
        if cycle_time is not None
        else "N/A"

    )

    b.metric(

        "Cavity",

        fmt_number(
            standard.get("cavity")
        )

    )

    c.metric(

        "OEE Target",

        fmt_pct(
            standard.get("ho_oee_target")
        )

    )

    # =====================================
    # PRODUCTION TIME SUMMARY
    # =====================================

    st.divider()

    st.subheader("Production Time Summary")

    a, b, c = st.columns(3)

    a.metric(

        "Available Time",

        fmt_minutes(
            time_summary.get("available_min")
        )

    )

    b.metric(

        "Planned Losses",

        fmt_minutes(
            time_summary.get("planned_losses")
        )

    )

    c.metric(

        "Planned Production Time",

        fmt_minutes(
            time_summary.get("planned_min")
        )

    )

    a, b = st.columns(2)

    a.metric(

        "Unplanned Losses",

        fmt_minutes(
            time_summary.get("unplanned_losses")
        )

    )

    b.metric(

        "Running Time",

        fmt_minutes(
            time_summary.get("running_min")
        )

    )

    # =====================================
    # HISTORICAL KPI
    # =====================================

    st.divider()

    st.subheader("Historical KPI")

    a, b, c, d = st.columns(4)

    a.metric(
        "Availability",
        fmt_pct(kpi.get("availability"))
    )

    b.metric(
        "Performance",
        fmt_pct(kpi.get("performance"))
    )

    c.metric(
        "Quality",
        fmt_pct(kpi.get("quality"))
    )

    actual_oee = kpi.get("oee")

    target_oee = standard.get("ho_oee_target")

    if (
        isinstance(actual_oee, (int, float))
        and isinstance(target_oee, (int, float))
    ):

        gap = (actual_oee - target_oee) * 100

        d.metric(

            "OEE",

            fmt_pct(actual_oee),

            delta=f"{gap:+.2f} pp vs target"

        )

    else:

        d.metric(
            "OEE",
            fmt_pct(actual_oee)
        )

    a, b, c, d = st.columns(4)

    a.metric(

        "Planned Capacity",

        fmt_number(
            kpi.get("planned_capacity")
        )

    )

    b.metric(

        "Reject Rate",

        fmt_pct(
            kpi.get("reject_rate")
        )

    )

    c.metric(

        "Downtime Rate",

        fmt_pct(
            kpi.get("downtime_rate")
        )

    )

    d.metric(

        "Utilization",

        fmt_pct(
            kpi.get("utilization")
        )

    )

    st.caption(
        "Historical KPI values are taken "
        "from the original audit snapshot."
    )

    # =====================================
    # AUDIT INFORMATION
    # =====================================

    st.divider()

    with st.expander("Audit Information"):

        st.write(

            "Created By:",

            production.get("created_by")

        )

        st.write(

            "Created At:",

            production.get("created_at")

        )

        st.write(

            "Updated At:",

            production.get("updated_at")

        )

        st.write(

            "Audit Records:",

            len(selected["audits"])

        )
