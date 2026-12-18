"""Frozen final v2: four distinct real Berka clients. No fabricated purchases.
Run: python scripts/build_data.py. Requires pandas; raw sources included.
"""
from pathlib import Path
from decimal import Decimal, ROUND_HALF_UP
import json, hashlib
import pandas as pd

ROOT=Path(__file__).resolve().parents[1]
ACCOUNTS=[887,6273,3096,4434]
PURPOSES={'POJISTNE':'insurance_payment','SLUZBY':'bank_fee','UROK':'interest_income',
 'SANKC. UROK':'overdraft_interest','SIPO':'household_payment','DUCHOD':'pension_income','UVER':'loan_payment'}
def units(v):return int((Decimal(str(v))*100).quantize(Decimal('1'),rounding=ROUND_HALF_UP))
def save(d,name):d.to_csv(ROOT/'data'/name,index=False,encoding='utf-8-sig',lineterminator='\n')
def read(name):return pd.read_csv(ROOT/'source'/(name+'.asc'),sep=';',keep_default_na=False)
def features(t):
 d=pd.to_datetime(t.date.astype(str),format='%y%m%d')
 return pd.DataFrame({'transaction_id':'BK'+t.trans_id.astype(str),'account_id':t.account_id,
 'date':d.dt.strftime('%Y-%m-%d'),'amount':t.amount.map(units),
 'direction':t.type.map({'PRIJEM':'credit','VYDAJ':'debit','VYBER':'debit'}),
 'operation':t.operation.replace('','unknown'),'month_number':d.dt.month,'day_of_month':d.dt.day})
