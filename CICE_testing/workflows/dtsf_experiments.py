"""Prepare matched 1995–96 global experiments, without enabling unvalidated feedback."""
import argparse
from datetime import date, timedelta
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess

NAMES = ("dtsf-ctrl", "dtsf-waves-only", "dtsf-baseline")
DATES = tuple(date(y,m,1) for y,m in [(1995,1),(1995,7),(1996,1),(1996,7),(1997,1)])
FILES = ("cice.build","cice.run","cice.settings","env.gadi1_intel","Macros.gadi1_intel","makdep.c","Makefile")
FSD = ("f_fsdrad","f_fsdperim","f_afsd","f_afsdn","f_dafsd_wave","f_wave_sig_ht")
BUDGET = ("f_hs","f_Tsfc","f_snow","f_rain","f_sst","f_sss","f_congel","f_frazil","f_snoice","f_melts","f_meltt","f_meltb","f_meltl","f_fresh","f_fsalt","f_fhocn","f_fswthru")
# Differences in physical parameters are deliberately limited. History settings
# are evaluated separately because the smoke output is not the paper output.
PHYSICS = ("grid_nml","tracer_nml","thermo_nml","dynamics_nml","shortwave_nml","ponds_nml","snow_nml","forcing_nml","domain_nml","zbgc_nml")
ALLOWED = {"nfsd","tr_fsd","restart_fsd","wave_spec_type","wave_spec_file","atm_data_dir","ycycle","max_blocks"}
# Explicitly reviewed additions in the DTSF source template. They must stay
# neutral for the two controls; a new or changed addition is a review gate.
EXTRA = {
    "dyntens_g_const":"1.0", "dyntens_g_mode":"'constant'",
    "use_dyntens":".false.", "use_dyntens_diagnostics":".false.",
    "yield_curve":"'ellipse'", "era5_mod_fac":"1.0", "era5_mod_var":"'none'",
    "tide_curr_fac":"1.0", "tide_data_format":"'CICE_TMD3'",
    "tide_data_type":"'none'", "tide_depth_mismatch":"4.0",
    "tide_h_eff_min":"50.0", "tide_ramp_days":"20.0", "tide_speed_cap":"2.0",
    "tide_use_bathymetry_limit":".true.", "tide_use_currents":".false.",
    "tide_use_ssh":".false.", "tide_wct_full":"80.0", "tide_wct_min":"20.0",
    "tide_data_file":"'/g/data/gv90/da1339/afim_input/CATS08_v23/CATS2008_v2023_on_CICE_tgrid_SH50_proto.nc'",
}

def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def values(text):
    result = {}
    group = None
    for line in text.splitlines():
        line = line.split("!",1)[0].strip()
        if line.startswith("&"):
            group = line[1:].lower()
        elif line == "/":
            group = None
        elif group and "=" in line:
            k,v = line.split("=",1)
            key = (group,k.strip().lower())
            if key in result:
                raise ValueError(f"Duplicate namelist key: {key}")
            result[key] = re.sub(r"\s+","",v).rstrip(",")
    return result

def setval(text,key,val):
    text,n = re.subn(r"(?mi)^([ \t]*"+re.escape(key)+r"[ \t]*=[ \t]*)[^!\n]*",
                     lambda m:m[1]+val+" ",text)
    if n != 1:
        raise ValueError(f"Expected one {key}, got {n}")
    return text

def compare(ref, template):
    a,b = values(ref),values(template)
    differences = []
    for k in sorted(a.keys() | b.keys()):
        if a.get(k) != b.get(k):
            group,key = k
            differences.append(dict(group=group,key=key,reference=a.get(k),template=b.get(k),
                review_required=group in PHYSICS and key not in ALLOWED and
                (k not in b or (k in a and k in b) or (k not in a and b[k] != EXTRA.get(key)))))
    return differences

