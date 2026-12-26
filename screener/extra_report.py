"""Round 4 tables: what size and manager data add. Run: python -m screener.extra_report"""
from .blend_report import *
from . import extra as X, style as ZZ
TAG={'加每日净值（现在）':None,'再加规模':'加规模','再加经理':'加经理','再加规模和经理':'加规模和经理'}; old={'收益12':Y.OUT/'加每日 收益12.parquet','收益3':Y.OUT/'加每日 收益3.parquet','扣市场收益':Y.OUT/'加每日 扣市场收益.parquet','风险':Y.OUT/'加每日 风险.parquet','回撤3':B.OUT/'回撤3.parquet'}
V4=S['A V4 多因子']; M={}; IC=[]
for t,g in TAG.items():
    m_={n:rd(old[n] if g is None else X.OUT/f'{g} {n}.parquet') for n in old}
    two_,_=B.learned({'a':m_['收益12'],'b':m_['收益3'],'c':m_['扣市场收益'],'d':m_['风险'],'e':V4},(PR[12]+PD[12])/2,months,12,START)
    M|={('B 只预测收益',t):m_['收益3'],('C 固定 80/20',t):B.fixed(m_['收益3'],m_['回撤3'],.8),('旧基线 V4+旧两层',t):k(V4)+k(two_)}
    for n,s in m_.items():
        y=PD if n in('风险','回撤3') else PR; h=3 if n.endswith('3') else 12
        for nm,per in (('2018.12-2024.11',P2),('2016-2018.11',P1)): IC.append(dict(模型=n,用到的数据=t,时间=nm,预测相关性=np.nanmean([s.loc[a].corr(y[h].loc[a],method='spearman') for a in months if per[0]<=a<=per[1]])))
s_,g_=pd.read_pickle(X.OUT/'features.pkl'); own=cut(ZZ.look(D,ZZ.drivers(D.index),list(R.index),wrong)['x_own']); M|={('A V4','现在'):V4,('A V4','加经理在本基金的记录'):V4+k(cut(g_['m_record'])).fillna(.5),('A V4','加经理全部基金的记录'):V4+k(cut(g_['m_skill'])).fillna(.5),('A V4','加扣除风格后的收益'):V4+k(own).fillna(.5)}
def unit2(a):
    (n,t),h=a; s=B.arrange(M[n,t],band,HOW[h]); q,e=[],{}
    for nm,per,tp in (('2018.12-2024.11',P2,T2),('2016-2018.11',P1,T1)):
        z=s.loc[per[0]:per[1]]
        if z.notna().any(axis=1).mean()<1: continue
        L=W.top(z,100); net,turn=trade(s,tp,100,'Qlib 每月最多换1/10'); b=base(tp).reindex(net.index); o,_=money(net,turn,b,I['funds'].reindex(net.index)); p=ret[12].loc[L.index]; ex=p.where(L).mean(axis=1)-p.mean(axis=1); fl=fal[12].loc[L.index]; fx=fl.where(L).mean(axis=1)-fl.mean(axis=1)
        q.append(dict(时间=nm,方法=n,用到的数据=t,选法=h)|quality(L,per)|{'动态调仓 '+c:o[c] for c in('扣费后年化','比全部基金','最大回撤','全部基金最大回撤','跑赢年份')}); e[nm,n,t,h]=(ex,fx,net)
    return q,e
if __name__=='__main__':
    with ProcessPoolExecutor(4) as p: Z=list(p.map(unit2,[(a,h) for a in M for h in ('直接选','硬性分档')]))
    q=pd.DataFrame([r for z in Z for r in z[0]]); E={a:b for z in Z for a,b in z[1].items()}; out=[]
    for (nm,n,t,h),v in E.items():
        u=E.get((nm,n,'现在' if n=='A V4' else list(TAG)[0],h)); 
        if u is v: continue
        o=dict(时间=nm,方法=n,选法=h,加了什么=t)
        for lab,i,bl,f in (('12个月收益',0,12,1),('12个月回撤',1,12,1),('动态调仓每年',2,6,12)): d=v[i]-u[i]; lo,hi=Q.interval(d,bl); o|={lab+'差':d.mean()*f,lab+'低':lo*f,lab+'高':hi*f}
        out.append(o)
    d=pd.DataFrame(out); ic=pd.DataFrame(IC); q.to_csv(X.OUT/'quality.csv',index=False); d.to_csv(X.OUT/'gain.csv',index=False); ic.to_csv(X.OUT/'ic.csv',index=False)
    pd.options.display.width=250; pd.options.display.unicode.east_asian_width=True; print(ic.pivot_table(index=['时间','模型'],columns='用到的数据',values='预测相关性').round(3).to_string())
    c=['12月收益前25%','12月收益中间50%','12月收益后25%','12月回撤前25%(跌得少)','12月回撤中间50%','12月回撤后25%(跌得多)','12月上涨时收益差','12月下跌时收益差','12月平均收益差','动态调仓 扣费后年化','动态调仓 最大回撤']; z=q.set_index(['时间','选法','方法','用到的数据'])[c].sort_index()*100; z.columns=['r25','r50','r-25','d25','d50','d-25','up','dn','avg','net','mdd']; print(z.round(1).to_string()); print((d.set_index(['时间','选法','方法','加了什么']).sort_index()*100).round(1).to_string())
