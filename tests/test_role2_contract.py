"""Integration/contract regression tests for the five person-2 modules."""
from pathlib import Path
import math
import pandas as pd
import pytest
from pfm.analytics import monthly_summary, insights
from pfm.forecast import forecast_cashflow
from pfm.budget_optimizer import recommend_budget
from pfm.anomaly import detect
from pfm.health_score import score

ROOT=Path(__file__).resolve().parents[1]

def sample():
    rows=[]
    for i in range(1,13):
        rows += [
            {'customer_id':'A','transaction_id':f'c{i}','date':f'2025-{i:02d}-10','amount':14000,'direction':'credit','category':'pension_income'},
            {'customer_id':'A','transaction_id':f'h{i}','date':f'2025-{i:02d}-11','amount':4000,'direction':'debit','category':'household_payment'},
            {'customer_id':'A','transaction_id':f'u{i}','date':f'2025-{i:02d}-12','amount':3000,'direction':'debit','category':'unknown'},
            {'customer_id':'A','transaction_id':f'f{i}','date':f'2025-{i:02d}-13','amount':100,'direction':'debit','category':'bank_fee'},
        ]
    return pd.DataFrame(rows)

def test_monthly_minor_units_unchanged():
    r=monthly_summary(sample(),'A')
    assert r.loc[(r.month=='2025-01') & (r.category=='household_payment'),'total'].item()==4000

def test_analytics_do_not_cross_customers():
    a=sample()
    b=a.copy();b['customer_id']='B';b['amount']=999999
    assert monthly_summary(pd.concat([a,b]),'A').equals(monthly_summary(a,'A'))
    assert isinstance(insights(a,'A'),list)

def test_forecast_contract_monthly_gross():
    m=ROOT/'data/forecast_train.csv'
    d=pd.read_csv(m)
    cid=d.customer_id.iloc[0]
    f=forecast_cashflow(d,cid,3)
    assert len(f)==3
    assert {'month','income_pred','expense_pred','lower','upper','net_cashflow_pred','method'}.issubset(f.columns)
    assert f.month.tolist()==['1998-10','1998-11','1998-12']
    assert f.income_pred.notna().all() and f.expense_pred.notna().all()
    assert (f.income_pred-f.expense_pred==f.net_cashflow_pred).all()
    assert f.income_pred.map(lambda a: isinstance(a,int)).all()

def test_forecast_net_only_does_not_invent_gross():
    m=pd.DataFrame({'customer_id':['A']*6,'month':[f'2025-{i:02d}' for i in range(1,7)],'net_cashflow':[100]*6})
    f=forecast_cashflow(m,'A')
    assert f.income_pred.isna().all() and f.expense_pred.isna().all()
    assert f.net_cashflow_pred.tolist()==[100]*3

def test_forecast_transaction_input_filters_customer():
    s=sample()
    s2=s.copy();s2.customer_id='B';s2.amount=999999
    a=forecast_cashflow(s,'A',2)
    b=forecast_cashflow(pd.concat([s,s2]),'A',2)
    assert a.equals(b)

def test_forecast_missing_and_bad_horizon():
    d=pd.read_csv(ROOT/'data/forecast_train.csv')
    assert forecast_cashflow(d,'nope').empty
    with pytest.raises(ValueError):forecast_cashflow(d,'BK_C1068',0)
    with pytest.raises(ValueError):forecast_cashflow(d,'BK_C1068',1.5)

def test_forecast_missing_period_implicitly_zero():
    d=pd.DataFrame({'customer_id':['A','A'], 'month':['2025-01','2025-03'],
                    'credit_total':[1000,3000], 'debit_total':[100,500]})
    out=forecast_cashflow(d,'A',1)
    assert len(out)==1 and out.month.item()=='2025-04'

