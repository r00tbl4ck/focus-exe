#!/usr/bin/env python3
"""Launcher for running Focus.exe from a source checkout: ``python focus.py``."""

import sys

from focus_exe.main import main

if __name__ == "__main__":
    sys.exit(main())
