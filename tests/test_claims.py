"""Jede Zahl der README steht hier: Tabellen werden aus data/messung.json und der Prüfung neu gebildet und zeilenweise in der README gesucht."""
import json
import sys
from pathlib import Path

import pf_brett as B
import pf_constants as C
import pf_pruefung as P

WURZEL = Path(__file__).resolve().parent.parent
README = (WURZEL / "README.md").read_text(encoding="utf-8")
M = json.loads((WURZEL / "data" / "messung.json").read_text(encoding="utf-8"))


def pct(a: int, b: int) -> str:
    return f"{100 * a / b:.1f} %".replace(".", ",")


def zahl(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def mittel(summe: int, n: int) -> str:
    return f"{summe / n:.1f}".replace(".", ",")


def zeile_unklar(name: str, d: dict) -> str:
    n = d["versuche"]
    return (f"| {name} | {n} | {d['unklar']} | {d['ohne_gleichstand']} ({pct(d['ohne_gleichstand'], n)}) | {d['ohne_gleichstand_richtig']} von {d['ohne_gleichstand']} | "
            f"{d['gleichstand']} ({pct(d['gleichstand'], n)}) | {mittel(d['gleichstand_kandidaten_summe'], d['gleichstand'])} | {d['wahrer_unter_kandidaten']} ({pct(d['wahrer_unter_kandidaten'], n)}) |")


def test_messung_ist_in_sich_stimmig():
    assert M["partien"] == 300 and M["mindestlaenge"] == 24
    for k in ("zusatz", "zeichen", "luecke"):
        d = M[k]
        assert d["unklar"] <= d["versuche"] and d["ohne_gleichstand"] + d["gleichstand"] == d["unklar"]
        assert d["ohne_gleichstand_richtig"] == d["ohne_gleichstand"], k       # ohne Gleichstand ist der erste Kandidat jedes Mal der wahre Zug
        assert d["gleichstand_wahrer_dabei"] <= d["gleichstand"] and d["wahrer_unter_kandidaten"] <= d["unklar"]
    assert M["zeichen"]["eindeutig"] + M["zeichen"]["mehrere"] == M["zeichen"]["unklar"] and M["zeichen"]["regelverstoss"] == 0


def test_tabelle_unklar_steht_in_der_readme():
    for name, k in (("Zusatz weggelassen (`Nbd7` → `Nd7`)", "zusatz"), ("ein Zeichen durch `?` ersetzt", "zeichen"), ("Zelle leer gelassen", "luecke")):
        assert zeile_unklar(name, M[k]) in README, k


def test_tabelle_regelverstoesse_steht_in_der_readme():
    e, zf, fr = M["erfunden"], M["zielfeld"], M["frueher"]
    zeilen = [
        f"| erfundene Figur-Feld-Angabe, die nicht geht | {e['versuche']} | {e['als_regelverstoss']} ({pct(e['als_regelverstoss'], e['versuche'])}) als Regelverstoß | "
        f"alle {e['vorschlaege_geprueft']} Vorschläge sind legale Züge |",
        f"| Ziellinie eines wahren Zugs um eins verschoben | {zf['versuche']} | {zf['regelverstoss']} ({pct(zf['regelverstoss'], zf['versuche'])}) als Regelverstoß | "
        f"in allen {zf['wahrer_unter_vorschlaegen']} steht der wahre Zug unter den Vorschlägen; in den übrigen {zf['versuche'] - zf['regelverstoss']} war der verschobene Zug selbst legal und ist nicht erkennbar |",
        f"| früherer Zug durch einen anderen legalen Zug derselben Figurenart ersetzt | {fr['versuche']} | {fr['spaeter_regelverstoss']} ({pct(fr['spaeter_regelverstoss'], fr['versuche'])}) später als Regelverstoß, "
        f"davon {fr['davon_im_fenster']} ({pct(fr['davon_im_fenster'], fr['spaeter_regelverstoss'])}) höchstens {P.FRUEHER_FENSTER} Halbzüge nach der Ursache | "
        f"in {fr['frueher_genannt']} dieser {fr['davon_im_fenster']} ({pct(fr['frueher_genannt'], fr['davon_im_fenster'])}) nennt die App die frühere Zelle mit dem wahren Zug |",
    ]
    for z in zeilen:
        assert z in README, z
    assert e["als_regelverstoss"] == e["versuche"] and e["vorschlaege_legal"] == e["vorschlaege_geprueft"] and zf["wahrer_unter_vorschlaegen"] == zf["regelverstoss"]


def test_saetze_mit_zahlen():
    fr, lk, c, zf = M["frueher"], M["luecke"], M["zeichen"], M["zielfeld"]
    assert f"{fr['spaeter_regelverstoss'] - fr['davon_im_fenster']} der {fr['spaeter_regelverstoss']} Verstöße zeigten sich später" in README
    assert f"in den {lk['unklar'] - lk['wahrer_unter_kandidaten']} Fällen ohne den wahren Zug" in README
    assert f"{c['eindeutig']} der {c['unklar']} Fälle" in README
    assert f"300 Zufallspartien (Zufalls-Seeds 0 bis {M['partien'] - 1}, mindestens {M['mindestlaenge']} Halbzüge" in README
    assert "zehn Halbzügen davor" in README and P.FRUEHER_FENSTER == 10
    assert zf["versuche"] - zf["regelverstoss"] == 29


def perft(st: B.Stellung, tiefe: int) -> int:
    zuege = st.legale_zuege()
    return len(zuege) if tiefe == 1 else sum(perft(st.ausfuehren(z), tiefe - 1) for z in zuege)


def test_perft_tabelle_steht_in_der_readme():
    sys.path.insert(0, str(WURZEL / "tests"))
    import test_brett as T
    namen = {"Grundstellung": "Grundstellung", "Kiwipete": "Kiwipete", "Stellung 3": "Stellung 3", "Stellung 4": "Stellung 4", "Stellung 5": "Stellung 5", "Stellung 6": "Stellung 6"}
    for name, fen, soll in T.PERFT:
        st = B.Stellung.aus_fen(fen)
        werte = [perft(st, d) for d in (1, 2, 3)]
        assert werte == soll, name
        assert f"| {namen[name]} | " + " | ".join(zahl(w) for w in werte) + " |" in README, name


def test_beispieltabelle_steht_in_der_readme():
    falle = {
        "Saubere Partie": "Opernpartie (Morphy, Paris 1858) in deutscher Schreibweise, alles in Ordnung",
        "Unscharf geschrieben": "dieselbe Partie mit `e2-e4`, `d:e5`, fehlendem x und +, und `Sd7` bei zwei Springern",
        "Unleserliches Zeichen": "Légals Mattfalle mit `Lg?`, `L?7+` und einem ganz unleserlichen 4. Zug von Schwarz",
        "Regelverstoß": "3. Zug von Schwarz lässt den König im Schach",
        "Fehler früher": "`0-0` statt `0-0-0` im 12. Zug, der Verstoß zeigt sich erst im 13.",
        "Zug nach dem Matt": "nach dem Matt von Schwarz steht noch ein Zug",
    }
    for name, text in falle.items():
        z = P.pruefe(C.PRESETS[name]["Zeilen"]).zaehlen()
        gesamt = sum(z.values())
        gegen = z["illegal"] + z["nach_ende"]
        zeile = f"| {name} | {text} | {gesamt} | {z['ok']} | {z['hinweis']} | {z['unklar']} | {gegen} | {z['nicht_pruefbar']} |"
        assert zeile in README, zeile
    assert set(falle) == set(C.PRESETS) - {"Leeres Formular"}


def test_stichprobe_der_messung_ist_reproduzierbar():
    """Die ersten 40 Partien der Messung ergeben jedes Mal dieselben Zahlen: Zufalls-Seeds, Regeln und Reihenfolge der Kandidaten sind deterministisch."""
    sys.path.insert(0, str(WURZEL / "tools"))
    import messung
    soll = json.loads((WURZEL / "data" / "messung_stichprobe.json").read_text(encoding="utf-8"))
    assert messung.messe(soll["partien"]) == soll


def test_foto_lesen_zahlen_der_readme():
    import pytest

    import pf_ctc
    import pf_erkenner as E
    import pf_lesen
    import pf_raster
    h = json.loads((WURZEL / "data" / "hcs_beschriftungen.json").read_text(encoding="utf-8"))
    assert f"nur {h['voll_legal']} von {h['blaetter']} Blättern vollständig regelkonform" in README
    assert f"{zahl(h['legaler_anfang'])} von {zahl(h['halbzuege'])} Halbzügen ({pct(h['legaler_anfang'], h['halbzuege'])})" in README
    assert h["voll_legal"] <= h["blaetter"] and h["legaler_anfang"] <= h["halbzuege"]
    assert f"Sicherheit unter {str(pf_lesen.SCHWELLE_ZEICHEN).replace('.', ',')}" in README
    assert f"{zahl(E.MODELL_BYTES)} Bytes" in README and f"{len(pf_ctc.ZEICHEN)} Klassen" in README
    assert f"{pf_raster.MODELL_HOEHE}×{pf_raster.MODELL_BREITE} Pixel" in README
    dl = WURZEL.parent / "_daten_spielwiese" / "hcs" / "dl"
    if (dl / "config.sjon").exists():                  # nur auf dem Rechner mit den heruntergeladenen Daten
        import pyarrow.parquet as pq
        konfig = json.loads((dl / "config.sjon").read_text(encoding="utf-8"))
        assert f"{konfig['performance']['move_recognition_accuracy'] * 100:.1f} %".replace(".", ",") in README
        zugbilder = sum(pq.ParquetFile(dl / f"train-0000{i}-of-00002.parquet").metadata.num_rows for i in (0, 1))
        assert f"{zahl(zugbilder)} Zugbilder" in README
        assert pq.ParquetFile(dl / "unprocessed-00000.parquet").metadata.num_rows == h["blaetter"] == 206
        assert pf_ctc.ZEICHEN_ORIGINAL == konfig["charset"]
        assert E.sha256(dl / "chess_ocr.onnx") == E.ORIGINAL_SHA256 and (dl / "chess_ocr.onnx").stat().st_size == E.ORIGINAL_BYTES
    else:
        pytest.skip("Datensatz liegt nur lokal")


def test_messung_echtes_modell_steht_in_der_readme():
    def lade(name):
        return json.loads((WURZEL / "data" / f"{name}.json").read_text(encoding="utf-8"))
    z, a60, a20 = lade("hcs_messung_zellen"), lade("hcs_messung_blaetter_auto60"), lade("hcs_messung_blaetter_auto20")
    suche, fest = lade("hcs_messung_blaetter"), lade("hcs_messung_blaetter_ohne_suche")
    assert z["erkenner"] == a60["erkenner"] == a20["erkenner"] == suche["erkenner"] == fest["erkenner"] == "onnx"
    assert a60["raster_automatisch"] and a20["raster_automatisch"] and suche["rastersuche"] and not fest["rastersuche"] and not fest.get("raster_automatisch", False)
    richtig = round(z["mra"] * z["zellen"])
    assert abs(richtig / z["zellen"] - z["mra"]) < 1e-9
    assert f"die ersten {z['zellen']} Zellen des Datensatzes, gieriger Text gegen die Beschriftung: {pct(richtig, z['zellen'])} der Zellen ganz richtig, Zeichenfehlerrate 0,22 %" in README
    assert f"{100 * z['cer']:.2f}".replace(".", ",") == "0,22"
    n = a60["halbzuege"]
    zeilen = [f"| Text des Erkenners allein | {a60['roh_richtig']} ({pct(a60['roh_richtig'], n)}) | | | |",
              f"| Text mit Regelprüfung | {a60['basis_richtig']} ({pct(a60['basis_richtig'], n)}) | {a60['basis_still_falsch']} ({pct(a60['basis_still_falsch'], n)}) | {a60['basis_unklar']} | {a60['basis_nicht_pruefbar']} |",
              f"| Text mit Regelprüfung und Bildwahrscheinlichkeit | {a60['bild_richtig']} ({pct(a60['bild_richtig'], n)}) | {a60['bild_still_falsch']} ({pct(a60['bild_still_falsch'], n)}) | {a60['bild_unklar']} | {a60['bild_nicht_pruefbar']} |"]
    for zeile in zeilen:
        assert zeile in README, zeile
    assert f"die ersten {a60['blaetter']} Blätter" in README and f"({n} Halbzüge;" in README
    assert f"({a60['bild_nicht_pruefbar']} nicht prüfbar)" in README and f"({a60['basis_nicht_pruefbar']} nicht prüfbar)" in README
    m = fest["halbzuege"]
    assert a20["halbzuege"] == suche["halbzuege"] == m == 262 and a20["blaetter"] == suche["blaetter"] == fest["blaetter"] == 20
    for zeile in (f"| feste Voreinstellung (Oberkante und Unterkante geraten) | {fest['roh_richtig']} ({pct(fest['roh_richtig'], m)}) |",
                  f"| mit dem Erkenner gesucht (Oberkante und Unterkante, Drehung geschätzt) | {suche['roh_richtig']} ({pct(suche['roh_richtig'], m)}) |",
                  f"| automatisch aus den gedruckten Linien, entzerrt | {a20['roh_richtig']} ({pct(a20['roh_richtig'], m)}) |"):
        assert zeile in README, zeile
    assert f"dieselben ersten {fest['blaetter']} Blätter, {m} Halbzüge" in README
    assert fest["roh_richtig"] < suche["roh_richtig"] < a20["roh_richtig"]


def test_trocr_vergleich_steht_in_der_readme():
    t = json.loads((WURZEL / "data" / "trocr_messung.json").read_text(encoding="utf-8"))
    n = t["zellen"]
    assert t["kandidaten_je_zelle"] == 8 and n % 8 == 0 or n // 8 == 12
    for zeile in (f"| Schach-Modell (Trainingsdaten, also optimistisch) | {t['schach_modell']} von {n} |",
                  f"| TrOCR, Bild auf 384×384 gestaucht (üblich) | {t['trocr_gestaucht']} von {n} |",
                  f"| TrOCR, Seitenverhältnis erhalten | {t['trocr_seitenverhaeltnis']} von {n} |",
                  f"| Schach-Modell plus {str(t['gewicht_trocr']).replace('.', ',')} × TrOCR | {t['schach_plus_trocr']} von {n} |"):
        assert zeile in README, zeile
    assert f"{n} Zugbilder; Zufall wäre 1 von 8, also {n // 8} Treffer" in README
    assert t["trocr_gestaucht"] <= 2 * (n // 8) and t["schach_plus_trocr"] <= t["schach_modell"] + 2         # TrOCR liegt im Bereich des Zufalls und verbessert nichts


def test_glm_ocr_vergleich_steht_in_der_readme():
    def lade(name):
        return json.loads((WURZEL / "data" / f"{name}.json").read_text(encoding="utf-8"))
    b, bz, z, ch = lade("ocr_messung_blaetter"), lade("ocr_messung_blaetter_zuschnitt"), lade("ocr_messung_zellen"), lade("hcs_messung_blaetter_auto20")
    n = b["halbzuege"]
    assert n == bz["halbzuege"] == ch["halbzuege"] == 262 and b["blaetter"] == bz["blaetter"] == ch["blaetter"] == 20 and not b["zuschnitt"] and bz["zuschnitt"]
    for zeile in (f"| Schach-Modell (Trainingsdaten, also optimistisch) | {ch['roh_richtig']} ({pct(ch['roh_richtig'], n)}) | {ch['basis_richtig']} ({pct(ch['basis_richtig'], n)}) |",
                  f"| GLM-OCR, ganze Zelle | {b['roh_richtig']} ({pct(b['roh_richtig'], n)}) | {b['basis_richtig']} ({pct(b['basis_richtig'], n)}) |",
                  f"| GLM-OCR, auf die Schrift zugeschnitten | {bz['roh_richtig']} ({pct(bz['roh_richtig'], n)}) | {bz['basis_richtig']} ({pct(bz['basis_richtig'], n)}) |"):
        assert zeile in README, zeile
    assert f"An den {z['zellen']} Zugbildern des Datensatzes liest GLM-OCR {z['normiert_richtig']} ({pct(z['normiert_richtig'], z['zellen'])}) ganz richtig, die Zeichenfehlerrate liegt bei {100 * z['cer_normiert']:.0f} %" in README
    assert b["roh_richtig"] < ch["roh_richtig"] and bz["roh_richtig"] < ch["roh_richtig"]


def test_nachtraining_zahlen_der_readme():
    n = json.loads((WURZEL / "data" / "nachtraining.json").read_text(encoding="utf-8"))

    def p(x: float) -> str:
        return f"{100 * x:.1f} %".replace(".", ",")

    a, c = n["rezept_A_nur_echt"], n["rezept_C_mit_deutsch_und_gerendert"]
    assert n["epochen"] == 120 and n["trainingsblaetter"] + n["pruefblaetter"] == 195
    assert f"{n['trainingsblaetter']} Blätter ({zahl(n['zellen_training'])} Zellen) zum Training, {n['pruefblaetter']} Blätter ({zahl(n['zellen_pruefung'])} Zellen) nur zur Prüfung" in README
    assert f"({zahl(n['zellen_training'] + n['zellen_pruefung'])} Zellen)" in README
    assert f"| {p(a['echt_englisch']['mra'])} | {p(a['deutsch_eingesetzt']['mra'])} | {p(a['gerendert_unbekannte_schriften']['mra'])} |" in README
    assert f"| {p(c['echt_englisch']['mra'])} | {p(c['deutsch_eingesetzt']['mra'])} | {p(c['gerendert_unbekannte_schriften']['mra'])} |" in README
    assert f"Zeichenfehlerrate {p(c['echt_englisch']['cer'])}" in README and f"{zahl(c['gerendert_unbekannte_schriften']['n'])} Zellen aus echten Lichess" in README
    assert f"(Rezept B) lernt langsamer ({p(n['nach_30_epochen']['B']['echt_englisch']['mra'])} nach 30 Epochen)" in README
    a30, c30 = n["nach_30_epochen"]["A"]["echt_englisch"]["mra"], n["nach_30_epochen"]["C"]["echt_englisch"]["mra"]
    assert round(100 * a30) == round(100 * c30) and f"Nach 30 Epochen lagen beide bei {round(100 * a30)} % (echt)" in README
    k = n["kalibrierung_echt"]
    assert f"T = {str(n['temperatur']).replace('.', ',')}" in README and f"von {k['ohne_nll']:.2f} auf {k['mit_nll']:.2f}".replace(".", ",") in README
    z = {x["stufe"]: x for x in n["zuverlaessigkeit"]}
    assert f"ab 0,9 ({p(z[0.9]['anteil_der_zellen'])} der Zellen) stimmt der gelesene Text in {p(z[0.9]['trefferquote'])}" in README
    assert f"ab 0,97 ({p(z[0.97]['anteil_der_zellen'])} der Zellen) in {p(z[0.97]['trefferquote'])}" in README
    t = n["tta"]
    assert f"von {p(t['echt_mra_ohne'])} auf {p(t['echt_mra'])} und auf den deutschen von {p(t['deutsch_mra_ohne'])} auf {p(t['deutsch_mra'])}" in README


def test_messung_eigener_scan_steht_in_der_readme():
    """Nur Summenzahlen eines privaten Scans (Bild und Züge sind nicht im Repository): jede Zahl der README aus data/messung_eigener_scan.json."""
    m = json.loads((WURZEL / "data" / "messung_eigener_scan.json").read_text(encoding="utf-8"))
    n = m["halbzuege_wahrheit"]
    assert f"Der gierig gelesene Text stimmt in {m['zellen_gierig_exakt']} von {n} Zellen (" in README
    assert f"die Strahlsuche setzt {m['strahlsuche_richtig']} von {n} Halbzügen richtig ({round(100 * m['strahlsuche_richtig'] / n)} %)" in README
    assert f"der erste Fehler liegt bei Halbzug {m['erster_fehler_halbzug']}" in README
    assert f"Vor dem ersten Fehler ist kein Halbzug falsch ({m['vor_erstem_fehler_falsch']}), danach {m['nach_erstem_fehler_falsch']} von {m['nach_erstem_fehler_zellen']}" in README
    assert f"{m['sicher_ab_90_prozent']} Halbzüge haben mindestens 90 % Anteil" in README and f"nur {m['sicher_davon_richtig']} davon sind richtig" in README
    assert f"{m['unsicher_markiert']} Halbzüge sind als unsicher markiert, darunter {m['unsicher_davon_falsch']} der {m['falsch_gesamt']} falschen (unmarkiert bleibt {m['falsch_ohne_markierung']})" in README
    assert f"{m['schlecht_markiert']} Halbzüge passen schlecht, {m['schlecht_davon_falsch']} davon sind falsch" in README
    assert f"nach {m['korrekturen_bis_fehlerfrei']} Korrekturen fehlerfrei" in README
    assert f"Mit 50, 100 und 300 Hypothesen sind {m['strahl_50_richtig']}, {m['strahlsuche_richtig']} und {m['strahl_300_richtig']} Halbzüge richtig" in README
    assert f"setzt die Strahlsuche {m['strahlsuche_richtig']} von {n} Halbzügen richtig (siehe oben)" in README
    assert m["strahl"] == 100 and m["falsch_gesamt"] == n - m["strahlsuche_richtig"]
    assert m["unsicher_davon_falsch"] + m["falsch_ohne_markierung"] == m["falsch_gesamt"]
    assert m["vor_erstem_fehler_falsch"] + m["nach_erstem_fehler_falsch"] == m["falsch_gesamt"]


def test_messung_eigenes_foto_steht_in_der_readme():
    """Nur Summenzahlen zweier privater Blätter (Bilder und Züge sind nicht im Repository): jede Zahl der README aus data/messung_eigenes_foto.json."""
    m = json.loads((WURZEL / "data" / "messung_eigenes_foto.json").read_text(encoding="utf-8"))
    n = m["halbzuege_wahrheit"]
    assert f"dieselbe Partie mit {n} Halbzügen auf zwei Formularen mit drei Blöcken zu {m['zeilen_je_block']} Zeilen" in README
    assert f"an dieser Kopie {m['zeilen_frueher']} Zeilen je Block, und die Strahlsuche setzte {m['strahlsuche_richtig_frueher']} von {n} Halbzügen richtig" in README
    assert (f"aber altem Zuschnitt, waren es {m['strahlsuche_richtig_alter_zuschnitt']}, mit dem neuen Zuschnitt {m['strahlsuche_richtig_eine_fassung']}, "
            f"mit den drei Fassungen {m['strahlsuche_richtig']};") in README
    assert f"sind es in der Originalgröße {m['strahlsuche_richtig_mit_entzerrung']}." in README
    assert f"in {m['rang1']} statt {m['rang1_alter_zuschnitt']} von {n} Fällen auf Rang 1" in README
    v = m["varianten"]
    assert all(len(reihe) == 6 for blatt in v.values() for reihe in blatt.values())
    spanne = lambda werte: f"{min(werte)} bis {max(werte)}"  # noqa: E731
    assert (f"| Foto | {spanne(v['foto_alt']['rang1'])} | {spanne(v['foto_neu']['rang1'])} | {spanne(v['foto_alt']['suche'])} | {spanne(v['foto_neu']['suche'])} |") in README
    ohne_ausfall = lambda werte: f"{spanne([w for w in werte if w != 1])}, einmal 1"  # noqa: E731
    assert (f"| Scan | {ohne_ausfall(v['scan_alt']['rang1'])} | {spanne(v['scan_neu']['rang1'])} | {ohne_ausfall(v['scan_alt']['suche'])} | {spanne(v['scan_neu']['suche'])} |") in README
    assert f"schnitt sie an einem Blatt ohne Restzeiten {m['scan_uhrzeit_schnitte_je_zelle']} von {m['scan_beschrieben']} beschriebenen Zellen" in README
    assert f"waren es {m['foto_uhrzeit_schnitte_je_zelle']} von {m['foto_beschrieben']}." in README
    assert f"auf den {m['hcs_blaetter']} Blättern des Datensatzes HCS bestätigen sie in keinem Fall" in README and m["hcs_blaetter_raster_abweichend"] == 0
    k = m["suche_kuerzer_prozent"]
    assert f"die erste Suche {k[0]} bis {k[1]} % kürzer" in README
    for blatt, titel in (("foto", "Foto"), ("scan", "Scan")):
        gekippt = m["seitlich"][blatt]
        assert f"| {titel} | {spanne(gekippt['ohne'])} | {spanne(gekippt['mit'])} |" in README
    mk = m["markierung"]
    assert mk["erste_falsche_markiert"] == mk["varianten"]
    assert (f"In den {mk['varianten']} Varianten der Tabelle oben war die erste falsche Zelle jedes Mal markiert; von zusammen {mk['falsch']} falschen Halbzügen waren {mk['falsch_markiert']} markiert, "
            f"aber nur {mk['falsch_markiert']} der {mk['markiert']} markierten waren falsch.") in README
    for lauf in m["pruefkarte"]:
        assert lauf["am_ende_falsch"] == 0 and lauf["suchen"] < lauf["klicks"]
        assert f"| {lauf['name']} | {lauf['klicks']} | {lauf['stimmt']} | {lauf['auf_knopf']} von {lauf['klicks']} | {lauf['klicks']} auf {lauf['suchen']} |" in README
    k = m["nachsuche_kuerzer_prozent"]
    assert f"gesammelt {k[0]} bis {k[1]} % kürzer" in README
    f = m["formularfehler"]
    spanne_f = lambda x: f"{x[0]} bis {x[1]}"  # noqa: E731
    assert f"| Zug vergessen | {spanne_f(f['vergessen_ohne_reparatur'])} | {spanne_f(f['vergessen_mit_knopf'])} |" in README
    assert f"| Zug doppelt notiert | {spanne_f(f['doppelt_ohne_reparatur'])} | {spanne_f(f['doppelt_mit_knopf'])} |" in README
    assert f"ohne Fehler {spanne_f(f['ohne_fehler'])}:" in README
    assert f"in {f['doppelt_gestrichen_gleich_ohne_fehler']} von {f['faelle_je_art']} Fällen genau so gut wie ohne Fehler" in README
    assert (f"nur in {f['vergessen_knopf_mindestens_wie_ohne_fehler']} Fällen oder besser, sonst fehlten bis zu {f['vergessen_knopf_groesster_rueckstand']} richtige Halbzüge") in README
    d = f["vergessen_dann_pruefkarte"]
    assert d["am_ende_falsch"] == 0 and f"in allen {d['faelle']} Fällen am Ende vollständig richtig ({spanne_f(d['klicks'])} Klicks)" in README
    g, n = f["fehlender_zug_selbst_getroffen"]
    assert f"In {n} nachgestellten Fällen (4 Varianten, 8 Stellen) traf sie den fehlenden Zug selbst in {g}." in README
    assert f"Alle {f['ohne_fehler_unveraendert_varianten'][1]} gespeicherten Varianten ergaben dieselben Züge und Zellanteile wie vorher." in README
    a, b = f["bestaetigung_aenderte_etwas"]
    assert f"nur in {a} von {b} Fällen an anderen Zügen etwas" in README
    schmal, breit = f["breite_freie_zelle_richtig_normal_zehnfach"]
    assert f"brachten zusammen nur {breit - schmal} richtige Halbzüge mehr ({breit} statt {schmal})" in README
    import pf_lesen
    assert pf_lesen.NACH_LUECKE == 2 and "wenn mindestens zwei beschriebene folgen" in README


def test_messung_plausibilitaet_steht_in_der_readme():
    """Die Zahlen zur Zugbewertung kommen aus data/zugplausibilitaet.json (Lernlauf) und data/messung_plausibilitaet.json (nur Summenzahlen)."""
    import pf_lesen
    import pf_plausibel
    lern = json.loads((WURZEL / "data" / "zugplausibilitaet.json").read_text(encoding="utf-8"))
    m = json.loads((WURZEL / "data" / "messung_plausibilitaet.json").read_text(encoding="utf-8"))
    komma = lambda x: f"{x}".replace(".", ",")  # noqa: E731
    gewicht = komma(m["gewicht"])
    assert pf_lesen.PLAUSIBEL_GEWICHT == m["gewicht"] and f"je Halbzug {gewicht} mal log P(Zug | Stellung)" in README
    assert lern["merkmale"] == pf_plausibel.N_MERKMALE and f"linearen Modell mit {lern['merkmale']} Merkmalen" in README
    assert f"aus {lern['partien_lernen']} Lichess-Partien" in README
    p = lern["pruefpartien"]
    assert f"An {lern['partien_pruefen']} getrennten Partien stand der gespielte Zug in {komma(p['rang1_prozent'])} % der Stellungen auf Rang 1 und in {komma(p['top3_prozent'])} % unter den ersten drei" in README

    f = m["fremde_blaetter"]
    je = f["richtig_je_gewicht"]
    assert f"| {f['blaetter']} fremde Blätter (HCS), richtig von {f['halbzuege']} Halbzügen | {je['0.0']} | {je[str(m['gewicht'])]} |" in README
    assert max(je, key=je.get) == str(m["gewicht"]), "gewählt wurde das beste der geprüften Gewichte"
    assert je["0.25"] == je["0.75"] and f"({je['0.25']} richtig bei 0,25 und 0,75, {je['1.0']} bei 1,0)" in README
    ohne, mit = m["eigene_blaetter"]["ohne"], m["eigene_blaetter"]["mit"]
    for art, name in (("foto", "Handyfoto"), ("scan", "Scan")):
        werte = [f"{komma(x[art]['mittel'])} ({x[art]['kleinste']} bis {x[art]['groesste']})" for x in (ohne, mit)]
        assert f"| {name}, {mit[art]['varianten']} Bildvarianten, richtig von 95: Mittel (Spanne) | {werte[0]} | {werte[1]} |" in README
    assert f"| eigene Blätter, 12 Läufe: falsche Halbzüge | {ohne['falsch']} | {mit['falsch']} |" in README
    assert f"| davon ohne Markierung | {ohne['unmarkiert_falsch']} | {mit['unmarkiert_falsch']} |" in README
    besser, gleich, schlechter = m["eigene_blaetter"]["besser_gleich_schlechter"]
    assert f"wurden {besser} besser, {gleich} blieb gleich, {schlechter} wurde schlechter" in README

    laeufe = m["pruefkarte"]["laeufe"]
    summe = {b: {k: sum(x[k] for x in laeufe if x["mit_bewertung"] == b) for k in ("klicks", "anderer_zug", "am_ende_falsch", "nachsuchen")} for b in (False, True)}
    assert len(laeufe) == 8 and all(x["am_ende_falsch"] == 0 for x in laeufe) and "endeten fehlerfrei" in README
    assert f"| Prüfkarte, 4 Läufe: Klicks / davon „anderer Zug“ | {summe[False]['klicks']} / {summe[False]['anderer_zug']} | {summe[True]['klicks']} / {summe[True]['anderer_zug']} |" in README
    assert f"mit Bewertung mit {summe[True]['nachsuchen']} statt {summe[False]['nachsuchen']} Nachsuchen" in README

    z, s = m["erste_suche_s"], m["suche_behaelt_mb"]
    assert f"beim Foto {komma(z['foto']['mit'])} statt {komma(z['foto']['ohne'])} s, beim Scan {komma(z['scan']['mit'])} statt {komma(z['scan']['ohne'])} s" in README
    assert all(1.7 <= z[a]["mit"] / z[a]["ohne"] <= 2.2 for a in ("foto", "scan")), "„etwa doppelt so lang“"
    assert f"(Foto {s['foto']['mit']} statt {s['foto']['ohne']} MB, Scan {s['scan']['mit']} statt {s['scan']['ohne']} MB)" in README
    assert all(10 <= s[a]["mit"] - s[a]["ohne"] <= 12 for a in ("foto", "scan")), "„rund 11 MB mehr“"
    assert m["pruefung_der_umsetzung"] == {"gewicht_0_gleich_vorher": [12, 12], "abkuerzung_gleich_vollstaendig": [12, 12]} and "an 12 gespeicherten Lesungen" in README


def test_messung_markierung_steht_in_der_readme_und_passt_zur_regel():
    """Die README-Zahlen zur Markierungsregel kommen aus data/messung_markierung.json, und gemessen wurden die Schwellen, die die App benutzt."""
    import pf_lesen
    m = json.loads((WURZEL / "data" / "messung_markierung.json").read_text(encoding="utf-8"))
    neu = m["regel_neu"]
    assert (pf_lesen.SCHWELLE_UNSICHER, pf_lesen.SCHWELLE_SUCHE) == (neu["bild_und_gesamtanteil_unter"], neu["oder_suche_unter"])
    assert f"weniger als {round(100 * neu['oder_suche_unter'])} % ihrer Hypothesen" in README and f"zusammen unter {round(100 * neu['bild_und_gesamtanteil_unter'])} % liegt" in README
    s, k, r = m["starr"], m["pruefkarte"], m["reparatur"]
    zeile = lambda name, a, b: f"| {name} | {a} | {b} |"  # noqa: E731
    for name, quelle, feld in (("Prüfkarte durchgespielt, eigene Blätter (12 Läufe): Klicks", k["eigene"], "klicks"), ("davon „anderer Zug“", k["eigene"], "anderer_zug"), ("Nachsuchen", k["eigene"], "nachsuchen"),
                               ("Prüfkarte, 27 fremde Blätter: Klicks", k["fremde"], "klicks"), ("nach vergessenem Zug und Reparatur (12 Fälle): Klicks", r["vergessen"], "klicks"),
                               ("nach doppeltem Zug und Reparatur (12 Fälle): Klicks", r["doppelt"], "klicks"), ("**vor** dem Durcharbeiten, eigene Blätter: markierte Halbzüge", s["eigene"], "markiert")):
        assert zeile(name, quelle["frueher"][feld], quelle["neu"][feld]) in README, name
    e = s["eigene"]
    assert zeile(f"**vor** dem Durcharbeiten: falsche Halbzüge ohne Markierung (von {e['neu']['falsch']} falschen)", e["frueher"]["unmarkiert_falsch"], e["neu"]["unmarkiert_falsch"]) in README
    alle = [x[regel] for x in (k["eigene"], k["fremde"], r["vergessen"], r["doppelt"]) for regel in ("frueher", "neu")]
    assert all(x["am_ende_falsch"] == 0 and x["fehlerfrei"] == x["laeufe"] for x in alle), "„in allen durchgespielten Läufen vollständig richtig“"
    assert [k["eigene"]["neu"]["laeufe"], k["fremde"]["neu"]["laeufe"], r["vergessen"]["neu"]["laeufe"] + r["doppelt"]["neu"]["laeufe"]] == [12, 27, 24] and "(12 eigene, 27 fremde, 24 Reparaturfälle)" in README
    f = s["fremde"]
    assert f["frueher"]["unmarkiert_falsch"] == f["neu"]["unmarkiert_falsch"] and f"dort bleiben vorher und jetzt {f['neu']['unmarkiert_falsch']} falsche Halbzüge unmarkiert" in README
    assert f"in {f['neu']['erste_falsche_markiert']} von {f['neu']['mit_fehlern']} Fällen markiert (früher in {f['frueher']['erste_falsche_markiert']}), an den eigenen in {e['neu']['erste_falsche_markiert']} von {e['neu']['mit_fehlern']} Läufen mit Fehlern" in README


def test_messung_zwei_formulare_steht_in_der_readme_und_passt_zum_modul():
    """Die README-Zahlen zu zwei Formularen und zum Tempo kommen aus data/messung_zwei.json, und gemessen wurden die Einstellungen, die die App benutzt."""
    import pf_zwei as Z
    m = json.loads((WURZEL / "data" / "messung_zwei.json").read_text(encoding="utf-8"))
    e = m["einstellungen"]
    assert (Z.VERSATZ_STRAFE, Z.LAGEN_RESERVE, Z.MAX_VERSATZ, Z.MAX_AENDERUNGEN, Z.MIN_UEBEREINSTIMMUNG) == tuple(
        e[k] for k in ("abzug_je_fehler", "reserve_je_versatzlage", "groesster_versatz", "hoechstens_fehler", "mindest_uebereinstimmung"))
    assert f"kostet {e['abzug_je_fehler']} Punkte" in README and f"höchstens {e['hoechstens_fehler']} je Partie" in README and f"je Versatzlage {e['reserve_je_versatzlage']} erhalten" in README
    von = lambda s: f"{s[0]}" if s[0] == s[1] else f"{s[0]} bis {s[1]}"  # noqa: E731
    for g in m["faelle"]:
        assert f"| {g['faelle']} | {von(g['richtig'])} | {von(g['richtig_ohne_versatzsuche'])} | {von(g['klicks'])} |" in README, g["gruppe"]
        assert g["unmarkiert_falsch"] == 0 and g["am_ende_falsch"] == 0 and g["laenge_95"] == g["faelle"] and g["als_fremd_gemeldet"] == 0
    assert sum(g["faelle"] for g in m["faelle"]) == 39 and "In allen 39 Fällen stimmte die Länge" in README
    k, f = m["klicks_ein_blatt"], m["fremdes_blatt"]
    assert f"brauchte sie {von(k['foto'])} (Foto) und {von(k['scan'])} Klicks (Scan)" in README
    assert f"In {f['erkannt']} von {f['laeufe']} Versuchen mit fremden Formularen" in README and f["erkannt"] == f["laeufe"]
    assert f["hoechste_uebereinstimmung_fremd"] < e["mindest_uebereinstimmung"] < f["kleinste_uebereinstimmung_echt"]
    assert f"(höchster Wert {round(100 * f['hoechste_uebereinstimmung_fremd'])} %)" in README and f"(kleinster Wert {round(100 * f['kleinste_uebereinstimmung_echt'])} %)" in README
    assert f"von {von(f['richtig_eigenes_allein'])} auf {von(f['richtig_gemeinsam_eigenes_zuerst'])} richtige Halbzüge" in README
    for stufe in ("4", "8"):
        assert m["abzug_bei_bekannter_laenge"][stufe]["fehlerfrei_mit_falschem_versatz"] > 0
    assert m["abzug_bei_bekannter_laenge"]["12"]["fehlerfrei_mit_falschem_versatz"] == 0
    assert f"nur {m['abzug_16_derselbe_zug_fehlt_auf_beiden_richtig'][0]} Halbzüge richtig" in README
    komma = lambda x: f"{x:.1f}".replace(".", ",")  # noqa: E731
    for name, werte in m["tempo"]["sekunden"].items():
        if "(Scan), Nachsuche" not in name:
            assert f"| {komma(werte['vorher_s'])} | {komma(werte['nachher_s'])} |" in README, name
        assert werte["nachher_s"] < werte["vorher_s"]
    g = m["tempo_ergebnisgleich"]
    assert g["suchen_gleiche_zuege"][0] == g["suchen_gleiche_zuege"][1] and f"In {g['suchen_gleiche_zuege'][1]} Suchen" in README
    assert f"in {g['regeln_stellungen']} Stellungen mit {g['regeln_zuege']} Zügen" in README and g["groesste_zahlenabweichung"] < 1e-12
    s = m["suche_behaelt_mb"]
    assert f"rund {s['ein_blatt']['jetzt']} MB mit einem und {s['zwei_blaetter']['jetzt']} MB mit zwei Blättern" in README


def test_unabhaengige_paare_stehen_in_der_readme():
    """Die README-Zahlen zu den Paaren zweier Schreiber kommen aus data/messung_zwei.json."""
    import pf_zwei as Z
    p = json.loads((WURZEL / "data" / "messung_zwei.json").read_text(encoding="utf-8"))["unabhaengige_paare"]
    a, u, f = p["mit_der_app_gelesen"], p["ungesehen_vergleichsmodell"], p["falsch_gepaart"]
    proz = lambda x: f"{round(100 * x)} %"  # noqa: E731
    assert f"**{a['paare']} Paare, wie die App gelesen**" in README and f"; {a['ohne_brauchbares_raster']} weiteres ohne brauchbares Raster" in README and a["ausgewaehlt"] - a["paare"] == a["ohne_brauchbares_raster"]
    assert f"Gemeinsam waren {a['richtig_gemeinsam']} von {a['pruefbare_halbzuege']} Halbzügen richtig" in README and a["richtig_gemeinsam"] == a["richtig_je_paar_besseres_blatt"]
    assert f"(erstes Blatt {a['richtig_erstes_blatt']}, zweites {a['richtig_zweites_blatt']})" in README and a["unmarkiert_falsch"] == 0 and a["als_fremd_verworfen"] == 0
    n = p["gemeldete_versaetze_an_den_abschriften_nachgeprueft"] if "gemeldete_versaetze_an_den_abschriften_nachgeprueft" in p else a["gemeldete_versaetze_an_den_abschriften_nachgeprueft"]
    assert n["paare"] == n["echt"] == a["paare_mit_versatz_im_pruefbaren_teil"] and f"In {n['paare']} Paaren" in README
    for (allein, gemeinsam), pruefbar in zip(n["richtig_betroffenes_blatt_allein_und_gemeinsam"], n["pruefbar"]):
        assert gemeinsam == pruefbar and f"allein {allein} von {pruefbar}" in README and f"gemeinsam {gemeinsam})" in README
    assert Z.MIN_UEBEREINSTIMMUNG < a["kleinste_uebereinstimmung"] and f"Der kleinste Wert war {proz(a['kleinste_uebereinstimmung'])}" in README
    assert f["verworfen"] == f["laeufe"] and f["hoechste_uebereinstimmung"] < Z.MIN_UEBEREINSTIMMUNG and f"Alle {f['verworfen']} von {f['laeufe']} absichtlich falsch gepaarten" in README
    assert f"(höchster Wert {proz(f['hoechste_uebereinstimmung'])})" in README
    assert f"**{u['paare']} Paare, die ein Vergleichsmodell nie sah:** {u['richtig_gemeinsam']} von {u['pruefbare_halbzuege']} Halbzügen richtig, mit dem besseren Blatt allein {u['richtig_je_paar_besseres_blatt']}" in README
    assert u["richtig_gemeinsam"] <= u["richtig_je_paar_besseres_blatt"] and "**Hier brachte das zweite Blatt nichts:**" in README


def test_messung_threads_steht_in_der_readme_und_passt_zur_regel():
    """Die README-Zahlen zur Threadzahl kommen aus data/messung_threads.json, und die Regel der App wählt in den gemessenen Umgebungen das, was gemessen wurde."""
    import pf_erkenner as E
    m = json.loads((WURZEL / "data" / "messung_threads.json").read_text(encoding="utf-8"))
    zeilen, u = m["beobachtungen_oeffentliche_fassung"]["zeilen"], m["umgebungen"]
    wahl = [E.threadzahl({"kerne_gemeldet": z["kerne_gemeldet"], "kerne_zugeteilt": z["kerne_zugeteilt"], "cpu_grenze": z["cpu_grenze_kerne"]}) for z in zeilen]
    assert [z["cpu_grenze_kerne"] for z in zeilen] == [2.0, "keine"] and wahl == [2, 0], "beide Beobachtungen: einmal greift die Regel, einmal nicht"
    assert wahl[0] == u["cloud"]["varianten"]["regel"]["faeden"] == u["festgelegt"]["varianten"]["regel"]["faeden"]
    assert u["frei"]["varianten"]["regel"]["faeden"] == u["frei"]["varianten"]["vorgabe"]["faeden"] == 0 and "Ohne Grenze greift die Regel nicht" in README
    erste = zeilen[0]
    assert f"wurden {erste['kerne_gemeldet']} gemeldete Kerne und {erste['speichergrenze_mb']} MB Speichergrenze beobachtet, **die CPU-Grenze aber nicht einheitlich:**" in README
    assert f"nannte {int(erste['cpu_grenze_kerne'])} Kerne" in README and "stand dort „keine“. Ob die Grenze erst später gesetzt wird oder vom Server abhängt, ist offen." in README
    assert "erlaubt ihm aber nur" not in README, "der frühere, zu starke Satz"
    n = m["grenze_nachtraeglich"]
    k_ = lambda x: f"{x:.1f}".replace(".", ",")  # noqa: E731
    assert (f"Lesen ohne Grenze {k_(n['lesen_ohne_grenze_s'])} s, danach mit der alten Sitzung {k_(n['lesen_mit_grenze_alte_sitzung_s'])} s, nach dem Nachprüfen {k_(n['lesen_mit_grenze_nach_nachpruefen_s'])} s") in README
    assert n["bitgleiche_zellen"][0] == n["bitgleiche_zellen"][1] and n["lesen_mit_grenze_nach_nachpruefen_s"] < n["lesen_mit_grenze_alte_sitzung_s"] / 2
    komma = lambda x: f"{x:.1f}".replace(".", ",")  # noqa: E731
    for name in ("cloud", "festgelegt"):
        v, r = (u[name]["varianten"][a]["lesen_s"] for a in ("vorgabe", "regel"))
        spanne = lambda x: f"{komma(x['median'])} ({komma(x['kleinste'])} bis {komma(x['groesste'])})"  # noqa: E731
        assert f"| {u[name]['titel']} | {u[name]['varianten']['regel']['laeufe']} | {spanne(v)} | {spanne(r)} |" in README
        assert r["median"] < v["median"]
    for umgebung in u.values():
        assert all(gleich == alle == 102 for gleich, alle in umgebung["bitgleiche_zellen_gegen_voreinstellung"].values())
    w = u["cloud"]["varianten"]
    assert w["regel-ohne-warten"]["lesen_s"]["median"] >= w["regel"]["lesen_s"]["median"] and w["regel-ohne-warten"]["suche_danach_s_median"] > w["regel"]["suche_danach_s_median"]
    assert f"({komma(w['regel-ohne-warten']['lesen_s']['median'])} s im Median)" in README and f"({komma(w['regel-ohne-warten']['suche_danach_s_median'])} statt {komma(w['regel']['suche_danach_s_median'])} s)" in README
    assert "In der Cloud selbst ist die Wirkung noch nicht gemessen" in README


def test_messung_speicher_steht_in_der_readme_und_passt_zur_stapelgroesse():
    """Die README-Zahlen zum Speicher kommen aus data/messung_speicher.json, und gemessen wurde die Stapelgröße, die die App benutzt."""
    import pf_erkenner
    m = json.loads((WURZEL / "data" / "messung_speicher.json").read_text(encoding="utf-8"))
    alt, neu = str(m["stapel_vorher"]), str(m["stapel_jetzt"])
    assert pf_erkenner.STAPEL == m["stapel_jetzt"]
    assert f"Mit {neu} statt {alt} Bildern je Durchlauf" in README and f"({m['beschriebene_zellen']} beschriebene Zellen) etwa halb so groß" in README
    namen = {"ein_lesen": "ein Lesen", "zwei_zugleich": "zwei Lesungen zugleich", "zweites_modellobjekt_dazu": "dazu ein zweites Modellobjekt"}
    for schluessel, name in namen.items():
        w, lx = m["spitze_mb"][schluessel]["windows"], m["spitze_mb"][schluessel]["linux"]
        assert f"| {name} | {w[alt]} → {w[neu]} | {lx[alt]} → {lx[neu]} |" in README
        assert all(0.4 < s[neu] / s[alt] < 0.55 for s in (w, lx)), "„etwa halb so groß“"
    gleich, alle = m["ausgabe_bitgleiche_zellen"]
    assert gleich == alle and f"bei {gleich} von {alle} Zellen bitgleich" in README

    def spanne(art):
        _, kleinste, groesste = m["modellzeit_30_gegen_60_prozent"][art]["abweichung"]
        return f"{kleinste} bis +{groesste} %".replace("-", "−")

    zeit = {art: wert["abweichung"][0] for art, wert in m["modellzeit_30_gegen_60_prozent"].items() if art != "bedeutung"}
    assert f"unter Windows um {zeit['windows']} % höher (einzelne Runden {spanne('windows')})" in README
    assert f"unter Linux um {zeit['linux']} % ({spanne('linux')})" in README
    assert f"in einem Container mit 2 Kernen um {zeit['linux_2_kerne']} % ({spanne('linux_2_kerne')})" in README
    assert f"gleichauf ({zeit['linux_2_kerne_2_threads']} %; {spanne('linux_2_kerne_2_threads')}, " in README
