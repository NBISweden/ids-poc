"""
Central configuration for the portal.

Deliberately simple for the PoC: everything is read from environment
variables with sane local-dev defaults, and the subunit registry is loaded
from a JSON file rather than hardcoded so new subunits can be wired up
without touching application code.
"""

import json
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-change-me")

# SQLAlchemy connection string. Swapping to Postgres later is just a matter
# of changing this (and adding the right driver to requirements.txt) -
# nothing in the rest of the app assumes sqlite.
DATABASE_URL = os.environ.get("DATABASE_URL", f"sqlite:///{BASE_DIR / 'data' / 'portal.db'}")

# Where to find the subunit adaptor registry (key -> display_name/base_url/api_key).
SUBUNITS_CONFIG_PATH = os.environ.get(
    "SUBUNITS_CONFIG_PATH", str(BASE_DIR / "subunits_config.json")
)

# How long to wait for a subunit adaptor before treating it as unavailable.
SUBUNIT_REQUEST_TIMEOUT_SECONDS = float(os.environ.get("SUBUNIT_REQUEST_TIMEOUT_SECONDS", "5"))

# Password seeded for every demo account (see seed.py) - set this in
# docker-compose.yml rather than relying on the fallback default once this
# is anywhere other than a local, throwaway demo.
DEMO_PASSWORD = os.environ.get("DEMO_PASSWORD", "demo123")


def load_subunits_config() -> dict:
    path = Path(SUBUNITS_CONFIG_PATH)
    if not path.exists():
        return {}
    with path.open() as f:
        return json.load(f)


SUBUNITS_CONFIG = load_subunits_config()
