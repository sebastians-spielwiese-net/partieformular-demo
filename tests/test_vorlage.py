"""Linienformulare ohne senkrechte Linien (pf_vorlage): Prüfbild ist ein selbst gezeichnetes Ligaformular mit drei Blöcken zu 20 Zeilen, gedruckten Zeilenlinien und blasser Schrift.
Nichts davon ist ein echter Scan: Echte Formulare enthalten Namen und gehören nicht ins Repository."""
import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

import pf_entzerren as E
import pf_erkenner as ER
import pf_lesen as LS
import pf_raster as R
import pf_vorlage as V


def liga_formular(bloecke=3, zeilen=20, breite=1120, hoehe=1640, drehung=0.0, texte=None, blass=True, seed=0, nummern=True, durchgezogen=()):
    """Gelbes Blatt, Kopfzeilen, je Block Zugnummern und je Zeile zwei aneinander stoßende Zellenlinien (Weiß, Schwarz; Schwarz leicht hinterlegt). Rückgabe: Bild und die Mitten
    der Zellen {(Zug, Spalte): (x, y)} im ungedrehten Blatt."""
    rng = np.random.default_rng(seed)
    papier = (250, 246, 190)
    bild = Image.new("RGB", (breite, hoehe), papier)
    d = ImageDraw.Draw(bild)
    schrift = ImageFont.load_default(size=40)
    zahl = ImageFont.load_default(size=26)
    linie = (150, 150, 140) if blass else (40, 40, 40)
    oben = 460
    schritt = (hoehe - 60 - oben) / zeilen
    for y in (250, 345, 400, oben):                                    # Kopfzeilen: eine lange Linie, nicht gleichmäßig mit der Tabelle
        d.line([(30, y), (1060, y)], fill=(30, 30, 30), width=3)
    pitch = 345
    mitten = {}
    for b in range(bloecke):
        x0 = 120 + b * pitch
        d.rectangle([x0 + 125, oben, x0 + 248, hoehe - 60], fill=(236, 232, 176))
        for i in range(zeilen):
            n = b * zeilen + i + 1
            y = oben + (i + 1) * schritt
            if nummern:
                d.text((x0 - 55, y - 40), str(n), fill=(20, 20, 20), font=zahl)
            d.line([(x0, y), (x0 + 119, y)], fill=linie, width=2)
            d.line([(x0 + 125, y), (x0 + 248, y)], fill=linie, width=2)
            if i + 1 in durchgezogen:                                  # Weiß und Schwarz als ein Stück: die Zeile hat nur ein Linienstück je Block
                d.line([(x0, y), (x0 + 248, y)], fill=linie, width=2)
            for spalte, xa in enumerate((x0, x0 + 125)):
                mitten[(n, spalte)] = (xa + 60, y - 30)
                t = (texte or {}).get((n, spalte))
                if t:
                    d.text((xa + 8, y - 48), t, fill=(120, 130, 100), font=schrift)
    rng.random()
    if drehung:
        bild = bild.rotate(drehung, resample=Image.BICUBIC, fillcolor=papier)
    return bild, mitten


def test_findet_drei_bloecke_zu_zwanzig_zeilen():
    bild, _ = liga_formular()
    gefunden = V.finde(bild)
    assert gefunden is not None
    raster, hinweise = gefunden
    assert (raster.bloecke, raster.zeilen) == (3, 20)
    assert raster.spaltenlage is not None and len(raster.spaltenlage) == 3 and len(raster.zeilenlinien) == 21
    assert not raster.bereinigen and not raster.einrasten
    assert "3 Blöcke zu 20 Zeilen" in hinweise[0]


def test_zellen_liegen_um_die_gezeichneten_mitten():
    bild, mitten = liga_formular()
    raster, _ = V.finde(bild)
    boxen = R.zellboxen(*bild.size, raster)
    assert len(boxen) == 60
    for n in (1, 7, 20, 21, 33, 40, 41, 60):
        for spalte in (0, 1):
            a, b, c, d = boxen[n - 1][spalte]
            x, y = mitten[(n, spalte)]
            assert a - 6 <= x <= c + 6 and b - 6 <= y <= d + 6, (n, spalte, (a, b, c, d), (x, y))