def main():
 for name in ['data','reports']: (ROOT/name).mkdir(exist_ok=True)
 provenance=json.loads((ROOT/'source/provenance.json').read_text())
 for name,meta in provenance['files'].items():
  assert hashlib.sha256((ROOT/'source'/name).read_bytes()).hexdigest()==meta['sha256'],f'Source changed: {name}'
 t=read('trans');disp=read('disp');client=read('client');district=read('district');account=read('account')
 assert len(t)==1056320 and len(account)==4500
 assert t.trans_id.is_unique
 assert set(t.type)<= {'PRIJEM','VYDAJ','VYBER'}
 t['k_symbol']=t.k_symbol.str.strip()
 sub=t[t.account_id.isin(ACCOUNTS)].copy()
 owners=disp[disp.account_id.isin(ACCOUNTS)]
 assert len(owners)==4 and owners.type.eq('OWNER').all() and owners.client_id.nunique()==4
 a2c=dict(zip(owners.account_id,owners.client_id))
 out=features(sub)
 out['customer_id']=sub.account_id.map(a2c).map(lambda n:f'BK_C{n}')
 out['source_transaction_id']=sub.trans_id
 out['source_type']=sub.type
 out['source_k_symbol']=sub.k_symbol
 out['balance_after']=sub.balance.map(units)
 out['currency']='CZK';out['amount_unit']='minor_0.01_CZK'
 out['category']=sub.k_symbol.map(PURPOSES).fillna('unknown')
 out['category_source']=out.category.eq('unknown').map({True:'not_labeled_in_source',False:'source_bank_purpose_code'})
 out['is_anomaly']=pd.Series(pd.NA,index=out.index,dtype='Int64')
 for key in ['time','merchant','mcc']:out[key]=''
 out['channel']=sub.operation.map({'VYBER KARTOU':'card_withdrawal','VKLAD':'cash','VYBER':'cash','PREVOD Z UCTU':'transfer','PREVOD NA UCET':'transfer'}).fillna('unknown')
 # Display-only translation of known bank codes. It is not original merchant text,
 # and MUST NOT be a classifier input, since it encodes the target label.
 out['description']=sub.operation.replace('','unknown')+' | '+sub.k_symbol.replace('','purpose unavailable')
 out['description_source']='generated_display_of_bank_codes_not_merchant_text'
 out['signed_amount']=out.amount.where(out.direction.eq('credit'),-out.amount)
 out['analysis_window']=out.date.between('1995-01-01','1998-12-31').astype(int)
 out=out.sort_values(['customer_id','date','source_transaction_id']).reset_index(drop=True)
 assert out.amount.gt(0).all() and out.transaction_id.is_unique and out.direction.notna().all()
 save(out,'transactions_history.csv');core=out[out.analysis_window.eq(1)].copy();save(core,'transactions.csv')
 sample=core.groupby('customer_id',group_keys=False).head(5);save(sample,'sample_transactions.csv')
 # Dates identify transaction days only: no inferred intraday sequence/closing balance.
 monthly=[]
 for cid,g in core.groupby('customer_id'):
  for period in pd.period_range('1995-01','1998-12',freq='M'):
   m=str(period);h=g[g.date.str[:7].eq(m)];credit=h[h.direction.eq('credit')];debit=h[h.direction.eq('debit')]
   monthly.append(dict(customer_id=cid,month=m,credit_total=int(credit.amount.sum()),
    debit_total=int(debit.amount.sum()),net_cashflow=int(h.signed_amount.sum()),
    noninterest_credit=int(credit.loc[~credit.category.eq('interest_income'),'amount'].sum()),
    pension_credit=int(credit.loc[credit.category.eq('pension_income'),'amount'].sum()),
    labeled_household_debit=int(debit.loc[debit.category.eq('household_payment'),'amount'].sum()),
    labeled_loan_debit=int(debit.loc[debit.category.eq('loan_payment'),'amount'].sum()),
    labeled_insurance_debit=int(debit.loc[debit.category.eq('insurance_payment'),'amount'].sum()),
    unknown_purpose_debit=int(debit.loc[debit.category.eq('unknown'),'amount'].sum()),
    transaction_count=len(h),currency='CZK',amount_unit='minor_0.01_CZK'))
 monthly=pd.DataFrame(monthly);save(monthly,'monthly_cashflow.csv')
 save(monthly[monthly.month.lt('1998-10')],'forecast_train.csv')
 save(monthly[monthly.month.ge('1998-10')],'forecast_test.csv')
 for cid,h in core.groupby('customer_id'):
  assert int(h.signed_amount.sum())==int(monthly.loc[monthly.customer_id.eq(cid),'net_cashflow'].sum())
 crows=[]
 for aid in ACCOUNTS:
  cid=a2c[aid];r=client[client.client_id.eq(cid)].iloc[0];b=f'{int(r.birth_number):06d}'
  mm=int(b[2:4]);female=mm>50;mm=mm-50 if female else mm
  born=pd.Timestamp(year=1900+int(b[:2]),month=mm,day=int(b[4:]))
  dr=district[district.A1.eq(r.district_id)].iloc[0]
  h=out[out.account_id.eq(aid)]
  age=1998-born.year-((12,31)<(born.month,born.day))
  crows.append(dict(customer_id=f'BK_C{cid}',source_client_id=int(cid),account_id=aid,
   birth_date=born.strftime('%Y-%m-%d'),sex='F' if female else 'M',age_at_1998_12_31=age,
   residence_district_id=int(r.district_id),residence_district=str(dr.A2),region=str(dr.A3),
   account_open_date=pd.to_datetime(str(account.loc[account.account_id.eq(aid),'date'].iloc[0]),format='%y%m%d').strftime('%Y-%m-%d'),
   history_start=h.date.min(),history_end=h.date.max(),history_transactions=len(h),
   occupation='',household_size='',verified_monthly_income='',currency='CZK'))
 save(pd.DataFrame(crows),'customers.csv')
 totals=core.assign(month=core.date.str[:7]).groupby(['customer_id','month','category','direction'],as_index=False).amount.sum().rename(columns={'amount':'total'})
 save(totals,'monthly_category_totals.csv')
 for name in ['order','loan','card','disp','account']:
  d=read(name)
  if 'account_id' in d:d=d[d.account_id.isin(ACCOUNTS)]
  elif name=='card':d=d[d.disp_id.isin(owners.disp_id)]
  save(d,f'{name}_selected.csv')
 # Background bank-purpose learning: outside the four demo accounts, pre-1998.
 # k_symbol and display descriptions are excluded from feature columns.
 bg=t[~t.account_id.isin(ACCOUNTS)&t.k_symbol.isin(PURPOSES)&t.date.lt(980101)]
 train=pd.concat([g.sample(min(5000,len(g)),random_state=42) for _,g in bg.groupby('k_symbol')],ignore_index=True)
 feat=features(train);feat['category']=train.k_symbol.map(PURPOSES);save(feat,'purpose_classifier_train.csv')
 test=core[core.date.ge('1998-01-01')&~core.category.eq('unknown')]
 save(test[list(feat.columns)],'purpose_classifier_test.csv')
 save(core[['transaction_id','customer_id','category','category_source']],'reference_categories.csv')
 report={'package_version':'2.0.0_FINAL','status':'PASS','real_clients':4,'distinct_single_owner_accounts':4,
 'source_total_accounts':4500,'source_total_clients':len(client),'source_total_transactions':len(t),
 'selected_account_ids':ACCOUNTS,'history_transactions':len(out),'core_transactions':len(core),
 'shared_window':['1995-01-01','1998-12-31'],'months_per_client':48,'monthly_rows':len(monthly),
 'forecast_training_months_per_client':45,'forecast_test_months':['1998-10','1998-11','1998-12'],
 'classifier_training_rows':len(feat),'classifier_test_rows':len(test),
 'classifier_training_excludes_demo_accounts':True,'classifier_training_excludes_1998':True,
 'classifier_task':'7 bank-purpose classes, not grocery/restaurant merchant classes',
 'unknown_purpose_core_rows':int(core.category.eq('unknown').sum()),
 'category_counts':core.category.value_counts().astype(int).to_dict(),
 'all_selected_values_come_from_original_rows':True,'monthly_cashflow_exactly_reconciles_transaction_sums':True,
 'transaction_time_or_intraday_order_invented':False,'synthetic_customer_records':0,
 'anomaly_ground_truth_available':False,'unavailable_features_nullable':True,
 'balance_note':'Reported source balances retained. Intraday order is unknown; no fabricated monthly closing balance is produced.',
 'currency':'CZK','amount_unit':'integer hundredths of CZK; divide by 100 for display'}
 (ROOT/'reports/validation_report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
 print(json.dumps(report,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
