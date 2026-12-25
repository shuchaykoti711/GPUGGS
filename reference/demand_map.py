"""Best option by demand change for an assumed 8-GPU lab at 70% load, and how induced demand should be valued.
All inputs are illustrative. Writes results/demand_*.csv and results/induced_demand.csv"""
from math import erf, sqrt
import ctypes, subprocess, sys, csv, numpy as np
from pathlib import Path
H=Path(__file__).parent; so=H/"liboverflow.so"
subprocess.run(["cc","-O2","-ffp-contract=off","-shared","-fPIC",str(H/"overflow.c"),"-o",str(so)],check=True)
lib=ctypes.CDLL(str(so)); P=lambda a,t:a.ctypes.data_as(ctypes.POINTER(t)); DD,II=ctypes.c_double,ctypes.c_int
def replay(s,d,g,cap,budget=-1.,prov=1/6):
    w=np.zeros(len(s)); c=np.zeros(len(s),np.int32); lib.replay(II(len(s)),P(s,DD),P(d,DD),P(g,II),II(cap),DD(budget),DD(prov),P(w,DD),P(c,II)); return w,c
if __name__=="__main__" and "--check" in sys.argv:
    from reference import simulate
    rng=np.random.default_rng(3); bad=0
    for k in range(60):
        n=400; s=np.cumsum(rng.exponential(1.6,n)).round(6); d=(6*np.exp(1.5*rng.normal(size=n)-1.1)).round(6)+1e-3; g=rng.choice([1,2,4],n,p=[.7,.2,.1]).astype(np.int32)
        bad+=int((np.abs(np.array(simulate(list(zip(s,d,g.tolist())),8,True))-s-replay(s,d,g,8)[0])>1e-6).sum())
    print("jobs differing from reference:",bad,"of",60*400); assert bad==0
REPS,MONTHS,WARM,BASE,LOAD,MAXM=60,12,2,8,.7,3.0
CLOUD,SPEED=2.73,1.2
_r=1.10**(1/12)-1; _a=_r/(1-(1+_r)**-36)                      # monthly payment per dollar over 36 months at 10% a year
GPU=(24400-.2*24400/1.1**3+sum(2600/1.1**(t-.5) for t in (1,2,3)))*_a   # owned GPU, dollars per month
ENG=80*100*_a                                                  # 80 engineering hours at $100
T=(MONTHS+WARM)*730.; MEDIAN,SIGMA,CAP=6*np.exp(-1.62),1.8,168.
phi=lambda z:.5*(1+erf(z/sqrt(2))); Z=np.log(CAP/MEDIAN)/SIGMA
MEAN=MEDIAN*np.exp(SIGMA**2/2)*phi(Z-SIGMA)+CAP*(1-phi(Z))   # exact mean after the 168 h cap, so LOAD is the real load
lam=LOAD*BASE/(MEAN*1.5); reps=[]
for b in range(REPS):
    r=np.random.default_rng(100+b); n=r.poisson(lam*MAXM*T); s=np.sort(r.uniform(0,T,n)); d=np.minimum(6*np.exp(1.8*r.normal(size=n)-1.62),168)
    reps.append((s,d,r.choice([1,2,4],n,p=[.7,.2,.1]).astype(np.int32),r.random(n)))
OPT={"keep":(0,1,-1,0),"buy 1":(1,1,-1,0),"buy 2":(2,1,-1,0),"buy 4":(4,1,-1,0),"rent after 24 h":(0,1,24,0),"rent after 4 h":(0,1,4,0),"tune code 1.2x":(0,SPEED,-1,ENG)}
def run(m,opt):
    add,sp,bud,fix=OPT[opt]; out=[]
    for s,d,g,u in reps:   # nested thinning: higher demand keeps every job of lower demand
        k=u<m/MAXM; s1,d1,g1=s[k],d[k]/sp,g[k]; w,c=replay(s1,d1,g1,BASE+add,bud); v=s1>=WARM*730
        out.append(((w+d1)[v].sum()/MONTHS,add*GPU+fix+CLOUD*(g1*d1*c)[v].sum()/MONTHS,v.sum()/MONTHS,d1[v].sum()/MONTHS,(g1*d1*c)[v].sum()/MONTHS,w[v].sum()/MONTHS))
    return np.array(out)   # turnaround hours, cash, jobs, runtime hours, cloud GPU-hours, wait hours (all per month)
