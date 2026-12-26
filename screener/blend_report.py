"""Round 3 tables: list quality and trading after fees for every method and list rule. Run: python -m screener.blend_report"""
import warnings; warnings.filterwarnings('ignore')
import numpy as np, pandas as pd
from concurrent.futures import ProcessPoolExecutor
from screener import blend as B, compare as C, daily as Y, features as F, goals as N, grid as G, walk as W, task as T, portfolio as Q
from screener.rebalance import hold
from screener.pool import pool,new_names
R,I,f,closed,x,ok=C.load(); months=[m for m in R.index if m>=G.FIRST]; col=ok.columns; OK=ok.loc[months]; cut=lambda y:y.reindex(index=months,columns=col).where(OK); k=B.place
rd=lambda p:pd.read_parquet(p).reindex(index=months,columns=col).where(OK)
ret={h:cut(F.forward(R,h,closed)) for h in (3,6,12)}; fal={3:cut(pd.read_parquet(B.OUT/'outcome_fall3.parquet')),6:cut(pd.read_parquet(B.OUT/'outcome_fall6.parquet')),12:cut(pd.read_parquet(Y.OUT/'outcome_fall.parquet'))}
PR={h:F.percentile(v,OK) for h,v in ret.items()}; PD={h:F.percentile(v,OK) for h,v in fal.items()}
D,mk,wrong=Y.load(); vol=cut(Y.look(D,mk,list(R.index),wrong)['d_vol']); band=B.bands(vol)
P1,P2=(pd.Timestamp('2015-12-01'),pd.Timestamp('2018-11-30')),(pd.Timestamp('2018-12-01'),pd.Timestamp('2024-11-30')); START=P2[0]
S={}; r3,d3,o3,r6,d6=(rd(p) for p in (Y.OUT/'加每日 收益3.parquet',B.OUT/'回撤3.parquet',B.OUT/'扣市场3.parquet',B.OUT/'收益6.parquet',B.OUT/'回撤6.parquet'))
S['A V4 多因子']=cut(C.M.RULES['V4 多因子评分'](F.stack(x,I,ok)).unstack()); S['对照 V7 原始']=rd(T.OUT/'标签 原始 10-10-10-70.parquet')
S['B 纯收益3个月']=r3
for w in (.8,.65,.5): S[f'C 固定权重 {w*100:.0f}/{100-w*100:.0f}']=B.fixed(r3,d3,w)
WT={}
for w in (1,.8,.65,.5): S[f'D 第二层学权重 {w*100:.0f}/{100-w*100:.0f}'],WT[w]=B.learned({'收益3':r3,'回撤3':d3},w*PR[3]+(1-w)*PD[3],months,3,START)
S['D+ 第二层加V4和扣市场 80/20'],WT['+']=B.learned({'收益3':r3,'回撤3':d3,'扣市场3':o3,'V4':S['A V4 多因子']},.8*PR[3]+.2*PD[3],months,3,START)
S['C 扣市场收益 80/20']=B.fixed(o3,d3,.8); S['C 用6个月 80/20']=B.fixed(r6,d6,.8); S['C 用12个月 80/20']=B.fixed(rd(Y.OUT/'加每日 收益12.parquet'),rd(Y.OUT/'加每日 风险.parquet'),.8); S['V4 + C80 各半']=k(S['A V4 多因子'])+k(S['C 固定权重 80/20'])
o12=rd(Y.OUT/'加每日 扣市场收益.parquet'); two,_=B.learned({'a':rd(Y.OUT/'加每日 收益12.parquet'),'b':r3,'c':o12,'d':rd(Y.OUT/'加每日 风险.parquet'),'e':S['A V4 多因子']},(PR[12]+PD[12])/2,months,12,START); S['旧基线 V4+旧两层']=k(S['A V4 多因子'])+k(two)
S['对照 过去波动最小']=-vol
HOW={'直接选':'direct','硬性分档':'hard','软性分档':'soft'}
base=lambda per:Q.run(OK.loc[per[0]:per[1]],R,0,0)[0]
def three(p,y): q=y.loc[p.index].where(p); n=q.notna().sum(axis=1).astype(float); s=lambda t:(t.sum(axis=1)/n).mean(); return s(q>.75),s((q>.25)&(q<=.75)),s(q<=.25)
def quality(M,per):
    p=M.loc[per[0]:per[1]]; o={}
    for h in (3,6,12):
        o|=dict(zip([f'{h}月收益前25%',f'{h}月收益中间50%',f'{h}月收益后25%',f'{h}月回撤前25%(跌得少)',f'{h}月回撤中间50%',f'{h}月回撤后25%(跌得多)'],three(p,PR[h])+three(p,PD[h])))
        a=ret[h].loc[p.index]; mr=a.mean(axis=1); e=a.where(p).mean(axis=1)-mr; g=mr>0; lo,hi=Q.interval(e,max(6,h)); o|={f'{h}月上涨时收益差':e[g].mean(),f'{h}月下跌时收益差':e[~g].mean(),f'{h}月平均收益差':e.mean(),f'{h}月低':lo,f'{h}月高':hi}
    return o|dict(每月新增=new_names(p),波动位置=k(vol).loc[p.index].where(p).mean(axis=1).mean())
