import sys; sys.path[:0]=['.','screener']
import io, contextlib, glob, pathlib
import numpy as np, pandas as pd
with contextlib.redirect_stdout(io.StringIO()): import screener.task_report as TR
from sklearn.linear_model import Ridge
from screener import goals as N, daily as Y, features as F, grid as G, walk as W, task as T, portfolio as Q
E=TR.E; R,I,ok,x,closed,months,col=E.R,E.I,E.ok,E.x,E.closed,E.months,E.col; OK=E.OK; L=N.ahead(R,closed); m=I['funds'].reindex(R.index); cut=lambda y:y.reindex(index=months,columns=col).where(OK)
r12=cut(F.forward(R,12,closed)); dd=cut(pd.read_parquet(Y.OUT/'outcome_fall.parquet')); PR,PD=F.percentile(r12,OK),F.percentile(dd,OK); P3=E.pc; up,dn=cut(N.capture(L,m,12,True)),cut(N.capture(L,m,12,False))
rd=lambda p:pd.read_parquet(p).reindex(index=months,columns=col); k=lambda s:s.rank(axis=1,pct=True)
S={'旧 收益3':rd(G.OUT/'V9 回归叶7.parquet'),'旧 收益12':rd(N.OUT/'收益 未来12个月.parquet'),'旧 扣市场收益':rd(N.OUT/'扣除市场后的收益 未来12个月.parquet'),'旧 风险(月末标签)':rd(N.OUT/'风险 未来12个月回撤.parquet')}
S|={pathlib.Path(p).stem:rd(p) for p in glob.glob(str(Y.OUT/'*.parquet')) if 'outcome' not in p}; S['V4']=E.S['V4 多因子评分']; S['V7 原始']=TR.load(T.OUT/'标签 原始 10-10-10-70.parquet'); S['V7 四档']=TR.load(T.OUT/'标签 四档 每25%.parquet'); S['对照 过去月波动小']=-x['vol12'].loc[months].where(OK)
D,mk,wrong=Y.load(); d=Y.look(D,mk,list(R.index),wrong); S['对照 过去每日波动小']=-cut(d['d_vol']); S['对照 过去每日回撤小']=cut(d['d_fall'])
for a in ('旧','加每日'): S[f'{a} 收益12+风险 各半']=k(S[f'{a} 收益12'])+k(S[f'{a} 风险']); S[f'{a} 收益3+风险 各半']=k(S[f'{a} 收益3'])+k(S[f'{a} 风险'])
def second(lay):
    Z=pd.concat({n:k(S[n]).stack() for n in lay},axis=1).dropna(); goal=((PR+PD)/2).stack().reindex(Z.index); lev=Z.index.get_level_values(0); out=[]
    for i,t in enumerate([z for z in months if z>=pd.Timestamp('2018-12-01')]):
        if i%3==0: tr=lev.isin(W.known(months,t,12))&goal.notna().values; mod=Ridge(10).fit(Z[tr],goal[tr])
        q=Z.loc[[t]]; out.append(pd.Series(mod.predict(q),q.index))
    return pd.concat(out).unstack().reindex(index=months,columns=col)
for a in ('旧','加每日'): S[f'两层 {a}']=second([f'{a} 收益12',f'{a} 收益3',f'{a} 扣市场收益',f'{a} 风险','V4'])
def monthly(M,per):
    p=M.loc[per[0]:per[1]]; g=lambda y:y.loc[p.index].where(p); n=g(PR).notna().sum(axis=1); return ((g(PR)>.5)&(g(PD)>.5)).sum(axis=1)/n, g, n
def row(n,M,per):
    b,g,c=monthly(M,per); s=lambda t:(t.sum(axis=1)/c).mean(); lo,hi=Q.interval(b,12)
    return dict(方法=n,两项都前半=b.mean(),低=lo,高=hi,收益3排名=g(P3).mean(axis=1).mean(),收益12排名=g(PR).mean(axis=1).mean(),回撤排名=g(PD).mean(axis=1).mean(),收益最差25=s(g(PR)<=.25),回撤最差25=s(g(PD)<=.25),收益最好10=s(g(PR)>.9),涨市月差=g(up).mean(axis=1).mean()*100,跌市月差=g(dn).mean(axis=1).mean()*100,平均收益=g(r12).mean(axis=1).mean(),平均最大回撤=g(dd).mean(axis=1).mean(),每月新增=TR.new_names(M.loc[per[0]:per[1]]))
pd.options.display.width=260; pd.options.display.max_columns=40; pd.options.display.unicode.east_asian_width=True; pers={'2016-2018':(pd.Timestamp('2015-12-01'),pd.Timestamp('2018-11-30')),'2020-2024.11':(pd.Timestamp('2019-12-01'),pd.Timestamp('2024-11-30'))}
for nm,per in pers.items():
    A=pd.DataFrame([row('全部基金',OK,per)]+[row(n,W.top(s,100),per) for n,s in S.items() if s.loc[per[0]:per[1]].notna().any(axis=1).all()]).sort_values('两项都前半'); A.to_csv(Y.OUT/f'daily_{nm}.csv',index=False); print('\n##',nm); print(A.round(3).to_string(index=False))
    for a,b in (('加每日 风险','旧 风险'),('加每日 收益12','旧 收益12'),('加每日 收益3','旧 收益3'),('加每日 收益12+风险 各半','旧 收益12+风险 各半'),('两层 加每日','两层 旧'),('两层 加每日','V4'),('加每日 收益12+风险 各半','V4')):
        if S[a].loc[per[0]:per[1]].notna().any(axis=1).all(): z=monthly(W.top(S[a],100),per)[0]-monthly(W.top(S[b],100),per)[0]; print(a,'-',b,round(z.mean(),3),[round(v,3) for v in Q.interval(z,12)])
    t0=[t for t in months if per[0]<=t<=per[1]]; ic=pd.DataFrame({n:{z:np.nanmean([s.loc[t].corr(y.loc[t],method='spearman') for t in t0]) for z,y in (('收益3',P3),('收益12',PR),('回撤',PD))} for n,s in S.items()}).T; ic.to_csv(Y.OUT/f'daily_ic_{nm}.csv'); print(ic.round(3))