@pytest.mark.parametrize("winkel", [-1.0, 0.0, 0.8])
def test_leichte_drehung_wird_ausgeglichen(winkel):
    bild, _ = liga_formular(drehung=winkel)
    gefunden = V.finde(bild)
    assert gefunden is not None
    raster, _ = gefunden
    assert (raster.bloecke, raster.zeilen) == (3, 20) and abs(raster.drehung + winkel) <= 0.6


def test_zwei_bloecke_und_andere_zeilenzahl():
    bild, _ = liga_formular(bloecke=2, zeilen=30)
    raster, _ = V.finde(bild)
    assert (raster.bloecke, raster.zeilen) == (2, 30)


def test_kein_formular_ergibt_none():
    assert V.finde(Image.new("RGB", (800, 1100), (250, 246, 190))) is None
    zufall = Image.fromarray(np.random.default_rng(3).integers(0, 255, (600, 500, 3), dtype=np.uint8))
    assert V.finde(zufall) is None


def test_raster_finden_nimmt_den_linienweg_ohne_senkrechte_linien():
    bild, _ = liga_formular()
    raster, hinweise = R.raster_finden(bild, 30)
    assert raster.spaltenlage is not None and (raster.bloecke, raster.zeilen) == (3, 20)


def test_raster_prueft_zusammengehoerende_felder():
    with pytest.raises(ValueError):
        R.Raster(spaltenlage=((0.1, 0.2, 0.2, 0.3),)).pruefe()                                   # Zeilenlinien fehlen
    with pytest.raises(ValueError):
        R.Raster(zeilen=2, bloecke=1, spaltenlage=((0.1, 0.2, 0.2, 0.3),), zeilenlinien=(0.1, 0.2)).pruefe()   # zu wenige Linien


def test_bereinigung_hebt_blasse_schrift_auf_vollen_kontrast_und_entfernt_die_linie():
    zelle = Image.new("L", (130, 60), 235)
    d = ImageDraw.Draw(zelle)
    d.line([(0, 57), (130, 57)], fill=60, width=2)                                              # gedruckte Linie
    d.text((20, 10), "e4", fill=205, font=ImageFont.load_default(size=36))                      # blasser Strich, kaum dunkler als das Papier
    sauber = np.asarray(R.bereinige_zelle(zelle, aufrichten=False))
    assert sauber[:50].min() < 40, "Schrift ist nach der Bereinigung kräftig"
    assert sauber[55:].min() > 200, "die gedruckte Linie ist gelöscht"
    assert R.ist_leer(zelle) is False and R.ist_leer(R.bereinige_zelle(Image.new("L", (130, 60), 235))) is True


def test_schraege_wird_geschaetzt_und_aufgerichtet():
    tinte = np.zeros((60, 120))
    for x in (30, 60, 90):                                                                       # senkrechte Striche, um 20 Grad geneigt
        for y in range(60):
            tinte[y, int(x + (30 - y) * np.tan(np.radians(20)))] = 1.0
    winkel = R._scheren(tinte, 0.0)
    assert abs(R.schraege_schaetzen(tinte)) > 10                                                 # eine deutliche Neigung wird erkannt
    assert winkel.shape[0] == 60


def test_dekodiere_findet_die_legale_partie_aus_unsicheren_zellen():
    """Zellen, deren Bild nur grob zum Zug passt (der Wahre bekommt die höchste, aber keine eindeutige Wahrscheinlichkeit), ergeben die Partie, wenn die Folge legal sein muss."""
    import pf_ctc as C

    partie = ["e4", "e5", "Nf3", "Nc6", "Bb5", "a6"]
    zellen = []
    for ply, san in enumerate(partie):
        logp = np.full((8, len(C.ZEICHEN)), -9.0)
        for t, ziffer in enumerate(C.kodiere(san)[:8]):
            logp[t, ziffer] = -0.3
        for t in range(len(C.kodiere(san)), 8):
            logp[t, 0] = -0.1
        zellen.append(LS.ZellLesung(ply, False, san, logp))
    ent = LS.dekodiere(LS.FormularLesung(zellen), strahl=50)
    assert [e.san for e in ent] == partie
    assert all(0.0 < e.wahrscheinlichkeit <= 1.0 for e in ent)


