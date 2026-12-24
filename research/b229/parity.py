"""網站版 wave/turns.py 跟研究版 turn.py 逐筆比對：python research/b229/parity.py"""
import sys,time,numpy as np,pandas as pd
import os; H=os.path.dirname(os.path.abspath(__file__)); sys.path[:0]=[H,os.path.join(H,'..','..')]
import turn as T
from wave import turns as W
b=T.L.load(); cx=T.ctx(b); s=T.signals(cx)["30分早抓1U"]; res={}
for rel,cn in ((1,"順60分＋日盤"),(-1,"逆60分＋日盤")):            # B231 順、逆大方向各自一次一筆
    m=T.cond(s["F"],cn); i=s["i"][m]; x,ex,ds=T.sim(b.o,b.h,b.l,b.c,cx["send"],i,s["sd"][m],s["u"][m],s["ext"][m],99.,1,12,0,True)
    res.update({int(b.ts[a]+300):(int(q),float(r),rel) for a,q,r in zip(i,s["sd"][m],x) if not np.isnan(r)})
raw=pd.read_csv(os.path.join(H,'..','b227','data','tx5.csv.gz')).dropna().sort_values('ts')
for a,z in (("2026-11-10","2026-12-22"),("2024-07-20","2024-09-02"),("2022-05-01","2022-06-12")):
    t0,t1=(pd.Timestamp(q,tz='Asia/Taipei').timestamp() for q in (a,z))
    r=raw[(raw.ts>=t0)&(raw.ts<t1)]; rows=list(zip(r.ts.astype(int),r.o,r.h,r.l,r.c,r.v))
    c=time.time(); o=W.replay(rows,t1); c=time.time()-c
    w0=t0+14*86400
    A={k:v for k,v in res.items() if w0<=k<t1}; E={t['sig_ts']:t['e'] for t in o['trades'] if t.get('e')}; B={t['sig_ts']:(t['side'],t.get('pts'),t['rel']) for t in o['trades'] if t['sig_ts']>=w0}
    print(a,z,'研究',len(A),'網站',len(B),'一致',len([k for k in A if k in B and A[k][0]==B[k][0] and A[k][2]==B[k][2] and B[k][1] is not None and abs((A[k][1]-.0002)*E[k]-B[k][1])<.6]),round(c,2),'秒')
    for k in sorted(set(A)^set(B)): print('  差',pd.Timestamp(k,unit='s',tz='Asia/Taipei'),A.get(k),B.get(k))
