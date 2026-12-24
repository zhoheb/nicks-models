from pathlib import Path
import json,joblib,numpy as np
from sklearn.pipeline import Pipeline
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import Ridge,LogisticRegression
from sklearn.metrics import mean_absolute_error,mean_squared_error,brier_score_loss,log_loss
from historical import build_game_features
from model_config import *
import store
ROOT=Path(__file__).resolve().parent.parent; MD=ROOT/MODEL_DIR;MD.mkdir(parents=True,exist_ok=True)
def _xy(df,target):
 feats=[c for c in df.columns if c.startswith('diff_') or c in ('weather_wind','weather_temp')]
 keep=df.filter(df[target].is_not_null())
 return keep.select(feats).to_numpy(),keep[target].to_numpy(),feats,keep
def train():
 g=build_game_features()
 train=g.filter(g['season'].is_in(TRAIN_SEASONS));val=g.filter(g['season']==VALIDATION_SEASON);test=g.filter(g['season']==TEST_SEASON)
 X,y,feats,_=_xy(train,'target_margin')
 margin=Pipeline([('imp',SimpleImputer()),('scale',StandardScaler()),('model',Ridge(alpha=12.0))]);margin.fit(X,y)
 metrics={}
 for name,d in [('validation',val),('test',test)]:
  Xd,yd,_,kd=_xy(d,'target_margin');p=margin.predict(Xd);metrics[name]={'margin_mae':float(mean_absolute_error(yd,p)),'margin_rmse':float(mean_squared_error(yd,p)**.5),'n':int(len(yd))}
 # total model
 Xt,yt,feats_t,_=_xy(train,'target_total');total=Pipeline([('imp',SimpleImputer()),('scale',StandardScaler()),('model',Ridge(alpha=12.0))]);total.fit(Xt,yt)
 for name,d in [('validation',val),('test',test)]:
  Xd,yd,_,_= _xy(d,'target_total');p=total.predict(Xd);metrics[name]['total_mae']=float(mean_absolute_error(yd,p))
 # win probability: use same football features, target actual home win
 tr=train.filter(train['target_margin'].is_not_null()).with_columns((train['target_margin']>0).cast(int).alias('home_win'))
 Xw=tr.select(feats).to_numpy();yw=tr['home_win'].to_numpy();win=Pipeline([('imp',SimpleImputer()),('scale',StandardScaler()),('model',LogisticRegression(C=.35,max_iter=2000))]);win.fit(Xw,yw)
 for name,d in [('validation',val),('test',test)]:
  kd=d.filter(d['target_margin'].is_not_null()).with_columns((d['target_margin']>0).cast(int).alias('home_win'));pr=win.predict_proba(kd.select(feats).to_numpy())[:,1]; yy=kd['home_win'].to_numpy();metrics[name]['brier']=float(brier_score_loss(yy,pr));metrics[name]['logloss']=float(log_loss(yy,pr))
 bundle={'features':feats,'margin':margin,'total':total,'win':win,'metrics':metrics,'version':'4.1-efficiency'};joblib.dump(bundle,MD/'football.joblib');store.save_run('4.1-efficiency',TRAIN_SEASONS,VALIDATION_SEASON,TEST_SEASON,metrics)
 print(json.dumps(metrics,indent=2));return metrics
if __name__=='__main__':train()
