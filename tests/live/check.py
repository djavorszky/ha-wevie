"""Read the real wevie with a real key and check the answer against the contract and the parser.

Catches a wevie release that changed the summary in a way the integration does not understand. CI runs it daily with the WEVIE_KEY secret (a key from an account with vehicles).

    WEVIE_KEY=wevie_ha_… python tests/live/check.py
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import types
import urllib.error
import urllib.request

from jsonschema import Draft202012Validator, FormatChecker

ROOT = Path(__file__).resolve().parents[2]

# The integration's package without its __init__, which needs Home Assistant; api.py needs only aiohttp.
_package = types.ModuleType("wevie")
_package.__path__ = [str(ROOT / "custom_components" / "wevie")]
sys.modules["wevie"] = _package

from wevie.api import parse_summary  # noqa: E402
from wevie.const import API_PATH, DEFAULT_URL  # noqa: E402


def main() -> int:
    key = os.environ.get("WEVIE_KEY", "").strip()
    if not key:
        print("WEVIE_KEY is not set; skipping the live check.")
        return 0
    url = os.environ.get("WEVIE_URL", DEFAULT_URL).rstrip("/") + API_PATH
    request = urllib.request.Request(
        url, headers={"Authorization": f"Bearer {key}", "Accept": "application/json", "User-Agent": "ha-wevie-ci"}
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            data = json.load(response)
    except urllib.error.HTTPError as err:
        print(f"wevie answered {err.code}: {err.read()[:200]!r}")
        return 1
    schema = json.loads((ROOT / "tests" / "contract" / "summary.schema.json").read_text())
    errors = sorted(Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(data), key=str)
    for error in errors:
        print(f"contract: {'.'.join(map(str, error.absolute_path)) or 'answer'}: {error.message}")
    summary = parse_summary(data)
    print(f"OK: {len(summary.vehicles)} vehicles, month {summary.month}, {summary.currency}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
