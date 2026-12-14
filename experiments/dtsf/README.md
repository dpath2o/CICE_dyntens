# DTSF two-year experiments (1995–1996)

The exact supplied Cs-high reference is [Cs-high.ice_in](reference/Cs-high.ice_in), Git blob 18ce43b8a4f67d0a4299ea4b986967a1e3b11110. CICE_free-slip develop was inspected at ea93f93cd2253d93007fd66a354893a9cab58775; the two model source trees differ. The control is a physically matched configuration, not a demonstrated bitwise historical reproduction.

| Case | FSD | CAWCR waves | Feedback |
|---|---|---|---|
| dtsf-ctrl | off, nfsd=1 | none | off |
| dtsf-waves-only | on, nfsd=12 | constant mode with spectral file | off |
| dtsf-baseline | on | same | BLOCKED pending G1/G2 |

All cases start independently without ice on 1995-01-01. Four segments have 181, 184, 182, 184 days. Daily mean history is mandatory; monthly restart dumps and final checkpoint are independent. Continuations preserve FSD for the waves cases. The common forcing layout is the validated monthly ERA5 files, not monthly mean model output; ycycle=11 is adequate for these years. The source template uses eight-byte history, additional daily FSD and physical budget variables and grid metadata. Block capacity is 10 as in Cs-high. Tides and ERA5 perturbations remain disabled. Some historical lateral-drag diagnostics are not present in the DTSF namelist; review the comparison report before interpreting stress budgets. Do not call the waves-only contrast a pure wave fracture experiment: FSD-dependent thermodynamics may change too.

## Gadi

```bash
cd /g/data/gv90/da1339/src/CICE_dyntens
git pull --ff-only origin dev
load_modules
RUNS=/g/data/gv90/da1339/cice-dirs/runs
python -m CICE_testing.workflows.dtsf_experiments plan --repo "$PWD" --runs "$RUNS"
python -m CICE_testing.workflows.dtsf_experiments prepare --repo "$PWD" --runs "$RUNS"
```

Inspect the printed comparison and manifests. Prepare never submits. Baseline gets only a blocked manifest, not a fake feedback-off launcher. Build the controls with the same source/compiler, then stage segment 1 and submit explicitly from each case. Before staging subsequent segments, ensure no queued/running jobs access the case. The stage action requires the previous completion marker, correct dated restart pointer, and every prior daily history file. Inspect the checkpoint contents and PBS report, and verify restart FSD continuity. The stage action changes the active ice_in, so never stage a future segment while a previous job is queued or running.

```bash
CASE=dtsf-ctrl
( cd "experiments/dtsf/$CASE" && ./cice.build )
python -m CICE_testing.workflows.dtsf_experiments stage --runs "$RUNS" --case "$CASE" --segment 1
( cd "experiments/dtsf/$CASE" && qsub cice.run )
```

Repeat for waves-only. Submit segments 2–4 only after verification. Ten-hour PBS requests need seasonal performance monitoring. The global feedback implementation remains blocked by the G1 normalization policy and G2 test requirements; box fixtures and prescribed constant coefficients are not global live feedback.

## Preserve historical validation

Archive root: `/g/data/gv90/da1339/afim_output/LFI-waves-dyntens/validation`. Native NetCDF, logs, binaries, restart pointers and case evidence are preserved without shuga, conversion or deletion. The workflow uses a same-filesystem rename with a relocation ledger, preserving old run paths as symlinks during migration. Inspect qstat and active analysis before apply. Exclude any active case, and do not relaunch historical cases through archived aliases.

```bash
ARCHIVE=/g/data/gv90/da1339/afim_output/LFI-waves-dyntens/validation
python -m CICE_testing.workflows.archive_runs plan --runs "$RUNS" --archive "$ARCHIVE"
# After reviewing candidates and confirming they are inactive:
python -m CICE_testing.workflows.archive_runs apply --runs "$RUNS" --archive "$ARCHIVE" --confirm-inactive
```

Add `--exclude CASE` to both commands for an active or unreviewed case. Tracked G0 configurations and reference files remain in Git. Local untracked logs and evidence are moved, not committed. Keep compatibility symlinks until notebook paths have been audited. Non-DTSF runs and ambiguous shared backups are not selected.
