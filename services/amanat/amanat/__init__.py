"""Amanat: Pakistan savings and investment guide (standalone SAHARA agent)."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
DB_PATH = DATA / "amanat.db"
RAW_DIR = DATA / "raw"
