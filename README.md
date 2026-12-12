# Mahlkönig E64 WS (lokal) – Home Assistant Integration

Inoffizielle Integration für die Mahlkönig **E64 WS** – komplett **lokal**, ohne Mahlkönig-Cloud-Konto.

Die Mühle bietet auf ihrer Service-Webseite (`https://<ip>/`) einen Datenbank-Export an. Die Integration meldet sich dort an, lädt die SQLite-Datenbank **nur bei Bedarf** und wertet sie **ausschließlich im Arbeitsspeicher** aus.

> Nicht von Mahlkönig / Hemro. Getestet mit Firmware V01.16 build #24 (Datenbankversion 31). Nutzung auf eigenes Risiko.

## Wann wird abgerufen? (Schutz der Mühle)

Bei jedem Abruf erzeugt die Mühle eine vollständige Kopie ihrer Datenbank. Ob diese im internen Flash-Speicher entsteht, ist unbekannt. Damit häufige Abrufe die Mühle nicht abnutzen, fragt der Einrichtungsdialog, was einen Abruf auslösen soll:

| Auslöser | Verhalten | Abrufe |
|---|---|---|
| **Zwischenstecker an der Mühle** (empfohlen) | Leistung steigt über den Schwellwert → Abruf nach 30 s, 5 min, 15 min | ca. 3 pro Mahlvorgang |
| **Zwischenstecker an der Kaffeemaschine** | Leistung bleibt mindestens die Mindestdauer über dem Schwellwert (Nachheizen nach einem Bezug) → Abruf nach 30 s, 5 min, 15 min | ca. 3 pro Bezug, plus Fehlauslöser (Aufheizen, Milchschäumen) |
| **Bewegungsmelder** im Raum | Bewegung → Abruf nach 2, 7, 20 min; weitere Bewegung innerhalb 10 min wird ignoriert | abhängig von der Raumnutzung |
| **Festes Intervall** (nicht empfohlen) | alle n Sekunden (mind. 120 s) | z. B. 96 pro Tag bei 15 min |

- Bei Zwischenstecker, Kaffeemaschine und Bewegungsmelder lässt sich eine optionale **Bedingung** wählen: Die Integration reagiert nur, solange diese Entität an ist oder in den letzten 5 Minuten an war (z. B. Anwesenheit in der Küche oder der Schalter der Kaffeemaschine).
- Bei Zwischenstecker, Kaffeemaschine und Bewegungsmelder holt ein **Sicherheitsintervall** (Standard 6 h) verpasste Daten nach.
- Unabhängig vom Auslöser wird **nie öfter als einmal pro Minute** abgerufen.
- Die Nachabrufe sind nötig, weil die Shot-Daten der Sync Scale über die Mahlkönig-Cloud verzögert in die Mühle gelangen.
- Der Zwischenstecker sollte Leistungsänderungen innerhalb weniger Sekunden melden (ein Mahlvorgang dauert oft nur 5–10 s). Sensoren in kW werden automatisch umgerechnet.

### Bezugserkennung an der Kaffeemaschine

Eine Siebträgermaschine hält den Kessel mit kurzen Heizimpulsen warm, die nach ein, zwei Messwerten wieder auf Standby fallen. Nach einem Bezug heizt sie das entnommene Wasser nach; die Leistung bleibt dann eine Minute oder länger ohne Unterbrechung hoch. Ein Abruf wird ausgelöst, wenn die Leistung mindestens die **Mindestdauer** lang über dem **Schwellwert** bleibt.

Beispiel aus einem getesteten Setup (Zigbee-Zwischenstecker, Messwert etwa alle 10 s):

| Situation | Leistungsverlauf |
|---|---|
| Warmhalten | Impulse von 300–1.100 W für ca. 10 s, danach ca. 2 W |
| Nach einem Bezug | 1–4 Minuten durchgehend 160–1.300 W |

Daraus ergeben sich die Vorschläge **100 W** und **45 s**. Prüfe den Verlauf deines Leistungssensors in der Verlaufsansicht und passe beide Werte an, wenn deine Maschine anders heizt. Das Aufheizen nach dem Einschalten, Milchschäumen und Heißwasser lösen ebenfalls Abrufe aus; das ist unschädlich, kostet aber ein paar Abrufe. Eine Anwesenheits-Bedingung verhindert Abrufe, wenn die Maschine morgens automatisch eingeschaltet wird.

