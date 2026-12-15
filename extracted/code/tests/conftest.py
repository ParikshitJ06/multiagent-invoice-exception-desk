"""conftest.py — Pytest configuration"""
import os
from pathlib import Path

# Set DATA_DIR to point to the extracted data pack
CODE_DIR = Path(__file__).resolve().parent.parent
os.environ["DATA_DIR"] = str(CODE_DIR.parent)