def configure(template, ref, name, segment):
    waves = name != NAMES[0]
    a,b = values(ref),values(template)
    text = template
    # Preserve all shared daily Cs-high history requests; unavailable diagnostics
    # are recorded separately, not inserted as unsupported namelist keys.
    for (group,key),val in a.items():
        if group.startswith("icefields") and val=="'d'" and (group,key) in b and key not in ("f_dagedtt","f_dagedtd"):
            text = setval(text,key,"'d'")
    for key in BUDGET+("f_aice","f_hi","f_uvel","f_vvel","f_aicen"):
        text = setval(text,key,"'d'")
    for key in FSD:
        text = setval(text,key,"'d'" if waves else "'x'")
    start,end = DATES[segment-1:segment+1]
    edits = dict(year_init=str(start.year),month_init=str(start.month),day_init="1",
                 sec_init="0",istep0="0",npt_unit="'d'",npt=str((end-start).days),
                 runtype="'initial'" if segment==1 else "'continue'",
                 ice_ic="'none'",use_restart_time=".false." if segment==1 else ".true.",
                 restart_fsd=".true." if waves and segment>1 else ".false.",
                 tr_fsd=".true." if waves else ".false.",nfsd="12" if waves else "1",
                 wave_spec_type="'constant'" if waves else "'none'",
                 wave_spec_file=b[("forcing_nml","wave_spec_file")] if waves else a[("forcing_nml","wave_spec_file")],
                 use_dyntens=".false.",use_dyntens_diagnostics=".false.",
                 dyntens_g_mode="'constant'",dyntens_g_const="1.0",
                 histfreq="'d','x','x','x','x'",histfreq_n="1,1,1,1,1",
                 hist_avg=".true.,.true.,.true.,.true.,.true.",
                 dumpfreq="'m','x','x','x','x'",dumpfreq_n="1,1,1,1,1",
                 dump_last=".true.",write_ic=".true." if segment==1 else ".false.",
                 history_precision="8",debug_forcing=".false.",max_blocks="10")
    for k,v in edits.items():
        text=setval(text,k,v)
    return text

def prepare(repo,runs,reference,apply):
    template=repo/"global_tests/G0/dt_1995_smoke_off"
    ref=reference.read_text()
    source=(template/"ice_in").read_text()
    diffs=compare(ref,source)
    report={"differences":diffs,"feedback_status":"BLOCKED: G1/G2 not accepted",
            "missing_daily_reference_fields":[d["key"] for d in diffs if d["group"].startswith("icefields") and d["reference"]=="'d'" and d["template"] is None]}
    print(json.dumps(report,indent=2))
    if any(d["review_required"] for d in diffs):
        raise ValueError("Unexpected shared or missing physical setting; reconcile before preparing")
    if not apply:
        return
    commit=subprocess.check_output(["git","-C",str(repo),"rev-parse","HEAD"],text=True).strip()
    status=subprocess.check_output(["git","-C",str(repo),"status","--porcelain","--untracked-files=all"],text=True)
    if any(line[3:].startswith(("cicecore/","icepack/","configuration/")) for line in status.splitlines()):
        raise ValueError("Model source is dirty")
    for name in NAMES:
        if (repo/"experiments/dtsf"/name).exists() or (runs/name).exists():
            raise ValueError("Destination exists: "+name)
    for name in NAMES:
        case=repo/"experiments/dtsf"/name
        case.mkdir(parents=True)
        (case/"segments").mkdir()
        (case/"cs-high.reference.ice_in").write_text(ref)
        manifest=dict(case=name,source_commit=commit,reference_sha256=digest(reference),
                      template_sha256=digest(template/"ice_in"),start="1995-01-01",
                      end_exclusive="1997-01-01",history="daily",segments=[],
                      **report)
        if name==NAMES[2]:
            # No executable launcher or masquerading feedback-off namelist.
            manifest["status"]="BLOCKED"
        else:
            manifest["status"]="prepared, not submitted"
            run=runs/name
            for d in ("history","restart"):
                (run/d).mkdir(parents=True)
            (case/"logs").mkdir()
            for f in FILES:
                shutil.copy2(template/f,case/f)
            settings=(case/"cice.settings").read_text()
            for key,value in {"ICE_CASENAME":name,"ICE_CASEDIR":str(case),"ICE_RUNDIR":str(run),
                              "ICE_SANDBOX":str(repo),"ICE_SCRIPTS":str(repo/"configuration/scripts")}.items():
                settings,n=re.subn(r"(?m)^([ \t]*setenv[ \t]+"+key+r"[ \t]+).*$",
                                    lambda m:m[1]+value,settings)
                if n!=1: raise ValueError(key)
            (case/"cice.settings").write_text(settings)
            launcher=(case/"cice.run").read_text()
            launcher=re.sub(r"(?m)^cd .*global_tests/G0/dt_1995_smoke_off$", "cd "+str(case)+" || exit 2",launcher)
            launcher=launcher.replace("dt_1995_smoke_off",name)
            launcher=launcher.replace("cd ${ICE_RUNDIR}","cd ${ICE_RUNDIR} || exit 2")
            if str(case) not in launcher or "global_tests/G0" in launcher:
                raise ValueError("Failed to retarget PBS launcher")
            (case/"cice.run").write_text(launcher)
            for i in range(1,5):
                p=case/"segments"/f"ice_in.{i:02d}"
                p.write_text(configure(source,ref,name,i))
                manifest["segments"].append(dict(segment=i,start=str(DATES[i-1]),end=str(DATES[i]),sha256=digest(p)))
            shutil.copy2(case/"segments/ice_in.01",case/"ice_in")
        (case/"manifest.json").write_text(json.dumps(manifest,indent=2)+"\n")

