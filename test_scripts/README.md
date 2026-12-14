# Testing entry points

Implementation now lives in [CICE_testing](../CICE_testing/README.md). This
folder retains compatibility entry points only; regression tests live under CICE_testing/tests.
Use the [workflow scripts](../CICE_testing/scripts/) or installed `cice-test-*`
commands for new work. All report figures use PyGMT; see the
[figure notebook](../CICE_testing/notebooks/validation_figures.ipynb).

# Restart FSD diagnosis

`diagnose_restart_fsd.py` is read-only and needs Python, numpy and netCDF4.
It examines the inherited FSD issue independently of g=1 equivalence.
Use a history file from the matching run for the actual T-cell mask,
latitude and area. It checks dimension order and metadata units, converts
area to km2, and stops on unrecognised units or invalid ocean concentration.
Matching array sizes alone cannot prove that two files use the same grid;
provide the history from this baseline, not another grid configuration.

```bash
cd /g/data/gv90/da1339/src/CICE_dyntens
runs=/g/data/gv90/da1339/cice-dirs/runs/dyntens01/baselines
off="$runs/control.4DKEkGK8"
python3 test_scripts/diagnose_restart_fsd.py \
  --grid-history "$off/history/iceh.2000-09-01.nc" \
  "$off/input_restart/iced.2000-09-01-00000.nc" \
  "$off/restart/iced.2000-09-02-00000.nc" \
  "$off/restart/iced.2000-09-03-00000.nc"
```

There is no need to re-read the old and g1 outputs for this diagnosis:
the user-reported comparisons found exact equality of both output restarts
across all three runs. The input and the two disabled-run output restarts
show whether the inherited issue changes during these two days.

The report addresses:

1. Counts on ocean cells globally and by hemisphere (`hm > 0.5`, matching CICE’s logical T-cell mask), with
   occupied entries on inactive T cells (`hm <= 0.5`) and unknown/masked grid-mask cells
   reported separately. NH includes the equator. Categories are counted
   separately; affected grid-cell counts are also printed.
2. Four disjoint classes: normalised sums (within 1e-10 of one), effectively
   zero distributions (every bin within 1e-12 of zero), other sums, and
   invalid bins (masked/nonfinite or outside [-1e-12,1+1e-12]). Invalid bins
   take precedence, including when their sum happens to equal one. Sum
   extrema exclude nonfinite sums; `nan` means no finite sum is available.
3. Ice area, `sum(aicen*tarea)`, for each class and its percentage of the
   occupied ocean ice area in that hemisphere. This is ice area, not ice
   extent or a percentage of grid cells. Categories with aicen <= 1e-12
   are excluded. `count_a>1e-6` helps distinguish substantial from tiny
   concentrations; it does not change classification or denominators.

Up to three ocean examples per failure class show latitude, one-based
category/j/i indices, concentration and FSD sum at the same location.
These examples are the first encountered, not the worst cases. Unknown
mask entries are excluded from area denominators and must be resolved if
present before treating the totals as complete.

A successful script exit means the diagnosis completed, not that FSD passed.
No input, model state, thresholds in the model, or source physics is changed.
Do not renormalise the restart based solely on these reports.

Synthetic test of classification, land exclusion, weighting and unit conversion:

```bash
python3 -m pytest CICE_testing/tests -q
```

## Nonbinary history masks

If the history mask contains finite values outside [0,1], the script stops and
prints its metadata, frequent values, nonbinary values and counts. It does
not interpret arbitrary positive values as ocean or silently discard them.
Inspect the mask alone with:

```bash
python3 test_scripts/diagnose_restart_fsd.py \
  --grid-history "$off/history/iceh.2000-09-01.nc" --inspect-grid
```

In this source, the NetCDF history variable named `tmask` is written from
`hm`, and the internal logical T-cell mask is constructed with `hm > 0.5`.
The standalone kmt path sets hm to zero or one. Unexpected output values
therefore need inspection before changing diagnostic classification; missing
markers must not be mistaken for ocean cells by applying a generic threshold.

The reported history has 46 values of exactly 0.5. The diagnostic now
accepts finite hm in [0,1] and uses the model's strict `hm > 0.5` rule.
Thus 0.5 is inactive, not a half-weight ocean cell. Excluded entries are
labelled `inactive_T`, which does not assert that they are all physical land.
Fill/masked entries remain `unknown_mask`; they are not silently called land.
The underlying cause of the fractional and missing history-mask values is
not established by this diagnostic. No model mask or restart is modified.

## Error magnitude and location

The same command now also reads `TLON` from the matching history and prints:

- Cumulative counts, distinct grid-cell counts, ice area and percentage of
  all occupied ocean ice area for absolute sum errors strictly greater than
  1e-8, 1e-6, 1e-4, 1e-3 and 1e-2. Threshold rows overlap and must not be added.
  The last two thresholds correspond to 0.1% and 1% departures from unity.
- Separate ice areas for deficits (sum < 1) and surpluses (sum > 1).
  These are affected ice areas, not estimates of lost/gained physical ice.
- The ten largest absolute errors per hemisphere, with longitude in
  [-180,180), latitude, one-based category/j/i, concentration, category ice
  area, FSD sum and signed error. Locations refer to grid-cell centres.
  Entries are category locations, so multiple categories may share a cell.

Thresholds and worst lists include only individually valid bins. Invalid
bins remain in their original separate class and in the all-ice denominator.
Largest errors are not necessarily largest contributions to regional ice
area; use the area tables alongside the worst-location list. The report
continues to use the existing strict normalisation classification, and no
restart values are changed. Actual Gadi data must be supplied to determine
which geographic locations are affected.
