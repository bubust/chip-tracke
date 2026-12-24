# S1「幾天內不破前低」10 天 vs 60 天 vs 不檢查：考卷和看過的資料各算一次（描述用，不是新考題）
import sys,os; sys.path.insert(0,os.getcwd()); sys.path.insert(0,os.path.join(os.getcwd(),"..",".."))
import numpy as np, pandas as pd, explore as X, port as PT, stk as K, scanner
from run_fut import boot
base=sys.argv[1]; Z,O,H,L,C,F,lup,ldn=PT.data(base); d=np.array(Z["dates"]).astype(str); pool,near=Z["pool"],Z["F_離一年高點10%內"]
P=dict(np.load(f"data/{base}.npz")); lo,hi=(np.searchsorted(d,"20211001"),np.searchsorted(d,"20261020")) if base=="seen" else (0,len(d)-2)
V={n:np.zeros(pool.shape,bool) for n in (60,10,0)}
src=open("stk.py",encoding="utf-8").read()
for s in range(C.shape[1]):
    i=np.where(np.isfinite(C[:,s]))[0]
    if len(i)<240: continue
    o,h,l,c=(A[i,s] for A in (O,H,L,C)); raw=P["C"][i,s]; T=np.arange(1,len(i)+1)
    a1,a2,a3=K.macd(c,12,26,9); b1,b2,b3=K.macd(c,108,216,18); o1,o2=K.lag(a3),K.lag(a3,2)
    with np.errstate(invalid="ignore"):
        q=(T>=234)&(raw>10)&(c>o)&(a1>0)&(a2>0)&(a3<0)&((o1<o2)|(o1<=K.lag(K.rmin(a3,12))+1e-9))&(np.abs(a3)<np.abs(o1))&(b1>0)&(b2>0)&(b3>0)
    for t in np.where(q)[0]:
        a=max(0,t-499)
        if not scanner.held_prev_low(c[a:t+1]): continue
        for n in V: V[n][i[t],s]= n==0 or not scanner.broke_prior_low(h[a:t+1],l[a:t+1],float(c[t]),n)
print("60 天版跟考卷的 S1 一樣：",bool((V[60]==Z["sig_S1"]).all()))
ym=np.array([int(x[:6]) for x in d]); need=(V[0])&pool; stp,tgt,tr,mm,cap=PT.EXITS["戊 −15%/60天"]
R,Xt=PT.run(O,H,L,C,C,lup,ldn,pool,stp,tgt,tr,False,cap); A,W=X.ctl(R,pool,Z["sd"],need,20,2411)
lo2=lo if base=="seen" else 250
for n in V:
    for nr in (0,1):
        q0=V[n]&pool&(near if nr else True); q=X.pick(q0,R,Xt,lo,hi)&np.isfinite(A); t,s=np.where(q); y=R[t,s]; m,l_,h_,p=boot(y-A[t,s],ym[t])
        a=np.array([PT.perf(PT.port(q0,R,Xt,O,F,lo2,hi,10,i)[0],(d[lo2],d[hi])) for i in range(30)])
        print(base,f"{n} 天" if n else "不檢查","近高" if nr else "    ",len(t),"勝率 %.1f 每筆 %.2f 差 %.2f [%.2f, %.2f] 照做 %.1f 最慘 %.0f"%((y>0).mean()*100,y.mean()*100,m*100,l_*100,h_*100,np.median(a[:,0]),np.median(a[:,1])))
