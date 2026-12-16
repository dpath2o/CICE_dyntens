"""Submit dependency-chained continuation jobs; stage only after predecessor exits."""
import argparse
import json
import re
import shlex
import subprocess
import sys
from pathlib import Path
from .dtsf_experiments import NAMES, DATES, digest, stage

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo",type=Path,default=Path.cwd())
    p.add_argument("--runs",type=Path,required=True)
    p.add_argument("--case",choices=NAMES,required=True)
    p.add_argument("--start",type=int,choices=(2,3,4),required=True)
    p.add_argument("--after",help="Active predecessor PBS job ID")
    p.add_argument("--submit",action="store_true")
    a=p.parse_args()
    repo,runs=a.repo.resolve(),a.runs.resolve()
    case=repo/"experiments/dtsf"/a.case
    run=runs/a.case
    manifest=json.loads((case/"manifest.json").read_text())
    if not (run/"cice").is_file(): raise ValueError("Missing executable")
    for n in range(a.start,5):
        if digest(case/"segments"/f"ice_in.{n:02d}")!=manifest["segments"][n-1]["sha256"]:
            raise ValueError(f"Segment {n} checksum mismatch")
        if (run/"history"/f"iceh.{DATES[n-1]}.nc").exists():
            raise ValueError(f"Segment {n} already has output")
    if a.after and not re.fullmatch(r"[0-9]+(?:\.[A-Za-z0-9_.-]+)?",a.after):
        raise ValueError("Invalid predecessor ID")
    # Use the original resource directives and launch script unchanged.
    original=(case/"cice.run").read_text()
    directives=[l for l in original.splitlines() if l.startswith("#PBS ")]
    if not directives: raise ValueError("No PBS directives found")
    ledger=case/"logs"/f"chain-from-{a.start:02d}.json"
    if ledger.exists(): raise ValueError(f"Existing submission ledger: {ledger}")
    jobs=subprocess.check_output(["qstat","-u",__import__("getpass").getuser()],text=True)
    active=[line for line in jobs.splitlines() if len(line.split())>=5 and line.split()[1]==a.case]
    if active and (not a.after or len(active)!=1 or active[0].split()[0].split(".")[0]!=a.after.split(".")[0]):
        raise ValueError("Unexpected active job for case; inspect qstat")
    if not a.after:
        start=DATES[a.start-1]
        pointer=(run/"ice.restart_file").read_text().strip().strip("'"+chr(34))
        if Path(pointer).name!=f"iced.{start}-00000.nc" or not (run/"restart"/Path(pointer).name).is_file():
            raise ValueError("Previous restart missing or incorrect")
        if (run/"mpi_exit_status.txt").read_text().strip()!="0" or "CICE COMPLETED SUCCESSFULLY" not in (run/"ice_diag.d").read_text():
            raise ValueError("Previous segment not successful")
    previous=a.after
    records=[]
    for n in range(a.start,5):
        script=case/"logs"/f"chain-segment{n:02d}.pbs"
        cmd=[sys.executable,"-m","CICE_testing.workflows.dtsf_experiments","stage","--repo",str(repo),"--runs",str(runs),"--case",a.case,"--segment",str(n)]
        body="\n".join(["#!/bin/bash",*directives,"set -euo pipefail","cd "+shlex.quote(str(repo)),
            shlex.join(cmd),"cd "+shlex.quote(str(case)),
            "exec /bin/csh -f ./cice.run",""])
        print(f"Segment {n}: afterok={previous or 'none'}; {script}")
        if not a.submit:
            previous=f"planned-segment-{n}"
            continue
        script.write_text(body)
        args=["qsub"]
        if previous: args+=["-W",f"depend=afterok:{previous}"]
        args+=[str(script)]
        # Persist each accepted job immediately; partial submission is not retried silently.
        previous=subprocess.check_output(args,cwd=case,text=True).strip()
        records.append(dict(segment=n,job_id=previous,script=str(script)))
        ledger.write_text(json.dumps(records,indent=2)+"\n")
        print("Submitted",previous,flush=True)

if __name__=="__main__":
    main()
