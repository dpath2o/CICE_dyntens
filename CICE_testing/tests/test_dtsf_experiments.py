"""Synthetic and real-reference configuration regressions (no model execution)."""
from pathlib import Path
from CICE_testing.workflows.dtsf_experiments import (
    DATES, NAMES, compare, configure, configure_baseline, values, prepare, stage,
)
from CICE_testing.workflows.archive_runs import category
import pytest

ROOT = Path(__file__).resolve().parents[2]
REF = ROOT/"experiments/dtsf/reference/Cs-high.ice_in"
TEMPLATE = ROOT/"global_tests/G0/dt_1995_smoke_off/ice_in"

def test_real_reference_comparison():
    differences = compare(REF.read_text(), TEMPLATE.read_text())
    assert not [d for d in differences if d["review_required"]]
    assert any(d["key"]=="max_blocks" for d in differences)
    assert any(d["key"]=="atm_data_dir" for d in differences)

def test_unknown_physics_change_detected():
    changed=TEMPLATE.read_text().replace("Pstar                = 2.75e4","Pstar                = 3.00e4")
    assert any(d["key"]=="pstar" and d["review_required"] for d in compare(REF.read_text(),changed))

def test_modified_neutral_extra_detected():
    changed=TEMPLATE.read_text().replace("tide_use_currents         = .false.","tide_use_currents         = .true.")
    assert any(d["key"]=="tide_use_currents" and d["review_required"] for d in compare(REF.read_text(),changed))

@pytest.mark.parametrize("name", NAMES[:2])
@pytest.mark.parametrize("segment", range(1,5))
def test_daily_segment_contract(name, segment):
    d=values(configure(TEMPLATE.read_text(),REF.read_text(),name,segment))
    setup=lambda k:d["setup_nml",k]
    tracer=lambda k:d["tracer_nml",k]
    assert setup("histfreq")=="'d','x','x','x','x'"
    assert setup("npt")==str((DATES[segment]-DATES[segment-1]).days)
    assert setup("runtype")==("'initial'" if segment==1 else "'continue'")
    assert setup("use_restart_time")==(".false." if segment==1 else ".true.")
    assert tracer("restart_fsd")==(".true." if name==NAMES[1] and segment>1 else ".false.")
    assert tracer("tr_fsd")==(".true." if name==NAMES[1] else ".false.")
    assert d["dynamics_nml","use_dyntens"]==".false."
    assert d["domain_nml","max_blocks"]=="10"
    for key in ("f_aice","f_hi","f_uvel","f_vvel"):
        assert d["icefields_nml",key]=="'d'"

@pytest.mark.parametrize("manifest", [None, '{"status":"BLOCKED"}'])
def test_blocked_feedback(tmp_path, manifest):
    repo=tmp_path/"repo"
    runs=tmp_path/"runs"
    case=repo/"experiments/dtsf"/NAMES[2]
    case.mkdir(parents=True)
    if manifest is not None:
        (case/"manifest.json").write_text(manifest)
    with pytest.raises(ValueError,match="feedback is blocked"):
        stage(repo,runs,NAMES[2],1)

def test_archive_classification():
    assert category("dt_b65f_mixed_map_s1")=="box"
    assert category("dt_g0_off")=="global/G0"
    assert category("Cs-high-mnthly-frcg") is None
    assert category("free-slip05") is None
    assert category("dtsf-baseline") is None

@pytest.mark.parametrize("segment", range(1,5))
def test_baseline_only_changes_dtsf(segment):
    waves=configure(TEMPLATE.read_text(),REF.read_text(),NAMES[1],segment)
    before=values(waves)
    after=values(configure_baseline(waves))
    changed={key for key in before.keys()|after.keys() if before.get(key)!=after.get(key)}
    expected={
        ("dynamics_nml",key) for key in ("use_dyntens","use_dyntens_diagnostics",
            "dyntens_g_mode","dyntens_box_fixture","dyntens_diameter_threshold","dyntens_g_min")
    }|{
        ("icefields_nml",key) for key in ("f_dyntens_large_fraction","f_dyntens_g_candidate",
            "f_ktens_eff_candidate","f_dyntens_g","f_ktens_eff")
    }
    assert changed==expected
    assert after["dynamics_nml","dyntens_g_mode"]=="'global_fsd'"
    assert after["dynamics_nml","dyntens_g_min"]=="0.05"
    assert after["setup_nml","runtype"]==("'initial'" if segment==1 else "'continue'")
    assert after["tracer_nml","restart_fsd"]==(".false." if segment==1 else ".true.")
