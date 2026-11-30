"""Die Plausibilitätsbewertung in der Strahlsuche (`pf_lesen.Dekodierer`): ihr Einfluss, ihre Grenzen und die Abkürzung, die kein Ergebnis ändern darf."""
import heapq

import numpy as np
import pytest

import pf_brett as B
import pf_ctc as C
import pf_lesen as L
import pf_plausibel as PL


def zelle(ply: int, *sans: str, rauschen: int | None = None) -> L.ZellLesung:
    """Zellbild, das zwischen den genannten Zügen nicht unterscheidet (gleiche Wahrscheinlichkeit je Zeichen); mit `rauschen` stattdessen zufällige Verteilungen (Seed)."""
    if rauschen is None:
        folgen = [C.kodiere(s) for s in sans]
        assert len({len(f) for f in folgen}) == 1, "gleich lange Schreibweisen"
        p = np.full((2 * len(folgen[0]) + 1, len(C.ZEICHEN)), 1e-6)
        p[0::2, 0] = 1.0                                                # Leerzeichen zwischen den Zeichen
        for f in folgen:
            for i, klasse in enumerate(f):
                p[2 * i + 1, klasse] += 1.0 / len(folgen)
    else:
        p = np.random.default_rng(rauschen).dirichlet(np.full(len(C.ZEICHEN), 0.15), size=9) + 1e-9
    return L.ZellLesung(ply, False, logp=np.log(p / p.sum(axis=1, keepdims=True)))


def test_bei_unentschiedenem_bild_gewinnt_der_uebliche_zug():
    les = L.FormularLesung([zelle(0, "e4", "h3")])                 # die Zeichen beider Züge gemischt: e4, e3, h4 und h3 passen gleich gut
    mit, ohne = L.dekodiere(les)[0], L.dekodiere(les, gewicht=0.0)[0]
    anteile = {mit.san: mit.wahrscheinlichkeit, **dict(mit.alternativen)}
    assert mit.san == "e4" and anteile["e4"] > anteile["h3"] + 0.15, "e4 ist als erster Zug weit üblicher als h3"
    assert ohne.wahrscheinlichkeit == pytest.approx(0.25, abs=0.01), "ohne die Bewertung entscheidet nichts zwischen den vier"
    assert mit.zellanteil == pytest.approx(0.25, abs=0.01) and mit.unsicher(), "die Markierung folgt weiter aus dem Bild: unentschieden bleibt unsicher"


def test_ein_klares_bild_setzt_sich_gegen_die_plausibilitaet_durch():
    assert L.dekodiere(L.FormularLesung([zelle(0, "h3")]))[0].san == "h3"


def test_freie_zelle_nimmt_den_ueblichsten_zug():
    ent = L.dekodiere(L.FormularLesung([L.freie_zelle(0)]))[0]
    st = B.Stellung.start()
    p = PL.log_wahrscheinlichkeiten(st, st.legale_zuege())
    assert ent.san == st.san(st.legale_zuege()[int(np.argmax(p))]) and ent.frei


def test_negatives_gewicht_wird_abgelehnt():
    with pytest.raises(ValueError, match="negativ"):
        L.Dekodierer(L.FormularLesung([zelle(0, "e4")]), gewicht=-0.1)


class _NieAbbrechen:
    """Ersatz für heapq: Die Liste der besten Punktzahlen bleibt leer, also bricht `_schritt` nie ab und bewertet jede Hypothese."""
    heappush = staticmethod(lambda liste, wert: None)
    heapreplace = staticmethod(lambda liste, wert: None)


def _verlauf(d: L.Dekodierer) -> list:
    return [[(h[0], h[2]) for h in strahl] for strahl in d.strahlen]


@pytest.mark.parametrize("seed,gewicht,strahl", [(1, 0.5, 20), (2, 0.5, 3), (3, 2.0, 12), (4, 0.0, 8)])
def test_abkuerzung_aendert_kein_ergebnis(monkeypatch, seed, gewicht, strahl):
    """Zufällige Zellbilder (der schwierige Fall: viele fast gleich gute Züge), dazu eine freie und später eine bestätigte Zelle."""
    zellen = [zelle(i, rauschen=100 * seed + i) for i in range(18)]
    zellen[7] = L.freie_zelle(7)
    les = L.FormularLesung(zellen)
    kurz = L.Dekodierer(les, strahl=strahl, gewicht=gewicht)
    ent = kurz.lauf()
    fest = {5: ent[5].san}
    ent_fest = kurz.lauf(fest)
    monkeypatch.setattr(L, "heapq", _NieAbbrechen)
    voll = L.Dekodierer(les, strahl=strahl, gewicht=gewicht)
    assert voll.lauf() == ent
    assert voll.lauf(fest) == ent_fest
    assert _verlauf(voll) == _verlauf(kurz)
    assert L.heapq is _NieAbbrechen and heapq is not _NieAbbrechen