def test_dekodiere_behaelt_das_matt_auch_wenn_danach_eine_leere_aussehende_zelle_folgt():
    """Eine Zelle nach dem Matt (Rauschen, ein Strich) darf die richtige Partie nicht aus dem Rennen werfen: Die beendete Partie zahlt nur, was die Zelle als leer unwahrscheinlich ist."""
    import pf_ctc as C

    partie = ["f3", "e5", "g4", "Qh4#"]
    zellen = []
    for ply, san in enumerate(partie + [""]):
        logp = np.full((8, len(C.ZEICHEN)), -9.0)
        ziffern = C.kodiere(san)[:8] if san else []
        for t, ziffer in enumerate(ziffern):
            logp[t, ziffer] = -0.3
        for t in range(len(ziffern), 8):
            logp[t, 0] = -0.1
        zellen.append(LS.ZellLesung(ply, False, san, logp))
    ent = LS.dekodiere(LS.FormularLesung(zellen), strahl=50)
    assert [e.san for e in ent] == partie


def _zelle(ply, san, alternativ=None, breite=10):
    """Zellbild als Verteilung: Zeichen von `san`; steht `alternativ` daneben, teilen sich beide Schreibweisen jede abweichende Stelle zur Hälfte."""
    import pf_ctc as C

    a = C.kodiere(san)
    b = C.kodiere(alternativ) if alternativ else a
    logp = np.full((breite, len(C.ZEICHEN)), -9.0)
    for t in range(breite):
        if t < len(a):
            if a[t] == b[t]:
                logp[t, a[t]] = -0.05
            else:
                logp[t, a[t]] = logp[t, b[t]] = -0.7
        else:
            logp[t, 0] = -0.05
    return LS.ZellLesung(ply, False, san, logp)


PARTIE = ["e4", "e5", "Nf3", "Nc6", "Bb5", "a6"]


def _lesung_mit_zweifel():
    zellen = [_zelle(i, s) for i, s in enumerate(PARTIE)]
    zellen[3] = _zelle(3, "Nc6", "Nf6")                          # Zelle 3: das Bild kann Nc6 oder Nf6 sein
    return LS.FormularLesung(zellen)


def test_unsichere_zelle_wird_markiert_sichere_nicht():
    ent = LS.dekodiere(_lesung_mit_zweifel(), strahl=50)
    assert [e.unsicher() for e in ent] == [False, False, False, True, False, False]
    assert ent[3].zellanteil == pytest.approx(0.5, abs=0.05) and ent[3].bild_alternativen[0][0] in ("Nf6", "Nc6")
    assert all(e.zellanteil > 0.95 for i, e in enumerate(ent) if i != 3)


def test_passt_schlecht_wenn_der_zug_nicht_zum_bild_passt():
    partie = ["e4", "e6", "Qh5", "Nc6", "Qxe5+"]                  # Zelle 1 zeigt e6, aber Qxe5+ gibt es nur, wenn Schwarz e5 gezogen hat
    zellen = [_zelle(i, s) for i, s in enumerate(partie)]
    ent = LS.dekodiere(LS.FormularLesung(zellen), strahl=50, strafdeckel=2.0)
    assert ent[1].san == "e5" and ent[1].passt_schlecht() and not ent[0].passt_schlecht()


def test_bestaetigte_zelle_entscheidet_und_der_rest_folgt():
    les = _lesung_mit_zweifel()
    ent = LS.dekodiere(les, strahl=50, fest={3: "Sf6"})            # deutsche Schreibweise, wie sie auf dem Formular steht
    assert [e.san for e in ent][3] == "Nf6"
    assert not ent[3].unsicher() or ent[3].zellanteil < 0.95       # die Zelle selbst bleibt im Ergebnis, sie wird nur nicht mehr als Zweifel gezeigt (das macht die App)


def test_nachsuche_mit_gedaechtnis_gibt_dasselbe_wie_eine_neue_suche():
    les = _lesung_mit_zweifel()
    d = LS.Dekodierer(les, strahl=50)
    erste = [e.san for e in d.lauf()]
    zweite = [e.san for e in d.lauf({3: "Nf6"})]
    frisch = [e.san for e in LS.dekodiere(les, strahl=50, fest={3: "Nf6"})]
    assert zweite == frisch and zweite[3] == "Nf6" and erste[:3] == zweite[:3]
    assert len(d.strahlen) == len(PARTIE) + 1
    zurueck = [e.san for e in d.lauf({})]                          # Bestätigung wieder weg: wie die erste Suche
    assert zurueck == erste