def configure_baseline(text):
    """Change only DTSF switches and diagnostic output in a matched waves segment."""
    for key,val in dict(use_dyntens=".true.",use_dyntens_diagnostics=".true.",
                        dyntens_g_mode="'global_fsd'").items():
        text=setval(text,key,val)
    additions={"dynamics_nml":{"dyntens_box_fixture":"'none'",
                                "dyntens_diameter_threshold":"300.0",
                                "dyntens_g_min":"0.05"},
               "icefields_nml":{"f_dyntens_large_fraction":"'d'",
                                "f_dyntens_g_candidate":"'d'",
                                "f_ktens_eff_candidate":"'d'",
                                "f_dyntens_g":"'d'","f_ktens_eff":"'d'"}}
    for group,fields in additions.items():
        for key,val in fields.items():
            if (group,key) in values(text):
                text=setval(text,key,val)
            else:
                text,n=re.subn(r"(?mi)^([ \t]*&"+group+r"[ \t]*)$",
                               lambda m:m[0]+"\n    "+key+" = "+val,text)
                if n!=1: raise ValueError("Missing group "+group)
    return text

def prepare_baseline(repo,runs):
    """Explicit opt-in: populate existing placeholder only, never touch controls."""
    case=repo/"experiments/dtsf"/NAMES[2]
    waves=repo/"experiments/dtsf"/NAMES[1]
    run=runs/NAMES[2]
    manifest=json.loads((case/"manifest.json").read_text())
    wm=json.loads((waves/"manifest.json").read_text())
    if manifest["status"]!="BLOCKED" or run.exists() or run.is_symlink():
        raise ValueError("Baseline destination already populated")
    if any((case/"segments").iterdir()) or any((case/f).exists() for f in FILES+("ice_in","logs")):
        raise ValueError("Baseline placeholder not empty")
    commit=subprocess.check_output(["git","-C",str(repo),"rev-parse","HEAD"],text=True).strip()
    status=subprocess.check_output(["git","-C",str(repo),"status","--porcelain","--untracked-files=all"],text=True)
    if any(line[3:].startswith(("cicecore/","icepack/","configuration/")) for line in status.splitlines()):
        raise ValueError("Model source is dirty")
    if manifest["reference_sha256"]!=wm["reference_sha256"]:
        raise ValueError("Control reference mismatch")
    configs=[]
    for i,entry in enumerate(wm["segments"],1):
        p=waves/"segments"/f"ice_in.{i:02d}"
        if digest(p)!=entry["sha256"]: raise ValueError("Waves segment changed")
        configs.append(configure_baseline(p.read_text()))
    if len(configs)!=4: raise ValueError("Expected four waves segments")
    for d in ("history","restart"): (run/d).mkdir(parents=True)
    (case/"logs").mkdir()
    for f in FILES: shutil.copy2(waves/f,case/f)
    for f in ("cice.settings","cice.run"):
        p=case/f
        p.write_text(p.read_text().replace(NAMES[1],NAMES[2]))
    manifest.update(source_commit=commit,control_source_commit=wm["source_commit"],
                    status="experimental live feedback, prepared",feedback_status="G1/G2 live validation outstanding",
                    mapping="global_fsd",gmin=.05,closure_warn=.05,zero_sum_policy="category neutral",segments=[])
    for i,config in enumerate(configs,1):
        p=case/"segments"/f"ice_in.{i:02d}"
        p.write_text(config)
        manifest["segments"].append(dict(segment=i,start=str(DATES[i-1]),end=str(DATES[i]),sha256=digest(p)))
    shutil.copy2(case/"segments/ice_in.01",case/"ice_in")
    (case/"manifest.json").write_text(json.dumps(manifest,indent=2)+"\n")
    print("PREPARED EXPERIMENTAL BASELINE (NOT SUBMITTED)",case)

