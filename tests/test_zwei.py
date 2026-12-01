"""Zwei Formulare derselben Partie gemeinsam entschlüsseln (`pf_zwei`), mit simulierten Lesungen: Versatz erkennen, Länge selbst bestimmen, bestätigte Züge, Nachrechnen der Punkte."""
import numpy as np
import pytest
from test_lesen import OPER, lesung_aus
from test_suche_plausibel import zelle

import pf_brett as B
import pf_lesen as L
import pf_plausibel as PL
import pf_zwei as Z


def blatt(seed: int, sans=OPER, unsicher=0.15, falsch=0.08) -> L.FormularLesung:
    return lesung_aus(sans, unsicher=unsicher, falsch=falsch, seed=seed)


def falsche(ent, sans=OPER) -> list:
    return [i for i, (e, s) in enumerate(zip(ent, sans)) if e.san.rstrip("+#") != s.rstrip("+#")]


def verdoppelt(les: L.FormularLesung, k: int) -> L.FormularLesung:
    return L._neu_gezaehlt(les.zellen[:k + 1] + [les.zellen[k]] + les.zellen[k + 1:])


def test_zwei_heile_blaetter_ergeben_die_partie_ohne_angenommene_fehler():
    d = Z.ZweiDekodierer(blatt(1), blatt(2))
    ent = d.lauf()
    assert len(ent) == len(OPER) and falsche(ent) == [] and d.aenderungen == () and d.gescheitert is None
    assert d.benutzt == tuple((i, i) for i in range(len(OPER))) and not any(e.frei for e in ent)
    assert all(a > 0.8 for a in d.uebereinstimmung(ent))


@pytest.mark.parametrize("x", [0, 1])
@pytest.mark.parametrize("art", ["fehlt", "doppelt"])
@pytest.mark.parametrize("k", [6, 17])
def test_fehler_auf_einem_blatt_wird_erkannt_und_ausgeglichen(x, art, k):
    paar = [blatt(1), blatt(2)]
    paar[x] = paar[x].ohne_zelle(k) if art == "fehlt" else verdoppelt(paar[x], k)
    d = Z.ZweiDekodierer(*paar)
    ent = d.lauf()
    assert len(ent) == len(OPER) and falsche(ent) in ([], [k])
    assert len(d.aenderungen) == 1 and d.aenderungen[0][:2] == (x, art) and abs(d.aenderungen[0][2] - k) <= 2


def test_ohne_versatzausgleich_liest_ein_versetztes_blatt_schlechter():
    paar = (blatt(1), blatt(2).ohne_zelle(6))
    assert falsche(Z.ZweiDekodierer(*paar).lauf()) == []
    assert falsche(Z.ZweiDekodierer(*paar, max_aenderungen=0).lauf()) != []


def test_derselbe_zug_fehlt_auf_beiden_blaettern():
    k = 14
    d = Z.ZweiDekodierer(blatt(1).ohne_zelle(k), blatt(2).ohne_zelle(k))
    ent = d.lauf()
    assert len(ent) == len(OPER) and falsche(ent) in ([], [k])
    assert sorted(x for x, _, _ in d.aenderungen) == [0, 1] and all(art == "fehlt" and abs(p - k) <= 2 for _, art, p in d.aenderungen)


@pytest.mark.parametrize("x", [0, 1])
def test_frueher_endendes_blatt_kostet_nichts(x):
    paar = [blatt(1), blatt(2)]
    paar[x] = L.FormularLesung(paar[x].zellen[:-6])
    d = Z.ZweiDekodierer(*paar)
    ent = d.lauf()
    assert len(ent) == len(OPER) and falsche(ent) == [] and d.aenderungen == ()
    assert [d.benutzt[i][x] for i in range(len(OPER) - 6, len(OPER))] == [None] * 6
    assert d.bilder(len(OPER) - 1)[x] == (x, None)


def test_ohne_zweite_zellen_bleibt_die_laenge_die_des_ersten_blatts():
    ent = Z.ZweiDekodierer(blatt(1), L.FormularLesung([])).lauf()
    assert len(ent) == len(OPER) and falsche(ent) == []
    assert Z.ZweiDekodierer(L.FormularLesung([]), L.FormularLesung([])).lauf() == []


