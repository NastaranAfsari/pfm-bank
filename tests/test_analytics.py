import pandas as pd
from pfm.analytics import monthly_summary, insights
from pfm.forecast import forecast_cashflow
from pfm.budget_optimizer import recommend_budget
from pfm.anomaly import detect
from pfm.health_score import score


def sample():
    rows=[]
    for m in range(1,9):
        for direction,cat,amt in [('credit','pension_income',10000),('debit','household_payment',4000),('debit','bank_fee',100)]:
            rows.append({'customer_id':'A','transaction_id':f'{m}-{direction}-{cat}','date':f'2025-{m:02d}-10','amount':amt,'direction':direction,'category':cat})
    return pd.DataFrame(rows)


def test_monthly_summary_and_empty_customer():
    d=sample(); s=monthly_summary(d,'A')
    assert {'month','category','total','direction'} == set(s.columns)
    assert len(s)==24 and s.total.dtype.kind in 'iu'
    assert monthly_summary(d,'missing').empty


def test_insights_returns_persian_list():
    result=insights(sample(),'A')
    assert isinstance(result,list) and result and all(isinstance(x,str) for x in result)


def test_forecast_horizon_and_empty():
    d=pd.DataFrame({'customer_id':['A']*8,'month':[f'2025-{i:02d}' for i in range(1,9)],'net_cashflow':range(100,900,100)})
    f=forecast_cashflow(d,'A',3)
    assert len(f)==3 and f.month.tolist()==['2025-09','2025-10','2025-11']
    assert f.net_cashflow_pred.notna().all()
    assert forecast_cashflow(d,'X').empty


def test_budget_requires_goal_and_validates():
    d=sample()
    assert recommend_budget(d,'A',None,None)['status']=='needs_user_goal'
    assert recommend_budget(d,'A',10000,0)['status']=='invalid_input'
    r=recommend_budget(d,'A',10000,5,monthly_income=20000)
    assert r['status']=='ok' and r['monthly_saving']==2000
    assert 'spending_cap' in r['budget']


def test_anomaly_empty_and_required_columns():
    d=sample(); a=detect(d,'A')
    assert set(['transaction_id','score','flag','status','reason']).issubset(a.columns)
    assert detect(d,'X').empty


def test_health_missing_inputs_then_complete():
    d=sample()
    r=score(d,'A')
    assert r['status']=='needs_inputs' and r['score'] is None
    u={'verified_monthly_income_minor':20000,'goal_amount_minor':10000,'goal_months':5,
       'total_emergency_fund_minor':60000,'historical_budget_minor':10000}
    r=score(d,'A',u)
    assert r['status']=='ok' and 0 <= r['score'] <= 100
