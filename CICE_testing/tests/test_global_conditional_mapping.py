"""Compile the actual pure Fortran mapper and exercise the new conditional path."""
from pathlib import Path
import shutil
import subprocess
import pytest

ROOT=Path(__file__).resolve().parents[2]

def test_conditional_fortran(tmp_path):
    compiler=shutil.which("gfortran")
    if not compiler:
        pytest.skip("gfortran unavailable")
    source=ROOT/"cicecore/cicedyn/dynamics/ice_dyntens_mapping.F90"
    driver=tmp_path/"test.f90"
    driver.write_text("""program test
  use ice_dyntens_mapping
  use, intrinsic :: ieee_arithmetic
  implicit none
  integer, parameter :: rk=dyntens_kind
  real(rk) :: a(2),f(2,2),d(2),before(2,2),fl,g,k,fl0,g0,k0,err,werr,mw
  real(rk) :: aa(5),ff(12,5),dd(12)
  integer :: i
  integer :: s,s0
  d=[100._rk,400._rk]
  a=[.3_rk,.6_rk]
  f(:,1)=[1._rk,0._rk]
  f(:,2)=[0._rk,1._rk]
  call dyntens_map_fsd(a,f,d,300._rk,.05_rk,.2_rk,fl0,g0,k0,s0)
  call check()
  if (s/=dyntens_ok.or.fl/=fl0.or.g/=g0.or.k/=k0) stop 1
  f(:,1)=[.975_rk,0._rk]
  f(:,2)=[.2_rk,.81_rk]
  before=f
  call check()
  if (s/=dyntens_conditioned.or.any(f/=before)) stop 2
  if (abs(fl-(.6_rk/.9_rk)*(.81_rk/1.01_rk))>1e-12_rk) stop 3
  if (abs(k-.2_rk*(.05_rk+.95_rk*fl))>1e-12_rk) stop 4
  a=0
  f=ieee_value(0._rk,ieee_quiet_nan)
  call check()
  if (s/=dyntens_inactive.or.g/=1._rk.or.k/=.2_rk) stop 5
  a=[.3_rk,0._rk]
  f(:,1)=[.3_rk,.7_rk]
  call check()
  if (s/=dyntens_ok.or.abs(k-.143_rk)>1e-12_rk) stop 6
  f(:,1)=[.2_rk,.7_rk]
  call check()
  if (s/=dyntens_incomplete.or.abs(fl-.7_rk/.9_rk)>1e-12_rk) stop 7
  f(:,1)=0
  call check()
  if (s/=dyntens_missing.or.g/=1._rk.or.k/=.2_rk) stop 8
  f(:,1)=[-.01_rk,1._rk]
  call check()
  if (s/=dyntens_bad_fsd) stop 9
  f(:,1)=[.7_rk,.3_rk]
  a(1)=ieee_value(0._rk,ieee_quiet_nan)
  call check()
  if (s/=dyntens_bad_area) stop 10
  a=[.3_rk,0._rk]
  f(:,1)=[1._rk,0._rk]
  call check()
  if (s/=dyntens_ok.or.abs(k-.01_rk)>1e-12_rk) stop 11
  f(:,1)=[0._rk,1._rk]
  call check()
  if (s/=dyntens_ok.or.abs(k-.2_rk)>1e-12_rk) stop 12
  ! Reproduce exact timestep-2 failure: category 1, largest bin = 0.5.
  aa=0
  aa(1)=.02548046013846568_rk
  ff=0
  ff(12,1)=.5_rk
  dd=[(50._rk*i,i=1,12)]
  call dyntens_map_conditional(aa,ff,dd,300._rk,.05_rk,.2_rk,.05_rk,fl,g,k,s,err,werr,mw)
  if (s/=dyntens_incomplete.or.fl/=1._rk.or.k/=.2_rk) stop 13
  if (err/=.5_rk.or.werr/=.5_rk.or.mw/=0._rk) stop 14
  if (ff(12,1)/=.5_rk.or.sum(ff)/=.5_rk) stop 15
  ! Missing category contributes neutral scaling; valid small floes remain weak.
  a=[.3_rk,.6_rk]
  f(:,1)=[1._rk,0._rk]
  f(:,2)=0
  call check()
  if (s/=dyntens_missing.or.abs(fl-2._rk/3._rk)>1e-12_rk) stop 16
  if (abs(mw-2._rk/3._rk)>1e-12_rk) stop 17
  f(:,2)=[0._rk,1e-200_rk]
  call check()
  if (s/=dyntens_incomplete.or.abs(fl-2._rk/3._rk)>1e-12_rk) stop 18
  f(:,2)=[1._rk,1._rk]
  call check()
  if (s/=dyntens_incomplete.or.abs(fl-1._rk/3._rk)>1e-12_rk) stop 19
  f(:,2)=[ieee_value(0._rk,ieee_quiet_nan),1._rk]
  call check()
  if (s/=dyntens_bad_fsd) stop 20
  f(:,2)=[0._rk,1.1_rk]
  call check()
  if (s/=dyntens_bad_fsd) stop 21
contains
  subroutine check()
    call dyntens_map_conditional(a,f,d,300._rk,.05_rk,.2_rk,.05_rk,fl,g,k,s,err,werr,mw)
  end subroutine
end program
""")
    subprocess.run([compiler,"-std=f2008","-fcheck=all",str(source),str(driver),
                    "-o","test"],cwd=tmp_path,check=True)
    subprocess.run([str(tmp_path/"test")],cwd=tmp_path,check=True)
