import numpy as np, pandas as pd, run41 as R, os
B,sig,F,(r,x,a)=R.load("seen"); r,x,a=(np.asarray(q) for q in (r,x,a))
dates=B["dates"]; b,lo,hi=R.blocks("seen",dates)[0]
D=pd.read_csv("../b240/results/port_seen.csv")
for nm,k,f in (("S1＋近高","S1_60",("離高點10%內",)),("S2＋近高","S2",("離高點10%內",)),("S10＋近高","S10",("離高點10%內",)),("RSI鈍化＋近高","S_RSI_HOT",("離高點10%內",)),("負乖離","S_BIAS",())):
    m=sig(k)
    for q in f: m=m&F[q]
    p,c=R.csr(m); es=np.array([R.EN.index("停損15%、60天"),R.EN.index("停損15%、回落20%走"),R.EN.index("停損8%、停利25%")])
    g,d=R.accounts(p,c,r,x,B["O"],B["F"],es,lo,hi,R.years(dates,lo,hi),30,10); s=R.stats(p,c,r,x,a,es,lo,hi)
    for i,e in enumerate(("戊 −15%/60天","回落20%走","甲 −8%/+25%")):
        o=D[(D.sig==nm)&(D.ex==e)].iloc[0]
        print(nm,e,"新",round(np.median(g[i])*100,1),round(np.median(d[i])*100,1),int(s[i,0]),round(s[i,1]*100,1),round(s[i,2]*100,2),"｜舊",round(o.cagr,1),round(o.mdd,1),int(o.n),round(o.win,1),round(o.y,2))