def test_jede_hypothese_merkt_sich_ihre_letzten_beiden_zuege_und_die_punkte_stimmen():
    """Die Punktzahl jeder Hypothese ist die Summe aus Bildwert (mit Deckel) und gewichteter Plausibilität, unabhängig nachgerechnet."""
    les = L.FormularLesung([zelle(i, rauschen=7 + i) for i in range(6)])
    d = L.Dekodierer(les, strahl=4)
    d.lauf()
    for punkte, st, folge, letzte in d.strahlen[-1]:
        brett, verlauf, summe = B.Stellung.start(), [], 0.0
        for ply, san in enumerate(folge):
            zuege = brett.legale_zuege()
            namen = [brett.san(z) for z in zuege]
            bild = L.zug_logwahrscheinlichkeiten(les.zellen[ply].logp, namen)
            plaus = PL.log_wahrscheinlichkeiten(brett, zuege, verlauf[-1] if verlauf else None, verlauf[-2] if len(verlauf) > 1 else None)
            i = namen.index(san)
            summe += max(bild[i], max(bild) - d.strafdeckel) + d.gewicht * plaus[i]
            verlauf.append(zuege[i])
            brett = brett.ausfuehren(zuege[i])
        assert punkte == pytest.approx(summe, abs=1e-9)
        assert st.fen() == brett.fen() and letzte == (verlauf[-1], verlauf[-2])


@pytest.mark.parametrize("werte,markiert", [
    # (Anteil in der Suche, Zellanteil, Anteil mit Plausibilitaet, frei)
    ((1.0, 1.0, 1.0, False), False),
    ((0.995, 0.5, 0.9, False), False),        # Bild unklar, mit Plausibilitaet klar
    ((0.995, 0.9, 0.5, False), False),        # Bild klar, Plausibilitaet spricht dagegen
    ((0.995, 0.69, 0.69, False), True),
    ((0.995, 0.70, 0.10, False), False),
    ((0.989, 1.0, 1.0, False), True),         # die Suche ist nicht fast einig
    ((1.0, 1.0, 1.0, True), False),           # ohne Eintrag, aber nur ein legaler Zug
    ((1.0, 0.5, 0.99, True), True),           # ohne Eintrag gibt es kein Bild: die Plausibilitaet allein hebt die Markierung nicht auf
])
def test_markierungsregel(werte, markiert):
    suche, zell, gesamt, frei = werte
    e = L.Entscheidung(0, "e4", suche, [], zell, [], 0.0, frei, gesamt)
    assert e.unsicher() is markiert


@pytest.mark.parametrize("gewicht", [0.0, 0.5])
def test_gesamtanteil_wird_unabhaengig_nachgerechnet(gewicht):
    les = L.FormularLesung([zelle(i, rauschen=40 + i) for i in range(8)])
    d = L.Dekodierer(les, strahl=10, strafdeckel=3.0, gewicht=gewicht)
    ent = d.lauf()
    brett, verlauf = B.Stellung.start(), []
    for e in ent:
        zuege = brett.legale_zuege()
        namen = [brett.san(z) for z in zuege]
        bild = np.array(L.zug_logwahrscheinlichkeiten(les.zellen[e.ply].logp, namen))
        wert = np.maximum(bild, bild.max() - 3.0)
        if gewicht:
            wert = wert + gewicht * np.array(PL.log_wahrscheinlichkeiten(brett, zuege, verlauf[-1] if verlauf else None, verlauf[-2] if len(verlauf) > 1 else None))
        i = namen.index(e.san)
        assert e.gesamtanteil == pytest.approx(np.exp(wert[i] - np.logaddexp.reduce(wert)), abs=1e-9)
        verlauf.append(zuege[i])
        brett = brett.ausfuehren(zuege[i])

