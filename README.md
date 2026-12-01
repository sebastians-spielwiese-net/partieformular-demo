# Partieformular → PGN (partieformular-demo)

Interaktive Streamlit-Demo der [Sebastians Spielwiese](https://sebastians-spielwiese.net/) (Schach-Linie, Demo C). Du lädst ein **Foto oder einen Scan** eines Turnier-Partieformulars hoch, schwärzt im Browser die Namen,
und die App macht den Rest von selbst: Sie **findet das Raster**, **liest jede Zelle**, sucht die **wahrscheinlichste Partie, in der jeder Zug regelkonform ist**, **prüft jeden Zug gegen die Schachregeln**,
markiert **unklare Stellen**, begründet **Regelverstöße** und erzeugt ein **PGN** für die Datenbank.
Nacharbeit ist ausdrücklich vorgesehen: Jede Entscheidung steht als Text in der Zelle, nicht in einem versteckten Zustand. Handschrift liest die App nur teilweise richtig (Zahlen unten).

Live: [spielwiese-partieformular-demo.streamlit.app](https://spielwiese-partieformular-demo.streamlit.app/)

Lauffähig mit: `streamlit run app.py`

## Was die Demo zeigt

* **Foto:** Die Auswahl erscheint erst nach einer Bestätigung zum Datenschutz. Die Datei wird nur im Browser gelesen, Namen schwärzt Du dort; danach läuft alles automatisch (Raster, Zellen lesen, Partie suchen). Kopfdaten für das PGN sind optional.
* **Prüfung:** Jede Zelle bekommt einen Status: in Ordnung, bereinigt (genau ein Zug passt, die Schreibweise wurde geglättet), unklar, Regelverstoß oder nicht prüfbar (hinter einem Regelverstoß).
  Dazu eine Meldung zu jedem Fund, eine Tabelle mit Farben und, bei jeder Problemstelle, das Brett vor dem Zug mit den Kandidaten als Pfeilen.
* **Markieren und weitersuchen:** Unsichere Zellen stehen mit „⚠ unsicher“ oder „✗ passt schlecht“ in der Prüfung, ein Hinweis nennt die erste Zelle zum Prüfen. Korrigierte Zellen gelten als bestätigt, die Suche läuft ab dort neu.
* **Unsichere Züge prüfen:** Die App zeigt einen markierten Zug nach dem anderen mit Stellung, Zellbild und Zügen zum Anklicken. Bestätigst Du den eingetragenen Zug, geht es ohne neue Suche weiter (Abschnitt „Foto lesen“).
* **Zwei Formulare (optional):** Wer auch das Blatt des Gegners hat, kann es dazunehmen; die App liest beide zusammen und gleicht fehlende oder doppelte Zeilen selbst aus.
* **Fehler auf dem Formular:** Eine einzelne leere Zelle überbrückt die App. Einen vergessenen oder doppelt notierten Zug meldest Du mit einem Knopf; jede solche Änderung lässt sich zurücknehmen.
* **Nacharbeit:** Vorschläge übernehmen (der Zug wird in der Schreibweise des Formulars in die Zelle geschrieben, auf einem deutschen Formular also mit S, L, T, D), die Zelle selbst ändern, einen legalen Zug aus der Liste wählen, bei einem Zug nach dem Ende die Zellen leeren.
  Die gelesenen Züge stehen in einer Tabelle, die Du direkt ändern kannst; die Prüfung läuft sofort neu.
* **PGN:** sieben Pflichtzeilen in Standardreihenfolge, Zugnummern, Zeilen bis 80 Zeichen, Bewertungszeichen als NAG. Ist alles geklärt: das PGN. Sonst die Wahl zwischen einem Teil-PGN (nur gesicherte Züge) und einem vorläufigen PGN (gewählte Vorschläge, unklare Stellen als Kommentar).
* Unter „Erweitert“ lässt sich das Raster von Hand einstellen und neu lesen. Beispielformulare, Texteingabe und das Nachspielen gibt es nicht mehr; die Beispiele (Tabelle unten) sind die Testfälle der Prüfung.

## Wie die App eine Zelle liest und entscheidet

1. **Lesen** (`pf_notation.py`): deutsche und englische Figurenbuchstaben, ausführliche Schreibweise (`e2-e4`), Schlagzeichen `x` und `:`, Rochade mit Nullen oder O, Umwandlung mit und ohne `=`, Schach- und Mattzeichen, Bewertungszeichen, Figurensymbole, Zugnummer im Feld, Ergebnis in einer Zelle. Ein `?` mitten im Zug ist ein unleserliches Zeichen (`S?3`, `Sf?`, `?`).
2. **Abgleichen** (`pf_pruefung.py`): Alle legalen Züge der Stellung, die zu den lesbaren Zeichen passen. Zuerst streng (das Schlagzeichen stimmt), sonst ohne Rücksicht auf das Schlagzeichen (Hinweis).
3. **Entscheiden:**
   * genau ein Zug: in Ordnung oder bereinigt;
   * mehrere Züge, fehlende Umwandlungsfigur, unleserliches Zeichen, leere Zelle zwischen Zügen: **unklar**. Die App spielt für jeden Kandidaten den **Rest der Partie** nach und zählt, wie viele Folgezellen danach noch eindeutig und legal sind (ein abgeschriebenes Schach- oder Mattzeichen muss stimmen). Der Kandidat mit der längsten Fortsetzung wird vorläufig gewählt; ein Gleichstand wird als Gleichstand gemeldet;
   * kein Zug passt: **Regelverstoß** mit Begründung (gefesselt, Weg versperrt, Zug gehört dem Gegner, Rochaderecht verfallen, kein Schlag möglich und so weiter), ähnliche legale Züge (höchstens eine Abweichung in Figur, Ziellinie, Zielreihe oder angegebenem Ausgangsfeld) und eine Suche nach einer **früheren Ursache** in den zehn Halbzügen davor (zwei Abweichungen erlaubt).
4. **Partieende:** Nach Matt, Patt oder wenn kein Matt mehr möglich ist, darf kein Zug folgen. Fünfmal dieselbe Stellung und 75 Züge ohne Bauernzug und Schlag beenden die Partie nach FIDE-Regeln von selbst; die App warnt dann.
5. **Ergebnis:** Matt, Patt und das Ergebnis im Kopf müssen zusammenpassen; Aufgabe, Zeit oder Vereinbarung sind aus den Zügen nicht prüfbar und werden nur vermerkt.

Die **Schachregeln sind ein eigener, kleiner Zuggenerator** (`pf_brett.py`, nur Standardbibliothek). python-chess (GPL) wird nur in den Tests und der Messung benutzt, nicht in der App.

## Testfälle der Prüfung (frühere Beispielformulare)

Der Fall, den jedes Beispiel zeigt, und was die Prüfung daraus macht (Zählung aller Halbzüge; `tests/test_beispiele.py` und `tests/test_claims.py` rechnen es bei jedem Lauf neu):

| Beispiel | Fall | Halbzüge | ok | bereinigt | unklar | Regelverstoß | nicht prüfbar |
|---|---|---|---|---|---|---|---|
| Saubere Partie | Opernpartie (Morphy, Paris 1858) in deutscher Schreibweise, alles in Ordnung | 33 | 33 | 0 | 0 | 0 | 0 |
| Unscharf geschrieben | dieselbe Partie mit `e2-e4`, `d:e5`, fehlendem x und +, und `Sd7` bei zwei Springern | 33 | 24 | 8 | 1 | 0 | 0 |
| Unleserliches Zeichen | Légals Mattfalle mit `Lg?`, `L?7+` und einem ganz unleserlichen 4. Zug von Schwarz | 13 | 10 | 0 | 3 | 0 | 0 |
| Regelverstoß | 3. Zug von Schwarz lässt den König im Schach | 6 | 5 | 0 | 0 | 1 | 0 |
| Fehler früher | `0-0` statt `0-0-0` im 12. Zug, der Verstoß zeigt sich erst im 13. | 33 | 24 | 0 | 0 | 1 | 8 |
| Zug nach dem Matt | nach dem Matt von Schwarz steht noch ein Zug | 5 | 4 | 0 | 0 | 1 | 0 |

## Befunde (alle Zahlen: diese Messung, siehe unten)

**Wie gut löst die App Unklarheiten auf?** `tools/messung.py` nimmt 300 Zufallspartien (Zufalls-Seeds 0 bis 299, mindestens 24 Halbzüge, python-chess würfelt legale Züge, Bauernzüge bevorzugt), stört **je Partie eine Stelle** und vergleicht mit dem wahren Zug.
Die Tabellen und `data/messung.json` entstehen aus demselben Lauf; `tests/test_claims.py` liest die Tabellen aus der Datei neu und sucht sie zeilenweise hier.

*Drei Störungen, die „unklar“ ergeben:*

| Störung | Versuche | als unklar erkannt | Spitze ohne Gleichstand | davon: erster Kandidat ist der wahre Zug | Gleichstand an der Spitze | Kandidaten im Gleichstand (Mittel) | wahrer Zug unter den Kandidaten |
|---|---|---|---|---|---|---|---|
| Zusatz weggelassen (`Nbd7` → `Nd7`) | 173 | 173 | 134 (77,5 %) | 134 von 134 | 39 (22,5 %) | 2,0 | 173 (100,0 %) |
| ein Zeichen durch `?` ersetzt | 299 | 299 | 271 (90,6 %) | 271 von 271 | 28 (9,4 %) | 2,4 | 299 (100,0 %) |
| Zelle leer gelassen | 300 | 300 | 177 (59,0 %) | 177 von 177 | 123 (41,0 %) | 5,0 | 283 (94,3 %) |

*Heißt:* Wenn die Fortsetzung einen Kandidaten klar vorn sieht, war er in diesen Messungen jedes Mal der wahre Zug. Bei einem Gleichstand entscheiden die Regeln allein nichts, und das sagt die App.
Voraussetzung: **eine einzige Störung** je Partie und sonst eine regelkonforme Abschrift. Bei einer leeren Zelle zeigt die App höchstens acht Kandidaten; in den 17 Fällen ohne den wahren Zug standen mehr als acht zur Wahl. Für das „?“-Zeichen entfallen 175 der 299 Fälle auf genau einen passenden Zug (Zeile „eindeutig“ der Messung).

*Regelverstöße:*

| Störung | Versuche | erkannt | Anmerkung |
|---|---|---|---|
| erfundene Figur-Feld-Angabe, die nicht geht | 300 | 300 (100,0 %) als Regelverstoß | alle 462 Vorschläge sind legale Züge |
| Ziellinie eines wahren Zugs um eins verschoben | 162 | 133 (82,1 %) als Regelverstoß | in allen 133 steht der wahre Zug unter den Vorschlägen; in den übrigen 29 war der verschobene Zug selbst legal und ist nicht erkennbar |
| früherer Zug durch einen anderen legalen Zug derselben Figurenart ersetzt | 278 | 241 (86,7 %) später als Regelverstoß, davon 184 (76,3 %) höchstens 10 Halbzüge nach der Ursache | in 168 dieser 184 (91,3 %) nennt die App die frühere Zelle mit dem wahren Zug |

Die Rückwärtssuche sieht nur zehn Halbzüge zurück; 57 der 241 Verstöße zeigten sich später und werden nur als Verstoß gemeldet, ohne die frühere Ursache. Das ist eine Grenze der Demo, kein Fehler der Messung.

**Wie gut sind die Schachregeln selbst?** Der Zuggenerator zählt die bekannten Perft-Werte (Zahl der Stellungen nach n Halbzügen aus sechs Standardstellungen; die Werte sind die veröffentlichten Referenzwerte, nicht python-chess):

| Stellung | Tiefe 1 | Tiefe 2 | Tiefe 3 |
|---|---|---|---|
| Grundstellung | 20 | 400 | 8.902 |
| Kiwipete | 48 | 2.039 | 97.862 |
| Stellung 3 | 14 | 191 | 2.812 |
| Stellung 4 | 6 | 264 | 9.467 |
| Stellung 5 | 44 | 1.486 | 62.379 |
| Stellung 6 | 46 | 2.079 | 89.890 |

Dazu in den Tests (`tests/test_brett.py`, `tests/test_pruefung.py`), gegen python-chess: Zuglisten, SAN, FEN, Schach, Matt, Patt, zu wenig Material und Stellungswiederholung in Zufallspartien; für jede Figur und jedes Feld, ob ein legaler Zug passt; Rochade und en passant an ausgewählten Stellungen;
Partien in deutscher und englischer Schreibweise werden ohne Befund gelesen und das PGN liest python-chess ohne Fehler zurück.

## Foto lesen (Gerüst)

Nach dem Übernehmen des Fotos findet die App das Raster des Formulars selbst, ein Erkenner liest jede beschriebene Zelle, und eine Strahlsuche setzt daraus die Partie zusammen. Das Raster lässt sich unter „Erweitert“ von Hand nachstellen (Ausschnitt, Drehung, Zeilen, Blöcke, Spaltenbreiten).
**Datenschutz beim Foto:** Die Foto-Auswahl erscheint erst, wenn Du bestätigst, dass Du die Namen schwärzt oder die Spieler einverstanden sind. Die Datei wird nur in Deinem Browser gelesen (Komponente `pf_schwaerzen.py` mit `pf_schwaerzen_frontend/index.html`, reines HTML und JavaScript): Du ziehst schwarze Rechtecke über Namen und kannst die obere Zone schwärzen. Erst nach „Übernehmen“ geht ein **neu gezeichnetes JPEG** (ohne Dateiname und Aufnahmedaten, längste Seite höchstens 2200 Pixel) an den Server, auf dem die App läuft (öffentliche Fassung: Streamlit Community Cloud). Dort liegt es nur für die Sitzung im Arbeitsspeicher (`st.session_state`, kein sitzungsübergreifender Cache; `tests/test_app.py` prüft das). Die App speichert es nicht und gibt es nicht weiter. Ob alle Namen geschwärzt sind, kann die App nicht erkennen: Das prüfst Du selbst. Die Pixel des gesendeten Bildes wurden im Browser nachgemessen (obere Zone und Markierungen schwarz, der Rest unverändert); `tests/test_schwaerzen.py` prüft den Wert der Komponente und dass die Frontend-Datei nichts nach außen sendet. Für den Betrieb der Plattform gilt deren Datenschutzerklärung.

**Formulare ohne senkrechte Linien** (`pf_vorlage.py`, nur numpy und Pillow): Viele Ligaformulare haben keine Tabellenränder, sondern nur eine gedruckte Linie unter jeder Zelle, und drei Blöcke zu je 20 Zügen füllen die Seite.
Der Finder über senkrechte Linien (Hough-Verfahren) scheitert dort. Dieses Modul richtet das Bild gerade und bringt es auf eine feste Breite. Ist das Foto seitlich gekippt, laufen die Zeilenlinien fächerförmig zusammen, und Drehen reicht nicht. Dann misst das Modul die Neigung der Linien in der Bildmitte und ihren Unterschied zwischen oben und unten (`schaetze_faecher`) und entzerrt die Perspektive so, dass alle Linien waagerecht liegen (`faecher_ecken`); das gilt ab einem Unterschied von 0,01, wenn die Zeilen dadurch um den Faktor 1,1 schärfer werden und die Zugnummern die Zeilen bestätigen. Aus den waagerechten Linien kommen der ungefähre Zeilenabstand, die Spalten (rechte Enden der Linienstücke; Weiß und Schwarz liegen eine Zellenbreite auseinander) und die genaue Grenze jeder Zeile.
**Wie viele Zeilen es sind, sagen die gedruckten Zugnummern** links neben jedem Block. Die App liest sie nicht, sie zählt eine gleichmäßige Reihe kleiner, gleich hoher Zeichengruppen; bei mehreren Blöcken müssen mindestens zwei übereinstimmen. Fehlt eine erwartete Linie, gilt der Ort, den die Nummer vorgibt.
Allein aus den Linien ging das schief: Kopflinien können denselben Abstand haben wie die Tabellenzeilen, und eine Zeilenlinie mit wenigen erkannten Stücken sah wie eine Kopflinie aus. Finden sich keine übereinstimmenden Nummern, gilt die Linienfolge, und die App sagt das. Bestätigen die Nummern die Zeilen, hat dieses Raster Vorrang vor der Suche nach senkrechten Linien; auf den 206 Blättern des Datensatzes HCS bestätigen sie in keinem Fall, und das Raster ist dort dasselbe wie ohne diesen Schritt.
Ein Formular, bei dem die Nummern fehlen oder verdeckt sind (auch durch eine zu hohe Schwärzung), braucht die Kontrolle in der Vorschau. Gezählt wird nur, nicht gelesen: Fehlt in allen Blöcken dieselbe erste Nummer, merkt die App das nicht.

**Zuschnitt beim Linienformular** (`pf_raster.zellen`): Die Schrift beginnt oft links vor der Linie, deshalb reicht die Zelle für Weiß um 8 % ihrer Breite nach links, und Schwarz wird links nicht beschnitten. Eine hochgestellte Restzeit hinter dem Zug („e4 90“) schneidet `ohne_hochgestellte_uhrzeit` ab: an der ersten Lücke, hinter der nur noch höher stehende Zeichen folgen. Klebt die Zeit ohne Lücke am Zug, bleibt sie stehen.
**Ob geschnitten wird, entscheidet das ganze Blatt** (`uhrzeiten_abschneiden`): nur wenn die Regel bei mindestens 40 % der beschriebenen Zellen etwas findet. Zelle für Zelle angewandt, schnitt sie an einem Blatt ohne Restzeiten 13 von 102 beschriebenen Zellen, darunter echte Züge („c3“ wurde „c“): In blasser Schrift reißen Striche, und die Lücke sieht aus wie der Abstand vor einer Uhrzeit. An dem Blatt mit Restzeiten waren es 73 von 101.

**Drei Fassungen je Zelle** (`pf_raster.zellvarianten`, nur Linienformular): wie oben, mit um 8 % breiterem rechten Rand (Schrift läuft oft über das Linienende hinaus) und ohne die gedruckte Linie (neben ihr verliert blasse Schrift beim Spreizen des Kontrasts). Der Leser mittelt die Wahrscheinlichkeiten; das ist etwa die dreifache Rechenarbeit für das Modell.

**Tempo ohne Verlust:** Das Modell bekommt mehrere Bilder auf einmal (`pf_erkenner.STAPEL`, zuerst bis zu 60, jetzt 30; siehe „Speicher“), und die Suche bewertet alle Züge eines Halbzugs in einem gemeinsamen CTC-Durchlauf (`pf_ctc.logwahrscheinlichkeiten`). Auf beiden Blättern unten waren Verteilungen, Entscheidungen und Nachsuche vor und nach diesem Umbau bitgleich. In 4 abwechselnden Messungen (zwei Blätter, je zweimal) war die erste Suche 49 bis 67 % kürzer. Die Lesezeit schwankte dabei wegen anderer Rechnungen auf demselben Rechner zu stark für eine Angabe; das Modell allein brauchte in einer Einzelmessung mit Stapeln rund 30 % weniger Zeit. In der Cloud ist nichts davon gemessen.

Beim Laden des Modells, und wenn sich vor einem Lesen daran etwas geändert hat, schreibt die App eine Zeile mit Uhrzeit ins Serverprotokoll: gemeldete und zugeteilte Rechenkerne, CPU- und Speichergrenze der Linux-Kontrollgruppe, Version von onnxruntime (`pf_erkenner.rechengrenzen`; keine Nutzerdaten). Sie dient dazu, Messungen zu Tempo und Speicher auf den Server zu beziehen.

**Threadzahl des Modells** (`pf_erkenner.threadzahl`, `data/messung_threads.json`): Darf ein Programm weniger Kerne nutzen, als ihm gemeldet werden, startet onnxruntime zu viele Rechenfäden, die sich gegenseitig ausbremsen.
In der öffentlichen Fassung wurden 16 gemeldete Kerne und 3072 MB Speichergrenze beobachtet, **die CPU-Grenze aber nicht einheitlich:** Die Protokollzeile eines seit etwa einem Tag laufenden Prozesses nannte 2 Kerne; beim ersten Laden wenige Minuten nach einem Neustart (1.12.2026) stand dort „keine“. Ob die Grenze erst später gesetzt wird oder vom Server abhängt, ist offen.
Deshalb prüft die App **vor jedem Lesen** neu. Ändert sich die passende Threadzahl, bekommt das Modell eine neue Rechensitzung (es bleibt ein Modell; scheitert das, bleibt die alte).
Steht dem Prozess höchstens die Hälfte der gemeldeten Kerne zu (CPU-Grenze der Linux-Kontrollgruppe oder zugeteilte Kerne), bekommt das Modell so viele Fäden, wie ihm zustehen; sonst bleibt es bei der Voreinstellung. Sekunden für das ganze Lesen des Handyfotos, Median (Spanne), in Docker:

| Umgebung | Läufe je Variante | Voreinstellung | nach der Regel |
|---|---|---|---|
| 2 Kerne Rechenzeit, 3 GB | 3 | 170,9 (105,5 bis 214,6) | 39,0 (37,7 bis 61,7) |
| auf 2 Kerne festgelegt | 2 | 82,9 (78,7 bis 87,1) | 40,6 (39,8 bis 41,5) |

Die Modellausgaben waren in allen Varianten bitgleich (102 von 102 Zellen). Ohne Grenze greift die Regel nicht, die Einstellung ist dort dieselbe wie vorher. Zusätzlich die Warteschleife der Rechenfäden abzuschalten, brachte nichts: Das Lesen war nicht schneller (42,3 s im Median), die Suche danach im Median langsamer (10,7 statt 5,4 s).
Die Zeiten schwankten stark (nebenher lief ein anderer Container). **Grenze, die erst nach dem Start kommt** (nachgestellt, ein Lauf: Container ohne Grenze gestartet, Modell geladen, dann bei laufendem Betrieb auf 2 Kerne begrenzt): Lesen ohne Grenze 26,7 s, danach mit der alten Sitzung 105,3 s, nach dem Nachprüfen 37,8 s; die Ausgaben aller drei Lesungen waren bitgleich (102 von 102 Zellen).
**In der Cloud selbst ist die Wirkung noch nicht gemessen.**

**Speicher** (`data/messung_speicher.json`, nur Summenzahlen): Mit 30 statt 60 Bildern je Durchlauf ist die Speicherspitze beim Lesen des Handyfotos unten (101 beschriebene Zellen) etwa halb so groß. Spitzenspeicher des ganzen Prozesses in MB, je der größere Wert aus zwei Läufen:

| Fall | Windows: 60 → 30 | Linux: 60 → 30 |
|---|---|---|
| ein Lesen | 1104 → 530 | 1136 → 565 |
| zwei Lesungen zugleich | 1495 → 729 | 1575 → 842 |
| dazu ein zweites Modellobjekt | 2441 → 1120 | 2584 → 1271 |

Die Modellausgabe blieb bei 102 von 102 Zellen bitgleich. Die Modellzeit allein lag mit 30 gegen 60 im Median je Runde unter Windows um 6 % höher (einzelne Runden −27 bis +13 %), unter Linux um 5 % (−5 bis +16 %) und in einem Container mit 2 Kernen um 9 % (−31 bis +20 %), jeweils in 7 Runden. Mit zusätzlich auf 2 begrenzter Threadzahl lagen beide im Median gleichauf (0 %; −12 bis +18 %, 5 Runden). Die Schwankung je Runde ist größer als diese Unterschiede; „ohne jeden Tempoverlust“ belegt das nicht. Gemessen auf einem Rechner mit 16 Kernen und in Docker (Python 3.12), nicht in der Cloud.

**Messung an zwei eigenen Blättern** (`data/messung_eigenes_foto.json`, nur Summenzahlen; Bilder und Züge sind nicht im Repository): dieselbe Partie mit 95 Halbzügen auf zwei Formularen mit drei Blöcken zu 20 Zeilen, einmal als Handyfoto (Kugelschreiber, hinter fast jedem Zug eine Restzeit), einmal als Scan (blasser Bleistift, ohne Restzeiten; der Scan des folgenden Abschnitts).
Beim Foto fand der frühere Stand an dieser Kopie 19 Zeilen je Block, und die Strahlsuche setzte 11 von 95 Halbzügen richtig. Mit allen 20 Zeilen, aber altem Zuschnitt, waren es 40, mit dem neuen Zuschnitt 84, mit den drei Fassungen 89; mit der Perspektiventzerrung, die auch bei diesem leicht gekippten Foto greift, sind es in der Originalgröße 84. Betrachtet man jede Zelle allein in der richtigen Stellung, steht der wahre Zug in 88 statt 71 von 95 Fällen auf Rang 1.
Jedes Blatt wurde in 6 Varianten gelesen (so wie es ist, in drei anderen Bildhöhen und um 1° nach beiden Seiten gedreht), vor und nach diesen Änderungen:

| Blatt, 6 Varianten | wahrer Zug in der Zelle auf Rang 1, vorher | nachher | Strahlsuche richtig, vorher | nachher |
|---|---|---|---|---|
| Foto | 2 bis 28 | 86 bis 90 | 0 bis 23 | 77 bis 90 |
| Scan | 67 bis 70, einmal 1 | 72 bis 76 | 34 bis 43, einmal 1 | 45 bis 63 |

„Einmal 1“: In einer Bildhöhe fand der frühere Stand beim Scan das Raster nicht. **Die Trefferzahl der Strahlsuche schwankt stark:** Eine andere Bildgröße oder Strahlbreite verschiebt sie um viele Züge, weil ein früher Fehler die folgenden mitzieht. Die Werte je Zelle sind stabiler.
**Diese Zahlen sind optimistisch:** Schwellen und Zellfassungen wurden an genau diesen zwei Blättern derselben Partie gewählt (unter anderem wurden 12 einzelne Bildaufbereitungen und 4 Mittelwerte daraus verglichen). Wie gut das auf anderen Formularen und Handschriften ist, ist nicht gemessen.

**Seitlich gekippte Aufnahmen** (jedes Blatt künstlich verzerrt, eine Seite um 4 oder 8 % kürzer, nach links und rechts: 4 Fassungen je Blatt):

| Blatt, 4 gekippte Fassungen | Strahlsuche richtig ohne Entzerrung | mit Entzerrung |
|---|---|---|
| Foto | 0 bis 1 | 85 bis 90 |
| Scan | 0 bis 0 | 41 bis 58 |

Ohne Entzerrung fand die App dort das Raster nicht. Gewölbte oder geknickte Blätter gleicht die Entzerrung nicht aus, und an echten gekippten Fotos ist sie nur an dem einen, leicht gekippten Handyfoto geprüft.
Die Zellbereinigung (Papierton abziehen, gedruckte Linien löschen, Schrift aufrichten, `pf_raster.bereinige_zelle`) ist eingebaut, aber aus: Sie verbesserte das Lesen mit dem jetzigen Modell nicht.

**Strahlsuche über die ganze Partie** (`pf_lesen.dekodiere`): Statt jede Zelle für sich zu lesen, bewertet die App Zugfolgen. Jede Hypothese ist eine legale Zugfolge, ihre Punktzahl ist die Summe der Logwahrscheinlichkeiten, mit denen das Bild jeder Zelle zum Zug passt,
und es bleiben die 100 besten Hypothesen je Halbzug. Ein falsch gelesener Zug, nach dem die Folgezellen nicht mehr passen, verliert so gegen den richtigen. Der **Strafdeckel** (12 in der Logwahrscheinlichkeit) begrenzt den Abzug für eine Zelle:
Kein Zug wird in einer Stellung um mehr als diesen Wert schlechter gewertet als der beste Zug dort, damit eine unleserliche Zelle die Partie nicht abbricht. Die Suche endet bei der ersten leeren Zelle, außer sie ist überbrückt (siehe „Fehler auf dem Formular“). Eine beendete Partie (Matt, Patt) bleibt im Rennen und zahlt für weitere Zellen nur, was die Zelle als leer unwahrscheinlich ist.

**Korrigieren und weitersuchen** (`pf_lesen.Dekodierer`): Du änderst eine falsch gelesene Zelle in der Tabelle und startest die Nachsuche. Die geänderten Zellen gelten als bestätigt: Dort zählen nur Züge, die zum Text passen (`pf_pruefung.passende`), und die Zelle kostet nichts.
Die Suche merkt sich die Strahlen aller Halbzüge und setzt bei der ersten geänderten Zelle neu an; die legalen Züge je Stellung und die Bildwerte je Zug werden ebenfalls gemerkt. Ein richtiger Zug macht oft die Zellen dahinter eindeutig.
Der Strahl hat 100 statt 300 Hypothesen, das ist schneller. Mehr Breite hilft am Scan unten nicht: Mit 50, 100 und 300 Hypothesen sind 68, 65 und 52 Halbzüge richtig. Die höhere Punktzahl einer breiteren Suche gehört dort nicht zur richtigeren Partie.

**Wie üblich ist der Zug?** (`pf_plausibel`, `data/messung_plausibilitaet.json`): Bild und Regeln lassen oft mehrere Züge offen. Die Punktzahl einer Hypothese enthält deshalb zusätzlich je Halbzug 0,5 mal log P(Zug | Stellung). Diese Wahrscheinlichkeit kommt aus einem linearen Modell mit 840 Merkmalen (Figur, Schlagen, Abtauschbilanz, hängende Figuren, Schach, Felder); es ist keine Engine und rechnet keine Züge voraus.
Gelernt ist es aus 3500 Lichess-Partien vom Oktober 2026 (Lichess-Datenbank, CC0; beide Spieler 1300 bis 2100, Grundbedenkzeit ab 10 Minuten). An 400 getrennten Partien stand der gespielte Zug in 37,9 % der Stellungen auf Rang 1 und in 65,1 % unter den ersten drei (`data/zugplausibilitaet.json`; `tools/plausibel_lernen.py` erzeugt die Gewichte neu). Die App rechnet die Merkmale mit eigenem Schachcode, `tests/test_oracle_plausibel.py` rechnet sie mit python-chess nach.
**Alle anderen Suchzahlen dieser README stammen aus Messungen ohne diese Bewertung.** Mit Gewicht 0 liefert die Suche an 12 gespeicherten Lesungen dieselben Züge und Anteile wie unmittelbar vor dem Einbau.

| Messung (gleicher Code) | ohne | mit |
|---|---|---|
| 27 fremde Blätter (HCS), richtig von 591 Halbzügen | 545 | 557 |
| Handyfoto, 6 Bildvarianten, richtig von 95: Mittel (Spanne) | 84,5 (77 bis 90) | 91,8 (85 bis 95) |
| Scan, 6 Bildvarianten, richtig von 95: Mittel (Spanne) | 53,7 (45 bis 63) | 65,8 (51 bis 90) |
| eigene Blätter, 12 Läufe: falsche Halbzüge | 311 | 194 |
| davon ohne Markierung | 23 | 12 |
| Prüfkarte, 4 Läufe: Klicks / davon „anderer Zug“ | 211 / 38 | 203 / 9 |

Von den 12 Läufen an den eigenen Blättern wurden 10 besser, 1 blieb gleich, 1 wurde schlechter. Alle durchgespielten Läufe der Prüfkarte (stets mit der richtigen Antwort) endeten fehlerfrei, mit Bewertung mit 11 statt 40 Nachsuchen. Die Zeilen „ohne Markierung“ und „Prüfkarte“ sind noch mit der früheren Markierungsregel gemessen (die jetzige steht unter „Markierung unsicherer Zellen“).

**Grenzen:** Das Gewicht 0,5 wurde an den 27 fremden Blättern gewählt (555 richtig bei 0,25 und 0,75, 550 bei 1,0); der Gewinn dort ist deshalb eher zu hoch geschätzt. Die fremden Blätter sind nur die regelkonformen Anfänge, gelesen von einem Vergleichsmodell, das ohne sie trainiert wurde. Die eigenen Blätter sind zwei Formulare derselben Partie; an anderen Schreibern ist die Bewertung mit dem Modell der App nicht gemessen. Ein ungewöhnlicher Zug oder grober Fehler hat es jetzt schwerer, wenn er undeutlich geschrieben ist.

**Preis:** Die erste Suche dauerte etwa doppelt so lang: beim Foto 10,3 statt 5,8 s, beim Scan 12,9 statt 6,1 s (Windows, 16 Kerne, Median aus 3 abwechselnden Läufen; Auslastung nach dem Lauf 26 %). Je Sitzung behält die Suche rund 11 MB mehr (Foto 93 statt 82 MB, Scan 98 statt 87 MB). Die Suche bewertet nur die Züge von Hypothesen, die noch unter die besten 100 kommen können; an den 12 gespeicherten Lesungen war das Ergebnis in allen Suchschritten dasselbe wie bei vollständiger Bewertung. In der Cloud ist nichts davon gemessen.

**Markierung unsicherer Zellen:** Markiert ist ein Halbzug, wenn die Suche ihn in weniger als 99 % ihrer Hypothesen hat, **oder** wenn er nach dem Zellbild allein (**Zellanteil**: Anteil unter allen legalen Zügen der Stellung) **und auch** nach Bild und Zugbewertung zusammen unter 70 % liegt.
Ein Halbzug ohne Eintrag ist markiert, sobald es mehr als einen legalen Zug gibt. Passt der Zug schlecht zum Bild (**Passung**: log-Wahrscheinlichkeit des Zugs minus die des wahrscheinlichsten Zeichenpfads, unter −3), steht bei einem markierten Zug „✗ passt schlecht“, sonst „⚠ unsicher“. „Datenbanktauglich“ erscheint nur, wenn nichts markiert ist.
Früher reichte ein Zellanteil unter 95 % oder ein Anteil in der Suche unter 80 %. Die neue Regel ist **für die Prüfkarte gemacht** (`data/messung_markierung.json`):

| Messung (beide Regeln mit Zugbewertung) | früher | jetzt |
|---|---|---|
| Prüfkarte durchgespielt, eigene Blätter (12 Läufe): Klicks | 594 | 315 |
| davon „anderer Zug“ | 33 | 34 |
| Nachsuchen | 39 | 45 |
| Prüfkarte, 27 fremde Blätter: Klicks | 184 | 128 |
| nach vergessenem Zug und Reparatur (12 Fälle): Klicks | 618 | 330 |
| nach doppeltem Zug und Reparatur (12 Fälle): Klicks | 609 | 315 |
| **vor** dem Durcharbeiten, eigene Blätter: markierte Halbzüge | 644 | 361 |
| **vor** dem Durcharbeiten: falsche Halbzüge ohne Markierung (von 194 falschen) | 12 | 49 |

In allen durchgespielten Läufen endete die Partie mit beiden Regeln vollständig richtig (12 eigene, 27 fremde, 24 Reparaturfälle). Weil die Suche nach abweichenden Antworten neu rechnet, verschwinden dabei auch unmarkierte Fehler. **Der Preis steht in den letzten zwei Zeilen:** Wer die Karte nicht zu Ende durcharbeitet, bekommt für deutlich mehr falsche Züge keine Warnung; die App sagt das. Dass am Ende nichts falsch bleibt, ist nicht garantiert, und eine falsche Antwort ist nicht nachgestellt.

**Grenzen:** Die Schwellen sind nur an den fremden Blättern gewählt (dort bleiben vorher und jetzt 9 falsche Halbzüge unmarkiert); ihre Zahlen dort sind kein unabhängiger Test. Unter fünf durchgespielten Regeln wurde die mit den wenigsten Klicks an den eigenen Blättern genommen, und diese zeigen nur eine Partie. An den fremden Blättern war der erste falsche Halbzug in 6 von 7 Fällen markiert (früher in 7), an den eigenen in 10 von 10 Läufen mit Fehlern.
Die Zahlen der folgenden Abschnitte zu Prüfkarte, Reparatur, „Wo anfangen“ und zum eigenen Scan sind mit der früheren Regel gemessen.

**Unsichere Züge prüfen:** Solange Züge markiert sind, zeigt die App den ersten davon von oben: die Stellung davor, das Bild der Zelle und bis zu vier Züge zum Anklicken (der eingetragene zuerst, dann die nächstbesten nach Bild und Suche), dazu eine Liste aller legalen Züge. **Bestätigst Du den eingetragenen Zug, sucht die App nicht neu,** sondern merkt sich die Bestätigung. Gesucht wird erst wieder, wenn Du einen anderen Zug wählst, die Tabelle änderst oder kein markierter Zug mehr offen ist; dann zählen alle gesammelten Bestätigungen. Eine sofortige Suche nach jeder Bestätigung änderte vor diesem Umbau nur in 5 von 171 Fällen an anderen Zügen etwas. Beim Durchspielen derselben vier Varianten war die Rechenzeit der Nachsuchen gesammelt 63 bis 85 % kürzer (je ein Lauf auf einem mitbenutzten Rechner). Auch ohne Suche baut Streamlit die Seite bei jedem Klick neu auf; die Raster-Vorschau wird dabei nur noch neu gezeichnet, wenn sich Foto oder Raster ändern. Durchgespielt mit der richtigen Antwort bei jedem Klick (`data/messung_eigenes_foto.json`) war die Partie am Ende jedes Mal vollständig richtig:

| Variante | Klicks | davon „der eingetragene Zug stimmt“ | richtiger Zug auf einem der Knöpfe | Suchläufe statt einer je Klick |
|---|---|---|---|---|
| Foto, Originalgröße | 31 | 24 | 30 von 31 | 31 auf 8 |
| Foto, um 1° gedreht | 39 | 37 | 39 von 39 | 39 auf 3 |
| Scan, Originalgröße | 69 | 56 | 65 von 69 | 69 auf 13 |
| Scan, andere Bildhöhe | 72 | 56 | 68 von 72 | 72 auf 16 |

Dass am Ende nichts falsch bleibt, ist an diesen vier Läufen gemessen, nicht garantiert: Ein falscher Zug ohne Markierung kann stehen bleiben, und die App sagt das.

**Fehler auf dem Formular** (`pf_lesen.ueberbruecke`, `mit_freier_zelle`, `ohne_zelle`): Die Suche ordnet jeder Zelle einen Halbzug zu. Vorher beendete eine leere Zelle die Partie, und hinter einem vergessenen oder doppelt notierten Zug war fast alles falsch.
* **Eine einzelne leere Zelle** zwischen beschriebenen wird überbrückt, wenn mindestens zwei beschriebene folgen: Dort ist jeder legale Zug ohne Abzug möglich. Zwei oder mehr leere Zellen bleiben das Ende; auf den zwei eigenen Blättern folgen auf den letzten Zug drei leere Zellen und danach wieder Beschriebenes.
* **Zwei Knöpfe** in der Prüfkarte und unter ihr für jede Stelle: „Hier fehlt ein Zug“ fügt davor einen Halbzug ein, „Diese Zelle streichen“ nimmt die Zelle heraus. Alles dahinter rückt mit, auch die Zellbilder; Bestätigungen ab der Stelle gelten nicht mehr. Die Zwischenstände der Suche davor werden übernommen (das Ergebnis ist dasselbe wie bei einer Suche von vorn). Jede Änderung lässt sich zurücknehmen.
* **Ein Halbzug ohne Eintrag** steht in der Spalte „Bild“ als „○ kein Eintrag“ und wird wie jeder unsichere Zug zur Prüfung vorgelegt. Die Suche rät ihn oft falsch: In 32 nachgestellten Fällen (4 Varianten, 8 Stellen) traf sie den fehlenden Zug selbst in 10. Die Karte zeigt dann manchmal nur einen Vorschlag, die Liste aller legalen Züge steht darunter. Zehnmal so viele Hypothesen an dieser Stelle brachten zusammen nur 4 richtige Halbzüge mehr (2125 statt 2121).

Nachgestellt an den gespeicherten Lesungen der zwei eigenen Blätter (12 Fälle je Art: 4 Varianten, Fehler bei Halbzug 21, 41 oder 61), **repariert an der richtigen Stelle**; richtige Halbzüge von 95, ohne Fehler 45 bis 90:

| Fehler auf dem Formular | ohne Reparatur | mit dem Knopf, direkt danach |
|---|---|---|
| Zug vergessen | 18 bis 55 | 43 bis 90 |
| Zug doppelt notiert | 20 bis 57 | 45 bis 90 |

Nach dem Streichen war es in 12 von 12 Fällen genau so gut wie ohne Fehler. Nach dem Einfügen war es das nur in 6 Fällen oder besser, sonst fehlten bis zu 19 richtige Halbzüge. Ging es danach mit der Prüfkarte und stets richtiger Antwort weiter, war die Partie in allen 12 Fällen am Ende vollständig richtig (31 bis 73 Klicks). Eine überbrückte leere Zelle an derselben Stelle ergab dieselben Zahlen wie das Einfügen.
**Grenzen:** Die Stelle muss der Mensch finden; die App erkennt von selbst nicht, dass ein Zug fehlt oder doppelt steht. Die Fehler sind künstlich nachgestellt, kein echtes Blatt mit einem solchen Fehler ist gemessen. Ohne Fehler ändert sich nichts: Alle 12 gespeicherten Varianten ergaben dieselben Züge und Zellanteile wie vorher.

**Wo anfangen:** Spätere Fehler sind oft Folgen früherer, deshalb nennt die App immer die erste markierte Zelle. In den 12 Varianten der Tabelle oben war die erste falsche Zelle jedes Mal markiert; von zusammen 311 falschen Halbzügen waren 288 markiert, aber nur 288 der 672 markierten waren falsch. Eine frühere Fassung vermutete außerdem, ab welchem Zug ein früherer Fehler die Ursache ist, und riet, bei der ersten Zelle zu beginnen, die „schlecht passt“. Beides ist entfernt: Von den ausprobierten Regeln traf keine den ersten Fehler verlässlich, und beim Scan lag die erste schlecht passende Zelle in allen 6 Varianten hinter dem ersten Fehler.

**Messung an einem eigenen Scan** (`data/messung_eigener_scan.json`, nur Summenzahlen; Bild und Züge sind privat und nicht im Repository): ein Ligaformular mit 95 Halbzügen in Bleistift-Schreibschrift auf gelbem Papier, drei Blöcke zu 20 Zeilen ohne senkrechte Linien, das Modell hat solche Schrift nicht gesehen.
Die Zahlen sind mit dem jetzigen Stand gemessen, am Scan in seiner vorliegenden Form; wie sehr die Trefferzahl der Suche mit der Bildvariante schwankt, zeigt die Tabelle oben. Zum Vergleich: Vor den Zellfassungen waren 37 Halbzüge richtig, und es brauchte 25 Korrekturen.
Das Raster wird richtig gefunden. Der gierig gelesene Text stimmt in 14 von 95 Zellen (Schach- und Mattzeichen nicht gezählt); die Strahlsuche setzt 65 von 95 Halbzügen richtig (68 %), der erste Fehler liegt bei Halbzug 17.
Vor dem ersten Fehler ist kein Halbzug falsch (0), danach 30 von 79: ein Hinweis auf Folgefehler.
Die Zuversicht der Suche ist zu hoch: 84 Halbzüge haben mindestens 90 % Anteil unter den Hypothesen, aber nur 65 davon sind richtig. Mit den Bildmaßen: 74 Halbzüge sind als unsicher markiert, darunter 29 der 30 falschen (unmarkiert bleibt 1);
5 Halbzüge passen schlecht, 4 davon sind falsch. Bei so blasser Schrift sind auch viele richtige Zellen markiert.
Bestätigt man immer die erste falsche Zelle und sucht neu, ist die Partie nach 12 Korrekturen fehlerfrei.
Für Schrift dieser Art reicht das Modell also nicht; die Prüfkarte ersetzt das Nachlesen vieler Zellen nicht, macht es aber zu einem Klick je Zelle. Ein Nachtraining auf der eigenen Handschrift wäre der Hebel, ist aber nicht gemacht.

Der Weg vom Bild zum Zug hat zwei Teile, die in der Prüfung zusammenlaufen:

* **Text:** Das gierige Ergebnis des Erkenners, unsichere Zeichen (Sicherheit unter 0,6) als `?`. Der Text läuft wie abgetippter Text durch Lese- und Prüfregeln, also mit den Jokern und dem Fortsetzungstest von oben.
* **Bildwahrscheinlichkeit:** Für jeden legalen Zug der Stellung rechnet die App aus, wie wahrscheinlich das Zellbild genau diese Zeichenfolge zeigt (CTC-Vorwärtsverfahren auf der Ausgabe des Erkenners, die Schreibweisen mit und ohne Schlag- und Schachzeichen addiert),
  und normiert über die legalen Züge. Sie ordnet Kandidaten bei Gleichstand der Fortsetzung, schlägt bei einem nicht legalen Text die Züge vor, die dem Bild am ehesten entsprechen (die Prüfung läuft damit vorläufig weiter, die Zelle steht als „unklar“ da),
  und meldet Zweifel, wenn ein legaler Zug zum Text passt, aber ein anderer dem Bild fast ebenso gut entspricht.
  Hat der Mensch eine Zelle geändert, gilt seine Entscheidung und das Bild wird nicht mehr dagegen gehalten.

**Hilft ein allgemeines Handschriftmodell?** Gemessen mit TrOCR-small-handwritten (Microsoft, MIT, ONNX-Gewichte von Xenova, 87 und 159 MB, `tools/trocr_messung.py`, ohne PyTorch). TrOCR bewertet wie das Schach-Modell Kandidaten: log P(Kandidat | Zellbild) im Entschlüsseler mit vorgegebener Zeichenfolge.
Aufgabe: der wahre Zug gegen die sieben ähnlichsten anderen Beschriftungen des Datensatzes (kleinster Editierabstand), 100 Zugbilder; Zufall wäre 1 von 8, also 12 Treffer. Zahlen in `data/trocr_messung.json`.

| Bewertung | wahrer Zug vorn |
|---|---|
| Schach-Modell (Trainingsdaten, also optimistisch) | 92 von 100 |
| TrOCR, Bild auf 384×384 gestaucht (üblich) | 15 von 100 |
| TrOCR, Seitenverhältnis erhalten | 11 von 100 |
| Schach-Modell plus 0,3 × TrOCR | 92 von 100 |

TrOCR liegt auf dem Niveau des Zufalls, und die Kombination ändert nichts. Die Anbindung stimmt: Gerenderter englischer Text („Mr. Brown commented icily.“) liest TrOCR richtig; Schachnotation (`Nxe5+`) kennt es nicht. Ohne Nachtraining auf Schachzüge hilft das allgemeine Modell bei den unsicheren Zellen also nicht.
Ein Feintuning wäre der nächste Schritt gewesen; das spezialisierte Modell ist inzwischen nachtrainiert (siehe unten), TrOCR wurde nicht nachtrainiert.

**Und ein freies, kleines OCR-Modell?** Gemessen mit GLM-OCR (zai-org, 0,9 Milliarden Parameter, MIT-Lizenz, läuft lokal auf der GPU, `tools/ocr_messung.py`; derzeit eines der stärksten kleinen Dokument-OCR-Modelle), gleiche Blätter und gleiches Raster wie oben (262 Halbzüge, die ersten 20 Blätter, jede Zelle einzeln gelesen,
Ausgabe bereinigt: Zugnummer weg, Malzeichen zu x, Groß- und Kleinschreibung der Felder). Zahlen in `data/ocr_messung_*.json`.

| Leser | Text allein richtig | mit Regelprüfung richtig |
|---|---|---|
| Schach-Modell (Trainingsdaten, also optimistisch) | 234 (89,3 %) | 161 (61,5 %) |
| GLM-OCR, ganze Zelle | 80 (30,5 %) | 36 (13,7 %) |
| GLM-OCR, auf die Schrift zugeschnitten | 82 (31,3 %) | 43 (16,4 %) |

An den 300 Zugbildern des Datensatzes liest GLM-OCR 115 (38,3 %) ganz richtig, die Zeichenfehlerrate liegt bei 47 %.
In den ersten zwölf Proben fielen auf: `g` als `9` („Ng4“ → „N94“), `b` als `6`, `a` als `0` (nicht im ganzen Satz ausgewertet). Ein Allgemein-OCR-Modell kennt Schachnotation nicht und nutzt keinen Zeichensatz mit nur 28 Zeichen; ohne Nachtraining ist es für diese Aufgabe deutlich schlechter als das Schach-Modell, obwohl das auf HCS im Vorteil ist.
Das Modell gibt außerdem nur Text aus, keine Wahrscheinlichkeiten: Die Bewertung der legalen Züge gegen das Bild fällt weg.

**Raster und Perspektive** (`pf_entzerren.py`, nur numpy und Pillow, kein Erkenner nötig): Ein gedrucktes Formular hat viele gleich weit entfernte Linien. Die App markiert dunklere Punkte als ihre Umgebung (unabhängig von der Beleuchtung) und lässt sie auf Geraden abstimmen (Hough-Verfahren),
getrennt für die linke und die rechte Bildhälfte, weil die Blöcke gegeneinander verschoben sein können. Die längste Folge gleichmäßig verteilter Linien ist das Zeilenraster (30 Zeilen, also 31 Linien; fehlt am Rand eine, wird sie ergänzt, am oberen Bildrand auch bei nur teilweise sichtbarer erster Zeile).
Die äußeren senkrechten Linien zwischen oberster und unterster Zeilenlinie ergeben mit ihnen die vier Ecken der Tabelle; daraus entsteht die Entzerrung (Perspektivtransformation). Im entzerrten Bild liegen die senkrechten Linien aufrecht, ihre Spitzen ergeben Blöcke und Spaltenbreiten
(die Vorlage: Weiß und Schwarz teilen sich den Rest hinter der schmalen Nummernspalte, Weiß|Schwarz liegt in der Blockmitte). Das Verfahren setzt gedruckte Zeilenlinien voraus; ohne sie meldet die App, dass sie nichts gefunden hat, und bleibt bei der Einstellung von Hand.
Ob die erste Zeile im Raster wirklich Zug 1 ist, kann die App nicht wissen: Eine um eine Zeile verschobene Lage liest lauter gültige Züge. Deshalb zeigt die Vorschau das Raster, und die Hinweise nennen ergänzte Linien.

**Nachtraining für deutsche Buchstaben und fremde Schreiber** (`training/`, PyTorch auf der GPU, Zahlen in `data/nachtraining.json`). Das Original kennt nur englische Notation (28 Klassen) und hat alle HCS-Blätter gesehen, seine 89,3 % sind für fremde Schreiber also zu gut.
Das Modell der App ist deshalb nachtrainiert: 32 Klassen (dazu S, L, T, D), dieselbe Architektur, **von Zufallsgewichten aus** trainiert (nicht vom Original aus, damit die Messung sauber bleibt), nach Blättern getrennt gemessen.
Die 195 Blätter mit sauber gefundenem Raster (12.822 Zellen) wurden nach Blatt geteilt: 156 Blätter (10.517 Zellen) zum Training, 39 Blätter (2.305 Zellen) nur zur Prüfung. Prüfmengen, die kein Modell im Training sah:

* **echt, englisch:** echte Zellen der 39 Prüfblätter;
* **deutsch eingesetzt:** echte Bauernzüge der Prüfblätter, vor die Feldangabe ist eine Handschrift-Glyphe (S, L, T oder D, aus EMNIST, getrennte Prüfglyphen) gesetzt, aus „f3“ wird „Sf3“. Das ist keine echte deutsche Handschrift;
* **gerendert, unbekannte Schriften:** 3.000 Zellen aus echten Lichess-Partien (Oktober 2026), in vier Schriften gerendert, die im Training fehlten.

Anteil der Zellen, die ganz richtig gelesen werden (gieriger Text), nach 120 Epochen:

| Rezept | echt, englisch | deutsch eingesetzt | gerendert, unbekannte Schriften |
|---|---|---|---|
| A: nur echte Zellen, leichte Verfremdung | 55,5 % | 0,0 % | 19,5 % |
| C: starke Verfremdung, deutsche Varianten und 12.000 gerenderte Zellen je Epoche | 56,9 % | 73,4 % | 92,5 % |

Nach 30 Epochen lagen beide bei 43 % (echt): Mehr Epochen helfen noch, auch A, das auf den Trainingsdaten überlernt. Starke Verfremdung allein (Rezept B) lernt langsamer (11,2 % nach 30 Epochen); der Gewinn von C kommt aus den gerenderten und den deutschen Zellen.
**Grenzen:** Auf Blättern fremder Schreiber liest das beste Modell nur etwa 6 von 10 Zellen ganz richtig (Zeichenfehlerrate 29,6 %). Echte deutsche Ligabögen kennt es nicht; die 73,4 % beschreiben eingesetzte Buchstaben, nicht echte Handschrift.
Das Modell kennt Zellen so, wie die App sie aus einem Blatt schneidet; die fertig zugeschnittenen Einzelzellen des Datensatzes (anderer Zuschnitt) liest es deutlich schlechter als das Original. Für die App zählt der Weg vom Blatt, deshalb misst `tools/messung_hcs.py zellen` weiter das Original.

**Kalibrierung und Test-Time-Augmentation.** Das Modell war überzuversichtlich. Die Temperatur T = 1,8 (auf einer Hälfte der Prüfblätter gewählt, auf der anderen gemessen) senkt die negative Log-Wahrscheinlichkeit der richtigen Beschriftung je Zelle von 6,04 auf 4,19.
Sie steckt in der ONNX-Datei, die Zeichen-Wahrscheinlichkeiten und die Schwelle für „?“ (0,6) haben dadurch eine Bedeutung: Bei Lesungen mit Zuversicht ab 0,9 (19,4 % der Zellen) stimmt der gelesene Text in 90,7 % der Fälle, ab 0,97 (6,5 % der Zellen) in 97,2 %.
Liest die App jede Zelle fünfmal (verschoben und gestreckt) und mittelt die Wahrscheinlichkeiten, steigt die Trefferquote auf echten Zellen von 56,9 % auf 58,1 % und auf den deutschen von 73,4 % auf 74,2 %; die Lesezeit je Zelle verfünffacht sich, die App tut das beim Lesen, nicht bei der Rastersuche.

**Das Modell der App** ist Rezept C mit 120 Epochen, aber auf **allen** 195 Blättern trainiert (also auch den 39 Prüfblättern), damit es mehr Schreiber kennt. Seine Zahlen auf den Prüfblättern sind deshalb nicht mehr ungesehen und stehen hier nicht; als ehrliche Schätzung für fremde Schreiber gelten die 56,9 % des Laufs ohne die Prüfblätter.

**Modell und Daten** (beides nicht im Repo; die Download-Quellen und Prüfsummen stehen in `pf_erkenner.py`):

* Modell der App: Architektur „chess-ocr-bilstm“ von Gerhard Trippen auf Hugging Face (MIT): CNN, BiLSTM und CTC, nachtrainiert (siehe oben), 43.276.402 Bytes als ONNX, Eingabe 64×256 Pixel in Graustufen, 32 Klassen (K Q R B N, a bis h, 1 bis 8, x + # = O -, dazu S L T D).
  Die App lädt es auf Knopfdruck und prüft Größe und SHA-256. Das Original (43.266.310 Bytes, 28 Klassen, laut Modellkarte 82,9 % der Züge ganz richtig) ist nur noch für die Vergleichsmessungen in `tools/` im Einsatz.
* Datensatz HCS (Handwritten Chess Scoresheet; Eicher, Farmer, Li, Majid), Apache-2.0, Spiegel `BenjaminKost/processed_hcs` (13.731 Zugbilder mit Beschriftung) und `unprocessed_hcs` (206 ganze Blätter mit Zugliste). Der Originalserver (tc11.cvc.uab.es) war beim Download nicht erreichbar.

**Befund zu den Daten:** Die Beschriftungen der ganzen Blätter geben wieder, was auf dem Blatt steht, auch Fehler und Kritzel. Als Schachpartie gelesen sind nur 10 von 206 Blättern vollständig regelkonform,
und der regelkonforme Anfang aller Blätter umfasst 3.351 von 13.735 Halbzügen (24,4 %). Messungen am ganzen Blatt zählen deshalb nur den regelkonformen Anfang (`tools/messung_hcs.py`); die Zahlen stehen in `data/hcs_beschriftungen.json`, `data/hcs_messung_*.json`.

**Was getestet ist und was nicht:**

* Getestet (`tests/test_ctc.py`, `test_raster.py`, `test_lesen.py`): die CTC-Rechnung gegen eine Brute-Force-Summe über alle Ausrichtungen; Rasterschnitt, Einrasten, Geraderichten und Modelleingabe an selbst gezeichneten Formularen; die Dekodierung gegen die Regeln mit einem **simulierten Erkenner**
  (Verwechslungen und unsichere Zeichen nach einer Verwechslungstabelle); der Ablauf in der App. Mit dem simulierten Erkenner liest die Prüfung mit Bildwahrscheinlichkeit deutlich mehr Züge richtig als der Text allein; das prüft die Dekodierung, **nicht** die Güte eines Handschriftmodells, und echte Lesefehler sind stärker gebündelt als simulierte.
* **Nicht gemessen:** die Güte auf Deinen Formularen. Die Messung unten nutzt Blätter, aus denen das Modell selbst trainiert wurde, und sagt deshalb nur, dass der Ablauf mit dem echten Modell funktioniert.

**Messung mit dem Original-Modell** (`tools/messung_hcs.py`, onnxruntime 1.32.0; Zahlen in `data/hcs_messung_zellen.json` und `data/hcs_messung_blaetter.json`).
Vorbehalt vorweg: HCS ist der Trainingsdatensatz dieses Modells, die Zahlen sind deshalb zu gut für fremde Formulare. Die Modellkarte nennt auf ihrem Prüfanteil 82,9 %.

* **Zugbilder:** die ersten 300 Zellen des Datensatzes, gieriger Text gegen die Beschriftung: 99,3 % der Zellen ganz richtig, Zeichenfehlerrate 0,22 %.
* **Ganze Blätter:** die ersten 60 Blätter, gezählt nur am regelkonformen Anfang der Beschriftung (814 Halbzüge; dahinter ist die Beschriftung selbst fehlerhaft), Raster und Perspektive automatisch aus den gedruckten Linien bestimmt (siehe oben, ohne den Erkenner):

| Auswertung | richtig | stille Fehler | unklar | nicht prüfbar |
|---|---|---|---|---|
| Text des Erkenners allein | 718 (88,2 %) | | | |
| Text mit Regelprüfung | 548 (67,3 %) | 17 (2,1 %) | 22 | 233 |
| Text mit Regelprüfung und Bildwahrscheinlichkeit | 704 (86,5 %) | 27 (3,3 %) | 113 | 0 |

„Richtig“ heißt: Der Zug nach der Prüfung (bei „unklar“ der vorläufig gewählte) ist der der Beschriftung, ohne Schach- und Mattzeichen verglichen. „Stille Fehler“ sind Zellen, die als in Ordnung dastehen und falsch sind.
Die Regelprüfung allein verliert hier Züge, weil ein Lesefehler die Prüfung abbricht (233 nicht prüfbar). Mit der Bildwahrscheinlichkeit läuft sie ohne Abbruch durch (0 nicht prüfbar), dafür stehen mehr Zellen als „unklar“ zur Bestätigung da.
Der Text des Erkenners allein trifft hier etwas mehr Züge als die Prüfung mit Bild; die Prüfung legt dafür die unsicheren Stellen zur Bestätigung vor. Ob die als „unklar“ vorgelegten Zellen gerade die falschen sind und woher die etwas höheren stillen Fehler mit Bild kommen, habe ich nicht ausgewertet.

**Raster im Vergleich** (dieselben ersten 20 Blätter, 262 Halbzüge, Text des Erkenners allein richtig):

| Rasterlage | richtig |
|---|---|
| feste Voreinstellung (Oberkante und Unterkante geraten) | 103 (39,3 %) |
| mit dem Erkenner gesucht (Oberkante und Unterkante, Drehung geschätzt) | 207 (79,0 %) |
| automatisch aus den gedruckten Linien, entzerrt | 234 (89,3 %) |

Das Raster ist der empfindlichste Teil: Mit der alten Voreinstellung lag nur etwa jede dritte Zelle richtig, mit der automatischen Lage fast neun von zehn.

* Offen: Nachtraining an echten deutschen Ligabögen und an Deiner Handschrift; Raster für Formulare ganz ohne gedruckte Zeilenlinien (dort bleibt die Einstellung von Hand).

## Zwei Formulare derselben Partie (optional)

Meist schreiben beide Spieler mit. Mit dem Schalter „Zweites Formular derselben Partie dazunehmen“ liest die App ein zweites Foto und entschlüsselt beide gemeinsam (`pf_zwei.py`); ohne den Schalter bleibt alles wie mit einem Foto. Je Halbzug zählen die Bildwerte beider Zellen.
Fehlt auf einem Blatt ein Zug oder steht einer doppelt, rutschen die Zeilen gegeneinander. Deshalb führt jede Hypothese je Blatt einen Versatz und darf annehmen, dass dort ein Zug fehlt, eine Zelle zu viel ist oder beiden derselbe Zug fehlt.
Jede solche Annahme kostet 12 Punkte (Logwahrscheinlichkeit), höchstens 4 je Partie und ein Versatz von höchstens 2 je Blatt; die App nennt die angenommenen Stellen. Zusätzlich zu den 100 besten Zugfolgen bleiben je Versatzlage 3 erhalten, damit eine teure Annahme nicht ausscheidet, bevor die folgenden Zellen sie bestätigen
(an simulierten Lesungen mit beidseitig fehlendem Zug 15 statt 14 von 15 Fällen richtig). Die Länge der Partie bestimmt die Suche selbst; ein Blatt, das früher endet, kostet nichts.

**Gemessen an einer einzigen Partie** (`data/messung_zwei.json`; 95 Halbzüge, Handyfoto und Scan; Fehler künstlich erzeugt, beim „doppelten“ Zug dieselbe Zelle zweimal):

| Fall | Fälle | richtig von 95 | ohne Versatzsuche | Klicks in der Prüfkarte |
|---|---|---|---|---|
| fehlerfrei | 6 | 94 bis 95 | 94 bis 95 | 4 bis 9 |
| ein Fehler | 12 | 94 | 29 bis 94 | 6 |
| zwei Fehler auf demselben Blatt | 6 | 94 bis 95 | 29 bis 73 | 6 |
| je ein Fehler pro Blatt | 6 | 94 | 33 bis 51 | 6 |
| derselbe Zug fehlt auf beiden | 3 | 94 | 21 bis 60 | 7 bis 8 |
| ein Blatt endet 4 oder 10 Halbzüge früher | 4 | 94 | 95 | 6 |
| 3 Zellen zu viel am Ende | 2 | 94 | 95 | 6 |

In allen 39 Fällen stimmte die Länge, kein falscher Halbzug blieb ohne Markierung, und die durchgespielte Prüfkarte (stets mit der richtigen Antwort) endete fehlerfrei. Mit einem Blatt brauchte sie 14 bis 20 (Foto) und 35 bis 39 Klicks (Scan).
**Falsches zweites Bild:** Passt auf einem Blatt der gemeinsame Zug in weniger als 65 % der Zellen auch nach dem Bild dieses Blatts am besten, verwirft die App das zweite Bild und sagt es. In 48 von 48 Versuchen mit fremden Formularen griff das (höchster Wert 61 %), bei keinem der 39 echten Fälle (kleinster Wert 77 %).
Ohne diese Prüfung hätte ein fremdes Blatt das Ergebnis des richtigen von 60 bis 95 auf 0 bis 81 richtige Halbzüge verändert.

**Unabhängige Paare** (zwei Schreiber, aus dem öffentlichen HCS-Datensatz; an fast gleicher Abschrift erkannt, prüfbar ist nur der regelkonforme gemeinsame Anfang):

* **16 Paare, wie die App gelesen** (Raster und Modell der App; 1 weiteres ohne brauchbares Raster). **Das Modell hat diese Blätter im Training gesehen, die Trefferzahlen sind zu günstig.** Gemeinsam waren 464 von 464 Halbzügen richtig, so viele wie mit dem je Paar besseren Blatt allein (erstes Blatt 425, zweites 450). Man muss also nicht wissen, welches Blatt besser lesbar ist. Kein falscher Halbzug blieb ohne Markierung; mit Abzug 8 oder 16 waren es ebenfalls 464 und 464 richtige.
* **Gemeldete Versätze:** In 2 Paaren meldete die Suche im prüfbaren Teil einen Versatz. Beide sind an den Abschriften bestätigt: Einmal hat ein Schreiber zwei Züge nicht notiert (sein Blatt allein 39 von 52 richtig, gemeinsam 52), einmal las das Raster zwei Zeilen über der Partie mit (das Blatt allein 0 von 26, gemeinsam 26).
* **Falsches zweites Bild:** Keines der echten Paare wurde verworfen, aber der Spielraum ist knapp: Der kleinste Wert war 67 % (das Paar mit dem verrutschten Raster), die Grenze liegt bei 65 %. Alle 16 von 16 absichtlich falsch gepaarten Läufen wurden verworfen (höchster Wert 57 %).
* **3 Paare, die ein Vergleichsmodell nie sah:** 35 von 36 Halbzügen richtig, mit dem besseren Blatt allein 36. **Hier brachte das zweite Blatt nichts:** Die prüfbaren Teile sind kurz und schon mit einem Blatt fast oder ganz fehlerfrei. Keines wurde verworfen.

**Grenzen:** Der Abzug 12, die Reserve und die 65 % wurden an der eigenen Partie beurteilt, an der auch die große Wirkung gezeigt wird; die unabhängigen Paare sprechen nicht gegen sie, messen die Wirkung bei schwer lesbaren fremden Formularen aber nicht. Ein Abzug von 4 oder 8 nahm bei fehlerfreien Blättern Fehler an, die es nicht gab; mit 16 blieben bei beidseitig fehlendem Zug nur 39 Halbzüge richtig. Nicht geprüft sind vertauschte Züge, echte Doppelnotationen und die Cloud. Das Raster beider Formulare lässt sich unter „Erweitert“ in je einem Reiter von Hand einstellen.

**Tempo der Suche:** Die Suche wurde beschleunigt, ohne Ergebnisse zu ändern (Schachzug-Erzeugung mit Abkürzungen, Zugbewertung ohne unnötiges Nachschlagen, gemerkte Zwischenwerte). Sekunden, Median aus 5 abwechselnden Runden auf einem nebenher belegten Rechner (Windows, 16 Kerne):

| | vorher | jetzt |
|---|---|---|
| erste Suche, ein Blatt (Foto) | 7,2 | 5,2 |
| erste Suche, ein Blatt (Scan) | 9,3 | 6,6 |
| erste Suche, zwei Blätter | 16,8 | 10,1 |
| Nachsuche ab Halbzug 21, ein Blatt (Foto) | 1,4 | 0,5 |
| Nachsuche ab Halbzug 21, zwei Blätter | 5,2 | 1,2 |

In 79 Suchen an den gespeicherten Lesungen kamen dieselben Züge heraus; mit einem Blatt (24 Suchen) auch bitgleiche Zahlen, mit zwei Blättern Abweichungen unter 10⁻¹² (andere Reihenfolge beim Addieren). Die beschleunigten Schachregeln stimmen in 54177 Stellungen mit 885274 Zügen samt Schreibweise mit python-chess überein.
Die Suche behält je Sitzung rund 97 MB mit einem und 140 MB mit zwei Blättern. Das Lesen der Zellen (das Handschrift-Modell) ist davon nicht betroffen und verdoppelt sich mit dem zweiten Blatt. Die Angaben zur Suchzeit im Abschnitt „Wie üblich ist der Zug?“ stammen von vor dieser Beschleunigung.

## Bewusst nicht enthalten

* **Verlässlich Handschrift lesen.** „Foto lesen“ ist ein Gerüst mit einem kleinen Modell: Auf Blättern fremder Schreiber liest es etwa 6 von 10 Zellen ganz richtig, und echte deutsche Ligabögen hat es nie gesehen (deutsche Buchstaben kennt es aus eingesetzten Handschrift-Buchstaben und Schriften). An einem eigenen Ligaformular in Bleistift-Schreibschrift setzt die Strahlsuche 65 von 95 Halbzügen richtig (siehe oben), in anderen Bildvarianten desselben Blatts weniger (gemessen ohne die Zugbewertung, siehe „Wie üblich ist der Zug?“); auf anderen Formularen ist es nicht gemessen. Das Raster findet die App nur bei gedruckten Zeilenlinien.
* **Varianten, Kommentare, Uhrzeiten** des Formulars. Text mit Klammern wird gelesen, die Klammern gehen verloren (mit Hinweis).
* **Andere Ausgangsstellungen:** nur die normale Grundstellung, kein Schach960, keine Partie ab FEN.
* **Fehlende oder doppelte Züge bei EINEM Formular selbst erkennen.** Die Stelle muss der Mensch finden und mit einem Knopf melden (mit zwei Formularen sucht die App sie selbst).
* **Mehrere Fehler auf einmal.** Die Auflösung der Unklarheiten ist für eine einzelne Störung gemessen. Gibt es mehrere, stehen die Kandidaten trotzdem da, aber die Fortsetzung kann sich an einer zweiten Störung totlaufen; ein Regelverstoß stoppt die Prüfung, bis er behoben ist.
* **Remis auf Antrag** (dreifache Wiederholung, 50 Züge) wird nur beim Abgleich mit dem Ergebnis erwähnt.
* **PGN in ChessBase und Scid geöffnet:** nicht geprüft. Das PGN ist UTF-8 und wird in den Tests von python-chess gelesen.

## Tests

`python -m pytest tests/` (Test-venv mit `requirements-dev.txt`; `chess` nur für die Orakel-Tests):

* `test_brett.py`: Perft, Zufallspartien Zug für Zug gegen python-chess, Sonderfälle (Rochade, en passant, Umwandlung, Matt), zu wenig Material, Wiederholung, SAN.
* `test_notation.py`: jede in der App genannte Schreibweise, Joker, Ergebnisse, Unlesbares.
* `test_pruefung.py`: Zufallspartien als Formular, Störungen, erfundene Züge, Begründungen, Fortsetzungstest, frühere Ursache.
* `test_pgn.py`: Datum, Kopf, Zeilenumbruch, NAG, Text zu Zellen, Rundlauf.
* `test_oracle_plausibel.py`: die Zugmerkmale der App gegen eine Referenz mit python-chess (`tests/plausibel_referenz.py`), Sonderstellungen und Zufallspartien.
* `test_zwei.py`, `test_app_zwei.py`: zwei Formulare (Versatz, Länge, bestätigte Züge, Punkte unabhängig nachgerechnet, falsches zweites Bild, Oberfläche); `test_rechengrenzen.py`: die Protokollzeile.
* `test_beispiele.py`: jedes Beispiel zeigt seinen Fall; `test_claims.py`: jede Zahl dieser README.
* `test_ctc.py`, `test_raster.py`, `test_entzerren.py`, `test_lesen.py`: Foto lesen (siehe dort).
* `test_app.py`: AppTest (Testfälle als Zustand, Vorschläge übernehmen, Tabelle bearbeiten über den Widget-Zustand, Foto nur nach Bestätigung, kein Bild-Cache); `test_lesen.py` auch die Automatik mit simuliertem Erkenner; `test_vorlage.py`: Linienformulare, Bereinigung, Strahlsuche; `test_schwaerzen.py`: Wert der Schwärzen-Komponente, Rahmen der Frontend-Datei; `test_modul_frisch.py`: geänderte Hilfsmodule werden nach einem Update neu geladen (`modul_frisch.py`, siehe unten); `test_runtime_imports.py`: Laufzeitpakete in `requirements.txt`, kein python-chess in der App.

## Dateien

`app.py` (Oberfläche) · `pf_brett.py` (Schachregeln) · `pf_notation.py` (Zelle lesen) · `pf_pruefung.py` (Auflösung, Begründung, Partieprüfung) · `pf_pgn.py` (Kopf, PGN, Text zu Zellen) · `pf_logik.py` (Zellen ändern, Export wählen) ·
`pf_schwaerzen.py` (Foto im Browser wählen und Namen schwärzen) · `modul_frisch.py` (lädt geänderte Hilfsmodule nach einem Update neu; die Streamlit Community Cloud behält sie sonst bis zum Neustart der App) · `pf_constants.py` (Beispiele, Texte) · `pf_ansicht.py` (Brett als SVG) · `pf_pieces.py` (Figuren) · `pf_raster.py` (Foto in Zellen), `pf_entzerren.py` (Raster finden, Perspektive), `pf_ctc.py` (CTC-Rechnung), `pf_erkenner.py` (ONNX-Modell, Simulation), `pf_lesen.py` (Foto lesen, Bildwahrscheinlichkeit, Strahlsuche), `pf_plausibel.py` (wie üblich ist ein Zug), `pf_zwei.py` (zwei Formulare gemeinsam) · `tools/plausibel_lernen.py` (lernt dessen Gewichte; braucht zusätzlich scipy) · `tools/messung.py`, `tools/zufall.py`, `tools/messung_hcs.py`, `tools/trocr_messung.py`, `tools/ocr_messung.py` (Messungen) · `data/messung.json`, `data/messung_stichprobe.json`, `data/hcs_beschriftungen.json`, `data/hcs_messung_*.json`.

## Quellen und Lizenzen

* **Partien der Beispiele:** die Opernpartie (Morphy gegen Herzog Karl von Braunschweig und Graf Isouard, Paris 1858) und Légals Mattfalle (1750) sind gemeinfreie Lehrpartien; die Züge werden in den Tests mit python-chess nachgespielt. Die übrigen Beispiele sind Eigenbau.
* **Figuren:** Satz „cburnett“ von Colin M. L. Burnett (Wikimedia Commons, BSD-Lizenz), Pfade aus `chess.svg` von python-chess, wie in den anderen Spielwiese-Demos.
* **Zugbewertung:** Gewichte gelernt aus Partien der [Lichess-Datenbank](https://database.lichess.org) (CC0); die Partien selbst sind nicht im Repository.
* **python-chess** (GPL-3.0 oder neuer) läuft nur in Tests, Messung und beim Lernen der Gewichte. Eine Lizenz für den Code dieser Demo ist noch nicht festgelegt.
