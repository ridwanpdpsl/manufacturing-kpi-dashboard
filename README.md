# Manufacturing KPI Dashboard
Streamlit dashboard for the DAILY PASS Excel template. Demo data is fictional. No company workbook is included.

Deploy: upload app.py, data_processing.py and requirements.txt to the root of your GitHub repository, then select app.py in Streamlit Community Cloud.

The app reads saved formula results, excludes subtotal rows, preserves missing and anomalous KPIs, and displays unweighted machine means. It does not recalculate Excel formulas or store uploads in a database. Do not upload confidential data to a public deployment without authorization.