def test_budget_required_status_and_keys():
    x=recommend_budget(sample(),'A',None,None)
    assert x['status']=='needs_user_goal'
    assert {'feasible','budget','monthly_saving'}.issubset(x)
    b=recommend_budget(sample(),'A',30000,6,monthly_income=14000)
    assert b['status']=='ok' and b['monthly_saving']==5000
    assert b['feasible'] is True
    assert b['budget']['household_payment']==4000
    assert b['income_basis']=='user_verified'
    assert sum(v for k,v in b['budget'].items() if k!='spending_cap')<=b['budget']['spending_cap']

def test_budget_infeasible_preserves_commitments():
    b=recommend_budget(sample(),'A',300000,1,monthly_income=14000)
    assert b['status']=='ok' and b['feasible'] is False
    assert b['budget']['household_payment']==4000

def test_budget_only_explicit_verified_income_is_salary():
    b=recommend_budget(sample(),'A',2000,2)
    assert b['status']=='ok' and b['income_basis']=='estimated_noninterest_inflow_not_salary'

def test_budget_rejects_fractional_minor_values():
    assert recommend_budget(sample(),'A',50.5,2)['status']=='invalid_input'
    assert recommend_budget(sample(),'A',500,2.4)['status']=='invalid_input'

def test_budget_only_known_bank_purpose_categories():
    b=recommend_budget(sample(),'A',0,1,monthly_income=14000)
    assert all(x in {'household_payment','unknown','bank_fee','spending_cap'} for x in b['budget'])

def test_anomaly_shape_no_fraud_claim():
    a=detect(sample(),'A')
    assert {'transaction_id','score','reason'}.issubset(a)
    assert a.transaction_id.nunique()==len(a)
    assert 'تقلب' not in ' '.join(a.reason.tolist())

def test_anomaly_same_day_is_not_past():
    d=pd.DataFrame([
        {'customer_id':'A','transaction_id':'1','date':'2025-01-01','amount':100,'direction':'debit','category':'unknown'},
        {'customer_id':'A','transaction_id':'2','date':'2025-01-01','amount':100000,'direction':'debit','category':'unknown'}])
    a=detect(d,'A')
    assert set(a.status)=={'insufficient_history'}

def test_anomaly_no_cross_customer_leakage():
    d=sample();other=d.copy();other.customer_id='B';other.amount=999999
    assert detect(d,'A').equals(detect(pd.concat([d,other]),'A'))

def test_health_income_or_fund_missing_means_no_score():
    for inp in [None, {'verified_monthly_income_minor':20000},
                {'total_emergency_fund_minor':30000}]:
        r=score(sample(),'A',inp)
        assert r['status']=='needs_inputs' and r['score'] is None

def test_health_only_two_required_inputs():
    r=score(sample(),'A',{'verified_monthly_income_minor':20000,'total_emergency_fund_minor':30000})
    assert r['status']=='ok' and isinstance(r['score'],int) and 0<=r['score']<=100
    assert set(r['components'])=={'monthly_surplus','emergency_buffer','observed_loan_burden'}
    assert math.isclose(sum(r['weights'].values()),1.0)

def test_health_zero_negative_or_missing_history():
    r=score(sample(),'A',{'verified_monthly_income_minor':0,'total_emergency_fund_minor':30000})
    assert r['status']=='invalid_inputs' and r['score'] is None
    r=score(sample(),'nobody',{'verified_monthly_income_minor':30000,'total_emergency_fund_minor':30000})
    assert r['status']=='needs_inputs' and r['score'] is None

def test_real_train_test_disjoint_and_four_customers():
    a=pd.read_csv(ROOT/'data/forecast_train.csv');b=pd.read_csv(ROOT/'data/forecast_test.csv')
    assert a.groupby('customer_id').size().tolist()==[45]*4
    assert b.groupby('customer_id').size().tolist()==[3]*4
    assert a.month.max() < b.month.min()

def test_result_never_claims_verified_salary_from_bank():
    b=recommend_budget(pd.read_csv(ROOT/'data/transactions.csv'),'BK_C1068',100000,6)
    assert b['income_basis'] != 'user_verified'
