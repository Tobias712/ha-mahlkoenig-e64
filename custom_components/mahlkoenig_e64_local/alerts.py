"""Readable texts and urgency for the grinder's alerts (alert_types in its database).

The names and the urgency of each alert follow the stock firmware V01.16, as
documented by the e64ws-open-firmware project (programs/control/alert-types.hpp,
reverse engineered from libNgxUi.so). The texts are our own short wording.
No Home Assistant imports, so the table can be tested on its own.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

# Alert::Urgency of the stock firmware, lowest to highest.
URGENCIES = ("none", "low", "normal", "high", "highest")

URGENCY_LABELS = {
    "de": {
        "none": "keine",
        "low": "niedrig",
        "normal": "normal",
        "high": "hoch",
        "highest": "kritisch",
    },
    "en": {
        "none": "none",
        "low": "low",
        "normal": "normal",
        "high": "high",
        "highest": "critical",
    },
}


@dataclass(frozen=True, slots=True)
class AlertText:
    """Urgency and texts of one alert type."""

    urgency: str
    title_de: str
    hint_de: str
    title_en: str
    hint_en: str


_SERVICE_DE = "Mühle neu starten; hilft das nicht, den Service kontaktieren."
_SERVICE_EN = "Restart the grinder; if that does not help, contact service."
_PURGE_DE = "Mühle leer mahlen (purgen) und die Verstellung erneut versuchen."
_PURGE_EN = "Purge the grinder and try the adjustment again."

ALERTS: dict[str, AlertText] = {
    "HopperNotMounted": AlertText(
        "low",
        "Bohnenbehälter nicht aufgesetzt",
        "Bohnenbehälter aufsetzen, sonst mahlt die Mühle nicht.",
        "Bean hopper not mounted",
        "Mount the hopper; the grinder will not grind without it.",
    ),
    "FanFailure": AlertText(
        "normal",
        "Lüfter defekt",
        "Lüfter blockiert oder ausgefallen. Service kontaktieren.",
        "Fan failure",
        "Fan blocked or failed. Contact service.",
    ),
    "SecurityDataMissing": AlertText(
        "normal",
        "Sicherheitsdaten fehlen",
        "Keine Cloud-Verbindung möglich.",
        "Security data missing",
        "No cloud connection possible.",
    ),
    "SystemConfigurationMissing": AlertText(
        "highest",
        "Systemkonfiguration fehlt",
        "Konfiguration fehlt oder ist unlesbar, Mühle nicht bedienbar. Service kontaktieren.",
        "System configuration missing",
        "Configuration missing or unreadable; the grinder cannot be used. Contact service.",
    ),
    "AgsaBlockage": AlertText(
        "normal",
        "Mahlgradverstellung blockiert",
        _PURGE_DE,
        "Grind adjustment blocked",
        _PURGE_EN,
    ),
    "AgsaOvercurrent": AlertText(
        "normal",
        "Mahlgradverstellung blockiert (Überstrom)",
        _PURGE_DE,
        "Grind adjustment blocked (overcurrent)",
        _PURGE_EN,
    ),
    "AgsaBlockedByHopper": AlertText(
        "normal",
        "Verstellung ohne Bohnenbehälter",
        "Bohnenbehälter aufsetzen, bevor der Mahlgrad verstellt wird.",
        "Adjustment without hopper",
        "Mount the hopper before the grind setting is adjusted.",
    ),
    "AgsaTimeout": AlertText(
        "normal",
        "Mahlgradverstellung zu langsam",
        "Zielwert nicht rechtzeitig erreicht. Erneut versuchen oder Blockade entfernen.",
        "Grind adjustment timed out",
        "Target not reached in time. Retry or remove the blockage.",
    ),
    "AgsaFaultPin": AlertText(
        "high",
        "Fehler im Verstellmotor",
        "Der Treiber der Mahlgradverstellung meldet einen Fehler. " + _SERVICE_DE,
        "Adjustment motor fault",
        "The grind adjustment driver reports a fault. " + _SERVICE_EN,
    ),
    "DiscCalibrationMissing": AlertText(
        "high",
        "Scheibenkalibrierung fehlt",
        "Mahlscheiben im Service-Menü kalibrieren.",
        "Disc calibration missing",
        "Calibrate the burrs in the service menu.",
    ),
    "LoadcellCalibrationMissing": AlertText(
        "high",
        "Waagenkalibrierung fehlt",
        "Wägezelle im Service-Menü kalibrieren.",
        "Load cell calibration missing",
        "Calibrate the load cell in the service menu.",
    ),
    "DddFailed": AlertText(
        "high",
        "Sensor für Scheibenabstand defekt",
        "Keine gültigen Werte, Mahlgradverstellung nicht möglich. " + _SERVICE_DE,
        "Disc distance sensor failed",
        "No valid readings, grind adjustment not possible. " + _SERVICE_EN,
    ),
    "Ntc1Failed": AlertText(
        "normal",
        "Temperatursensor 1 defekt",
        "Keine Lüftersteuerung möglich.",
        "Temperature sensor 1 failed",
        "Cooling control not possible.",
    ),
    "Ntc2Failed": AlertText(
        "none",
        "Temperatursensor 2 defekt",
        "Liefert keine gültigen Werte.",
        "Temperature sensor 2 failed",
        "No valid readings.",
    ),
    "WifiConnectionFailed": AlertText(
        "normal",
        "WLAN-Verbindung fehlgeschlagen",
        "Dauert die Neuverbindung länger als 2 Minuten, Router und WLAN-Zugang prüfen.",
        "Wi-Fi connection failed",
        "If reconnecting takes more than 2 minutes, check the router and Wi-Fi credentials.",
    ),
    "WifiDisconnectionFailed": AlertText(
        "normal",
        "WLAN-Trennung fehlgeschlagen",
        "Das WLAN lässt sich nicht trennen.",
        "Wi-Fi disconnection failed",
        "Wi-Fi cannot be disconnected.",
    ),
    "DateTimeInvalid": AlertText(
        "low",
        "Datum und Uhrzeit ungültig",
        "Uhrzeit einstellen oder mit dem Internet verbinden.",
        "Date and time invalid",
        "Set the clock or connect to the internet.",
    ),
    "NewFirmwareUpdateAvailable": AlertText(
        "low",
        "Neue Firmware verfügbar",
        "Update im Menü Konnektivität/Cloud starten.",
        "New firmware available",
        "Start the update in the connectivity/cloud menu.",
    ),
    "AgsaBlockagePrediction": AlertText(
        "low",
        "Verstellung könnte blockieren",
        "Bei großen Schritten zu feiner vorher leer mahlen (purgen).",
        "Grind adjustment may block",
        "Purge before large steps towards finer.",
    ),
    "EspUartFailed": AlertText(
        "high",
        "Funkchip antwortet nicht",
        _SERVICE_DE,
        "Radio chip not responding",
        _SERVICE_EN,
    ),
    "EspAliveFailed": AlertText(
        "high",
        "Funkchip antwortet nicht",
        _SERVICE_DE,
        "Radio chip not responding",
        _SERVICE_EN,
    ),
    "EspSdioFailed": AlertText(
        "high",
        "WLAN-Modul defekt",
        _SERVICE_DE,
        "Wi-Fi module failed",
        _SERVICE_EN,
    ),
    "EspFuseFailed": AlertText(
        "high",
        "WLAN-Modul defekt",
        _SERVICE_DE,
        "Wi-Fi module failed",
        _SERVICE_EN,
    ),
    "InternetConnectionFailed": AlertText(
        "normal",
        "Keine Internetverbindung",
        "Cloud nicht erreichbar. Router und Internetzugang prüfen.",
        "No internet connection",
        "Cloud unreachable. Check the router and internet access.",
    ),
    "Fan1Failure": AlertText(
        "normal",
        "Lüfter 1 defekt",
        "Lüfter blockiert oder ausgefallen. Service kontaktieren.",
        "Fan 1 failure",
        "Fan blocked or failed. Contact service.",
    ),
    "Fan2Failure": AlertText(
        "normal",
        "Lüfter 2 defekt",
        "Lüfter blockiert oder ausgefallen. Service kontaktieren.",
        "Fan 2 failure",
        "Fan blocked or failed. Contact service.",
    ),
    "AgsaLimitLowerHit": AlertText(
        "low",
        "Feinste Einstellung erreicht",
        "Untere Grenze erreicht. Feiner nur über das Service-Menü, Gefahr einer Blockade.",
        "Finest setting reached",
        "Lower limit reached. Finer only via the service menu, risk of blockage.",
    ),
    "PfHolderTouchedAtPurgeGrindStart": AlertText(
        "low",
        "Siebträgerhalter berührt",
        "Halter beim Start nicht berühren oder anderen Rezeptmodus wählen.",
        "Portafilter holder touched",
        "Do not touch the holder at start, or use another recipe mode.",
    ),
    "LoadCellDisabled": AlertText(
        "low",
        "Waage abgeschaltet",
        "Langes Drücken des Drehknopfs mahlt nach Zeit.",
        "Load cell disabled",
        "A long press of the rotary knob grinds by time.",
    ),
    "PortafilterSwitchDisabled": AlertText(
        "low",
        "Siebträgerschalter abgeschaltet",
        "Langes Drücken des Drehknopfs mahlt nach Zeit.",
        "Portafilter switch disabled",
        "A long press of the rotary knob grinds by time.",
    ),
    "LoadCellCalibrationReminder": AlertText(
        "low",
        "Waage kalibrieren",
        "Regelmäßige Erinnerung an die Kalibrierung der Wägezelle.",
        "Calibrate the scale",
        "Regular reminder to calibrate the load cell.",
    ),
    "UnreliableGbwOperation": AlertText(
        "low",
        "Mahlen nach Gewicht unzuverlässig",
        "Die Arbeitsfläche wackelt oder ist unruhig. Mühle stabil aufstellen.",
        "Grind-by-weight unreliable",
        "The worktop is unstable or shaky. Place the grinder firmly.",
    ),
    "NotInProductionCloud": AlertText(
        "normal",
        "Falscher Cloud-Typ",
        "Cloud-Typ auf „Production“ stellen, sonst gibt es Verbindungsprobleme.",
        "Wrong cloud type",
        "Set the cloud type to 'Production' to avoid connection problems.",
    ),
    "ConnectivityDiagnosisProblem": AlertText(
        "normal",
        "Verbindungsproblem",
        "Details im Menü Verbindungsdiagnose der Mühle.",
        "Connectivity problem",
        "See the grinder's connectivity diagnosis menu.",
    ),
    "FastPortafilterSwapDetected": AlertText(
        "low",
        "Siebträger zu schnell gewechselt",
        "Kurz warten, bevor der nächste Siebträger eingesetzt wird.",
        "Portafilter swapped too fast",
        "Wait a moment before inserting the next portafilter.",
    ),
    "BrewEventIgnoredForGbs": AlertText(
        "none",
        "Bezug für Grind-by-Sync ignoriert",
        "Der Bezug war zu kurz. Mahlgrad bei Bedarf von Hand feiner stellen.",
        "Brew ignored for Grind-by-Sync",
        "The brew was too short. Adjust finer by hand if needed.",
    ),
}


def _lang(language: str | None) -> str:
    return "de" if (language or "").lower().startswith("de") else "en"


def describe(name: str, language: str | None) -> dict[str, Any]:
    """Title, hint and urgency of an alert in the given language."""
    lang = _lang(language)
    text = ALERTS.get(name)
    if text is None:
        return {"name": name, "title": name, "hint": "", "urgency": "normal"}
    return {
        "name": name,
        "title": text.title_de if lang == "de" else text.title_en,
        "hint": text.hint_de if lang == "de" else text.hint_en,
        "urgency": text.urgency,
    }


def highest_urgency(names: list[str]) -> str | None:
    """The highest urgency among the alerts (None without alerts)."""
    if not names:
        return None
    return max(
        (ALERTS[n].urgency if n in ALERTS else "normal" for n in names),
        key=URGENCIES.index,
    )


def urgency_label(urgency: str | None, language: str | None) -> str | None:
    """Urgency as a word in the given language."""
    if urgency is None:
        return None
    return URGENCY_LABELS[_lang(language)].get(urgency, urgency)
