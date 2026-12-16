"""Read-only matched DTSF history comparison, streaming one daily file at a time."""
import argparse
from datetime import date,timedelta
from pathlib import Path
import re
import json
import numpy as np
import pandas as pd
import xarray as xr
from .fsd import read_grid
from ..workflows.dtsf_experiments import NAMES

EXTRA=("strength","fsdrad","fsdperim","wave_sig_ht","dtens_flarge",
       "dtens_gcand","ktens_cand","dyntens_g","ktens_eff")
DTSF=EXTRA[-5:]
METRICS=("ice_area_km2","ice_extent_km2","ice_volume_km3","slow_ice_area_km2","mean_speed_ms")
AC_MIN=.15
FI_SPEED=5e-4

def field(ds,name):
    x=ds[name]
    if "time" in x.dims:
        if x.sizes["time"]!=1: raise ValueError(f"{name}: expected one daily record")
        x=x.isel(time=0)
    return np.asarray(x.transpose("nj","ni").values,dtype=float)

def weighted_mean(x,w,mask):
    valid=mask&np.isfinite(x)&np.isfinite(w)
    den=w[valid].sum()
    return float((x[valid]*w[valid]).sum()/den) if den>0 else np.nan

def conditioning(path):
    text=path.read_text()
    c=[int(x) for x in re.findall(r"DTSF conditioned cells this evaluation\s*=\s*(\d+)",text)]
    e=[(int(a),int(b)) for a,b in re.findall(r"DTSF severe, zero-sum cells\s*=\s*(\d+)\s+(\d+)",text)]
    return dict(log=str(path),evaluations_reported=len(c),conditioned_cell_events=sum(c),
        max_conditioned=max(c,default=0),severe_cell_events=sum(a for a,b in e),
        zero_sum_cell_events=sum(b for a,b in e),max_zero_sum=max((b for a,b in e),default=0),
        invalid_messages=text.count("dyntens invalid"),completed="CICE COMPLETED SUCCESSFULLY" in text)

