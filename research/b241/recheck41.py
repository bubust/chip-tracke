"""B241 重驗：不用 numba、不共用程式，從官方原始價一筆一筆算（訊號只借用已跟網站比對過的）。每筆報酬＋帳戶各驗一次。"""
import sys, numpy as np, pandas as pd, random
z=np.load("../b240/data/exam.npz"); P={k:z[k] for k in z.files}; dates=P["dates"]; T,S=P["C"].shape
n=np.load("data/sig_exam.npz"); b=np.load("../b240/data/exam_prep.npz"); pool=b["pool"]
adj={k:P[k]*P["G"] for k in "OHLC"}
def limit(prev,up,d):
    r=prev*(1+(.10 if d>="20150601" else .07)*(1 if up else -1)); t=[.01,.05,.1,.5,1.,5.][sum(r>=x for x in (10,50,100,500,1000))]
    return (np.floor(r/t+1e-6) if up else np.ceil(r/t-1e-6))*t, t
def trade(s,t,stop,trail,cap):
    days=[j for j in range(t+1,T) if np.isfinite(P["C"][j,s])]
    if not days or days[0]!=t+1: return None
    def ref(j):
        k=j-1
        while not np.isfinite(P["C"][k,s]): k-=1
        return P["C"][k,s]/P["J"][j,s]
    u,tk=limit(ref(t+1),True,dates[t+1])
    if P["O"][t+1,s]>=u-tk*.1: return None
    p=adj["O"][t+1,s]; top=0; sell=False; out=None
    for i,j in enumerate(days,1):
        o,h,l,c=(adj[k][j,s] for k in "OHLC"); last=c; x=j
        dn,tk=limit(ref(j),False,dates[j]); locked=P["H"][j,s]<=dn+tk*.1
        if sell or i>cap:
            sell=True
            if locked: continue
            out=o; break
        if l<=p*(1-stop):
            if locked and j>t+1: sell=True; continue
            out=p*(1-stop) if j==t+1 or o>p*(1-stop) else o; break
        top=max(top,c)
        if c<=top*(1-trail)*(1+1e-9): sell=True
    if out is None: out=last
    return out*(1-.005425)/(p*1.002425)-1, x
hi=np.full((T,S),np.nan)
H=pd.DataFrame(adj["H"]).ffill()
hi=H.rolling(250,min_periods=120).max().to_numpy()
near=adj["C"]>=hi*.95
lo,mid=250,int(np.searchsorted(dates,"20160101"))
for k in sys.argv[1:]:
    q=(n[k] if k in n.files else np.load("data/sig_chip_exam.npz")[k] if k.startswith("S_TRUST") else b["sig_"+k])&pool&near; res={}; tr=[]
    for s in range(S):
        end=-1
        for t in np.where(q[mid:T-1,s])[0]+mid:
            r=trade(s,t,.15,.15,250)
            res[t,s]=r
            if t>=end and r: tr.append(r[0]); end=r[1]
    F=pd.DataFrame(adj["C"]).ffill().to_numpy(); g=[]
    by={}
    for (t,s),r in res.items():
        if r: by.setdefault(t,[]).append((s,r))
    for sd in range(60):
        rd=random.Random(sd); cash,pos,prev=1.,{},1.
        for t in range(mid+1,T):
            c=by.get(t-1,[])[:]; rd.shuffle(c)
            for s,r in c:
                if len(pos)>=10: break
                if s in pos: continue
                a=min(cash,prev/10)
                if a<=1e-9: break
                cash-=a; pos[s]=(a,r,adj["O"][t,s])
            v=0
            for s in list(pos):
                a,r,p=pos[s]
                if r[1]<=t: cash+=a*(1+r[0]); del pos[s]
                else: v+=a*F[t,s]/p
            prev=cash+v
        g.append(prev**(365.25/(pd.Timestamp(str(dates[T-2]))-pd.Timestamp(str(dates[mid]))).days)-1)
    print(k,"乙段 筆數",len(tr),"每筆",round(np.mean(tr)*100,2),"勝率",round(np.mean(np.array(tr)>0)*100,1),"照做一年",round(np.median(g)*100,1))
