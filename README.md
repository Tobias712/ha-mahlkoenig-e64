# Mahlkönig E64 WS (lokal) – Home Assistant Integration

Inoffizielle Integration für die Mahlkönig **E64 WS** – komplett **lokal**, ohne Mahlkönig-Cloud-Konto.

Die Mühle bietet auf ihrer Service-Webseite (`https://<ip>/`) einen Datenbank-Export an. Die Integration meldet sich dort an, lädt die SQLite-Datenbank in einem einstellbaren Intervall (Standard 60 s) und wertet sie **nur im Arbeitsspeicher** aus.

> Nicht von Mahlkönig / Hemro. Getestet mit Firmware V01.16 build #24. Nutzung auf eigenes Risiko.

## Sensoren

| Bereich | Entitäten |
|---|---|
| Letzter Mahlvorgang | Zeitpunkt, Mahlgewicht (g), Mahldauer (s), Mahlscheibenabstand (µm); Attribute: Erfolg, Auslöser, Rezept, Grind-by-Sync |
| Letzter Shot (Sync Scale) | Zeitpunkt, Ausbeute (g), Brühzeit (s), Brühverhältnis |
| Zähler | Mahlvorgänge heute/gesamt, Shots heute/gesamt, gesamt gemahlen (kg) |
| Rezept | gewähltes Rezept (mit allen Rezepten als Attribut), Dosis, Zielausbeute, Zielbrühzeit, Mahlgrad, vorhergesagte Mahlgröße (GbS) |
| Status | Binärsensor „Warnung“, Anzahl aktiver Warnungen (Liste als Attribut) |

Seriennummer, Modell und Firmware erscheinen in den Geräteinformationen.

**Hinweise**
- Shots der Sync Scale gelangen über die Mahlkönig-Cloud in die Mühle und erscheinen deshalb ggf. verzögert.
- Keine Live-Werte während des Mahlens und keine Steuerung – die Integration liest nur.

## Installation (HACS)

1. HACS → ⋮ → *Benutzerdefinierte Repositories* → `https://github.com/Tobias712/ha-mahlkoenig-e64-local`, Kategorie *Integration*.
2. „Mahlkönig E64 WS (lokal)“ herunterladen und Home Assistant neu starten.
3. *Einstellungen → Geräte & Dienste → Integration hinzufügen → Mahlkönig E64 WS (lokal)*.
4. IP-Adresse der Mühle und – falls gesetzt – das Besitzer-Passwort eingeben.

Eine feste IP-Adresse für die Mühle im Router wird empfohlen.

## Sicherheit

- Die Datenbank der Mühle enthält u. a. das **WLAN-Passwort im Klartext**. Ohne Besitzer-Passwort kann jedes Gerät im Heimnetz sie herunterladen – **setze an der Mühle ein Besitzer-Passwort** (Mahlen bleibt ohne Passwort möglich, geschützt sind nur Einstellungen und Web-Oberfläche).
- Die Integration liest aus der Tabelle `settings` ausschließlich eine feste Liste unkritischer Werte und schreibt die Datenbank nie auf die Festplatte.
- Das Zertifikat der Mühle ist selbstsigniert; die TLS-Prüfung ist deshalb für diese Verbindung abgeschaltet.

## Technik

1. `GET /login.php` → Session-Cookie
2. `POST /login.php` (`password=…`) → 302 auf `/index.php`
3. `POST /rest_api/check_session` → `session_valid`
4. `GET /rest_api/download_database` → SQLite-Datei

Die Session wird wiederverwendet; neu angemeldet wird nur, wenn sie abgelaufen ist.
