"""Supervised bank-purpose baseline. Not a merchant-spending classifier.
Labels are original bank k_symbol codes; feature set excludes those codes,
their translations, account IDs, source IDs, balance and future information.
"""
from pathlib import Path
import json
import numpy as np
import pandas as pd
import sklearn,joblib
from sklearn.feature_extraction import DictVectorizer
from sklearn.ensemble import RandomForestClassifier
from sklearn.pipeline import make_pipeline
from sklearn.metrics import classification_report,accuracy_score
ROOT=Path(__file__).resolve().parents[1]
def records(df):
 return [{'log_amount':float(np.log1p(r.amount)),'direction':str(r.direction),'operation':str(r.operation),'month_number':int(r.month_number),'day_of_month':int(r.day_of_month)} for r in df.itertuples()]
def main():
 tr=pd.read_csv(ROOT/'data/purpose_classifier_train.csv');te=pd.read_csv(ROOT/'data/purpose_classifier_test.csv')
 assert set(tr.account_id).isdisjoint(te.account_id)
 assert tr.date.max()<'1998-01-01' and te.date.min()>='1998-01-01'
 model=make_pipeline(DictVectorizer(),RandomForestClassifier(n_estimators=100,max_depth=14,min_samples_leaf=3,random_state=42,n_jobs=2,class_weight='balanced'))
 model.fit(records(tr),tr.category);pred=model.predict(records(te))
 report={'task':'7-class bank-purpose prediction on labeled transactions only; no claim about merchant spending or unlabeled rows','sklearn_version':sklearn.__version__,'training_rows':len(tr),'test_rows':len(te),'training_accounts':tr.account_id.nunique(),'held_out_accounts':te.account_id.nunique(),'accuracy_on_labeled_heldout_rows':accuracy_score(te.category,pred),'per_class':classification_report(te.category,pred,labels=list(model[-1].classes_),output_dict=True,zero_division=0),'not_in_features':['k_symbol','category','description','account_id','customer_id','balance','transaction_id']}
 (ROOT/'reports/classifier_metrics.json').write_text(json.dumps(report,indent=2)+'\n')
 labels=te[['transaction_id','category']].copy();labels['predicted_category']=pred
 labels.to_csv(ROOT/'reports/classifier_test_predictions.csv',index=False)
 core=pd.read_csv(ROOT/'data/transactions.csv')
 guesses=core[['transaction_id','customer_id','category','category_source']].copy()
 guesses['predicted_category']=model.predict(records(core))
 guesses['max_model_probability']=model.predict_proba(records(core)).max(axis=1)
 guesses['prediction_status']=np.where(core.category.eq('unknown'),'unverified_for_unlabeled_rows','observed_reference_available')
 guesses['probability_note']='raw_model_score_not_calibrated'
 guesses.to_csv(ROOT/'data/predictions.csv',index=False)
 (ROOT/'models').mkdir(exist_ok=True);joblib.dump(model,ROOT/'models/bank_purpose_baseline.joblib')
 print(json.dumps({k:v for k,v in report.items() if k!='per_class'},indent=2))
if __name__=='__main__':main()
