"""Build a synthetic grinder database with the real schema but invented data.

Never commit real grinder databases: they contain the Wi-Fi password.
"""

from __future__ import annotations

from pathlib import Path
import sqlite3
import tempfile

SCHEMA = (Path(__file__).parent / "schema.sql").read_text()

LOOKUPS = {
    "recipe_types": [(1, "SingleShot"), (2, "DoubleShot"), (3, "Custom"), (4, "Filter")],
    "recipe_modes": [
        (1, "Manually", "Manual Grinding"),
        (2, "ByWeight", "Grind by Weight (GbW)"),
        (3, "ByTime", "Grind by Time (GbT)"),
    ],
    "recipe_icons": [(3, "DoubleCup"), (5, "SingleCup")],
    "grind_trigger_modes": [
        (1, "StartButton"),
        (2, "PortafilterSwitch"),
        (3, "PortafilterDetection"),
    ],
    "alert_types": [
        (5, "AgsaBlockage"),
        (16, "NewFirmwareUpdateAvailable"),
        (24, "InternetConnectionFailed"),
    ],
    "brew_dose_types": [(3, "MassType")],
}


def build_db(
    *,
    wal: bool = True,
    version: str = "31",
    drop_column: bool = False,
    reconfigure_slot1: bool = False,
    grind_after_reconfigure: bool = False,
) -> bytes:
    """Return the bytes of a synthetic database."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "fixture.db"
        conn = sqlite3.connect(path)
        conn.executescript(SCHEMA)
        for table, rows in LOOKUPS.items():
            marks = ",".join("?" * len(rows[0]))
            conn.executemany(f"INSERT INTO {table} VALUES ({marks})", rows)
        conn.executemany(
            "INSERT INTO recipe_data (recipe_data_id, recipe_uuid, recipe_mode_id, recipe_amount,"
            " recipe_type_id, recipe_icon_id, recipe_coarseness, recipe_brew_time,"
            " recipe_brew_weight) VALUES (?,?,?,?,?,?,?,?,?)",
            [
                (1, "r1", 2, 9000, 1, 5, 100, 25000, 20000),
                (2, "r2", 2, 18000, 2, 3, 130, 24000, 38000),
                (3, "r2-old", 2, 17000, 2, 3, 125, 24000, 36000),  # older version of slot 2
            ],
        )
        conn.executemany(
            "INSERT INTO recipe_entries (recipe_index, recipe_data_id, recipe_active) VALUES (?,?,?)",
            [(1, 1, 1), (2, 2, 1)],
        )
        grinds = [
            (1, "g1", "", 2, 2, 1000, 8000, 0, 18000, 1, 3, 1),  # no timestamp
            (2, "g2", "2026-12-11T06:00:00Z", 2, 3, 1050, 8100, 0, 18100, 1, 3, 1),
            (3, "g3", "2026-12-12T06:59:00Z", 2, 2, 1088, 8200, 0, 0, 0, 3, 1),  # failed
            (4, "g4", "2026-12-12T07:30:00Z", 1, 1, 1090, 5000, 0, 9050, 1, 1, 0),
        ]
        conn.executemany(
            "INSERT INTO grind_log (grind_id, grind_uuid, grind_date_time, recipe_index,"
            " recipe_data_id, grind_ddd, grind_duration, grind_duration_noload, grind_weight,"
            " grind_successfull, grind_trigger_id, recipe_gbs_enabled)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            grinds,
        )
        conn.executemany(
            "INSERT INTO brew_events (brew_id, brew_uuid, brew_device_id, brew_group,"
            " brew_dose_index, brew_dose_type_id, brew_stop_target, brew_validity, brew_duration,"
            " brew_volume, brew_mass, grind_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            [
                (1, "b1", "SCALE", "0", 3, 3, 0, 1, 25000, 0, 36200, 2),
                (2, "b2", "SCALE", "0", 3, 3, 0, 1, 24500, 0, 20000, 4),
            ],
        )
        conn.executemany(
            "INSERT INTO alert_log (alert_id, alert_type_id, alert_uuid, alert_date_time,"
            " alert_active, alert_related_id) VALUES (?,?,?,?,?,?)",
            [
                (1, 24, "a1", "2026-12-10T14:00:00Z", 1, None),
                (2, 24, "a2", "2026-12-10T14:01:00Z", 0, 1),  # clears alert 1
                (3, 5, "a3", "2026-12-12T07:00:00Z", 1, None),
            ],  # still active
        )
        conn.executemany(
            "INSERT INTO settings (key, value) VALUES (?,?)",
            [
                ("Version", version),
                ("Grinding.SelectedRecipeIndex", "1"),  # 0-based: slot 2
                ("Standby.ActivationTimeSec", "1800"),
                (
                    "Gbs.State.EffectiveGrindSizePrediction",
                    b'{"grindSizeUm":108.797666574473,"version":1}',
                ),
                ("Wifi.StaSsid", "TEST-SSID-SHOULD-NOT-LEAK"),
                ("Wifi.StaPassword", "TEST-PASSWORD-SHOULD-NOT-LEAK"),
            ],
        )
        if reconfigure_slot1:  # slot 1 becomes a double shot (type + icon change)
            conn.execute(
                "INSERT INTO recipe_data (recipe_data_id, recipe_uuid, recipe_mode_id,"
                " recipe_amount, recipe_type_id, recipe_icon_id, recipe_coarseness,"
                " recipe_brew_time, recipe_brew_weight) VALUES (4, 'r1-new', 2, 18000, 2, 3,"
                " 128, 25000, 40000)"
            )
            conn.execute("UPDATE recipe_entries SET recipe_data_id = 4 WHERE recipe_index = 1")
            if grind_after_reconfigure:
                conn.execute(
                    "INSERT INTO grind_log (grind_id, grind_uuid, grind_date_time, recipe_index,"
                    " recipe_data_id, grind_ddd, grind_duration, grind_duration_noload,"
                    " grind_weight, grind_successfull, grind_trigger_id, recipe_gbs_enabled)"
                    " VALUES (5, 'g5', '2026-12-12T08:00:00Z', 1, 4, 1280, 8000, 0, 18050, 1,"
                    " 3, 1)"
                )
        if drop_column:
            conn.execute("ALTER TABLE brew_events DROP COLUMN brew_mass")
        conn.commit()
        conn.close()
        if wal:  # like the grinder: WAL mode, header bytes 18/19 == 2
            conn = sqlite3.connect(path)
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            conn.close()
        return path.read_bytes()
