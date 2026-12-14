#!/usr/bin/env python3
"""Prepare or correct unsubmitted 1995 ice-free G0 controls. Never submit jobs."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess

PLANS = (("dt_1995_smoke_off", 2, "d"), ("dt_1995_spinup_off", 731, "m"))
FILES = ("ice_in", "cice.settings", "cice.run", "cice.build", "Makefile",
         "makdep.c", "env.gadi1_intel", "Macros.gadi1_intel")

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def change(text, pattern, value):
    text, count = re.subn(pattern, lambda m: m.group(1) + value, text, flags=re.M)
    if count != 1:
        raise ValueError("Expected exactly one setting: " + pattern)
    return text

def nml(text, key, value):
    return change(text, r"^([ \t]*" + re.escape(key) + r"[ \t]*=[ \t]*)[^!\n]*", value)

def configure(text, days, restart_frequency):
    edits = dict(year_init="1995", month_init="1", day_init="1", sec_init="0",
                 istep0="0", runtype="'initial'", ice_ic="'none'",
                 use_restart_time=".false.", restart_fsd=".false.",
                 npt_unit="'d'", npt=str(days), use_dyntens=".false.",
                 use_dyntens_diagnostics=".false.", dyntens_g_mode="'constant'",
                 dyntens_g_const="1.0", histfreq="'d','x','x','x','x'",
                 histfreq_n="1,1,1,1,1", hist_avg=".true.,.true.,.true.,.true.,.true.",
                 dumpfreq="'" + restart_frequency + "','x','x','x','x'",
                 dumpfreq_n="1,1,1,1,1", dump_last=".true.")
    for key, value in edits.items():
        text = nml(text, key, value)
    for key in ("f_aice", "f_hi", "f_uvel", "f_vvel"):
        text = nml(text, key, "'d'")
    return text

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--repo", type=Path, default=Path.cwd())
    ap.add_argument("--runs", type=Path, required=True)
    ap.add_argument("--update-unsubmitted", action="store_true",
                    help="Correct existing empty cases; operator must confirm no queued/running jobs.")
    args = ap.parse_args()
    repo, runs = args.repo.resolve(), args.runs.resolve()
    template = repo / "global_tests/G0/dt_g0_off"
    commit = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
    status = subprocess.check_output(["git", "-C", str(repo), "status", "--porcelain", "--untracked-files=all"], text=True)
    # Notebook and other non-build changes are recorded, not a reason to block.
    for line in status.splitlines():
        path = line[3:]
        if path.startswith(("cicecore/", "icepack/", "configuration/")) or path == "cice.setup":
            raise SystemExit("Review model/build source change first: " + line)
    if any(not (template / f).is_file() for f in FILES):
        raise SystemExit("Incomplete G0 template")
    base = (template / "ice_in").read_text()
    launcher = (template / "cice.run").read_text()
    if "ncpus=1232" not in launcher or "mpirun -np 1232" not in launcher:
        raise SystemExit("Review changed MPI resources")
    prepared = []
    for name, days, restart_frequency in PLANS:
        case, run = repo / "global_tests/G0" / name, runs / name
        if args.update_unsubmitted:
            if not (case / "manifest.json").is_file() or not run.is_dir():
                raise SystemExit("Missing existing case/run: " + name)
            if any(p.is_file() or p.is_symlink() for p in run.rglob("*")):
                raise SystemExit("Run contains files; refusing update: " + name)
            if any(p.is_file() for p in (case / "logs").rglob("*")) or list(case.glob("*.o[0-9]*")):
                raise SystemExit("Case has execution evidence: " + name)
            record = json.loads((case / "manifest.json").read_text())
            if record.get("feedback") != "off" or record.get("ice_ic") != "none":
                raise SystemExit("Not an ice-free G0 control: " + name)
            for f, key in (("cice.settings", "cice_settings_sha256"), ("cice.run", "cice_run_sha256")):
                if sha(case / f) != record.get(key):
                    raise SystemExit("Launcher/settings changed; review first: " + name)
            original = (case / "ice_in").read_text()
            text = configure(original, days, restart_frequency)
            record["previous_manifest"] = {k: v for k, v in record.items() if k != "previous_manifest"}
        else:
            if case.exists() or run.exists():
                raise SystemExit("Refusing overwrite: " + name)
            text = configure(base, days, restart_frequency)
            record = {"source_commit": commit, "based_on": str(template),
                      "start": "1995-01-01", "end_exclusive": "1995-01-03" if days == 2 else "1997-01-01",
                      "ice_ic": "none", "feedback": "off"}
        prepared.append((name, case, run, text, record, restart_frequency))
    for name, case, run, text, record, restart_frequency in prepared:
        if not args.update_unsubmitted:
            case.mkdir(parents=True)
            (case / "logs").mkdir()
            for folder in ("history", "restart"):
                (run / folder).mkdir(parents=True)
            for f in FILES:
                if f != "ice_in":
                    shutil.copy2(template / f, case / f)
            settings = (case / "cice.settings").read_text()
            for key, value in dict(ICE_CASENAME=name, ICE_CASEDIR=str(case),
                                   ICE_RUNDIR=str(run), ICE_CLEANBUILD="true",
                                   ICE_SANDBOX=str(repo), ICE_SCRIPTS=str(repo / "configuration/scripts")).items():
                settings = change(settings, r"^([ \t]*setenv[ \t]+" + key + r"[ \t]+)[^\n]*", value)
            (case / "cice.settings").write_text(settings)
            (case / "cice.run").write_text(launcher.replace(str(template), str(case)).replace("dt_g0_off", name))
            (case / "cice.run").chmod(0o755)
        (case / "ice_in").write_text(text)
        record.update(configuration_source_commit=commit, preparation_git_status=status.splitlines(),
                      history_frequency="daily", restart_frequency=restart_frequency,
                      ice_in_sha256=sha(case / "ice_in"),
                      cice_settings_sha256=sha(case / "cice.settings"),
                      cice_run_sha256=sha(case / "cice.run"),
                      requires="Review forcing, initial ice/FSD, PBS resources and walltime before submission.")
        (case / "manifest.json").write_text(json.dumps(record, indent=2) + "\n")
        print("PREPARED (NOT SUBMITTED)", case, run)

if __name__ == "__main__":
    main()
