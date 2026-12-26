"""Round 1a checks on real data: other settings and seeds, shuffled answers, future removed, likeness of the picks. Run: python screener/robust.py a | b LEAVES TREES SEED | rf TOP"""
import sys; sys.path.insert(0,'.')
import numpy as np, pandas as pd, time
from screener import compare as C, features as F, methods as M, portfolio as Q, walk as W
R,I,f,closed,x,ok=C.load(); X=F.stack(x,I,ok); pct=F.percentile(F.forward(R,3,closed),ok); months=list(R.index); test=[m for m in months if m>=C.TEST]
def show(name,s):
    p=W.top(s.reindex(index=test,columns=ok.columns),100); r,t=Q.run(p,R); g,_=Q.run(p,R,0,0); print(name,'net',round(Q.yearly(r),3),'gross',round(Q.yearly(g),3),'dd',round(Q.drawdown(r),3),'hits10/20/50',[round(W.hits(p,pct.loc[test],q).mean(),3) for q in (.1,.2,.5)],flush=True)
w=sys.argv[1]
if w=='a':
    for g in (dict(top=.1,leaves=7),dict(top=.2,leaves=7),dict(top=.3,leaves=7),dict(top=.1,leaves=31)): show(f'V6 {g}',W.walk(lambda:M.Boost(**g),X,pct,months,C.TEST,C.SEAL,3))
    g=np.random.default_rng(7); v=pct.to_numpy(copy=True)
    for i in range(len(v)): j=np.flatnonzero(~np.isnan(v[i])); v[i,j]=v[i,g.permutation(j)]
    mix=pd.DataFrame(v,pct.index,pct.columns); s=W.walk(lambda:M.Boost(top=.5,leaves=7),X,mix,months,C.TEST,C.SEAL,3); print('real data, answers shuffled: hit50 vs shuffled',round(W.hits(W.top(s,100),mix.loc[test],.5).mean(),3),flush=True)
    t=pd.Timestamp('2022-12-30'); Rc=R[:t]; xc=F.features(Rc,I[:t]); okc=F.eligible(xc); print('eligible same',bool((okc.loc[t]==ok.loc[t]).all())); Xc=F.stack(xc,I[:t],okc); cl=[c for c in closed if Rc[c].notna().any() and Rc[c].last_valid_index()<t]; pc=F.percentile(F.forward(Rc,3,cl),okc)
    a=W.walk(lambda:M.Boost(top=.5,leaves=7),X,pct,months,t,t,3).loc[t].dropna(); b=W.walk(lambda:M.Boost(top=.5,leaves=7),Xc,pc,list(Rc.index),t,t,3).loc[t].dropna(); print('real data, future removed: max score change',(a-b).abs().max(),'top100 same',set(a.nlargest(100).index)==set(b.nlargest(100).index),flush=True)
    P=C.picks(ok,X,3); ex=R.sub(R.where(ok).mean(axis=1),axis=0)
    for n in ('V1 过去1个月涨幅','V4 多因子评分','V5 随机森林','V7 LightGBM 排序'):
        k=[np.corrcoef(ex.loc[:m,P[n].columns[P[n].loc[m]]].iloc[-12:].values.T)[np.triu_indices(100,1)].mean() for m in test]; u=[]
        print(n,'mean pair correlation of excess returns',round(np.nanmean(k),2),flush=True)
    rr=np.random.default_rng(1); print('random',round(np.nanmean([np.corrcoef(ex.loc[:m,rr.choice(ok.columns[ok.loc[m]],100,False)].iloc[-12:].values.T)[np.triu_indices(100,1)].mean() for m in test]),2))
elif w=="rf":
    q=float(sys.argv[2]); m=lambda: M.Forest(top=q); show(f"V5 top={q}",W.walk(m,X,pct,months,C.TEST,C.SEAL,3))
else:
    def mk(l,n,seed):
        m=M.Ranker(l,n); m.model.set_params(random_state=seed,n_jobs=2); return m
    l,n,s=map(int,sys.argv[2:]); show(f'V7 leaves={l} trees={n} seed={s}',W.walk(lambda:mk(l,n,s),X,pct,months,C.TEST,C.SEAL,3))