def stage(repo,runs,name,segment):
    if name==NAMES[2]:
        p=repo/"experiments/dtsf"/name/"manifest.json"
        if not p.is_file() or json.loads(p.read_text()).get("status")!="experimental live feedback, prepared":
            raise ValueError("Global feedback is blocked; run prepare-baseline explicitly")
    case,run=repo/"experiments/dtsf"/name,runs/name
    manifest=json.loads((case/"manifest.json").read_text())
    p=case/"segments"/f"ice_in.{segment:02d}"
    if digest(p)!=manifest["segments"][segment-1]["sha256"]:
        raise ValueError("Segment changed after preparation")
    if not (run/"cice").is_file(): raise ValueError("Build executable first")
    if segment>1:
        start=DATES[segment-1]
        pointer=(run/"ice.restart_file").read_text().strip().strip("'\"")
        expected=run/"restart"/f"iced.{start}-00000.nc"
        if not expected.is_file() or Path(pointer).name!=expected.name:
            raise ValueError("Restart pointer/date mismatch")
        if (run/"mpi_exit_status.txt").read_text().strip()!="0":
            raise ValueError("Previous MPI run failed")
        if "CICE COMPLETED SUCCESSFULLY" not in (run/"ice_diag.d").read_text():
            raise ValueError("No previous completion marker")
        for day in range((start-DATES[segment-2]).days):
            d=DATES[segment-2]+timedelta(days=day)
            if not (run/"history"/f"iceh.{d}.nc").is_file():
                raise ValueError(f"Missing daily output: {d}")
        # Preserve diagnostic and exit status before the next run overwrites them.
        for f in ("ice_diag.d","mpi_exit_status.txt","ice.restart_file"):
            dest=case/"logs"/f"{f}.segment{segment-1:02d}"
            if dest.exists(): raise ValueError("Already staged: "+str(dest))
            shutil.copy2(run/f,dest)
    if (run/"history"/f"iceh.{DATES[segment-1]}.nc").exists():
        raise ValueError("Segment output already exists")
    shutil.copy2(p,case/"ice_in")
    print("STAGED (NOT SUBMITTED)",case,segment)

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action",choices=("plan","prepare","prepare-baseline","stage"))
    ap.add_argument("--repo",type=Path,default=Path.cwd())
    ap.add_argument("--runs",type=Path,required=True)
    ap.add_argument("--reference",type=Path,help="Defaults to tracked exact Cs-high reference")
    ap.add_argument("--case",choices=NAMES)
    ap.add_argument("--segment",type=int,choices=range(1,5))
    args=ap.parse_args()
    if args.action=="prepare-baseline":
        prepare_baseline(args.repo.resolve(),args.runs.resolve())
    elif args.action=="stage":
        if not args.case or not args.segment: ap.error("stage requires --case and --segment")
        stage(args.repo.resolve(),args.runs.resolve(),args.case,args.segment)
    else:
        ref=args.reference or args.repo/"experiments/dtsf/reference/Cs-high.ice_in"
        prepare(args.repo.resolve(),args.runs.resolve(),ref,args.action=="prepare")

if __name__=="__main__":
    main()
