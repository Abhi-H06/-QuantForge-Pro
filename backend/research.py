"""Chronological research tools. Educational, not investment signals."""
import math, statistics
from dataclasses import replace
from .engine import Config, run

def ema(xs,n):
    a=2/(n+1); out=[]; e=xs[0]
    for x in xs:
        e=a*x+(1-a)*e; out.append(e)
    return out

def strategy_scan(rows, cfg):
    split=int(len(rows)*.7); start=max(cfg.slow,split)
    if len(rows)-start<10: raise ValueError('Insufficient held-out candles')
    out=[]
    for strategy in ('sma','ema','rsi','breakout','macd','bollinger'):
        c=replace(cfg,strategy=strategy); _,m,_=run(rows,c,start,len(rows)-1)
        out.append(dict(strategy=strategy,**m))
    # Fixed parameters: expanding-history, disjoint out-of-sample windows.
    # Each fold starts flat; do not compound the independent results.
    folds=[]; begin=max(cfg.slow, int(len(rows)*.5)); width=max(10,(len(rows)-begin)//4)
    while begin<len(rows)-1:
        end=min(len(rows)-1,begin+width-1)
        if end-begin<2: break
        _,m,_=run(rows,cfg,begin,end)
        folds.append(dict(start=rows[begin]['time'],end=rows[end]['time'],**m)); begin=end+1
    return dict(comparison=out,folds=folds,method='Fixed parameters; separate flat-start chronological windows; no parameter optimization.')

def std(xs): return statistics.pstdev(xs) if len(xs)>1 else 0.
def features(rows):
    c=[x['close'] for x in rows]; r=[0]+[b/a-1 for a,b in zip(c,c[1:])]; data=[]
    for i in range(20,len(c)-1):
        vals=[r[i],c[i]/c[i-5]-1,c[i]/c[i-20]-1,std(r[i-19:i+1]),c[i]/statistics.mean(c[i-19:i+1])-1]
        data.append((i,vals,int(c[i+1]>c[i])))
    return data

def intelligence(rows):
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler
    from sklearn.pipeline import make_pipeline
    f=features(rows); boundary=int(len(rows)*.7)
    train=[(x,y) for i,x,y in f if i+1<boundary]; test=[(x,y) for i,x,y in f if i>=boundary]
    if len(train)<25 or len(test)<10:raise ValueError('Insufficient train/test rows')
    if len({y for x,y in train})<2:raise ValueError('Training labels contain only one class')
    model=make_pipeline(StandardScaler(),LogisticRegression(max_iter=500,random_state=42)); model.fit([x for x,y in train],[y for x,y in train]); pred=model.predict([x for x,y in test]); truth=[y for x,y in test]
    majority=int(sum(y for x,y in train)>=len(train)/2); acc=sum(int(p==y) for p,y in zip(pred,truth))/len(truth)
    c=[r['close'] for r in rows]; rets=[b/a-1 for a,b in zip(c,c[1:])]; vol=std(rets[-20:]); trend=c[-1]/c[-21]-1; prior=rets[-21:-1]; z=(rets[-1]-statistics.mean(prior))/std(prior) if std(prior)>0 else 0
    return dict(train=len(train),test=len(test),accuracy=acc*100,baseline=100*sum(y==majority for y in truth)/len(truth),confusion=[[sum(int(y==a and p==b) for p,y in zip(pred,truth)) for b in (0,1)] for a in (0,1)],regime='UPTREND' if trend>.03 else 'DOWNTREND' if trend<-.03 else 'RANGE',daily_volatility_pct=vol*100,annualized_volatility_pct=vol*math.sqrt(252)*100,latest_return_z=z,anomaly=abs(z)>=3,method='Logistic classification of next daily close direction; chronological holdout; no trading or model selection on test.')

def portfolio(series):
    if not 2<=len(series)<=10:raise ValueError('Select 2 to 10 datasets')
    maps={k:{r['time']:r['close'] for r in rows} for k,rows in series.items()}; dates=sorted(set.intersection(*(set(m) for m in maps.values())))
    if len(dates)<30:raise ValueError('Need at least 30 common dates')
    names=list(maps); returns={k:[maps[k][b]/maps[k][a]-1 for a,b in zip(dates,dates[1:])] for k in names}; pr=[statistics.mean(x) for x in zip(*(returns[k] for k in names))]; curve=[1.]
    for r in pr:curve.append(curve[-1]*(1+r))
    peak=1.; dd=0.
    for v in curve:peak=max(peak,v); dd=max(dd,1-v/peak)
    corr=[]
    for a in names:
        corr.append([statistics.correlation(returns[a],returns[b]) if std(returns[a]) and std(returns[b]) else None for b in names])
    q=sorted(pr)[max(0,math.ceil(.05*len(pr))-1)]
    return dict(names=names,common_dates=len(dates),return_pct=(curve[-1]-1)*100,drawdown_pct=dd*100,annualized_volatility_pct=std(pr)*math.sqrt(252)*100,var95_pct=max(0,-q)*100,shock_all_pct=-10,shock_one_pct=-10/len(names),correlation=corr,method='Equal-weight daily rebalanced hypothetical portfolio; no trading costs; historical 95% one-day VaR; stress shocks are illustrative.')

def sentiment(text):
    import re
    pos={'growth','gain','gains','profit','profits','beat','beats','upgrade','strong','surge','rally','expansion','record','positive','improve','improved'}
    neg={'loss','losses','fall','falls','fraud','downgrade','weak','decline','declines','crash','probe','default','negative','miss','misses','cut','cuts','risk'}
    tokens=re.findall(r"[a-z]+",text.lower()); p=[t for t in tokens if t in pos]; n=[t for t in tokens if t in neg]; score=(len(p)-len(n))/max(1,len(p)+len(n))
    return dict(label='POSITIVE' if score>0 else 'NEGATIVE' if score<0 else 'NEUTRAL / UNKNOWN',score=score,positive=p,negative=n,method='Manual headline lexicon baseline; cannot reliably interpret context, negation or sarcasm; not used for orders.')
