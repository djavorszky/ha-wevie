# wevie for Home Assistant

Shows your [wevie](https://wevie.jdan.app) logbook in Home Assistant: each vehicle becomes a device with sensors for
whether it is charging, its last charge and refuel, this month's energy and running costs, the odometer and when
maintenance is due. It only reads; nothing in wevie can be changed from Home Assistant.

Needs wevie Plus and Home Assistant 2026.10 or newer.

## Install

1. In Home Assistant, go to **Settings › Marketplace** and select **Add from link**. Paste
   `https://github.com/djavorszky/ha-wevie`. The first time, Home Assistant asks you to sign in to GitHub; it only
   reads public repositories.
2. Open **wevie** on the Custom repositories page and select **Install**. The setup screen opens straight away.
3. In wevie, go to **Settings › Home Assistant** and select **Create a key**. Copy the line wevie shows and paste it
   into the **Key** field. Leave the address as it is, then select **Submit**.

Your vehicles appear under **Settings › Devices & services › wevie**. Figures refresh every 5 minutes, and a figure
with no data yet (no charge logged, no maintenance date) shows as unknown. Vehicles you add in wevie appear on their
own at the next refresh; a vehicle you delete in wevie goes unavailable, and you can then delete its device.

If you revoke the key in wevie, Home Assistant asks for a new one under **Settings › Devices & services**. Updates
show up under **Settings › Updates**.

## Entities

| Entity                                                                                            | For               |
| ------------------------------------------------------------------------------------------------- | ----------------- |
| Charging (on while a charge is running in wevie)                                                  | electric and PHEV |
| Last charge, its energy and cost                                                                  | electric and PHEV |
| Battery according to charges: the level a charge started at while it runs, then where it ended    | electric and PHEV |
| Energy charged, charging cost and price per kWh this month                                        | electric and PHEV |
| Last refuel and its cost, fuel cost this month                                                    | anything with a tank |
| Other costs and running costs this month                                                          | every vehicle     |
| Odometer, maintenance status, due date, distance to it, and the forecast date (diagnostic)        | every vehicle     |

Monthly sums restart on the 1st in your wevie time zone, and Home Assistant's statistics follow that, so long-term
graphs of monthly costs work. Amounts are in your wevie currency.

## How it is kept working

The integration can break from two sides: Home Assistant changing its APIs, and wevie changing what it sends.

- **Unit tests** (`tests/`) run on Home Assistant's own test harness: the setup screen and its errors, a new key
  after revocation, vehicles coming and going, failures while polling, and a snapshot of every entity.
- **Boot test** (`tests/smoke/boot.py`) starts a real Home Assistant, sets the integration up through its REST API
  against a stand-in wevie, and reads the entities. It also fails if Home Assistant logs an error or a deprecation
  warning about the integration, since those turn into breakage a few releases later. CI runs it daily on the oldest
  supported release, the newest release and the current beta.
- **Contract** (`tests/contract/summary.schema.json`) describes what the integration reads from
  `GET /api/home-assistant`. The parser refuses anything the schema refuses, which the contract tests check field by
  field.
- **Live check** (`tests/live/check.py`) reads the real wevie daily with the `WEVIE_KEY` repository secret and
  checks the answer against the contract.
- **Validate** runs the Marketplace's HACS action and Home Assistant's hassfest.

## Development

```sh
uv venv -p 3.14
uv pip install -r requirements_test.txt
uv pip install -r requirements_test.txt -c .venv/lib/python3.14/site-packages/homeassistant/package_constraints.txt
.venv/bin/python -m pytest
.venv/bin/ruff check . && .venv/bin/ruff format --check .
```

After a deliberate change to entities, refresh the snapshot with `pytest --snapshot-update` and review the diff.

To release, bump `version` in `custom_components/wevie/manifest.json` and publish a GitHub release tagged with the
same version (`v0.2.0` for `0.2.0`). The Marketplace offers releases as updates; the Release workflow checks the tag.