def test_bestaetigte_zelle_ohne_passenden_zug_meldet_scheitern():
    d = LS.Dekodierer(_lesung_mit_zweifel(), strahl=50)
    d.lauf({2: "Sc3"})                                             # nach 1. e4 e5 geht Sc3, nach 3. ... aber Nf3 verlangen die Folgezellen nicht: lauf bleibt gültig
    assert d.gescheitert is None
    d.lauf({0: "Dh5"})                                             # im ersten Zug gibt es kein Dh5
    assert d.gescheitert == 0


def test_bild_hinweis_je_nach_grund():
    import pf_logik as L

    def e(**kw):
        return LS.Entscheidung(0, "Nd7", kw.pop("wahrscheinlichkeit", 1.0), kw.pop("alternativen", []), kw.pop("zellanteil", 1.0), kw.pop("bild_alternativen", []), kw.pop("passung", 0.0),
                               gesamtanteil=kw.pop("gesamtanteil", 1.0))

    schlecht = L.bild_hinweis(e(passung=-6.0, zellanteil=0.3, bild_alternativen=[("Nb6", 0.6)]), "de")
    assert schlecht.startswith("Die Zelle sieht deutlich anders aus, als Sd7 aussehen müsste") and "eher Sb6 (60 %)" in schlecht
    knapp = L.bild_hinweis(e(zellanteil=0.62, gesamtanteil=0.6, bild_alternativen=[("Nb6", 0.36)]), "de")
    assert knapp == "Das Bild ist nicht eindeutig: Sd7 (62 %), daneben Sb6 (36 %)." and "nur" not in knapp
    assert "verteilt sich auf viele andere" in L.bild_hinweis(e(zellanteil=0.6, gesamtanteil=0.5), "en")
    suche = L.bild_hinweis(e(wahrscheinlichkeit=0.7, alternativen=[("Nb6", 0.3)]), "en")
    assert suche == "Die Suche ist sich hier nicht ganz sicher: Nd7 (70 %), daneben Nb6 (30 %)."
    assert L.bild_hinweis(e(wahrscheinlichkeit=0.7, zellanteil=0.5, gesamtanteil=0.9), "en").startswith("Die Suche ist sich"), "mit Plausibilität klar: der Grund ist die Suche"
    assert "(98 %)" in L.bild_hinweis(e(wahrscheinlichkeit=0.988), "en"), "unter der Schwelle von 99 % darf nicht gerundet „99 %“ stehen"


GESTOERT = (1, 2, 3, 4, 20)          # Zeilen, deren Linie je Block nur aus einem Stück besteht (so sahen sie an einem Handyfoto aus): die Stückzahl allein verwirft sie


@pytest.mark.parametrize("breite", [1.0, 0.8, 1.4])
def test_zugnummern_halten_alle_zeilen_wenn_linien_in_der_zaehlung_ausfallen(breite):
    bild, mitten = liga_formular(durchgezogen=GESTOERT)
    bild = bild.resize((round(bild.width * breite), round(bild.height * breite)), Image.LANCZOS)
    raster, hinweise = V.finde(bild)
    assert (raster.bloecke, raster.zeilen) == (3, 20)
    assert any(h.startswith(V.NUMMERN_HINWEIS) for h in hinweise)
    boxen = R.zellboxen(*bild.size, raster)
    for n in (1, 4, 20, 21, 41, 60):
        a, b, c, d = boxen[n - 1][0]
        x, y = (v * breite for v in mitten[(n, 0)])
        assert a - 6 <= x <= c + 6 and b - 6 <= y <= d + 6, (n, (a, b, c, d), (x, y))


def test_ohne_zugnummern_gelten_die_linien_und_ein_hinweis_sagt_es():
    bild, _ = liga_formular(nummern=False)
    raster, hinweise = V.finde(bild)
    assert (raster.bloecke, raster.zeilen) == (3, 20)
    assert any("Zugnummern wurden nicht gefunden" in h for h in hinweise)