RULE={'每月重选':{}, '跌出前两倍才换':dict(leave=2),'Qlib 每月最多换1/5':dict(drop=.2),'Qlib 每月最多换1/10':dict(drop=.1),'两个条件都用':dict(leave=2,drop=.2)}
def trade(s,per,size,rule):
    r=RULE[rule]; kw={a:int(size*b) for a,b in r.items()}; return hold(s.loc[per[0]:per[1]],R,k=size,**kw)
def money(net,turn,b,ix):
    e=net-b; lo,hi=Q.interval(e,6); g=b>0; y=lambda z:Q.yearly(z); yr=pd.DataFrame({'a':net,'b':b}).groupby(net.index.year).apply(lambda z:(1+z.a).prod()-(1+z.b).prod())
    return dict(扣费后年化=y(net),比全部基金=y(net)-y(b),比偏股基金指数=y(net)-y(ix),最大回撤=Q.drawdown(net),全部基金最大回撤=Q.drawdown(b),每年换手=turn.iloc[1:].mean()*12,月均超额=e.mean(),超额低=lo,超额高=hi,信息比率=e.mean()/e.std()*12**.5,上涨月超额=e[g].mean(),下跌月超额=e[~g].mean(),跑赢年份=f'{int((yr>0).sum())}/{len(yr)}'), yr
T2=(P2[0],pd.Timestamp('2025-10-31')); T1=(P1[0],pd.Timestamp('2018-10-31'))
def unit(a):
    n,h=a; s=B.arrange(S[n],band,HOW[h]); q,m,ys,nets=[],[],[],[]
    for nm,per,tp in (('2018.12-2024.11',P2,T2),('2016-2018.11',P1,T1)):
        z=s.loc[per[0]:per[1]]
        if z.notna().any(axis=1).mean()<1: continue
        M=W.top(s,100); q.append(dict(时间=nm,方法=n,选法=h)|quality(M,per))
        for size in (100,20):
            s2=s if size==100 else B.arrange(S[n],band,HOW[h],20)
            for rule in RULE:
                if rule not in ('跌出前两倍才换','Qlib 每月最多换1/10') and not (size==100 and n in ('C 固定权重 80/20','A V4 多因子','B 纯收益3个月')): continue
                net,turn=trade(s2,tp,size,rule); b=base(tp).reindex(net.index); o,yr=money(net,turn,b,I['funds'].reindex(net.index)); key=dict(时间=nm,方法=n,选法=h,只数=size,换仓规则=rule); m.append(key|o|dict(不扣费年化=Q.yearly(hold(s2.loc[tp[0]:tp[1]],R,k=size,buy=0,sell=0,**{a_:int(size*b_) for a_,b_ in RULE[rule].items()})[0]))); ys.append(key|yr.to_dict()); nets.append((nm,n,h,size,rule,net))
    return q,m,ys,nets
if __name__=='__main__':
    print({a:v.iloc[[0,-1]].round(2).to_dict('records') for a,v in WT.items()}); print('D80 average weights',WT[.8].mean().round(3).to_dict(),'D50',WT[.5].mean().round(3).to_dict(),'D+',WT['+'].mean().round(3).to_dict())
    ic=pd.DataFrame([dict(时间=nm,方法=n)|{f'{h}月{z}':np.nanmean([s.loc[t].corr(y[h].loc[t],method='spearman') for t in months if per[0]<=t<=per[1]]) for h in (3,12) for z,y in (('收益',PR),('回撤',PD))} for nm,per in (('2018.12-2024.11',P2),('2016-2018.11',P1)) for n,s in (S|{'单独的回撤3个月模型':d3,'单独的扣市场3个月模型':o3,'单独的收益6个月模型':r6}).items()]); ic.to_csv(B.OUT/'ic.csv',index=False); print(ic.round(3).to_string())
    with ProcessPoolExecutor(4) as p: X=list(p.map(unit,[(n,h) for n in S for h in HOW]))
    q,m,ys=(pd.DataFrame([r for u in X for r in u[i]]) for i in range(3)); q.to_csv(B.OUT/'quality.csv',index=False); m.to_csv(B.OUT/'money.csv',index=False); ys.to_csv(B.OUT/'years.csv',index=False)
    pd.to_pickle({r[:5]:r[5] for u in X for r in u[3]},B.OUT/'nets.pkl')
