# Global test configurations

[Global development contents](../docs/development/global_dev_dynamic_tensile_strength.md) · [Migration procedure](../docs/development/case_organisation.md)

G0–G2 are separate from the box programme. The inherited `dyntens01` template belongs to G0, but its presence is not acceptance of the new global forcing/unity gate. Planned global configurations must retain active baseline thermodynamics, forcing and wave/FSD provenance. `box_fsd` is currently guarded to the controlled box; no global feedback run is enabled by reorganising files.

## History-output contract for fast-ice experiments

All global cases intended for model fast-ice analysis, including spin-up, must write daily mean history (histfreq='d','x','x','x','x', histfreq_n=1, and daily aice, hi, uvel, vvel). Monthly history is not a substitute for daily classification. Restart cadence is independent; monthly checkpoints plus a final restart are appropriate for longer integrations. Preserve FSD and mechanical diagnostics as needed and benchmark actual storage and SU costs.

## 1995 ice-free G0 controls

From the repository root, after load_modules:

```bash
python CICE_testing/scripts/prepare_1995_pilot.py --repo "$PWD" --runs /g/data/gv90/da1339/cice-dirs/runs
```

For already prepared cases, add --update-unsubmitted only after checking that neither case has a queued or running job and that the run directories contain no files. This updates the namelist hashes and records earlier provenance. Review the resulting configuration, forcing coverage and PBS walltime before building/submitting. The two-day smoke and 731-day control are not G1 or G2 feedback experiments. Local generated configuration files should be reviewed and committed separately; do not commit NetCDF, binaries, logs or unrelated notebook changes.