@pytest.mark.parametrize("winkel", [-2.0, -1.0, 1.0, 2.0])
def test_raster_finden_nimmt_das_linienformular_auch_bei_schiefer_aufnahme(winkel):
    bild, _ = liga_formular(drehung=winkel)
    raster, _ = R.raster_finden(bild, 30)
    assert raster.spaltenlage is not None and (raster.bloecke, raster.zeilen) == (3, 20)


def _reihe(start, n, schritt=50.0, hoehe=18):
    return [(start + i * schritt, hoehe) for i in range(n)]


def test_nummernreihe_ueberbrueckt_eine_verdeckte_nummer_aber_nicht_zwei():
    alle = _reihe(100, 20)
    assert V.nummernreihe(alle, 50.0) == pytest.approx([y for y, _ in alle])
    eine_fehlt = alle[:7] + alle[8:]
    assert V.nummernreihe(eine_fehlt, 50.0) == pytest.approx([y for y, _ in alle])
    zwei_fehlen = alle[:9] + alle[11:]
    assert len(V.nummernreihe(zwei_fehlen, 50.0)) == 9


def test_nummernreihe_nimmt_nur_gleich_hohe_zeichengruppen_im_zeilenabstand():
    kopf = [(20.0, 40), (50.0, 40)]                                            # höherer Kopftext im Zeilenabstand davor
    assert len(V.nummernreihe(kopf + _reihe(100, 12), 50.0)) == 12
    assert V.nummernreihe(_reihe(100, 12, schritt=70.0), 50.0) == []           # anderer Abstand als die Zeilen
    assert V.nummernreihe(_reihe(100, V.MIN_ZEILEN - 1), 50.0) == []           # zu wenige


def test_nummernkandidaten_lassen_linien_und_schwaerzungen_weg():
    streifen = np.zeros((200, 60), dtype=bool)
    streifen[20:38, 20:36] = True              # eine Nummer
    streifen[70:72, :] = True                  # Linie über die ganze Breite
    streifen[100:190, 10:30] = True            # viel höher als eine Zeile erlaubt
    assert V.nummern_kandidaten(streifen, 50.0) == [(28.5, 18)]


def test_zeilen_aus_nummern_braucht_zwei_uebereinstimmende_bloecke():
    maske = np.zeros((700, 600), dtype=bool)
    bloecke, pitch = [(180.0, 280.0), (480.0, 580.0)], 100.0
    for i in range(10):
        maske[100 + 50 * i:118 + 50 * i, 40:56] = True                         # Nummern nur links neben dem ersten Block
    assert V.zeilen_aus_nummern(maske, bloecke, pitch, 50.0) is None
    for i in range(10):
        maske[101 + 50 * i:119 + 50 * i, 340:356] = True
    mitten, anzahl = V.zeilen_aus_nummern(maske, bloecke, pitch, 50.0)
    assert anzahl == 2 and len(mitten) == 10 and mitten[0] == pytest.approx(109.0)


def test_linien_zu_nummern_rastet_ein_und_ergaenzt_fehlende_linien():
    nummern = [100.0 + 50 * i for i in range(10)]
    linien = [y + 12 for y in nummern]
    linien[3] += 4                                                              # leicht daneben: die erkannte Linie gilt
    del linien[9]                                                               # letzte Linie nicht erkannt
    grenzen = V.linien_zu_nummern(nummern, linien)
    assert len(grenzen) == 11 and grenzen[0] == pytest.approx(62.0)
    assert grenzen[4] == pytest.approx(266.0) and grenzen[10] == pytest.approx(562.0)


def _uhrzeit_zelle(zug="e4", zeit="90", zeit_y=4, zeit_x=150, schwarz_bis=None):
    zelle = Image.new("L", (220, 80), 225)
    d = ImageDraw.Draw(zelle)
    d.line([(0, 74), (220, 74)], fill=70, width=2)
    d.text((10, 30), zug, fill=40, font=ImageFont.load_default(size=36))
    if zeit:
        d.text((zeit_x, zeit_y), zeit, fill=40, font=ImageFont.load_default(size=22))
    return zelle


def test_hochgestellte_uhrzeit_wird_abgeschnitten():
    zelle = _uhrzeit_zelle()
    ohne = R.ohne_hochgestellte_uhrzeit(zelle)
    assert 70 <= ohne.width <= 150