Auslöser und Intervalle lassen sich später unter *Konfigurieren* ändern. Der Diagnose-Sensor „Letzter Datenbankabruf“ zeigt, wann abgerufen wurde und wann der nächste Abruf geplant ist.

## Entitäten

| Bereich | Entitäten |
|---|---|
| Ereignisse | `event` **Mahlvorgang**, **Shot** und **Rezeptänderung** – je ein Ereignis pro neuem Eintrag (ideal für Automationen) |
| Letzter Mahlvorgang | Zeitpunkt, Rezept (Name), Mahlgewicht (g), Abweichung vom Soll (g), Mahldauer (s), Mahlscheibenabstand (µm); Attribute: Sollwerte der damals gültigen Rezeptversion, Erfolg, Auslöser, Grind-by-Sync |
| Letzter Shot (Sync Scale) | Zeitpunkt des zugehörigen Mahlvorgangs*, Ausbeute (g), Brühzeit (s), Brühverhältnis (Ausbeute ÷ gemessenes Mahlgewicht), Abweichung von Zielausbeute und Zielbrühzeit |
| Zähler | Mahlvorgänge heute/gesamt, Shots heute/gesamt, gesamt gemahlen (kg), **Mahlvorgänge pro Rezeptname und pro Typ** (mit „heute“ und Anteil in %) |
| Rezept | gewähltes Rezept (Name; alle Rezepte als Attribut), Dosis, Zielausbeute, Zielbrühzeit, Mahlgrad, vorhergesagte Mahlgröße (GbS) |
| Status | Binärsensor „Warnung“, Anzahl aktiver Warnungen, letzter Datenbankabruf |

\* Shots haben in der Datenbank keinen eigenen Zeitstempel.

### Rezeptnamen und Statistik pro Rezept

Die Mühle speichert für ihre Rezepte **keine Namen** und kennt nur die Plätze 1–6. Wird ein Platz umgestellt, liegt dort danach ein anderes Rezept. Die Integration teilt die Geschichte jedes Platzes deshalb in **Abschnitte**: Ein neuer Abschnitt beginnt, wenn sich **Typ, Modus oder Symbol** des Rezepts ändern. Dosis, Mahlgrad und Zielwerte ändern sich laufend (Feinjustierung, Grind-by-Sync) und starten keinen neuen Abschnitt.

- **Namen vergeben:** *Konfigurieren → Rezeptnamen* zeigt alle Abschnitte mit Platz, Typ, Zeitraum und Anzahl. Namen lassen sich auch rückwirkend vergeben; bestehende Namen stehen zur Auswahl.
- **Gleicher Name = gleiches Rezept:** Zieht ein Rezept auf einen anderen Platz um, bekommen beide Abschnitte denselben Namen und werden gemeinsam gezählt.
- **Bei einer Änderung an der Mühle** erscheint unter *Einstellungen → Reparaturen* der Hinweis „Rezept geändert“. Er führt in einen Dialog, der das neue Rezept zeigt, einen passenden bestehenden Namen vorschlägt (gleicher Typ/Modus/Symbol, sonst gleicher Typ, sonst bisheriger Name des Platzes) und einen neuen Namen oder die Bestätigung eines bestehenden entgegennimmt. Zusätzlich löst das Ereignis „Rezeptänderung“ aus – z. B. für eine Push-Nachricht per Automation.
- **Ohne Namen** heißt ein Rezept z. B. „Platz 2 · DoubleShot“ bzw. „Platz 1 · DoubleShot (bis 29.11.2026)“.

**Zähler:** „Mahlvorgänge ‹Name›“ pro benanntem Rezept und pro aktuellem, unbenanntem Platz, außerdem „Mahlvorgänge ‹Typ›“ (DoubleShot, SingleShot …) nach dem Typ, der beim jeweiligen Mahlvorgang galt. Gezählt werden erfolgreiche Mahlvorgänge; Attribute enthalten „heute“, den Anteil in % und die zugehörigen Abschnitte. Weil die Zähler nur steigen, führt Home Assistant dafür Langzeitstatistiken (z. B. Statistik-Karte, Zeitraum „Woche“, Statistikart „Änderung“). Vorgänge, die die Mühle ohne Platz speichert (bei Siebträgererkennung beobachtet), bilden eigene Abschnitte „Ohne Platz“ und lassen sich ebenfalls benennen.

