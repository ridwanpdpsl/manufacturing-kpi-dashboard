import streamlit as st
import pandas as pd
from connection_test import show_connection_test
from production_entry import show_production_entry
from auth import require_login, show_user_sidebar, has_role
import plotly.express as px
from data_processing import read_report, demo, RATES
st.set_page_config(page_title='Manufacturing KPI Dashboard',page_icon='🏭',layout='wide')

user = require_login()
show_user_sidebar(user)

menu_options = ["Production Dashboard"]

if has_role(user, ["SUPER_ADMIN"]):
    menu_options.append("Production Entry")
    menu_options.append("Database Connection")

page = st.sidebar.radio(
    "Navigation",
    menu_options
)

if page == "Database Connection":
    if not has_role(user, ["SUPER_ADMIN"]):
        st.error("Access denied.")
        st.stop()

    show_connection_test()
    st.stop()

if page == "Production Entry":

    if not has_role(user, ["SUPER_ADMIN"]):
        st.error("Access denied.")
        st.stop()

    show_production_entry(user)
    st.stop()
st.title('Manufacturing KPI Dashboard')
st.caption('Daily production performance | Excel-powered analytics')
with st.sidebar:
    st.header('Data source')
    uploaded=st.file_uploader('Upload DAILY PASS workbook',type=['xlsx'])
    st.caption('Use authorized or anonymized data only. Public cloud hosting is not suitable for confidential production data without approval.')
try:
    df,branch,date=read_report(uploaded.getvalue()) if uploaded else demo()
except Exception as e:
    st.error(f'Unable to read workbook: {e}'); st.stop()
if not uploaded: st.info('Demo mode — fictional production data. Upload your Excel report to view actual results.')
st.subheader(f'{branch or "Unknown plant"} | {date.strftime("%d %b %Y") if hasattr(date,"strftime") else date or "Unknown date"}')
with st.sidebar:
    products=st.multiselect('Product',sorted(df.Product.unique()),default=sorted(df.Product.unique()))
    subset=df[df.Product.isin(products)]
    machines=st.multiselect('Machine',sorted(subset.Machine.unique()),default=sorted(subset.Machine.unique()))
d=subset[subset.Machine.isin(machines)].copy()
if d.empty: st.warning('Select at least one machine and product.'); st.stop()
def total(c): return d[c].sum(min_count=1)
def fmt(v): return 'N/A' if pd.isna(v) else f'{v:,.0f}'
def pct(v): return 'N/A' if pd.isna(v) else f'{v:.2%}'
a,b,c,e=st.columns(4)
a.metric('Planned capacity',fmt(total('Planned capacity'))); b.metric('Total output',fmt(total('Total output'))); c.metric('Good output',fmt(total('Good output'))); e.metric('Reject (pcs)',fmt(total('Reject')))
a,b,c,e=st.columns(4)
for col,key in zip([a,b,c,e],['OEE','Reject rate','Downtime','Utilization']): col.metric('Mean '+key,pct(d[key].mean()))
st.caption('Mean KPIs are unweighted averages of available machine values, not Excel TOTAL rows. Missing values are excluded; output sums exclude missing cells.')
left,right=st.columns(2)
with left:
    st.subheader('Production vs plan')
    st.plotly_chart(px.bar(d,x='Machine',y=['Planned capacity','Total output','Good output'],barmode='group'),use_container_width=True)
with right:
    st.subheader('OEE vs target')
    fig=px.bar(d,x='Machine',y=['OEE','OEE target'],barmode='group'); fig.update_yaxes(tickformat='.0%'); st.plotly_chart(fig,use_container_width=True)
left,right=st.columns(2)
for panel,key,target in [(left,'Reject rate','Reject target'),(right,'Downtime','Downtime target')]:
    with panel:
        st.subheader(key+' vs target'); fig=px.bar(d,x='Machine',y=[key,target],barmode='group'); fig.update_yaxes(tickformat='.1%'); st.plotly_chart(fig,use_container_width=True)
st.subheader('Data validation')
flags=d[(d.OEE>1)|(d.Downtime<0)|d.OEE.isna()|d['Reject rate'].isna()|d.Downtime.isna()]
if len(flags): st.warning(f'{len(flags)} machine records have missing KPI values, OEE above 100%, or negative downtime. Original values are preserved.'); st.dataframe(flags[['Machine','OEE','Reject rate','Downtime','Excel row']],hide_index=True)
else: st.success('No flagged KPI records under the current checks.')
st.subheader('Machine performance details')
st.dataframe(d,hide_index=True,column_config={k:st.column_config.NumberColumn(k,format='percent') for k in RATES},use_container_width=True)
st.download_button('Download filtered CSV',d.to_csv(index=False).encode('utf-8-sig'),'manufacturing_kpi.csv','text/csv')
st.caption('Source: DAILY PASS saved Excel values. Recalculate and save the workbook in Excel before uploading. One report date per upload.')
