#!/usr/bin/env python3
"""Compatibility CLI; numerical implementation is in CICE_testing."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from CICE_testing.validation.compare_runs import *
if __name__ == "__main__":
    main()
