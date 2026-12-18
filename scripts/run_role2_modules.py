"""Reproducible role-2 execution and 3-month fixed-origin holdout evaluation.

Only data/forecast_train.csv is passed to the forecaster. Holdout is opened
solely *after* predictions exist, to compute errors. All csv/json amounts are
integer 0.01 CZK except explicitly *_CZK fields.
"""
from __future__ import annotations

from pathlib import Path
import json, math, sys
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pfm.analytics import monthly_summary, insights
from pfm.forecast import forecast_cashflow, _predict
from pfm.budget_optimizer import recommend_budget
from pfm.anomaly import detect
from pfm.health_score import score


def _method_pred(train: pd.DataFrame, cid: str, method: str) -> pd.DataFrame:
    g = train[train.customer_id.eq(cid)].sort_values('month')
    inc = _predict(g.credit_total.to_numpy(float), 3, method)
    exp = _predict(g.debit_total.to_numpy(float), 3, method)
    base = pd.Period(g.month.iloc[-1], freq='M')
    return pd.DataFrame({'month':[str(base + j) for j in range(1,4)],
                         'income_pred':np.rint(inc).astype(int),
                         'expense_pred':np.rint(exp).astype(int)})


def _metric(actual: pd.DataFrame, estimate: pd.DataFrame, cid: str, method: str) -> dict:
    t = actual.sort_values('month').merge(estimate, on='month', validate='one_to_one')
    if len(t) != 3:
        raise AssertionError('Each customer must have exactly 3 aligned test months')
    in_error = np.abs(t.credit_total.to_numpy(float) - t.income_pred.to_numpy(float))
    ex_error = np.abs(t.debit_total.to_numpy(float) - t.expense_pred.to_numpy(float))
    net_pred = t.income_pred.to_numpy(float)-t.expense_pred.to_numpy(float)
    net_error = np.abs(t.net_cashflow.to_numpy(float) - net_pred)
    return {'customer_id':cid, 'method':method, 'test_months':3,
            'MAE_income_minor':round(float(in_error.mean()),3),
            'MAE_expense_minor':round(float(ex_error.mean()),3),
            'MAE_net_minor':round(float(net_error.mean()),3),
            'MAE_net_CZK':round(float(net_error.mean()/100),3)}


