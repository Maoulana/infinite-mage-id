#!/usr/bin/env python3
"""Entrypoint CLI untuk Project Terjemahan Novel Infinite Mage (Indonesia -> Kindle EPUB)."""

import sys
from pathlib import Path

# Allow running directly without pip install -e .
SRC_DIR = Path(__file__).resolve().parent / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from infinite_mage_tl.cli import main

if __name__ == "__main__":
    sys.exit(main())