def test_bestaetigter_zug_mit_gedaechtnis_gleicht_einer_neuen_suche():
    paar = (blatt(1, unsicher=0.2, falsch=0.2), blatt(2, unsicher=0.2, falsch=0.2).ohne_zelle(9))
    d = Z.ZweiDekodierer(*paar, strahl=40)
    erste = d.lauf()
    fest = {9: erste[9].san, 20: erste[20].san}
    mit = d.lauf(fest)
    assert mit == Z.ZweiDekodierer(*paar, strahl=40).lauf(fest) and d.gescheitert is None
    assert mit[9].san == erste[9].san and mit[20].san == erste[20].san
    assert d.lauf({}) == erste, "Bestätigungen zurückgenommen: wie die erste Suche"


def test_unmoegliche_bestaetigung_meldet_scheitern():
    d = Z.ZweiDekodierer(blatt(1), blatt(2), strahl=20)
    assert d.lauf({0: "Dh5"}) == [] and d.gescheitert == 0
    assert falsche(d.lauf({})) == [] and d.gescheitert is None


def test_punkte_jeder_hypothese_werden_unabhaengig_nachgerechnet():
    """Zufällige Zellbilder auf zwei verschieden langen Blättern: Punktzahl = Summe über die Halbzüge aus gedeckelter Bildsumme (je Zelle log P(Zug) minus bester Zeichenpfad)
    und gewichteter Plausibilität, minus Strafe je angenommener Änderung."""
    a = L.FormularLesung([zelle(i, rauschen=200 + i) for i in range(7)])
    b = L.FormularLesung([zelle(i, rauschen=300 + i) for i in range(9)])
    d = Z.ZweiDekodierer(a, b, strahl=6, strafdeckel=5.0, strafe=1.5)
    d.lauf()
    assert any(aend for _, _, _, _, _, aend, _ in d.strahlen[-1]), "bei so billigen Änderungen kommen welche vor"
    for ebene in d.strahlen[1:]:
        for punkte, st, folge, letzte, versatz, aend, benutzt in ebene:
            brett, verlauf, summe = B.Stellung.start(), [], 0.0
            for p, san in enumerate(folge):
                zuege = brett.legale_zuege()
                namen = [brett.san(z) for z in zuege]
                bild = np.zeros(len(namen))
                for les, i in zip((a, b), benutzt[p]):
                    if i is not None:
                        bild += np.array(L.zug_logwahrscheinlichkeiten(les.zellen[i].logp, namen)) - les.zellen[i].logp.max(axis=1).sum()
                j = namen.index(san)
                plaus = PL.log_wahrscheinlichkeiten(brett, zuege, verlauf[-1] if verlauf else None, verlauf[-2] if len(verlauf) > 1 else None)
                summe += max(bild[j], bild.max() - 5.0) + d.gewicht * plaus[j]
                verlauf.append(zuege[j])
                brett = brett.ausfuehren(zuege[j])
            assert punkte == pytest.approx(summe - 1.5 * len(aend), abs=1e-9) and st.fen() == brett.fen()
            verschoben = [sum(-1 if art == "fehlt" else 1 for x, art, _ in aend if x == nr) for nr in (0, 1)]
            assert list(versatz) == verschoben and all(abs(v) <= Z.MAX_VERSATZ for v in versatz) and len(aend) <= Z.MAX_AENDERUNGEN


def test_ausgerichtete_lesung_und_zellbilder():
    k = 8
    a, b = blatt(1), blatt(2).ohne_zelle(k)
    for i, c in enumerate(a.zellen):
        c.png = f"a{i}".encode()
    for i, c in enumerate(b.zellen):
        c.png = f"b{i}".encode()
    d = Z.ZweiDekodierer(a, b)
    d.lauf()
    les = d.ausgerichtet()
    assert [c.ply for c in les.zellen] == list(range(len(OPER))) and [c.png for c in les.zellen] == [c.png for c in a.zellen]
    assert d.bilder(len(OPER) - 1) == [(0, f"a{len(OPER) - 1}".encode()), (1, f"b{len(OPER) - 2}".encode())]
    with pytest.raises(NotImplementedError):
        d.uebernehmen(d, 3)


def test_fremdes_zweites_blatt_stimmt_kaum_ueberein():
    fremd = "d4 d5 c4 e6 Nc3 Nf6 Bg5 Be7 e3 O-O Nf3 h6 Bh4 b6 cxd5 Nxd5 Bxe7 Qxe7 Nxd5 exd5 Rc1 Be6 Qa4 c5 Qa3 Rc8 Be2 Kf8 O-O a5 Rc3 Nd7 Rfc1".split()
    d = Z.ZweiDekodierer(blatt(1), blatt(2, sans=fremd))
    ent = d.lauf()
    assert d.passt_nicht(ent), d.uebereinstimmung(ent)
    heil = Z.ZweiDekodierer(blatt(1), blatt(2))
    assert not heil.passt_nicht(heil.lauf())
