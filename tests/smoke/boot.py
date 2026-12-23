"""Boot a real Home Assistant with the integration and set it up through its REST API, as a person would.

pytest-homeassistant-custom-component lags behind Home Assistant releases, so the unit tests run on an older
release. This script checks the integration on whatever Home Assistant is installed (CI runs it on the newest
release and on the beta): it starts `hass` against a stand-in wevie that serves tests/fixtures/summary.json, goes
through onboarding and the setup screen, reads the entities, and fails if Home Assistant logged an error or a
deprecation warning about the integration, since those turn into breakage a few releases later.

    python tests/smoke/boot.py
"""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import re
import shutil
import signal
import sys
import tempfile

from aiohttp import ClientSession, web

ROOT = Path(__file__).resolve().parents[2]
SUMMARY = json.loads((ROOT / "tests" / "fixtures" / "summary.json").read_text())
KEY = "wevie_ha_" + "a1" * 32
WEVIE_PORT = 18787
HA_PORT = 18123
HA = f"http://127.0.0.1:{HA_PORT}"
CLIENT_ID = f"{HA}/"

CONFIGURATION = f"""
homeassistant:
  name: Smoke
  unit_system: metric
  time_zone: Europe/Budapest
  currency: HUF
  country: HU
  latitude: 47.5
  longitude: 19.04
http:
  server_host: 127.0.0.1
  server_port: {HA_PORT}
api:
config:
onboarding:
logger:
  default: warning
"""

EXPECTED = {
    "binary_sensor.niro_charging": "on",
    "sensor.niro_odometer": "18250",
    "sensor.niro_last_charge_energy": "30.5",
    "sensor.niro_charging_cost_this_month": "5500",
    "sensor.niro_maintenance": "soon",
    "sensor.niro_maintenance_due": "2027-01-14",
    "sensor.outlander_last_refuel": "2026-12-10T15:00:00+00:00",
    "sensor.golf_maintenance": "due",
}

# Lines in Home Assistant's log that point at this integration.
TROUBLE = re.compile(r"(ERROR|WARNING|CRITICAL).*(custom_components[./]wevie|integration '?wevie'?|wevie\b)", re.I)
IGNORED = re.compile(r"We found a custom integration wevie which has not been tested by Home Assistant")


async def fake_wevie() -> web.AppRunner:
    async def summary(request: web.Request) -> web.Response:
        if request.headers.get("Authorization") != f"Bearer {KEY}":
            return web.json_response({"error": "key"}, status=401)
        return web.json_response(SUMMARY)

    app = web.Application()
    app.router.add_get("/api/home-assistant", summary)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", WEVIE_PORT).start()
    return runner


async def wait_for_ha(session: ClientSession, process: asyncio.subprocess.Process) -> None:
    for _ in range(240):
        if process.returncode is not None:
            raise SystemExit(f"Home Assistant exited with {process.returncode}")
        try:
            async with session.get(f"{HA}/api/onboarding") as response:
                if response.status == 200:
                    return
        except OSError:
            pass
        await asyncio.sleep(1)
    raise SystemExit("Home Assistant did not start within 4 minutes")


async def token(session: ClientSession) -> str:
    async with session.post(
        f"{HA}/api/onboarding/users",
        json={
            "client_id": CLIENT_ID,
            "name": "Smoke",
            "username": "smoke",
            "password": "smoke-test-pass",
            "language": "en",
        },
    ) as response:
        response.raise_for_status()
        code = (await response.json())["auth_code"]
    async with session.post(
        f"{HA}/auth/token", data={"grant_type": "authorization_code", "code": code, "client_id": CLIENT_ID}
    ) as response:
        response.raise_for_status()
        return (await response.json())["access_token"]


async def set_up_wevie(session: ClientSession, headers: dict[str, str]) -> None:
    async with session.post(f"{HA}/api/config/config_entries/flow", json={"handler": "wevie"}, headers=headers) as r:
        r.raise_for_status()
        form = await r.json()
    assert form["type"] == "form", form
    assert {field["name"] for field in form["data_schema"]} == {"api_key", "url"}, form
    async with session.post(
        f"{HA}/api/config/config_entries/flow/{form['flow_id']}",
        json={"api_key": f'wevie_home_assistant: "Bearer {KEY}"', "url": f"http://127.0.0.1:{WEVIE_PORT}"},
        headers=headers,
    ) as r:
        r.raise_for_status()
        result = await r.json()
    assert result["type"] == "create_entry", result


async def read_states(session: ClientSession, headers: dict[str, str]) -> dict[str, str]:
    for _ in range(30):
        async with session.get(f"{HA}/api/states", headers=headers) as r:
            r.raise_for_status()
            states = {state["entity_id"]: state["state"] for state in await r.json()}
        if all(entity in states for entity in EXPECTED):
            return states
        await asyncio.sleep(1)
    return states


async def main() -> int:
    config = Path(tempfile.mkdtemp(prefix="ha-wevie-smoke-"))
    (config / "configuration.yaml").write_text(CONFIGURATION)
    (config / "custom_components").mkdir()
    shutil.copytree(ROOT / "custom_components" / "wevie", config / "custom_components" / "wevie")
    wevie = await fake_wevie()
    log = config / "home-assistant.log"
    process = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "homeassistant", "--config", str(config), "--log-file", str(log),
        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
    )  # fmt: skip
    failures: list[str] = []
    try:
        async with ClientSession() as session:
            await wait_for_ha(session, process)
            async with session.get(f"{HA}/api/config") as r:
                pass
            headers = {"Authorization": f"Bearer {await token(session)}"}
            async with session.get(f"{HA}/api/config", headers=headers) as r:
                print(f"Home Assistant {(await r.json())['version']}")
            await set_up_wevie(session, headers)
            states = await read_states(session, headers)
            for entity, expected in EXPECTED.items():
                actual = states.get(entity)
                print(f"  {entity} = {actual}")
                if actual != expected:
                    failures.append(f"{entity} is {actual!r}, expected {expected!r}")
            wevie_entities = [
                entity for entity in states if "niro" in entity or "outlander" in entity or "golf" in entity
            ]
            print(f"  {len(wevie_entities)} wevie entities")
    finally:
        process.send_signal(signal.SIGTERM)
        try:
            await asyncio.wait_for(process.wait(), 60)
        except TimeoutError:
            process.kill()
        await wevie.cleanup()

    for line in log.read_text().splitlines() if log.exists() else []:
        if TROUBLE.search(line) and not IGNORED.search(line):
            failures.append(f"log: {line}")
    if failures:
        print("\n".join(["FAILED:", *failures]))
        if os.environ.get("GITHUB_ACTIONS"):
            print("::group::home-assistant.log")
            print(log.read_text() if log.exists() else "(no log)")
            print("::endgroup::")
        return 1
    print(
        f"OK ({sum(1 for line in log.read_text().splitlines() if IGNORED.search(line))} untested-integration notice ignored)"
    )
    shutil.rmtree(config, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