def test_ohne_hochgestelltes_bleibt_die_zelle_wie_sie_ist():
    for zelle in (_uhrzeit_zelle(zeit=""), _uhrzeit_zelle(zug="0 - 0 - 0", zeit=""), _uhrzeit_zelle(zeit="Sf3", zeit_y=34),
                  _uhrzeit_zelle(zug="0 - 0 - 0", zeit=""), Image.new("L", (220, 80), 225), Image.new("L", (5, 5), 225)):
        assert R.ohne_hochgestellte_uhrzeit(zelle).size == zelle.size


def test_linienformular_zelle_reicht_links_ueber_den_linienanfang():
    bild, _ = liga_formular()
    raster, _ = V.finde(bild)
    boxen = R.zellboxen(*bild.size, raster)
    zellen = R.zellen(bild, raster)
    weiss, schwarz = boxen[0]
    assert zellen[0][0].width == weiss[2] - weiss[0] + round(R.LINKS_ZUGABE_LINIENFORMULAR * (weiss[2] - weiss[0]))
    assert zellen[0][1].width == schwarz[2] - schwarz[0]


def test_uhrzeiten_werden_nur_geschnitten_wenn_das_blatt_welche_hat():
    """Vereinzelte Treffer (in blasser Schrift reißen Striche) dürfen keinen Zug kappen: Entschieden wird für das ganze Blatt."""
    mit, ohne = _uhrzeit_zelle(), _uhrzeit_zelle(zeit="")
    viele = [[mit, mit] for _ in range(8)] + [[ohne, ohne] for _ in range(2)]
    assert [z.width < mit.width for z in R.uhrzeiten_abschneiden(viele)[0]] == [True, True]
    einzelne = [[mit, ohne]] + [[ohne, ohne] for _ in range(9)]
    assert R.uhrzeiten_abschneiden(einzelne)[0][0].width == mit.width
    leer = Image.new("L", (220, 80), 225)
    nur_leere = [[mit, leer]] + [[leer, leer] for _ in range(9)]                # leere Zellen zählen nicht zum Anteil
    assert R.uhrzeiten_abschneiden(nur_leere)[0][0].width < mit.width
    assert R.uhrzeiten_abschneiden([[leer, leer]])[0][0].width == leer.width


def test_linienformular_hat_drei_fassungen_je_zelle_die_tabelle_nur_eine():
    bild, _ = liga_formular()
    raster, _ = V.finde(bild)
    grund, breiter, ohne_linie = R.zellvarianten(bild, raster)
    assert len(grund) == len(breiter) == len(ohne_linie) == 60
    zusatz = breiter[0][1].width - grund[0][1].width
    assert zusatz == pytest.approx(R.RECHTS_ZUGABE_VARIANTE * grund[0][1].width, abs=1.5)
    assert ohne_linie[0][1].size == grund[0][1].size
    assert len(R.zellvarianten(bild, R.Raster(zeilen=3, bloecke=2))) == 1


def test_gedruckte_linie_wird_entfernt_blasse_schrift_bleibt():
    zelle = Image.new("L", (130, 60), 235)
    d = ImageDraw.Draw(zelle)
    d.line([(0, 55), (130, 55)], fill=40, width=2)
    d.text((20, 10), "e4", fill=190, font=ImageFont.load_default(size=36))
    sauber = np.asarray(R.ohne_gedruckte_linie(zelle))
    assert sauber[52:].min() == 235, "die Linie ist auf Papierton gesetzt"
    assert np.array_equal(sauber[:50], np.asarray(zelle)[:50]), "oberhalb ändert sich nichts"


def test_mittel_logp_mittelt_wahrscheinlichkeiten():
    a, b = np.log(np.array([[0.9, 0.1]])), np.log(np.array([[0.1, 0.9]]))
    assert np.exp(LS.mittel_logp([a, b])) == pytest.approx(np.array([[0.5, 0.5]]))
    assert LS.mittel_logp([a]) is a


def test_lese_formular_mittelt_ueber_die_fassungen():
    class Zaehler(ER.Erkenner):
        zeichen = LS.C.ZEICHEN

        def __init__(self):
            self.aufrufe = []

        def logp(self, zelle, ply):
            self.aufrufe.append(ply)
            p = np.full((4, len(self.zeichen)), -9.0)
            p[:, 0] = 0.0
            return p

    bild, _ = liga_formular(texte={(1, 0): "e4"}, blass=False)
    raster, _ = V.finde(bild)
    erkenner = Zaehler()
    lesung = LS.lese_formular(bild, raster, erkenner)
    assert lesung.beschrieben() == 1 and erkenner.aufrufe == [0, 0, 0]


