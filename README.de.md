# Mahlkönig E64 WS – Grind-by-Sync mit jeder Waage (Home Assistant)

🇬🇧 [English version](README.md)

Inoffizielle Home-Assistant-Integration für die Mahlkönig **E64 WS**: **Grind-by-Sync mit jeder Waage** in Home Assistant (z. B. Acaia Lunar/Pearl, Bookoo Themis, Decent Scale, DiFluid Microbalance oder eine ESPHome-Waage) statt der Sync Scale, dazu Mahl- und Shot-Statistik – komplett **lokal**, ein Mahlkönig-Cloud-Konto ist nicht nötig.

Die Mühle bietet auf ihrer Service-Webseite (`https://<ip>/`) einen Datenbank-Export an. Die Integration meldet sich dort an, lädt die SQLite-Datenbank **nur bei Bedarf** und wertet sie **ausschließlich im Arbeitsspeicher** aus.

**Was sie kann:**

- Mahlungen und Shots der Sync Scale als Sensoren und Ereignisse (In, Out, Extraktionszeit, Brew Ratio, Soll/Ist-Vergleich)
- Langzeitstatistik ab der ersten Mahlung: Die Integration übernimmt die ganze Geschichte der Mühle in die Statistik von Home Assistant
- Statistik pro Rezept mit eigenen Rezeptnamen, Dialog bei Rezeptänderungen
- Warnungen der Mühle, gewähltes Rezept, Mahlgrad
- Automatische Erkennung der Mühle im Netz
- Abruf nur, wenn wirklich gemahlen wurde – erkannt über einen Zwischenstecker an der **Mühle** oder an der **Kaffeemaschine**, über einen Bewegungsmelder oder ein festes Intervall
- **Grind-by-Sync mit jeder Waage in Home Assistant** (z. B. Acaia, Bookoo, Decent Scale, ESPHome) statt der Sync Scale, komplett lokal (siehe [Grind-by-Sync mit Waage](#grind-by-sync-mit-waage-optional))
- Optional: Rezepte und Plätze aus der Mahlkönig-Sync-Cloud (nur lesend, siehe [Mahlkönig-Cloud](#mahlkönig-cloud-optional-nur-lesend))

> Nicht von Mahlkönig / Hemro. Getestet mit Firmware V01.16 build #24 (Datenbankversion 31). Nutzung auf eigenes Risiko.

## Installation

1. Im **Marketplace** (früher HACS) → ⋮ → *Benutzerdefinierte Repositories* → `https://github.com/Tobias712/ha-mahlkoenig-e64ws`, Kategorie *Integration*.
2. „Mahlkönig E64 WS – Grind-by-Sync with any scale“ herunterladen und Home Assistant neu starten.
3. Die Mühle erscheint unter *Einstellungen → Geräte & Dienste* als **Entdeckt**. Auf *Hinzufügen* klicken, das Besitzer-Passwort eingeben (falls gesetzt) und den Auslöser wählen (siehe unten).
4. Falls die Mühle nicht auftaucht: *Integration hinzufügen → Mahlkönig E64 WS* und IP-Adresse oder Netzwerknamen eingeben.

**Erkennung:** Die Mühle meldet sich beim Router als `Mahlkoenig` (beobachtet mit Firmware V01.16) oder als `hemrohsg` mit angehängter Seriennummer. Home Assistant erkennt sie daran, sobald sie ihre Adresse beim Router anfordert, und merkt sich ihre MAC-Adresse. Das geschieht beim Einschalten und in größeren Abständen danach. Wer nicht warten will, schaltet die Mühle einmal aus und wieder ein oder richtet sie manuell ein. Ändert sich später die IP-Adresse, übernimmt die Integration sie automatisch; eine feste IP im Router ist nicht nötig, schadet aber nicht.

**Manuelle Eingabe:** IP-Adresse (z. B. `192.168.178.50`) oder Netzwerkname. Bei einer FRITZ!Box steht die Mühle unter *Heimnetz → Netzwerk*; als Name funktioniert dort der angezeigte Gerätename mit `.fritz.box` (z. B. `mahlkoenig.fritz.box`).

## Auslöser: wann wird abgerufen?

Bei jedem Abruf erzeugt die Mühle eine vollständige Kopie ihrer Datenbank. Ob diese im internen Flash-Speicher entsteht, ist unbekannt. Damit häufige Abrufe die Mühle nicht abnutzen, fragt der Einrichtungsdialog, was einen Abruf auslösen soll.

| Auslöser | Wann geeignet | Abrufe |
|---|---|---|
| [Zwischenstecker an der Mühle](#zwischenstecker-an-der-mühle-empfohlen) (empfohlen) | Mühle hängt an einem Zwischenstecker mit Strommessung | ca. 3 pro Mahlung |
| [Zwischenstecker an der Kaffeemaschine](#zwischenstecker-an-der-kaffeemaschine) | Mühle ohne eigenen Zwischenstecker, aber Kaffeemaschine mit Strommessung | ca. 3 pro Bezug, plus wenige Fehlauslöser |
| [Bewegungsmelder](#bewegungsmelder) | weder Mühle noch Maschine messen Strom | abhängig von der Raumnutzung |
| [Festes Intervall](#festes-intervall-nicht-empfohlen) (nicht empfohlen) | kein passender Sensor vorhanden | z. B. 96 pro Tag bei 15 min |

Für alle Auslöser gilt:

- Nach einer erkannten Mahlung oder einem Bezug wird mehrmals abgerufen, weil die Shot-Daten der Sync Scale über die Mahlkönig-Cloud verzögert in die Mühle gelangen.
- Unabhängig vom Auslöser wird **nie öfter als einmal pro Minute** abgerufen.
- Auslöser und Werte lassen sich später unter *Konfigurieren → Auslöser für den Datenabruf* ändern. Der Diagnose-Sensor „Letzter Datenabruf“ zeigt, wann abgerufen wurde und wann der nächste Abruf geplant ist.

### Gemeinsame Felder

| Feld | Bedeutung |
|---|---|
| **Bedingung** (optional) | Die Integration reagiert nur, solange diese Entität an ist oder in den letzten 5 Minuten an war. Möglich sind Binärsensoren, Lichter, Schalter und Eingabe-Booleans – z. B. ein Anwesenheits- oder Bewegungsmelder in der Küche, das Küchenlicht oder der Schalter der Kaffeemaschine. Spart Abrufe, wenn der Auslöser auch ohne Kaffee anspringt. |
| **Sicherheitsintervall** | Zusätzlicher Abruf in diesem Abstand (Standard 6 h, 1–48 h), falls ein Auslöser verpasst wurde. |

### Zwischenstecker an der Mühle (empfohlen)

Die Mühle braucht im Standby nur wenige Watt, beim Mahlen mehrere hundert. Steigt die Leistung über den Schwellwert, wird nach 30 Sekunden, 5 und 15 Minuten abgerufen.

| Feld | Vorschlag | Hinweis |
|---|---|---|
| Leistungssensor | – | Sensor des Zwischensteckers (W oder kW, kW wird umgerechnet) |
| Schwellwert | 50 W | zwischen Standby und Motorlast |
| Mindestdauer | 0 s | für die Mühle normalerweise 0 (sofort reagieren) |

Der Zwischenstecker sollte Änderungen **innerhalb weniger Sekunden** melden, denn eine Mahlung dauert oft nur 5–10 s.

### Zwischenstecker an der Kaffeemaschine

Für alle, deren Mühle keinen eigenen Zwischenstecker hat, deren Siebträgermaschine aber an einem Zwischenstecker mit Strommessung hängt. Erkannt wird der **Bezug** – die Mahlung davor steht dann bereits in der Datenbank der Mühle.

**So funktioniert die Erkennung:** Die Maschine hält ihren Kessel mit kurzen Heizimpulsen warm, die nach ein, zwei Messwerten wieder auf Standby fallen. Nach einem Bezug heizt sie das entnommene Wasser nach; die Leistung bleibt dann eine Minute oder länger **ohne Unterbrechung** hoch. Ein Abruf wird ausgelöst, wenn die Leistung mindestens die **Mindestdauer** lang über dem **Schwellwert** bleibt. Danach wird wie bei der Mühle nach 30 Sekunden, 5 und 15 Minuten abgerufen.

| Feld | Vorschlag | Hinweis |
|---|---|---|
| Leistungssensor | – | Sensor des Zwischensteckers der Kaffeemaschine |
| Schwellwert | 100 W | deutlich über Standby, unter der Heizleistung |
| Mindestdauer | 40 s | länger als ein Warmhalte-Impuls, kürzer als das Nachheizen |
| Bedingung (optional) | Präsenzmelder in der Küche | verhindert Abrufe, wenn die Maschine automatisch eingeschaltet wird; alternativ Bewegungsmelder, Küchenlicht oder ein Schalter (siehe unten) |

**Beispiel aus einem getesteten Setup** (Zigbee-Zwischenstecker, Messwert etwa alle 10 s):

| Situation | Leistungsverlauf | Ergebnis bei 100 W / 40 s |
|---|---|---|
| Warmhalten | Impulse von 300–1.300 W für 10–30 s, danach ca. 2 W | kein Abruf |
| Nach einem Bezug (morgens, Double) | 1–4 Minuten durchgehend 160–1.300 W | Abruf |
| Nach einem Bezug (Maschine seit Stunden heiß, Single) | etwa 45 s durchgehend 900–1.200 W | Abruf (mit 45 s Mindestdauer knapp verpasst) |
| Aufheizen nach dem Einschalten | mehrere Minuten hohe Leistung | Abruf (ohne Bedingung) |
| Milchschäumen, Heißwasser | längeres Nachheizen | Abruf |

**Eigene Werte finden:** In Home Assistant den Leistungssensor der Maschine öffnen und den Verlauf eines Vormittags ansehen. Die Mindestdauer sollte länger sein als die längsten Warmhalte-Impulse und kürzer als das kürzeste Nachheizen nach einem Bezug – am besten den Verlauf nachmittags bei heißer Maschine und nach einem Single prüfen, dort ist das Nachheizen am kürzesten; der Schwellwert knapp über dem Standby-Verbrauch liegen. Meldet der Zwischenstecker seltener als alle 10–20 s, die Mindestdauer eher großzügig wählen.

**Bedingung:** Als Bedingung lässt sich jede Entität mit Zustand an/aus wählen: ein **Anwesenheits- oder Präsenzmelder**, ein **Bewegungsmelder**, ein **Licht** (z. B. das Küchenlicht), ein **Schalter** oder ein **Eingabe-Boolean** (Helfer). Die Integration reagiert dann nur, solange diese Entität an ist oder in den letzten 5 Minuten an war. Typische Beispiele:

| Bedingung | Wirkung |
|---|---|
| Präsenzmelder in der Küche | kein Abruf, wenn die Maschine morgens per Zeitplan aufheizt und niemand in der Küche ist |
| Küchenlicht | Abruf nur, wenn jemand in der Küche Licht gemacht hat |
| Eingabe-Boolean „Kaffeemodus“ | volle Kontrolle, z. B. per Automation oder Dashboard-Schalter |

Ohne Bedingung reagiert die Integration auf jedes längere Heizen.

**Grenzen:** Aufheizen, Milchschäumen und Heißwasser lösen zusätzliche Abrufe aus. Das ist unschädlich und kostet nur wenige Abrufe am Tag. Bei einem Espresso direkt nach dem Einschalten fallen Aufheizen und Bezug zusammen; das Sicherheitsintervall oder der nächste Bezug holen ihn dann nach.

### Bewegungsmelder

Nach erkannter Bewegung im Raum der Mühle wird nach 2, 7 und 20 Minuten abgerufen; weitere Bewegung innerhalb von 10 Minuten löst keine zusätzlichen Abrufe aus. Als **Bedingung** bietet sich der Schalter der Kaffeemaschine an: Dann wird nur abgerufen, wenn die Maschine an ist – nicht bei jedem Gang durch die Küche.

### Festes Intervall (nicht empfohlen)

Regelmäßiger Abruf unabhängig von der Nutzung, mindestens alle 120 s, Standard 15 Minuten. Nur sinnvoll, wenn kein passender Sensor vorhanden ist.

## Dashboard

Die Integration bringt eine fertige Ansicht mit – als **Dashboard-Strategy**. Sie wird automatisch geladen; eine Ressource muss nicht eingetragen werden. Die Ansicht sucht die Entitäten über das Gerät (nicht über Entitäts-IDs) und die Rezepte über die Statistik, passt sich also an Umbenennungen und neue Rezeptnamen selbst an. Sprache: Deutsch oder Englisch, je nach Profil.

**Als eigenes Dashboard:** *Einstellungen → Dashboards → Dashboard hinzufügen → „Mahlkönig E64 (Kaffee)“*.

**Als Ansicht in einem bestehenden Dashboard** (Raw-Konfiguration):

```yaml
views:
  - title: Kaffee
    path: kaffee
    icon: mdi:coffee
    strategy:
      type: custom:mahlkoenig-e64
      # device_id: …   nur nötig bei mehreren Mühlen
```

Inhalt: aktuelles Rezept (Soll), letzter Shot mit Abweichungen (Ist) – ist eine neuere Mahlung da, deren Shot-Daten noch fehlen, erscheinen ein Hinweis und die Schaltfläche **Jetzt abrufen** (nur bei Rezepten mit Grind-by-Sync, siehe unten) –, Tageszähler (Warnungen nur, wenn aktiv) und Langzeitstatistik (Mahlungen pro Tag und Woche nach Rezept und Typ, Tagesmittel für Out, Extraktionszeit, Brew Ratio und Scheibenabstand).

![Kaffee-Ansicht: aktuelles Rezept, letzter Shot und Tageszähler](docs/screenshots/kaffee-rezept-und-shot.png)

![Kaffee-Ansicht: Langzeitstatistik](docs/screenshots/kaffee-langzeit.png)

## Entitäten

| Bereich | Entitäten |
|---|---|
| Ereignisse | `event` **Mahlung**, **Shot** und **Rezeptänderung** – je ein Ereignis pro neuem Eintrag (ideal für Automationen) |
| Letzte Mahlung | Zeitpunkt, Rezept (Name), In (g), Δ In zum Soll (g), Mahldauer (s), Scheibenabstand (µm); Attribute: Sollwerte der damals gültigen Rezeptversion, Erfolg, Auslöser, Grind-by-Sync |
| Letzter Shot (Sync Scale) | Zeitpunkt der zugehörigen Mahlung*, Out (g), Extraktionszeit (s), Brew Ratio (Out ÷ In), Δ Out und Δ Extraktionszeit zum Rezept |
| Zähler | Mahlungen heute/gesamt, Shots heute/gesamt, Kaffee gemahlen (kg), **Mahlungen pro Rezeptname und pro Typ** (Double, Single; mit „heute“ und Anteil in %) |
| Rezept | aktives Rezept (Name; alle Rezepte als Attribut), Rezept In, Rezept Out, Rezept Extraktionszeit, Rezept Mahlgrad, Grind-by-Sync-Empfehlung |
| Status | Binärsensor „Warnung“, Binärsensor **„Shot-Daten ausstehend“** (letzte Mahlung mit Grind-by-Sync neuer als der letzte Shot), Anzahl aktiver Warnungen, letzter Datenbankabruf |
| Steuerung | Taste **„Daten jetzt abrufen“** – lädt die Datenbank sofort (höchstens einmal pro Minute), z. B. wenn die automatische Erkennung einen Bezug verpasst hat; auch in Automationen nutzbar (`button.press`) |

\* Shots haben in der Datenbank keinen eigenen Zeitstempel.

**Shot-Daten nur mit Grind-by-Sync:** Die Mühle übernimmt Shots der Sync Scale praktisch nur für Mahlungen, bei denen im Rezept Grind-by-Sync aktiv war (im getesteten Setup 105 von 139 Mahlungen mit, 2 von 47 ohne Grind-by-Sync). Zu einer Mahlung ohne Grind-by-Sync wartet die Integration deshalb nicht auf Shot-Daten.

Seriennummer, Modell und Firmware stehen in den Geräteinformationen (Firmware wird täglich aktualisiert). Keine Live-Werte während des Mahlens, keine Steuerung – die Integration liest nur.

### Rezeptnamen und Statistik pro Rezept

Die Mühle speichert für ihre Rezepte **keine Namen** und kennt nur die Plätze 1–6. Wird ein Platz umgestellt, liegt dort danach ein anderes Rezept. Die Integration teilt die Geschichte jedes Platzes deshalb in **Abschnitte**: Ein neuer Abschnitt beginnt, wenn sich **Typ, Modus oder Symbol** des Rezepts ändern. Dosis, Mahlgrad und Zielwerte ändern sich laufend (Feinjustierung, Grind-by-Sync) und starten keinen neuen Abschnitt.

- **Namen vergeben:** *Konfigurieren → Rezeptnamen* zeigt alle Abschnitte mit Platz, Typ, Zeitraum und Anzahl. Namen lassen sich auch rückwirkend vergeben; bestehende Namen stehen zur Auswahl.
- **Gleicher Name = gleiches Rezept:** Zieht ein Rezept auf einen anderen Platz um, bekommen beide Abschnitte denselben Namen und werden gemeinsam gezählt.
- **Bei einer Änderung an der Mühle** erscheint unter *Einstellungen → Reparaturen* der Hinweis „Rezept geändert“. Er führt in einen Dialog, der das neue Rezept zeigt, einen passenden bestehenden Namen vorschlägt (gleicher Typ/Modus/Symbol, sonst gleicher Typ, sonst bisheriger Name des Platzes) und einen neuen Namen oder die Bestätigung eines bestehenden entgegennimmt. Zusätzlich löst das Ereignis „Rezeptänderung“ aus – z. B. für eine Push-Nachricht per Automation.
- **Ohne Namen** heißt ein Rezept z. B. „Platz 2 · Double“ bzw. „Platz 1 · Double (bis 29.11.2026)“.

**Zähler:** „Mahlungen ‹Name›“ pro benanntem Rezept und pro aktuellem, unbenanntem Platz, außerdem „Mahlungen ‹Typ›“ (Double, Single …) nach dem Typ, der bei der jeweiligen Mahlung galt. Gezählt werden erfolgreiche Mahlungen; Attribute enthalten „heute“, den Anteil in % und die zugehörigen Abschnitte. Weil die Zähler nur steigen, führt Home Assistant dafür Langzeitstatistiken (z. B. Statistik-Karte, Zeitraum „Woche“, Statistikart „Änderung“). Vorgänge, die die Mühle ohne Platz speichert (bei Siebträgererkennung beobachtet), bilden eigene Abschnitte „Ohne Platz“ und lassen sich ebenfalls benennen.

Zu jeder Mahlung liest die Integration außerdem die damals gültige Rezeptversion – für den Soll/Ist-Vergleich und den Verlauf des Mahlgrads.

### Langzeitstatistik ab der ersten Mahlung

Home Assistant zeichnet Sensorwerte erst ab der Einrichtung auf. Die Datenbank der Mühle reicht aber bis zur ersten Mahlung zurück. Die Integration übernimmt diese Geschichte deshalb als **externe Statistik** (stündliche Werte) und ergänzt sie bei jeder neuen Mahlung:

| Statistik-ID `mahlkoenig_e64_local:<seriennummer>_…` | Inhalt |
|---|---|
| `grinds`, `shots` | Mahlungen (alle erfolgreichen) und Shots (nach Shot-Filter) |
| `type_double`, `type_single`, … | Mahlungen pro Typ |
| `recipe_<name>` | Mahlungen pro benanntem Rezept |
| `in`, `out`, `shot_time`, `ratio` | In, Out, Extraktionszeit und Brew Ratio der Shots (Mittel, Minimum, Maximum pro Stunde) |
| `disc_distance` | Scheibenabstand |

In einer **Statistik-Diagramm-Karte** lassen sich diese Statistiken auswählen (Suche nach dem Namen der Mühle), z. B. mit Zeitraum „Woche“ und Statistikart „Änderung“ für Mahlungen pro Woche. Mahlungen ohne Zeitstempel (bei den allerersten Einträgen beobachtet) fehlen in der Statistik.

**Shot-Filter:** Die Sync Scale zeichnet auch abgebrochene Bezüge, Spülungen oder eine weiterlaufende Waage auf und markiert sie trotzdem als gültig. Damit Mittelwerte und Shot-Zahlen aussagekräftig bleiben, zählt ein Shot in der Statistik nur, wenn er mindestens **15 g Out** hat, mindestens **10 s** lief und höchstens **200 % des Rezept-Out** erreicht. Die Grenzen lassen sich unter *Konfigurieren → Statistik: Shot-Filter* ändern (0 % = keine Obergrenze); die Statistik wird danach neu berechnet. Im getesteten Setup fielen so 22 von 108 Shots heraus. Die Sensoren „Letzter Shot“ und „Shots heute/gesamt“ zeigen weiterhin jeden Shot.

## Grind-by-Sync mit Waage (optional)

Grind-by-Sync stellt den Mahlgrad nach jedem Shot anhand von Extraktionszeit und Gewicht nach. Normalerweise liefert diese Werte die Sync Scale (über die Mahlkönig-Cloud) oder eine Xenia-Maschine. Die Integration kann stattdessen **selbst die Kaffeemaschine spielen** und den Shot mit einer beliebigen Waage messen, die in Home Assistant einen Gewichtssensor hat – etwa der Acaia-Integration. Alles bleibt im Heimnetz.

**Welche Waage?** Jede, die in Home Assistant einen **Gewichtssensor** (g, kg oder oz) liefert. Ein Timer der Waage („läuft“ an/aus) ist optional, macht den Ablauf aber bequemer. Beispiele:

| Waage | Anbindung an Home Assistant | Timer |
|---|---|---|
| Acaia Lunar, Pearl, Pyxis u. a. | eingebaute Integration [Acaia](https://www.home-assistant.io/integrations/acaia) (Bluetooth) | ja („Timer läuft“) – **getestet** |
| Bookoo Themis / Themis Ultra | Community-Integration [makerwolf/bookoo](https://github.com/makerwolf/bookoo) (Bluetooth) | je nach Integration |
| Decent Scale | Community-Integration [simon-bd/decent-scale](https://github.com/simon-bd/decent-scale) | je nach Integration |
| DiFluid Microbalance | Community-Integration [radecke/ha-difluid-microbalance](https://github.com/radecke/ha-difluid-microbalance) | ja |
| Eigenbau mit Wägezelle (HX711) | ESPHome | nein |

Getestet ist bisher nur die Acaia; Rückmeldungen zu anderen Waagen sind willkommen.

**Einrichten**

1. *Konfigurieren → Grind-by-Sync mit Waage*: einschalten, Gewichtssensor der Waage wählen, optional ihren Timer (bei der Acaia „Timer läuft“).
2. An der Mühle: *Settings → Connectivity → Machine To Machine* → **Enable Cloud Device ausschalten** (sonst ist Xenia gesperrt) → **Enable Xenia** einschalten und die **IP-Adresse von Home Assistant von Hand** eintragen (der Xenia-Scan der Mühle findet Home Assistant nicht). Der Sensor **Grind-by-Sync** wechselt nach wenigen Sekunden auf „Bereit“.
3. Ein Rezept mit aktiviertem GbS verwenden (blaues Ketten-Symbol).

**Ablauf:** Mahlen → Drehknopf drücken → sofort den Bezug starten. Ab dem Drücken misst die Integration. Ist ein Timer der Waage eingetragen, reicht es auch, den Bezug einfach an der Maschine zu starten: Sobald der Timer der Waage losläuft (bei der Acaia automatisch beim ersten Tropfen), beginnt die Messung, und die Mühle sieht einen laufenden Bezug. Die Tasse vorher auf die Waage stellen und tarieren lassen. Der Shot endet, wenn der Timer der Waage stoppt oder das Gewicht 4 Sekunden lang nicht mehr steigt; diese Wartezeit zählt nicht mit. Wurde der Knopf vorher gedrückt, zählt die Zeit ab dem Start des Waagen-Timers. Gewogen wird ab dem Gewicht beim Start; tariert die Waage danach (auch nach dem Aufstellen der Tasse), gilt der neue Wert als null. Wird die Tasse abgehoben, endet der Shot mit dem höchsten Gewicht. Liegt das gemessene Gewicht unter 50 % oder über 200 % des Zielgewichts, ist das ein Messfehler der Waage: Der Shot wird als abgebrochen gemeldet und die Mühle verstellt nichts. Das gilt auch, wenn nach 2 Minuten kein Ergebnis kommt. Shots bis 10 s oder über 80 s ignoriert die Mühle ohnehin.

**Standby der Mühle – Kaffeemaschine an/aus:** Ohne weitere Angabe meldet die emulierte Xenia der Mühle rund um die Uhr „bereit“. Das kann die Mühle wach halten. Zwei Wege, das zu vermeiden:

- **Mit Zwischenstecker an der Maschine:** Im Grind-by-Sync-Dialog unter „Kaffeemaschine an/aus“ den Schalter des Zwischensteckers wählen (z. B. `switch.schalter_kaffee`). Ist er aus, meldet die Xenia „aus“. Unbekannt oder nicht verfügbar zählt als an, damit Grind-by-Sync nie blockiert wird.
- **Ohne Zwischenstecker:** Das Feld leer lassen. Die Integration legt dann den Schalter **„Xenia“** an (Standard: an). Ihn von Hand, im Dashboard oder per Automation schalten, z. B. abends aus und morgens an, oder zusammen mit der Maschine, wenn sie anders in Home Assistant eingebunden ist. Ein eigener Helfer ist nicht nötig.

**Hinweise**

- Die Mühle fragt immer **Port 80** von Home Assistant ab (HTTP, alle 2 s). Ist Port 80 belegt, meldet die Integration das in den Reparaturen. Der Server antwortet nur der Mühle (IP-Adresse aus der Einrichtung) und keinen Browsern.
- **Nach einem Neustart von Home Assistant** fragt die Mühle manchmal nicht wieder an (Sensor bleibt „Nicht verbunden“). Dann an der Mühle Xenia aus- und einschalten, notfalls die Mühle neu starten.
- Die Mühle schickt ihr Zielgewicht und regelt nur nach einem **erfolgreichen GbS-Mahlvorgang** nach. Siebträger erst abnehmen, wenn die Mühle fertig ist. Danach fordert sie zum Drücken des Drehknopfs auf.
- **Den Drehknopf braucht die Mühle immer** – ohne ihn übernimmt sie keinen Shot. Mit der normalen Firmware lässt er sich aus Home Assistant nicht auslösen. Mit Timer-Entität ist der Zeitpunkt aber egal: vor, während oder bis 2 Minuten nach dem Bezug. Wird er erst nach dem Shot gedrückt, spielt die Integration den schon gemessenen Shot der Mühle noch einmal in Echtzeit vor (die Mühle zeigt dann so lange einen laufenden Bezug). Nach dieser Wartezeit stellt sie die Mahlscheiben sofort nach (getestet am 13.12.2026).
- Xenia und die Sync Scale schließen sich an der Mühle aus („Enable Cloud Device“ muss aus sein).
- Getestet am 13.12.2026 mit Acaia (Timer-Start): Mühle übernahm 24,1 g / 38 s bei Ziel 24 g / 22 s und stellte gröber.
- Die Waage braucht eine stabile Bluetooth-Verbindung zu Home Assistant (ggf. über einen Bluetooth-Proxy in der Nähe).
- Protokoll nach [ressl/mahlkoenig-e64-ws](https://github.com/ressl/mahlkoenig-e64-ws) (MIT) und [gbs-anywhere](https://github.com/Skamba/gbs-anywhere).

## Mahlkönig-Cloud (optional, nur lesend)

Wer die Rezepte in der App **Mahlkönig Sync** verwaltet, kann zusätzlich die Cloud anbinden: *Konfigurieren → Mahlkönig-Cloud*, E-Mail-Adresse und Passwort des Sync-Kontos eingeben. Die Integration sucht die Mühle im Konto anhand der Seriennummer und liest dann alle 30 Minuten

- die Rezepte im Konto und
- welches Rezept auf welchem Platz der Mühle liegt.

Der Sensor **Cloud-Rezepte** zeigt die Zahl der belegten Plätze; Namen, Bohne, Dosis, Out, Extraktionszeit und Mahlgrad je Platz stehen in den Attributen (`slots`). Die Cloud zählt Plätze ab 0; der Sensor zeigt sie wie das Display ab 1.

- **Nur lesend:** Der Cloud-Client kennt ausschließlich Lese-Endpunkte und verweigert alle anderen (`cloud.py`, `READ_PATHS`). An der Mühle und in der Cloud wird nichts verändert.
- **Unabhängig vom lokalen Teil:** Ist die Cloud nicht erreichbar oder lehnt sie die Anmeldung ab, wird nur der Cloud-Sensor unavailable (bei abgelehnter Anmeldung mit Hinweis in den Reparaturen). Mahlungen, Shots und Statistik laufen lokal weiter.
- **Inoffiziell:** Mahlkönig dokumentiert die Cloud-Schnittstelle nicht; sie kann sich jederzeit ändern. Endpunkte und Feldnamen stammen aus [ressl/mahlkoenig-e64-ws](https://github.com/ressl/mahlkoenig-e64-ws) (MIT). Der Diagnose-Export enthält die Feldnamen, die die Cloud tatsächlich liefert (keine Werte, keine Kontodaten) – hilfreich, falls etwas nicht passt.
- **Abschalten:** E-Mail-Adresse leer lassen und speichern.

## Sicherheit

- **Besitzer-Passwort setzen.** Die Datenbank der Mühle enthält u. a. das **WLAN-Passwort im Klartext**. Ohne Besitzer-Passwort kann jedes Gerät im Heimnetz sie herunterladen. Mahlen bleibt mit Passwort möglich; geschützt sind Einstellungen und Web-Oberfläche.
- **Achtung, Admin-Recht:** Das Besitzer-Passwort erlaubt über die Web-Oberfläche auch WLAN-Änderungen und Firmware-Uploads. Home Assistant speichert es (wie alle Integrationen) in `.storage` und in Backups – Backups daher verschlüsselt lassen.
- **Zertifikat-Pinning:** Das selbstsignierte Zertifikat der Mühle wird bei der Einrichtung gespeichert (SHA-256); danach werden nur Verbindungen mit genau diesem Zertifikat akzeptiert. Ändert es sich (z. B. nach Firmware-Update oder Werksreset), pausiert die Integration und meldet ein Problem in den Reparaturen. Mit *Neu konfigurieren* wird das neue Zertifikat übernommen. Ein Wechsel der IP-Adresse ändert daran nichts.
- **Datensparsam:** Aus der Tabelle `settings` werden nur fest definierte, unkritische Werte gelesen. Die Datenbank wird nie auf die Festplatte geschrieben, nie geloggt und ist nicht im Diagnose-Export enthalten. Downloads sind auf 20 MB begrenzt.
- **Cloud-Zugangsdaten** (optional) liegen wie das Besitzer-Passwort im Config-Entry von Home Assistant und gehen nur an `sync.mahlkoenig.com`.
- **Firmware-Updates:** Ändert sich das Datenbankschema, meldet die Integration das in den Reparaturen (unbekannte Version = Warnung, fehlende Tabellen/Spalten = Fehler).

## Fehlersuche

- **„Keine Verbindung zur Mühle“:** Ist die Mühle eingeschaltet und im WLAN (Display)? Stimmt die Adresse? Den genauen Grund schreibt die Integration als Warnung ins Protokoll (*Einstellungen → System → Protokolle*, Suche „mahlkoenig“).
- **„Anmeldung abgelehnt“:** Besitzer-Passwort prüfen; ohne gesetztes Passwort das Feld leer lassen.
- **Mühle erscheint nicht als „Entdeckt“:** Mühle aus- und wieder einschalten oder manuell einrichten.
- **Bezüge an der Kaffeemaschine werden nicht erkannt:** Verlauf des Leistungssensors ansehen und Schwellwert oder Mindestdauer unter *Konfigurieren → Auslöser für den Datenabruf* anpassen; „Letzter Datenabruf“ zeigt, ob ein Abruf stattfand. Den fehlenden Shot holt sofort die Taste **„Daten jetzt abrufen“**.

## Technik

1. `GET /login.php` → Session-Cookie
2. `POST /login.php` (`password=…`) → 302 auf `/index.php`
3. `POST /rest_api/check_session` → `session_valid`
4. `GET /rest_api/download_database` → SQLite-Datei (WAL-Modus)

Die Session wird wiederverwendet; neu angemeldet wird nur, wenn sie abgelaufen ist. Das Zertifikat für das Pinning wird bei der Einrichtung über eine eigene TLS-Verbindung gelesen. Die Erkennung nutzt die DHCP-Namen `mahlkoenig*` und `hemrohsg*`; eindeutige Kennung ist die Seriennummer von der Service-Seite, bis zur Anmeldung die MAC-Adresse.

## Entwicklung

```bash
pip install ruff pytest aiohttp
ruff check . && ruff format --check . && pytest
```

Die Tests nutzen eine synthetische Datenbank (`tests/fixture_db.py`) mit dem echten Schema. **Niemals echte Datenbank-Exporte committen** – sie enthalten das WLAN-Passwort (`*.db` ist in `.gitignore`). Die Bezugserkennung (`detector.py`) ist ohne Home Assistant testbar (`tests/test_detector.py`).

## Lizenz und Marken

Der Code steht unter der [MIT-Lizenz](LICENSE). Der Cloud-Client (`cloud.py`) basiert auf [ressl/mahlkoenig-e64-ws](https://github.com/ressl/mahlkoenig-e64-ws) (MIT, © 2026 Robert Ressl); Lizenztext in [THIRD_PARTY_NOTICES.md](custom_components/mahlkoenig_e64_local/THIRD_PARTY_NOTICES.md). „Mahlkönig“ ist eine Marke der Hemro Group; dieses Projekt ist weder mit Mahlkönig noch mit Hemro verbunden oder von ihnen unterstützt. Das Icon ist eine eigene, neutrale Darstellung (`custom_components/mahlkoenig_e64_local/brand/`, mit Variante für das dunkle Design), erzeugt mit `tools/draw_icons.py`.
