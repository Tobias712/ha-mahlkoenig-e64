# Mahlkönig E64 WS – Grind-by-Sync with any scale (Home Assistant)

🇩🇪 [Deutsche Version](README.de.md)

Unofficial Home Assistant integration for the **Mahlkönig E64 WS** espresso grinder. Use **Grind-by-Sync (GbS) with any coffee scale** that is connected to Home Assistant, for example an **Acaia Lunar or Pearl**, a **Bookoo Themis**, a **Decent Scale**, a **DiFluid Microbalance** or a DIY **ESPHome** load-cell scale, instead of the Mahlkönig Sync Scale. You also get grind and shot statistics. Everything runs **locally**; no Mahlkönig cloud account is needed.

**Features**

- **Grind-by-Sync with any scale:** Home Assistant acts as the espresso machine the grinder talks to (Xenia machine-to-machine protocol), measures each shot with your scale and hands time and yield to the grinder, which then adjusts its grind setting itself. See [Grind-by-Sync with any scale](#grind-by-sync-with-any-scale).
- Grinds and Sync Scale shots as sensors and events (dose in, yield out, extraction time, brew ratio, target vs. actual)
- Long-term statistics back to the very first grind, imported from the grinder's database
- Statistics per recipe with your own recipe names; a dialog when a recipe changes
- Grinder warnings, active recipe, grind setting, GbS recommendation
- Automatic discovery on the network (DHCP)
- Reads the grinder only when coffee was actually made, triggered by a smart plug on the **grinder** or the **espresso machine**, a motion sensor, or a fixed interval
- Ready-made dashboard (German and English)
- Optional: recipes and slot assignment from the Mahlkönig Sync cloud (read-only)

> Not affiliated with Mahlkönig / Hemro. Tested with firmware V01.16 build #24 (database version 31). Use at your own risk.

## Installation

1. In **HACS** (Marketplace) → ⋮ → *Custom repositories* → `https://github.com/Tobias712/ha-mahlkoenig-e64ws`, type *Integration*.
2. Download "Mahlkönig E64 WS – Grind-by-Sync with any scale" and restart Home Assistant.
3. The grinder shows up under *Settings → Devices & services* as **Discovered**. Click *Add*, enter the owner password (if set) and choose the trigger (see below).
4. If the grinder does not show up: *Add integration → Mahlkönig E64 WS* and enter its IP address or host name.

The grinder registers with the router as `Mahlkoenig` (firmware V01.16) or `hemrohsg…`. If the IP address changes later, the integration follows it automatically.

## Grind-by-Sync with any scale

Grind-by-Sync adjusts the grind setting after every shot based on extraction time and yield. Normally the Sync Scale (via the Mahlkönig cloud) or a Xenia espresso machine provides these values. This integration can **play the espresso machine** instead and measure the shot with **any scale that has a weight sensor in Home Assistant**. Everything stays on your local network.

**Which scales work?** Any scale that provides a **weight sensor** (g, kg or oz) in Home Assistant. A timer entity (running on/off) is optional but makes the workflow easier.

| Scale | Home Assistant integration | Timer |
|---|---|---|
| Acaia Lunar, Pearl, Pyxis and others | built-in [Acaia](https://www.home-assistant.io/integrations/acaia) integration (Bluetooth) | yes ("Timer running"), **tested** |
| Bookoo Themis / Themis Ultra | community integration [makerwolf/bookoo](https://github.com/makerwolf/bookoo) (Bluetooth) | depends on integration |
| Decent Scale | community integration [simon-bd/decent-scale](https://github.com/simon-bd/decent-scale) | depends on integration |
| DiFluid Microbalance | community integration [radecke/ha-difluid-microbalance](https://github.com/radecke/ha-difluid-microbalance) | yes |
| DIY load cell (HX711) | ESPHome | no |

So far only the Acaia has been tested. Reports for other scales are welcome.

**Setup**

1. *Configure → Grind-by-Sync with scale*: enable it, pick the scale's weight sensor and, optionally, its timer (Acaia: "Timer running").
2. On the grinder: *Settings → Connectivity → Machine To Machine* → **turn off Enable Cloud Device** (Xenia is locked while it is on) → **turn on Enable Xenia** and **enter the IP address of Home Assistant by hand** (the grinder's Xenia scan does not find Home Assistant). Within a few seconds the **Grind-by-Sync** sensor changes to "Ready".
3. Use a recipe with GbS enabled (blue chain icon).

**Pulling a shot**

1. Put the cup on the scale and let it tare.
2. Grind with the GbS recipe and wait until the grinder is done. It then sends its target yield and asks you to press the rotary knob.
3. Start the shot on your machine. With a timer entity, the measurement starts as soon as the scale's timer starts (Acaia: automatically with the first drops). Without a timer, press the knob right before the shot.
4. **Press the rotary knob.** The grinder only accepts a shot after the knob press. On the stock firmware there is no way to press it from Home Assistant. With a timer entity the moment does not matter: before, during, or up to 2 minutes after the shot. If you press it after the shot, the integration replays the measured shot to the grinder in real time. The grinder then shows a running brew for as long as the shot took and adjusts the burrs right after that wait (tested on 2026-12-13).
5. The shot ends when the scale's timer stops or the weight stops rising for 4 s (the waiting time is not counted). The grinder then adjusts its grind setting.

If the knob was pressed first, time counts from the scale timer start. Weight is measured from the weight at the start; if the scale tares itself afterwards (also after the cup is put on), that becomes the new zero. Lifting the cup ends the shot with the highest weight. A yield below 50 % or above 200 % of the target weight is treated as a scale error: the shot is reported as aborted and the grinder keeps its setting. The same happens without a result after 2 minutes. The grinder ignores shots of 10 s or less and over 80 s.

**Grinder standby – espresso machine on/off:** Without further setup the emulated Xenia tells the grinder it is ready around the clock, which may keep the grinder awake. Two ways to avoid that:

- **With a smart plug on the machine:** in the Grind-by-Sync dialog pick its switch under "Espresso machine on/off". While it is off, the Xenia reports "off". Unknown or unavailable counts as on, so Grind-by-Sync is never blocked.
- **Without a smart plug:** leave the field empty. The integration then adds the switch **"Xenia"** (on by default). Switch it by hand, on a dashboard or with an automation, e.g. off at night and on in the morning. No extra helper is needed.

**Notes**

- The grinder always polls **port 80** of Home Assistant (HTTP, every 2 s). If port 80 is in use, the integration raises a repair issue. The server only answers the grinder (IP address from the setup) and refuses browsers.
- **After a Home Assistant restart** the grinder sometimes stops polling (sensor stays "Not connected"). Turn Xenia off and on again on the grinder, or restart the grinder.
- Xenia and the Sync Scale exclude each other on the grinder ("Enable Cloud Device" must be off).
- Tested on 2026-12-13 with an Acaia: the grinder accepted 24.1 g / 38 s against a target of 24 g / 22 s and went coarser; a 15.1 s shot reported after a late knob press was stored as a valid brew.
- The scale needs a stable Bluetooth connection to Home Assistant (use an ESPHome Bluetooth proxy nearby if needed).
- Protocol based on [ressl/mahlkoenig-e64-ws](https://github.com/ressl/mahlkoenig-e64-ws) (MIT) and [gbs-anywhere](https://github.com/Skamba/gbs-anywhere).

## Trigger: when is the grinder read?

Every read makes the grinder create a full copy of its database. To keep this rare, the setup asks what should trigger a read:

| Trigger | When to use | Reads |
|---|---|---|
| Smart plug on the grinder (recommended) | grinder on a plug with power metering | about 3 per grind |
| Smart plug on the espresso machine | no plug on the grinder, but on the machine | about 3 per shot, plus a few false triggers |
| Motion sensor | neither grinder nor machine measure power | depends on room use |
| Fixed interval (not recommended) | no suitable sensor | e.g. 96 per day at 15 min |

Reads never happen more than once per minute. An optional **condition** entity (presence or motion sensor, kitchen light, switch, input boolean) limits reads to times when someone is making coffee. Details for each trigger, with suggested thresholds, are in the [German README](README.de.md#auslöser-wann-wird-abgerufen).

## Dashboard

The integration ships a **dashboard strategy**: *Settings → Dashboards → Add dashboard → "Mahlkönig E64 (Kaffee)"*, or as a view:

```yaml
views:
  - title: Coffee
    path: coffee
    icon: mdi:coffee
    strategy:
      type: custom:mahlkoenig-e64
```

It shows the current recipe, the last shot with deviations, today's counters and long-term statistics.

![Coffee view: recipe, last shot and counters](docs/screenshots/kaffee-rezept-und-shot.png)

## Entities

| Area | Entities |
|---|---|
| Events | `event` **Grind**, **Shot** and **Recipe change** |
| Last grind | time, recipe, dose in (g), Δ to target, grind time, disc distance (µm) |
| Last shot (Sync Scale) | yield out (g), extraction time (s), brew ratio, Δ to recipe |
| Counters | grinds and shots today/total, coffee ground (kg), grinds per recipe and per type |
| Recipe | active recipe, dose, yield, time, grind setting, GbS recommendation |
| Grind-by-Sync | state (not connected, ready, running, finishing), target yield, last shot sent to the grinder |
| Cloud (optional) | cloud recipes per slot |
| Status / control | warning, pending shot data, last read; button **Fetch data now** |

## Mahlkönig cloud (optional, read-only)

*Configure → Mahlkönig cloud*: e-mail and password of the Sync account. Every 30 minutes the integration reads the account's recipes and which recipe is assigned to which slot. The cloud client only knows read endpoints and refuses everything else. The local part keeps working when the cloud is unreachable.

## Security

- **Set an owner password.** The grinder's database contains your **Wi-Fi password in plain text**; without an owner password any device on your network can download it.
- The grinder's self-signed certificate is pinned at setup; a changed certificate pauses the integration and raises a repair issue.
- The database is parsed in memory only, never written to disk, logged or included in diagnostics.

## Development

```bash
pip install ruff pytest aiohttp
ruff check . && ruff format --check . && pytest
```

Tests use a synthetic database (`tests/fixture_db.py`). **Never commit real database exports**; they contain the Wi-Fi password.

## License and trademarks

Code under the [MIT license](LICENSE). The cloud client and the Grind-by-Sync protocol build on [ressl/mahlkoenig-e64-ws](https://github.com/ressl/mahlkoenig-e64-ws) (MIT, © 2026 Robert Ressl); see [THIRD_PARTY_NOTICES.md](custom_components/mahlkoenig_e64_local/THIRD_PARTY_NOTICES.md). "Mahlkönig" is a trademark of the Hemro Group; "Acaia", "Bookoo", "Decent" and "DiFluid" belong to their owners. This project is not affiliated with or endorsed by any of them.

**Keywords:** Mahlkönig E64 WS, Mahlkoenig, Hemro, Grind by Sync, GbS, Sync Scale alternative, Acaia Lunar, Acaia Pearl, Bookoo Themis, Decent Scale, DiFluid Microbalance, ESPHome scale, espresso grinder, coffee scale, Home Assistant, HACS.
