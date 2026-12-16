"""Old entry point, kept so existing commands work. Use `python -m vde fetch` instead.

Usage: python scripts/fetch_commons.py titles.txt out_dir
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from vde.cli import main  # noqa: E402

main(["fetch", sys.argv[2], "--titles", sys.argv[1]])