def write(nm,rows):
    with open(H/"results"/nm,"w",newline="") as f: w=csv.DictWriter(f,rows[0].keys()); w.writeheader(); w.writerows(rows)
DEM=[.8,1,1.25,1.5,2]; R={(m,o):run(m,o) for m in DEM for o in OPT}; rows=[]
for m in DEM:
    b=R[m,"keep"]
    for o in OPT:
        x=R[m,o]; r=dict(demand=f"{m-1:+.0%}",offered_load=round(LOAD*m,3),option=o,mean_wait_h=round(x[:,5].sum()/x[:,2].sum(),2),current_pool="overloaded" if LOAD*m>=1 else "stable",cash_per_month=round(x[:,1].mean()))
        for v in (.25,1,5):
            nb=v*(b[:,0]-x[:,0])-x[:,1]; r[f"net_v{v}"]=round(nb.mean()); r[f"p_v{v}"]=round((nb>0).mean(),2); r[f"p10_v{v}"]=round(np.percentile(nb,10))
        rows.append(r)
write("demand_map.csv",rows)
best=[]
for v in (.25,1,5):
    tab={o:[next(r for r in rows if r["option"]==o and r["demand"]==f"{m-1:+.0%}")[f"net_v{v}"] for m in DEM] for o in OPT}
    top=[max(tab[o][i] for o in OPT) for i in range(len(DEM))]
    for i,m in enumerate(DEM): best.append(dict(value_per_queue_hour=v,demand=f"{m-1:+.0%}",best=max(OPT,key=lambda o:tab[o][i]),net_benefit=top[i]))
    reg={o:max(top[i]-tab[o][i] for i in range(len(DEM))) for o in OPT}; o=min(reg,key=reg.get); best.append(dict(value_per_queue_hour=v,demand="smallest maximum regret",best=o,net_benefit=reg[o]))
write("demand_best.csv",best)
# cloud price at which each purchase starts to beat overflow, value of a queue hour = $1
bp=[]
for m in DEM:
    for buy in ("buy 1","buy 2","buy 4"):
        for rent in ("rent after 24 h","rent after 4 h"):
            x,y=R[m,buy].mean(0),R[m,rent].mean(0); bp.append(dict(demand=f"{m-1:+.0%}",purchase=buy,overflow=rent,cloud_price_where_buying_wins=round((x[0]+x[1]-y[0])/y[4],2)))
write("buy_vs_overflow_price.csv",bp)
# induced demand: jobs respond to turnaround (wait + runtime) with elasticity e; solve the fixed point
ind=[]
for opt in ("buy 1","buy 2"):
    b=R[1,"keep"]; n0,w0=b[:,2].mean(),b[:,5].sum()/b[:,2].sum(); t0=b[:,0].sum()/b[:,2].sum()
    for e in (0,.5,1,2):
        lo,hi=1.,MAXM
        for _ in range(18):
            m=(lo+hi)/2; x=run(m,opt); t1=x[:,0].sum()/x[:,2].sum()
            if (t1/t0)**(-e)>m: lo=m
            else: hi=m
        x=run(lo,opt); n1,w1=x[:,2].mean(),x[:,5].sum()/x[:,2].sum(); v=1
        ind.append(dict(option=opt,elasticity=e,extra_jobs=f"{n1/n0-1:+.0%}",wait_before_h=round(w0,2),wait_after_h=round(w1,2),old_formula=round(v*(n0*w0-n1*w1)-x[:,1].mean()),corrected=round(v*(w0-w1)*(n0+n1)/2-x[:,1].mean())))
write("induced_demand.csv",ind)
print(f"owned GPU ${GPU:.2f}/month, tuning ${ENG:.2f}/month"); import pandas as pd; pd.set_option("display.width",250); pd.set_option("display.max_columns",30)
for f in ("demand_map","demand_best","induced_demand","buy_vs_overflow_price"): print(pd.read_csv(H/"results"/f"{f}.csv").to_string())
