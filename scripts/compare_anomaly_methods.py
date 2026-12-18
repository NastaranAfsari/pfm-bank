"""Unsupervised comparison on Oct-Dec 1998, without fraud labels.

Isolation Forest fits BEFORE the holdout; robust Z-screen updates its history
only using earlier calendar days. Neither reports Precision or Recall.
"""
from pathlib import Path
import sys
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from pfm.anomaly import detect


def main():
    d=pd.read_csv(ROOT/'data/transactions.csv',parse_dates=['date'])
    rows=[]
    for cid,g in d.groupby('customer_id'):
        past=g[g.date<'1998-10-01'].copy()
        future=g[g.date>='1998-10-01'].copy()
        robust=detect(g,cid)[['transaction_id','score','flag','status']]
        x_train=np.column_stack([np.log1p(past.amount.to_numpy(float)),past.direction.eq('credit').astype(int).to_numpy()])
        x_test=np.column_stack([np.log1p(future.amount.to_numpy(float)),future.direction.eq('credit').astype(int).to_numpy()])
        if len(past)>=20 and len(future):
            model=IsolationForest(n_estimators=250,contamination='auto',random_state=42)
            model.fit(x_train)
            pred=model.predict(x_test)==-1
            scores=-model.decision_function(x_test)
        else:
            pred=np.zeros(len(future),dtype=bool)
            scores=np.full(len(future),np.nan)
        tmp=future[['transaction_id']].copy();tmp['customer_id']=cid
        tmp['isolation_score']=scores;tmp['isolation_flag']=pred
        tmp=tmp.merge(robust,on='transaction_id',how='left',validate='one_to_one')
        rows.append(tmp)
    out=pd.concat(rows,ignore_index=True)
    out.to_csv(ROOT/'reports/role2_anomaly_method_comparison.csv',index=False,encoding='utf-8-sig')
    summary=(out.assign(agreement=out.flag.fillna(False).eq(out.isolation_flag))
             .groupby('customer_id').agg(test_transactions=('transaction_id','count'),
                     robust_flags=('flag','sum'),isolation_flags=('isolation_flag','sum'),
                     agreement_rate=('agreement','mean')).reset_index())
    summary.to_csv(ROOT/'reports/role2_anomaly_method_summary.csv',index=False,encoding='utf-8-sig')
    print(summary.to_string(index=False))

if __name__=='__main__':main()