Zu jedem Mahlvorgang liest die Integration außerdem die damals gültige Rezeptversion – für den Soll/Ist-Vergleich und den Verlauf des Mahlgrads.

Seriennummer, Modell und Firmware stehen in den Geräteinformationen (Firmware wird täglich aktualisiert). Keine Live-Werte während des Mahlens, keine Steuerung – die Integration liest nur.

## Installation (HACS)

1. HACS → ⋮ → *Benutzerdefinierte Repositories* → `https://github.com/Tobias712/ha-mahlkoenig-e64-local`, Kategorie *Integration*.
2. „Mahlkönig E64 WS (lokal)“ herunterladen und Home Assistant neu starten.
3. Home Assistant findet die Mühle selbst: Sie erscheint unter *Einstellungen → Geräte & Dienste* als **Entdeckt**. Auf *Hinzufügen* klicken, das Besitzer-Passwort eingeben (falls gesetzt) und den Auslöser wählen.
4. Falls die Mühle nicht auftaucht: *Integration hinzufügen → Mahlkönig E64 WS (lokal)* und IP-Adresse oder Netzwerknamen eingeben.

**Erkennung:** Die Mühle meldet sich im Netz als `hemrohsg` mit angehängter Seriennummer (z. B. `hemrohsg398E15`). Home Assistant erkennt sie daran über DHCP, meist sofort, spätestens wenn die Mühle ihre Adresse neu anfordert (z. B. nach dem Einschalten). Ändert sich die IP-Adresse einer eingerichteten Mühle, wird sie automatisch übernommen; eine feste IP im Router ist deshalb nicht mehr nötig, schadet aber nicht.

## Sicherheit

- **Besitzer-Passwort setzen.** Die Datenbank der Mühle enthält u. a. das **WLAN-Passwort im Klartext**. Ohne Besitzer-Passwort kann jedes Gerät im Heimnetz sie herunterladen. Mahlen bleibt mit Passwort möglich; geschützt sind Einstellungen und Web-Oberfläche.
- **Achtung, Admin-Recht:** Das Besitzer-Passwort erlaubt über die Web-Oberfläche auch WLAN-Änderungen und Firmware-Uploads. Home Assistant speichert es (wie alle Integrationen) in `.storage` und in Backups – Backups daher verschlüsselt lassen.
- **Zertifikat-Pinning:** Das selbstsignierte Zertifikat der Mühle wird bei der Einrichtung gespeichert (SHA-256); danach werden nur Verbindungen mit genau diesem Zertifikat akzeptiert. Ändert es sich (z. B. nach Firmware-Update oder Werksreset), pausiert die Integration und meldet ein Problem in den Reparaturen. Mit *Neu konfigurieren* wird das neue Zertifikat übernommen.
- **Datensparsam:** Aus der Tabelle `settings` werden nur fest definierte, unkritische Werte gelesen. Die Datenbank wird nie auf die Festplatte geschrieben, nie geloggt und ist nicht im Diagnose-Export enthalten. Downloads sind auf 20 MB begrenzt.
- **Firmware-Updates:** Ändert sich das Datenbankschema, meldet die Integration das in den Reparaturen (unbekannte Version = Warnung, fehlende Tabellen/Spalten = Fehler).

## Technik

1. `GET /login.php` → Session-Cookie
2. `POST /login.php` (`password=…`) → 302 auf `/index.php`
3. `POST /rest_api/check_session` → `session_valid`
4. `GET /rest_api/download_database` → SQLite-Datei (WAL-Modus)

Die Session wird wiederverwendet; neu angemeldet wird nur, wenn sie abgelaufen ist.

## Entwicklung

```bash
pip install ruff pytest aiohttp
ruff check . && ruff format --check . && pytest
```

Die Tests nutzen eine synthetische Datenbank (`tests/fixture_db.py`) mit dem echten Schema. **Niemals echte Datenbank-Exporte committen** – sie enthalten das WLAN-Passwort (`*.db` ist in `.gitignore`).

## Lizenz und Marken

Der Code steht unter der [MIT-Lizenz](LICENSE). „Mahlkönig“ ist eine Marke der Hemro Group; dieses Projekt ist weder mit Mahlkönig noch mit Hemro verbunden oder von ihnen unterstützt. Das Icon ist eine eigene, neutrale Darstellung.
