"""Every trained setting in 2016-2019 and in 2020-2025.11: trading monthly and quarterly, against similar funds, and with settings chosen only from what was known. Run: python screener/evaluate.py"""
import sys; sys.path.insert(0,'.')
import numpy as np, pandas as pd, glob, pathlib
from sklearn.cluster import KMeans
from screener import compare as C, features as F, portfolio as Q, walk as W, grid as G
from screener.rebalance import spread
pd.options.display.width=250; pd.options.display.max_columns=40; pd.options.display.unicode.east_asian_width=True
R,I,f,closed,x,ok=C.load(); X=F.stack(x,I,ok); months=[m for m in R.index if m>=G.FIRST]; col=ok.columns; OK=ok.loc[months]
fw={h:F.forward(R,h,closed).loc[months].where(OK) for h in (1,3)}; pc=F.percentile(fw[3],OK); vol=x['vol12'].where(ok).rank(axis=1,pct=True).loc[months]
cp=C.S.HOME/'round1b_grid/cells.pkl'
if cp.exists(): cells=pd.read_pickle(cp)
else:
    d={}
    for m in months:
        Z=R.loc[:m,col[OK.loc[m]]].iloc[-12:]; Z=Z.sub(Z.mean(axis=1),axis=0).T; Z=Z/Z.std(axis=1).values[:,None]; d[m]=pd.Series(KMeans(20,n_init=1,random_state=0).fit_predict(Z),index=Z.index)*10+np.minimum((vol.loc[m,Z.index]*3).astype(int),2)
    cells=pd.DataFrame(d).T.reindex(columns=col); cells.to_pickle(cp)
def alike(p,h=3):
    """per month: picks' mean return minus mean of not-picked funds in the same style-and-volatility cell"""
    o={}
    for m in p.index:
        y=fw[h].loc[m]; k=cells.loc[m]; q=p.loc[m]&y.notna(); r=y.notna()&~p.loc[m]&k.notna(); e=y[r].groupby(k[r]).mean(); a=k[q].map(e); a=a.fillna((k[q]//10).map(y[r].groupby(k[r]//10).mean())); o[m]=(y[q]-a).mean() if q.any() else np.nan
    return pd.Series(o)
S={pathlib.Path(p).stem:pd.read_parquet(p).reindex(index=months,columns=col) for p in sorted(glob.glob(str(G.OUT/'*.parquet')))}
S|={n:r(X).unstack().reindex(index=months,columns=col) for n,r in C.M.RULES.items() if n[:2] in('V1','V4','V2')}
rk={n:s.rank(axis=1,pct=True) for n,s in S.items()}
fam={k:[n for n in S if n[:2]==k and 'V1' not in n] for k in ('V6','V7')}; boost=[n for n in S if n[:2] in('V6','V7','V9')]
S['合成 全部LightGBM平均']=sum(rk[n] for n in boost); S['合成 V7各版本平均']=sum(rk[n] for n in fam['V7'])
g=np.random.default_rng(1)
gain={n:(fw[3].where(W.top(S[n],100)).mean(axis=1)-fw[3].mean(axis=1)) for n in boost}
def nested(names):
    out=[];log={}
    for y in range(2018,2026):
        t0=pd.Timestamp(f'{y-1}-12-01'); known=[m for m in months if m<t0][:-2][-36:]          # outcomes of the last three months are not complete yet
        b=max(names,key=lambda n:gain[n].loc[known].mean()); log[y]=b; out.append(S[b].loc[[m for m in months if t0<=m<pd.Timestamp(f'{y}-12-01')]])
    return pd.concat(out),log
for k,names in (('V7',fam['V7']),('V6',fam['V6']),('全部LightGBM',boost)):
    S[f'滚动自选 {k}'],lg=nested(names); print(k,lg)
P1,P2=(pd.Timestamp('2015-12-01'),pd.Timestamp('2019-11-30')),(C.TEST,C.SEAL)
def row(n,s,per):
    s=s.loc[per[0]:per[1]]
    if len(s)<40 and not n.startswith('滚动'): return None
    if len(s)==0: return None
    p=W.top(s,100); z3=[a for a,_ in spread(s,R,3)]; z1=spread(s,R,1)[0][0]; base,_=Q.run(OK.loc[s.index],R,0,0); a=alike(p); a=a[:-3] if per[1]==C.SEAL else a; lo,up=Q.interval(a); ym=pd.concat(z3,axis=1).mean(axis=1); ex=(np.log1p(ym)-np.log1p(base)).groupby(base.index.year).sum()
    low=(pc.loc[s.index].where(p)<=.1).sum(axis=1).sum()/pc.loc[s.index].where(p).notna().sum().sum()
    return dict(方法=n,每月=Q.yearly(z1),每季=np.mean([Q.yearly(q) for q in z3]),等权=Q.yearly(base),回撤=np.mean([Q.drawdown(q) for q in z3]),前10=W.hits(p,pc.loc[s.index],.1).mean(),后10=low,前50=W.hits(p,pc.loc[s.index],.5).mean(),比相似基金3月=a.mean(),低=lo,高=up,胜年=f'{(ex>0).sum()}/{len(ex)}',去掉2020和2025=ex.drop([2020,2025],errors='ignore').mean())
if __name__=='__main__':
    rnd=[pd.DataFrame(g.random(OK.shape),index=months,columns=col).where(OK) for _ in range(5)]
    for nm,per in (('2016-2019',P1),('2020-2025.11',P2)):
        T=pd.DataFrame([r for n,s in S.items() if (r:=row(n,s,per))]); q=pd.DataFrame([row('随机',s,per) for s in rnd]).drop(columns=['方法','胜年']).mean(); T=pd.concat([T,pd.DataFrame([dict(方法='随机100',**q)])]); T.to_csv(G.OUT/f'eval_{nm}.csv',index=False); print('\n##',nm); print(T.round(3).to_string(index=False))