def _seitlich_gekippt(bild, k, links=True, fuell=(250, 246, 190)):
    """Das Blatt so, wie es seitlich gekippt fotografiert aussieht: Eine Seite ist um 2 * k der Höhe kürzer."""
    w, h = bild.size
    quad = [(0, k * h), (w, 0), (w, h), (0, (1 - k) * h)] if links else [(0, 0), (w, k * h), (w, (1 - k) * h), (0, h)]
    return bild.transform((w, h), Image.PERSPECTIVE, E.perspektive_koeffizienten(quad, [(0, 0), (w, 0), (w, h), (0, h)]), Image.BICUBIC, fillcolor=fuell)


BESCHRIEBEN = [(n, s) for n in (1, 2, 10, 19, 20, 21, 30, 40, 41, 50, 60) for s in (0, 1)]


def test_flaches_blatt_hat_keinen_faecher_und_wird_nur_gedreht():
    bild, _ = liga_formular(drehung=0.8)
    _, faecher, _ = V.schaetze_faecher(bild)
    assert abs(faecher) < V.FAECHER_MIN
    raster, _ = V.finde(bild)
    assert raster.ecken is None


@pytest.mark.parametrize("k,links", [(0.02, True), (0.02, False), (0.035, True), (0.035, False)])
def test_seitlich_gekipptes_foto_wird_entzerrt_und_jede_zelle_trifft_ihre_schrift(k, links):
    bild, _ = liga_formular(texte={ort: "Sf3" for ort in BESCHRIEBEN}, blass=False)
    gekippt = _seitlich_gekippt(bild, k, links)
    _, faecher, gewinn = V.schaetze_faecher(gekippt)
    assert (faecher > 0) == links and abs(faecher) >= V.FAECHER_MIN and gewinn >= V.FAECHER_GEWINN
    raster, hinweise = R.raster_finden(gekippt, 30)
    assert raster.ecken is not None and raster.spaltenlage is not None and (raster.bloecke, raster.zeilen) == (3, 20)
    assert any("Perspektive entzerrt" in h for h in hinweise)
    zellen = R.zellen(gekippt, raster)
    beschrieben = {(zug + 1, spalte) for zug, paar in enumerate(zellen) for spalte, zelle in enumerate(paar) if not R.ist_leer(zelle)}
    assert beschrieben == set(BESCHRIEBEN), "genau die beschriebenen Zellen haben Schrift: keine Zeile verrutscht"


@pytest.mark.parametrize("neigung,faecher", [(0.0, 0.08), (0.03, -0.05), (-0.04, 0.0)])
def test_faecher_ecken_legen_jede_linie_des_faechers_waagerecht(neigung, faecher):
    """Rechnerische Probe ohne Bild: Punkte auf einer Linie mit der Steigung ihrer Höhe landen im entzerrten Bild auf derselben Höhe."""
    breite, hoehe = 1500, 2000
    ecken = V.faecher_ecken(neigung, faecher, breite, hoehe)
    quelle = [(x * breite, y * hoehe) for x, y in ecken]
    assert quelle[0][0] == quelle[3][0] == 0 and quelle[1][0] == quelle[2][0] == breite and max(quelle[0][1], quelle[1][1]) <= 0.5 and min(quelle[2][1], quelle[3][1]) >= hoehe - 0.5
    ziel = [(0, 0), (1000, 0), (1000, 1000), (0, 1000)]
    a, b, c, d, e, f, g, h = E.perspektive_koeffizienten(quelle, ziel)                  # Quellbild -> entzerrtes Bild

    def entzerrt_y(x, y):
        return (d * x + e * y + f) / (g * x + h * y + 1)

    for y_mitte in (100, 700, 1300, 1900):
        steigung = neigung - faecher / 2 + faecher * y_mitte / hoehe
        werte = [entzerrt_y(x, y_mitte + steigung * (x - breite / 2)) for x in (50, 500, 750, 1000, 1450)]
        assert max(werte) - min(werte) < 0.05, (y_mitte, werte)
