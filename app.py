
import streamlit as st
import pandas as pd
import plotly.express as px

from connection_test import show_connection_test
from production_entry import show_production_entry
from production_history import show_production_history
from auth import require_login, show_user_sidebar, has_role

from data_processing import (
    read_report,
    demo,
    RATES,
    normalize_data
)


st.set_page_config(
    page_title="Manufacturing KPI Dashboard",
    page_icon="🏭",
    layout="wide"
)


# ==========================================
# AUTHENTICATION
# ==========================================

user = require_login()

show_user_sidebar(user)


# ==========================================
# NAVIGATION
# ==========================================

menu_options = ["Production Dashboard"]

if has_role(user, ["SUPER_ADMIN"]):
    menu_options.append("Production Entry")
    menu_options.append("Production History")
    menu_options.append("Database Connection")


page = st.sidebar.radio(
    "Navigation",
    menu_options
)


if page == "Database Connection":

    if not has_role(user, ["SUPER_ADMIN"]):
        st.error("Access denied.")
        st.stop()

    show_connection_test(user) if False else show_connection_test()
    st.stop()


if page == "Production History":

    if not has_role(user, ["SUPER_ADMIN"]):
        st.error("Access denied.")
        st.stop()

    show_production_history(user)
    st.stop()


if page == "Production Entry":

    if not has_role(user, ["SUPER_ADMIN"]):
        st.error("Access denied.")
        st.stop()

    show_production_entry(user)
    st.stop()


# ==========================================
# PRODUCTION DASHBOARD
# ==========================================

st.title("Manufacturing KPI Dashboard")

st.caption(
    "Daily production performance | Excel-powered analytics"
)


# ==========================================
# DATA SOURCE
# ==========================================

with st.sidebar:

    st.header("Data source")

    uploaded = st.file_uploader(
        "Upload DAILY PASS workbook",
        type=["xlsx"]
    )

    st.caption(
        "Use authorized or anonymized data only."
    )


try:

    if uploaded:
        df, branch, date = read_report(
            uploaded.getvalue()
        )
    else:
        df, branch, date = demo()

    df = normalize_data(df)

except Exception as e:

    st.error(f"Unable to read workbook: {e}")
    st.stop()


if not uploaded:

    st.info(
        "Demo mode — fictional production data. "
        "Upload your Excel report to view actual results."
    )


report_date = (
    date.strftime("%d %b %Y")
    if hasattr(date, "strftime")
    else date or "Unknown date"
)

st.subheader(
    f'{branch or "Unknown plant"} | {report_date}'
)


# ==========================================
# FILTERS
# ==========================================

with st.sidebar:

    product_options = sorted(
        df["Product"].unique()
    )

    products = st.multiselect(
        "Product",
        product_options,
        default=product_options
    )

    subset = df[
        df["Product"].isin(products)
    ]

    machine_options = sorted(
        subset["Machine"].unique()
    )

    machines = st.multiselect(
        "Machine",
        machine_options,
        default=machine_options
    )


d = subset[
    subset["Machine"].isin(machines)
].copy()


if d.empty:

    st.warning(
        "Select at least one machine and product."
    )

    st.stop()


# ==========================================
# HELPER FUNCTIONS
# ==========================================

def total(c):

    return d[c].sum(min_count=1)


def fmt(v):

    return "N/A" if pd.isna(v) else f"{v:,.0f}"


def pct(v):

    return "N/A" if pd.isna(v) else f"{v:.2%}"


def show_comparison_chart(
    title,
    columns,
    percentage=False
):

    st.subheader(title)

    chart_data = d[
        ["Machine"] + columns
    ].copy()

    for col in columns:

        chart_data[col] = pd.to_numeric(
            chart_data[col],
            errors="coerce"
        ).astype("float64")

    if chart_data[columns].isna().all().all():

        st.info("No data available.")
        return

    if chart_data[columns[0]].isna().all():

        st.caption(
            "Actual values are unavailable. "
            "Only available series are displayed."
        )

    fig = px.bar(
        chart_data,
        x="Machine",
        y=columns,
        barmode="group"
    )

    if percentage:

        fig.update_yaxes(
            tickformat=".1%"
        )

    fig.update_layout(
        legend_title_text=""
    )

    st.plotly_chart(
        fig,
        use_container_width=True
    )


# ==========================================
# PRODUCTION KPI
# ==========================================

a, b, c, e = st.columns(4)

a.metric(
    "Planned capacity",
    fmt(total("Planned capacity"))
)

b.metric(
    "Total output",
    fmt(total("Total output"))
)

c.metric(
    "Good output",
    fmt(total("Good output"))
)

e.metric(
    "Reject (pcs)",
    fmt(total("Reject"))
)


a, b, c, e = st.columns(4)

for col, key in zip(
    [a, b, c, e],
    ["OEE", "Reject rate", "Downtime", "Utilization"]
):

    col.metric(
        "Mean " + key,
        pct(d[key].mean())
    )


st.caption(
    "Mean KPIs are unweighted averages of "
    "available machine values. "
    "Missing values are excluded."
)


# ==========================================
# CHARTS
# ==========================================

left, right = st.columns(2)

with left:

    show_comparison_chart(
        "Production vs plan",
        [
            "Planned capacity",
            "Total output",
            "Good output"
        ]
    )


with right:

    show_comparison_chart(
        "OEE vs target",
        ["OEE", "OEE target"],
        percentage=True
    )


left, right = st.columns(2)

with left:

    show_comparison_chart(
        "Reject rate vs target",
        ["Reject rate", "Reject target"],
        percentage=True
    )


with right:

    show_comparison_chart(
        "Downtime vs target",
        ["Downtime", "Downtime target"],
        percentage=True
    )


# ==========================================
# DATA VALIDATION
# ==========================================

st.subheader("Data validation")

flags = d[
    (d["OEE"] > 1)
    | (d["Downtime"] < 0)
    | d["OEE"].isna()
    | d["Reject rate"].isna()
    | d["Downtime"].isna()
]


if not flags.empty:

    st.warning(
        f"{len(flags)} machine records have "
        "missing KPI values, OEE above 100%, "
        "or negative downtime. "
        "Original numeric values are preserved."
    )

    st.dataframe(
        flags[
            [
                "Machine",
                "OEE",
                "Reject rate",
                "Downtime",
                "Excel row"
            ]
        ],
        hide_index=True
    )

else:

    st.success(
        "No flagged KPI records under the current checks."
    )


# ==========================================
# MACHINE PERFORMANCE DETAILS
# ==========================================

st.subheader("Machine performance details")

st.dataframe(
    d,
    hide_index=True,
    column_config={
        k: st.column_config.NumberColumn(
            k,
            format="percent"
        )
        for k in RATES
    },
    use_container_width=True
)


# ==========================================
# EXPORT
# ==========================================

st.download_button(
    "Download filtered CSV",
    d.to_csv(index=False).encode("utf-8-sig"),
    "manufacturing_kpi.csv",
    "text/csv"
)

st.caption(
    "Source: DAILY PASS saved Excel values. "
    "Recalculate and save the workbook in Excel "
    "before uploading. One report date per upload."
)
