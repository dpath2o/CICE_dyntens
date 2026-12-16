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
  real(rk) :: a(2),f(2,2),d(2),before(2,2),fl,g,k,fl0,g0,k0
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
  if (s/=dyntens_bad_fsd) stop 7
  f(:,1)=0
  call check()
  if (s/=dyntens_bad_fsd) stop 8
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
contains
  subroutine check()
    call dyntens_map_conditional(a,f,d,300._rk,.05_rk,.2_rk,.05_rk,fl,g,k,s)
  end subroutine
end program
""")
    subprocess.run([compiler,"-std=f2008","-fcheck=all",str(source),str(driver),
                    "-o","test"],cwd=tmp_path,check=True)
    subprocess.run([str(tmp_path/"test")],cwd=tmp_path,check=True)