def main():
    train = pd.read_csv(ROOT/'data/forecast_train.csv')
    test = pd.read_csv(ROOT/'data/forecast_test.csv')
    raw = pd.read_csv(ROOT/'data/transactions.csv')
    ids = sorted(raw.customer_id.unique())
    if set(train.customer_id) != set(ids) or set(test.customer_id) != set(ids):
        raise AssertionError('Train/test and raw customer IDs do not agree')
    if not (train.month.max() < test.month.min()):
        raise AssertionError('Date leakage: training and holdout months overlap')
    if not (len(raw) == 1336 and len(ids) == 4 and len(train) == 180 and len(test) == 12):
        raise AssertionError('Unexpected Berka v2 data size; review data contract')
    out = ROOT/'reports';out.mkdir(exist_ok=True)
    summaries=[]; explanations=[]; forecasts=[]; metrics=[]; actual_predictions=[]
    anomaly=[]; budgets=[]; health=[]
    config = json.loads((ROOT/'config/user_inputs.json').read_text(encoding='utf-8'))
    configs = config.get('customers',{})
    for cid in ids:
        s = monthly_summary(raw, cid);s.insert(0,'customer_id',cid);summaries.append(s)
        explanations.extend({'customer_id':cid,'insight':message} for message in insights(raw,cid))
        f = forecast_cashflow(train,cid,3)
        if f.month.tolist() != sorted(test[test.customer_id.eq(cid)].month.tolist()):
            raise AssertionError('Forecast months are not aligned with test months')
        f.insert(0,'customer_id',cid)
        forecasts.append(f)
        real = test[test.customer_id.eq(cid)][['month','credit_total','debit_total','net_cashflow']].copy()
        for method in ('MA3','HoltWinters_add12'):
            predicted = _method_pred(train,cid,method)
            metrics.append(_metric(real,predicted,cid,method))
        selected = f[['month','income_pred','expense_pred']]
        metrics.append(_metric(real,selected,cid,'selected_train_only'))
        compared = real.merge(f, on='month', validate='one_to_one')
        # customer_id is already carried by the forecast table.
        actual_predictions.append(compared)
        supplied = configs.get(cid,{})
        budgets.append({'customer_id':cid,**recommend_budget(raw,cid,supplied.get('goal_amount_minor'),
                        supplied.get('goal_months'),supplied.get('verified_monthly_income_minor'))})
        health.append({'customer_id':cid,**score(raw,cid,supplied)})
        a = detect(raw,cid); a.insert(0,'customer_id',cid);anomaly.append(a)
    def save_csv(data, name):
        pd.DataFrame(data).to_csv(out/name, index=False, encoding='utf-8-sig')
    combined_summary = pd.concat(summaries,ignore_index=True)
    save_csv(combined_summary,'role2_monthly_summary.csv')
    save_csv(explanations,'role2_insights.csv')
    save_csv(pd.concat(forecasts,ignore_index=True),'role2_forecasts.csv')
    save_csv(metrics,'role2_forecast_metrics.csv')
    save_csv(pd.concat(actual_predictions,ignore_index=True),'role2_forecast_test_comparison.csv')
    save_csv(pd.concat(anomaly,ignore_index=True),'role2_anomaly_results.csv')
    (out/'role2_budget_results.json').write_text(json.dumps(budgets,ensure_ascii=False,indent=2),encoding='utf-8')
    (out/'role2_health_results.json').write_text(json.dumps(health,ensure_ascii=False,indent=2),encoding='utf-8')
    demo_id='BK_C3745'
    scenarios={
        'warning':'The following user-entered values are hypothetical DEMO inputs, not bank observations.',
        'customer_id':demo_id,
        'inputs_minor_CZK':{'goal_amount_minor':3000000,'goal_months':6,'verified_monthly_income_minor':2500000,
                            'total_emergency_fund_minor':5000000},
        'budget':recommend_budget(raw,demo_id,3000000,6,monthly_income=2500000),
        'health':score(raw,demo_id,{'verified_monthly_income_minor':2500000,'total_emergency_fund_minor':5000000})
    }
    (out/'role2_demo_scenarios.json').write_text(json.dumps(scenarios,ensure_ascii=False,indent=2),encoding='utf-8')
    for cid in ids:
        d=combined_summary[(combined_summary.customer_id.eq(cid)) & combined_summary.direction.eq('debit')].copy()
        p=d.pivot_table(index='month',columns='category',values='total',aggfunc='sum',fill_value=0)/100
        ax=p.plot(figsize=(10.5,4.6), linewidth=1.6)
        ax.set_title(f'Observed monthly debits by bank purpose | {cid}')
        ax.set_xlabel('Month (1995-1998)');ax.set_ylabel('CZK')
        ax.grid(alpha=.22);ax.legend(fontsize=7,loc='upper left',bbox_to_anchor=(1,1))
        plt.tight_layout();plt.savefig(out/f'role2_monthly_{cid}.png',dpi=180);plt.close()
    met = pd.DataFrame(metrics)
    plt.figure(figsize=(10,4.8))
    selected=met[met.method.eq('selected_train_only')]
    plt.bar(selected.customer_id,selected.MAE_net_CZK)
    plt.title('Holdout MAE of model selected on training only (Oct-Dec 1998)')
    plt.ylabel('Net-cashflow MAE (CZK)');plt.grid(axis='y',alpha=.25)
    plt.tight_layout();plt.savefig(out/'role2_forecast_mae.png',dpi=180);plt.close()
    status={'status':'PASS','customer_count':len(ids),'transaction_count':len(raw),
            'train_months_per_customer':45,'holdout_months_per_customer':3,
            'unit':'0.01 CZK per integer','forecast_selection':'rolling-origin within training only',
            'test_information_used_in_fit':False,
            'test_information_used_in_model_selection':False,
            'anomaly_ground_truth_available':False,
            'health_complete_without_user_inputs':False,
            'sources_of_demo_income_or_goal':'explicitly hypothetical; not present in bank data',
            'selected_method_MAE_net_CZK':round(float(selected.MAE_net_CZK.mean()),2)}
    (out/'role2_run_status.json').write_text(json.dumps(status,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(status,ensure_ascii=False,indent=2))

if __name__=='__main__':main()