def compare(runs,out,start,end,map_month):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    days=[start+timedelta(days=i) for i in range((end-start).days+1)]
    if not days: raise ValueError("Empty date interval")
    out.mkdir(parents=True,exist_ok=True)
    rows=[]
    reference=None
    for case in NAMES:
        files=[runs/case/"history"/f"iceh.{d}.nc" for d in days]
        missing=[str(p) for p in files if not p.is_file()]
        if missing: raise ValueError(f"Missing daily history: {missing[:10]}")
        mask,lat,area=read_grid(files[0])
        if reference is None: reference=(mask,lat,area)
        elif any(not np.array_equal(a,b,equal_nan=True) for a,b in zip(reference,(mask,lat,area))):
            raise ValueError(f"Grid differs: {case}")
        print(case,"unknown mask cells",int(np.isnan(mask).sum()),flush=True)
        regions={"SH":(mask==1)&(lat<0),"NH":(mask==1)&(lat>=0)}
        sums,counts={},{}
        for day,path in zip(days,files):
            with xr.open_dataset(path,decode_times=False) as ds:
                a,h,u,v=(field(ds,n) for n in ("aice","hi","uvel","vvel"))
                speed=np.hypot(u,v)
                fi=(a>=AC_MIN)&np.isfinite(speed)&(speed<=FI_SPEED)
                extra={n:field(ds,n) for n in EXTRA if n in ds}
                if case==NAMES[2] and not all(n in extra for n in DTSF):
                    raise ValueError(f"Missing DTSF fields in {path}")
                for hemi,region in regions.items():
                    valid=region&np.isfinite(a)
                    ice=valid&(a>=AC_MIN)
                    w=a*area
                    row=dict(case=case,date=day,hemisphere=hemi,
                        ice_area_km2=float(w[valid].sum()),
                        ice_extent_km2=float(area[ice].sum()),
                        ice_volume_km3=float((h*area)[valid&np.isfinite(h)].sum()/1000),
                        slow_ice_area_km2=float(w[region&fi].sum()),
                        slow_ice_extent_km2=float(area[region&fi].sum()),
                        mean_speed_ms=weighted_mean(speed,w,ice),
                        missing_aice_cells=int((region&~np.isfinite(a)).sum()),
                        missing_velocity_ice_cells=int((ice&~np.isfinite(speed)).sum()))
                    for n,x in extra.items(): row[n+"_mean"]=weighted_mean(x,w,ice)
                    if "ktens_eff" in extra:
                        k,g=extra["ktens_eff"],extra["dyntens_g"]
                        selected=ice&np.isfinite(k)
                        row["missing_ktens_ice_cells"]=int((ice&~np.isfinite(k)).sum())
                        row["ktens_out_of_bounds"]=int((selected&((k<.01-1e-10)|(k>.2+1e-10))).sum())
                        row["weakened_cells"]=int((selected&(k<.2-1e-10)).sum())
                        row["weakened_ice_km2"]=float(w[selected&(k<.2-1e-10)].sum())
                        row["ktens_min"]=float(k[selected].min()) if selected.any() else np.nan
                        row["ktens_max"]=float(k[selected].max()) if selected.any() else np.nan
                        for n,res in (("ktens_g_residual",abs(k-.2*g)),("candidate_residual",abs(k-extra["ktens_cand"]))):
                            good=selected&np.isfinite(res)
                            row[n]=float(res[good].max()) if good.any() else np.nan
                    rows.append(row)
                if day.strftime("%Y-%m")==map_month:
                    for n,x in {"aice":a,"hi":h,"speed":speed,"slow_ice":fi.astype(float),**extra}.items():
                        valid=(mask==1)&np.isfinite(a)&np.isfinite(x)
                        if n=="slow_ice": valid &= np.isfinite(speed)
                        if n not in sums:
                            sums[n]=np.zeros_like(x)
                            counts[n]=np.zeros(x.shape,dtype=np.int32)
                        sums[n]+=np.where(valid,x,0)
                        counts[n]+=valid
            if day.day==1 or day==end: print(case,day,flush=True)
        if sums:
            monthly=xr.Dataset({n:(("nj","ni"),np.divide(x,counts[n],out=np.full_like(x,np.nan),where=counts[n]>0)) for n,x in sums.items()})
            with xr.open_dataset(files[0],decode_times=False) as ds:
                for n in ("TLAT","TLON","tarea","tmask"): monthly[n]=ds[n].load()
            monthly.attrs.update(experiment=case,period=map_month,slow_ice_definition="daily mean speed <= 0.0005 m/s and aice >= 0.15; no persistence filter")
            monthly.to_netcdf(out/f"{case}_{map_month}.nc")
    df=pd.DataFrame(rows)
    df["date"]=pd.to_datetime(df.date)
    df.to_csv(out/"daily_metrics.csv",index=False)
    sh=df[df.hemisphere=="SH"]
    for metric in METRICS:
        pivot=sh.pivot(index="date",columns="case",values=metric)
        for diff in (False,True):
            fig,ax=plt.subplots(figsize=(11,4))
            if diff:
                ax.plot(pivot.index,pivot[NAMES[1]]-pivot[NAMES[0]],label="Waves minus control")
                ax.plot(pivot.index,pivot[NAMES[2]]-pivot[NAMES[1]],label="DTSF minus waves")
                ax.axhline(0,color="black",lw=.7)
            else:
                for case in NAMES: ax.plot(pivot.index,pivot[case],label=case)
            ax.set_title("Antarctic "+metric.replace("_"," "))
            ax.legend(); ax.grid(alpha=.25); fig.tight_layout()
            fig.savefig(out/f"{metric}{'_diff' if diff else ''}.png",dpi=180); plt.close(fig)
    b=sh[sh.case==NAMES[2]]
    fig,ax=plt.subplots(figsize=(11,4))
    ax.fill_between(b.date,b.ktens_min.to_numpy(float),b.ktens_max.to_numpy(float),alpha=.2,label="Spatial range")
    ax.plot(b.date,b.ktens_eff_mean,label="Ice-area-weighted mean")
    ax.axhline(.2,color="black",ls="--"); ax.axhline(.01,color="black",ls=":")
    ax.set_ylabel("Effective Ktens"); ax.legend(); ax.grid(alpha=.25); fig.tight_layout()
    fig.savefig(out/"ktens_evolution.png",dpi=180); plt.close(fig)
    month=sh[sh.date.dt.strftime("%Y-%m")==map_month]
    if not month.empty:
        summary=month.groupby("case")[list(METRICS)].mean().T
        summary["waves_effect"]=summary[NAMES[1]]-summary[NAMES[0]]
        summary["DTSF_effect"]=summary[NAMES[2]]-summary[NAMES[1]]
        summary["combined_effect"]=summary[NAMES[2]]-summary[NAMES[0]]
        summary.to_csv(out/f"{map_month}_summary.csv")
        print(summary.to_string())
    print("\nDTSF bounds and residuals (both hemispheres)")
    print(df[df.case==NAMES[2]][["ktens_min","ktens_max","ktens_g_residual","candidate_residual","ktens_out_of_bounds","missing_ktens_ice_cells","weakened_cells"]].agg(["min","max"]).to_string())

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--runs",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--start",type=date.fromisoformat,default=date(1995,1,1))
    p.add_argument("--end",type=date.fromisoformat,default=date(1995,6,30))
    p.add_argument("--map-month",default="1995-06")
    p.add_argument("--conditioning-log",type=Path,help="Explicit completed segment log; never infer its period")
    a=p.parse_args()
    compare(a.runs,a.out,a.start,a.end,a.map_month)
    if a.conditioning_log:
        report=conditioning(a.conditioning_log)
        (a.out/"conditioning.json").write_text(json.dumps(report,indent=2)+"\n")
        print(json.dumps(report,indent=2))

if __name__=="__main__":
    main()
