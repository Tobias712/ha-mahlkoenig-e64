"""Alert texts and urgency."""

from __future__ import annotations

from e64local.alerts import ALERTS, describe, highest_urgency, urgency_label

# The 36 alert types of the stock firmware V01.16 (alert_types table).
STOCK_ALERTS = {
    "HopperNotMounted", "FanFailure", "SecurityDataMissing", "SystemConfigurationMissing",
    "AgsaBlockage", "AgsaTimeout", "AgsaFaultPin", "DiscCalibrationMissing",
    "LoadcellCalibrationMissing", "DddFailed", "Ntc1Failed", "Ntc2Failed",
    "WifiConnectionFailed", "WifiDisconnectionFailed", "DateTimeInvalid",
    "NewFirmwareUpdateAvailable", "AgsaBlockagePrediction", "AgsaOvercurrent",
    "AgsaBlockedByHopper", "EspUartFailed", "EspAliveFailed", "EspSdioFailed", "EspFuseFailed",
    "InternetConnectionFailed", "Fan1Failure", "Fan2Failure", "AgsaLimitLowerHit",
    "PfHolderTouchedAtPurgeGrindStart", "LoadCellDisabled", "PortafilterSwitchDisabled",
    "LoadCellCalibrationReminder", "UnreliableGbwOperation", "NotInProductionCloud",
    "ConnectivityDiagnosisProblem", "FastPortafilterSwapDetected", "BrewEventIgnoredForGbs",
}  # fmt: skip


def test_every_stock_alert_has_texts() -> None:
    assert set(ALERTS) == STOCK_ALERTS
    for text in ALERTS.values():
        assert text.title_de and text.title_en and text.hint_de and text.hint_en


def test_describe_in_both_languages() -> None:
    de = describe("HopperNotMounted", "de")
    assert de["title"] == "Bohnenbehälter nicht aufgesetzt"
    assert de["urgency"] == "low"
    assert describe("HopperNotMounted", "en-GB")["title"] == "Bean hopper not mounted"


def test_unknown_alert_keeps_its_name() -> None:
    assert describe("SomethingNew", "de") == {
        "name": "SomethingNew",
        "title": "SomethingNew",
        "hint": "",
        "urgency": "normal",
    }


def test_highest_urgency() -> None:
    assert highest_urgency([]) is None
    assert highest_urgency(["HopperNotMounted", "DddFailed", "Ntc2Failed"]) == "high"
    assert highest_urgency(["SystemConfigurationMissing", "AgsaFaultPin"]) == "highest"
    assert urgency_label("highest", "de") == "kritisch"
    assert urgency_label("low", "en") == "low"
