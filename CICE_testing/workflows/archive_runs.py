"""Plan lossless relocation of historical DTSF output; no shuga or compression."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import os
import re
import subprocess

EXACT = {"dt_1995_smoke_off","dt_1995_spinup_off","dt_g0_off","dt_g0_unity",
         "dyntens01","dyntens_box01","boxTest1","b65-archive","b66-negligible-archive"}

def category(name):
    if name in {"dt_1995_smoke_off","dt_1995_spinup_off","dt_g0_off","dt_g0_unity","dyntens01"}:
        return "global/G0"
    if name in EXACT or re.fullmatch(r"dt_b[0-9][A-Za-z0-9_]*",name) or re.fullmatch(r"b63-before-(?:initfix|namefix)-[0-9-]+",name) or re.fullmatch(r"b5-compare\.[A-Za-z0-9]+",name) or re.fullmatch(r"b6-mapping-[0-9-]+\.log",name):
        return "box"
    return None

def tracked(repo,path):
    return bool(subprocess.check_output(["git","-C",str(repo),"ls-files","--",str(path)],text=True).strip())

def plan(repo,runs,archive,exclude=()):
    entries=[]
    def add(p,d):
        if p.is_symlink(): return
        if d.exists() or d.is_symlink(): raise ValueError("Collision: "+str(d))
        entries.append({"source":str(p),"target":str(d)})
    for p in sorted(runs.iterdir()):
        group=category(p.name)
        if p.name in exclude: continue
        if group: add(p,archive/group/"runs"/p.name)
    for case in sorted((repo/"global_tests/G0").iterdir()):
        if not case.is_dir() or case.name=="reference" or case.name in exclude: continue
        for p in sorted(case.iterdir()):
            if (p.name=="logs" or re.search(r"\.o[0-9]+$",p.name)) and not tracked(repo,p):
                add(p,archive/"global/G0/case-evidence"/case.name/p.name)
    for p in [repo/"test_scripts/results",repo/"box01_dt_cice_settings.txt"]:
        if p.exists() and not tracked(repo,p):
            add(p,archive/"box/case-evidence"/p.name)
    return entries

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("action",choices=("plan","apply"))
    p.add_argument("--repo",type=Path,default=Path.cwd())
    p.add_argument("--runs",type=Path,required=True)
    p.add_argument("--archive",type=Path,required=True)
    p.add_argument("--confirm-inactive",action="store_true",help="Confirm no job accesses ANY candidate and no notebooks are writing.")
    p.add_argument("--exclude",action="append",default=[],help="Skip a named case (e.g. active or not yet reviewed)")
    args=p.parse_args()
    repo,runs,archive=(x.resolve() for x in (args.repo,args.runs,args.archive))
    if archive==runs or runs in archive.parents or repo==archive or repo in archive.parents:
        p.error("Archive must be outside repo and active runs")
    entries=plan(repo,runs,archive,args.exclude)
    print(json.dumps(entries,indent=2))
    if args.action=="plan": return
    if not args.confirm_inactive: p.error("Check qstat and running analysis, then confirm inactive")
    if not entries: return
    archive.mkdir(parents=True,exist_ok=True)
    for e in entries:
        src,dst=Path(e["source"]),Path(e["target"])
        dst.parent.mkdir(parents=True,exist_ok=True)
        if src.stat().st_dev!=dst.parent.stat().st_dev:
            raise ValueError("Cross-filesystem move refused: "+str(src))
        if dst.exists() or dst.is_symlink(): raise ValueError("Collision: "+str(dst))
    stamp=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    ledger=archive/f"relocation-{stamp}.json"
    record={"entries":entries,"moved":[],"links":[]}
    def save():
        temp=ledger.with_suffix(".tmp")
        temp.write_text(json.dumps(record,indent=2)+"\n")
        os.replace(temp,ledger)
    save()
    for e in entries:
        src,dst=Path(e["source"]),Path(e["target"])
        # Atomic same-filesystem rename; no file deletion or format conversion.
        src.rename(dst)
        record["moved"].append(e); save()
        # Old absolute references remain usable while notebooks are migrated.
        # No links inside Git-controlled case directories.
        if src.parent==runs:
            src.symlink_to(dst,target_is_directory=dst.is_dir())
            record["links"].append(str(src)); save()
    print("Archive ledger:",ledger)

if __name__=="__main__":
    main()
