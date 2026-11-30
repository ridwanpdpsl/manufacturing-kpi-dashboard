import pandas as pd
from openpyxl import load_workbook
from io import BytesIO

COLS = {2:'Machine',5:'Product',6:'Cycle time',7:'Cavity',8:'Days',9:'Full day',10:'Available capacity',11:'Planned capacity',13:'Total output',15:'Good output',16:'Reject',17:'OEE target',18:'Reject target',19:'Downtime target',21:'Utilization',22:'OEE',23:'Reject rate',24:'Downtime'}
RATES = ['OEE target','Reject target','Downtime target','Utilization','OEE','Reject rate','Downtime']
def read_report(raw):
    wb=load_workbook(BytesIO(raw),data_only=True,read_only=True)
    try:
        if 'DAILY PASS' not in wb.sheetnames: raise ValueError('Sheet DAILY PASS not found.')
        s=wb['DAILY PASS']
        if s['M12'].value!='TOP' or s['V12'].value!='OEE': raise ValueError('Unexpected report layout. Use the original DAILY PASS template.')
        branch,date=s['D7'].value,s['D8'].value
        rows=[]
        for i,row in enumerate(s.iter_rows(min_row=13,max_col=24,values_only=True),13):
            if not row[1] or str(row[1]).strip().upper().startswith('TOTAL') or not row[4]: continue
            item={name:row[col-1] for col,name in COLS.items()}
            item['Excel row']=i
            rows.append(item)
        df=pd.DataFrame(rows)
        if df.empty: raise ValueError('No machine records found.')
        for c in COLS.values():
            if c not in ('Machine','Product'): df[c]=pd.to_numeric(df[c],errors='coerce')
        for c in ('Machine','Product'): df[c]=df[c].astype(str).str.strip()
        return df,branch,date
    finally: wb.close()

def demo():
    rows=[]
    for i,(machine,product,plan,top,good) in enumerate([('IMM-01','PET preform',50000,47000,46500),('IMM-02','PET preform',50000,44000,43000),('BM-01','HDPE bottle',30000,28000,27500),('CCM-01','Closure',100000,97000,96500)]):
        rows.append({'Machine':machine,'Product':product,'Planned capacity':plan,'Available capacity':plan,'Total output':top,'Good output':good,'Reject':top-good,'OEE':good/plan,'Reject rate':(top-good)/top,'Downtime':None,'Utilization':1,'OEE target':.94,'Reject target':.01,'Downtime target':.03,'Cycle time':None,'Cavity':None,'Days':1,'Full day':1,'Excel row':None})
    return pd.DataFrame(rows),'Demo plant','Sample data'
