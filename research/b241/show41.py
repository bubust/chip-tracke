import json, numpy as np, pandas as pd, os
import run41 as Q
D=json.load(open("results/long.json",encoding="utf-8")); BL=["甲","乙","丙"]; r=lambda x: None if x is None else round(x*100,1)
ANY=[d for d in D if d["k"]=="ANY"][0]
rows=[]
for d in D:
    o=[d["oos"][b]["cagr"]*100 for b in BL]; c=[d["common"][b]["cagr"]*100 for b in BL]; s=[d["site"][b]["cagr"]*100 for b in BL]
    st=d["oos_stat"] or {}; cs=d["common_stat"] or {}
    f=d.get("final",{}); fc=[f[b]["cagr"]*100 for b in BL] if f else [np.nan]*3; fa=[d["final_any"][b]["cagr"]*100 for b in BL] if f else [np.nan]*3
    rows.append(dict(k=d["k"],量身=np.mean(o),共用=np.mean(c),原本=np.mean(s),量甲=o[0],量乙=o[1],量丙=o[2],共甲=c[0],共乙=c[1],共丙=c[2],共慘=min(d["common"][b]["mdd"] for b in BL)*100,量慘=min(d["oos"][b]["mdd"] for b in BL)*100,
      d=st.get("d"),lo=st.get("lo"),q=st.get("q"),byb=str(list((st.get("byb") or {}).values())),共d=cs.get("d"),共lo=cs.get("lo"),共n=cs.get("n"),共勝=cs.get("win"),共對=cs.get("cwin"),最後=f.get("f"),最後賣=f.get("e"),最後平均=np.mean(fc),同條件隨便=np.mean(fa)))
T=pd.DataFrame(rows); pd.set_option("display.width",330,"display.max_columns",60,"display.unicode.east_asian_width",True)
print(T.iloc[:,:12].round(1).to_string(index=False)); print(T[["k","d","lo","q","byb","共d","共lo","共n","共勝","共對"]].round(3).to_string(index=False)); print(T[["k","最後","最後賣","最後平均","同條件隨便"]].round(1).to_string(index=False))
U=T[T.k!="ANY"]; print("平均 量身",U.量身.mean().round(2),"共用",U.共用.mean().round(2),"原本",U.原本.mean().round(2),"量身贏共用",(U.量身>U.共用).sum(),"/",len(U))
tr=json.load(open("../b240/results/taiex_tr.json"))
s=pd.Series({k:float(v) for k,v in tr.items()}).sort_index(); print(s.index[0],s.index[-1],len(s)); 
