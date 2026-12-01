"""Wie plausibel ist ein Zug in einer echten Partie? Ein kleines lineares Modell über Merkmale des Zugs (Softmax über die legalen Züge einer Stellung), gelernt aus
Lichess-Partien (`tools/plausibel_lernen.py`, Lichess-Datenbank, CC0). Die Strahlsuche (`pf_lesen.Dekodierer`) zählt log P(Zug | Stellung) mit einem Gewicht zum Bildwert dazu:
Passen zwei Züge ähnlich gut zum Zellbild, gewinnt der, den Menschen eher spielen.

Nur Standardbibliothek und numpy. Das Brett steht zusätzlich als Bitmasken da (Bit s = Feld s wie in `pf_brett`), weil die Suche sehr viele Angriffe prüft.
tests/test_oracle_plausibel.py rechnet dieselben Merkmale unabhängig mit python-chess nach (nur im Test).

Die Gewichte gelten nur für genau diese Merkmale: Wer eines ändert, muss neu lernen.
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np

import pf_brett as B

GEWICHTE_DATEI = Path(__file__).resolve().parent / "data" / "zugplausibilitaet.npy"

# --------------------------------------------------------------------------- Merkmalsnummern
_BLOECKE = (("figur", 6), ("schlaegt", 6), ("tausch", 14), ("ziel_angegriffen", 6), ("ziel_billiger", 6), ("flieht", 6), ("droht", 2), ("laesst_haengen", 4),
            ("rettet_andere", 1), ("schach", 3), ("rochade", 3), ("rochaderecht", 1), ("umwandlung", 2), ("wiedernehmen", 1), ("ziel_feld", 384), ("start_feld", 384),
            ("gleiche_figur", 2), ("abstand_gegner", 4), ("eroeffnung", 5))
START: dict[str, int] = {}
N_MERKMALE = 0
for _name, _n in _BLOECKE:
    START[_name] = N_MERKMALE
    N_MERKMALE += _n

# --------------------------------------------------------------------------- Angriffstabellen
ARTEN = "PNBRQK"
BAUER, SPRINGER, LAEUFER, TURM, DAME, KOENIG = range(6)
WERT = (1, 3, 3, 5, 9, 100)
BIT = tuple(1 << s for s in range(64))


def _maske(felder) -> int:
    m = 0
    for s in felder:
        m |= BIT[s]
    return m


_SPRUNG_N = tuple(_maske(B.SPRUNG["N"][s]) for s in range(64))
_SPRUNG_K = tuple(_maske(B.SPRUNG["K"][s]) for s in range(64))
# Felder, die ein Bauer der Farbe (0 Weiß, 1 Schwarz) von s aus angreift
_BAUER = tuple(tuple(_maske(t for t in (B._schritt(s, -1, d), B._schritt(s, 1, d)) if t is not None) for s in range(64)) for d in (1, -1))


class _Gleiter:
    """Angriffe eines Läufers oder Turms: nur die Felder, deren Besetzung etwas ändert (alle Strahlfelder außer dem letzten), bilden den Schlüssel; jedes Ergebnis wird einmal gerechnet."""

    def __init__(self, art: str):
        self.strahlen = tuple(B.STRAHLEN[art][s] for s in range(64))
        self.maske = tuple(_maske(t for strahl in self.strahlen[s] for t in strahl[:-1]) for s in range(64))
        self.tabelle: tuple = tuple({} for _ in range(64))

    def __call__(self, s: int, belegt: int) -> int:
        k = belegt & self.maske[s]
        wert = self.tabelle[s].get(k)
        if wert is None:
            wert = 0
            for strahl in self.strahlen[s]:
                for t in strahl:
                    wert |= BIT[t]
                    if k & BIT[t]:
                        break
            self.tabelle[s][k] = wert
        return wert


_laeufer = _Gleiter("B")
_turm = _Gleiter("R")
# alle Strahlfelder ohne Rücksicht auf Figuren: Steht dort kein passender Gleiter, braucht dessen Angriff nicht nachgeschlagen zu werden
_GERADEN = tuple(_maske(B.GERADEN[s]) for s in range(64))
_DIAGONALEN = tuple(_maske(B.DIAGONALEN[s]) for s in range(64))


def _angreifer(bb: list, farbe: int, s: int, belegt: int) -> int:
    """Figuren der Farbe `farbe` (nach den Masken `bb`), die das Feld s angreifen, wenn die Felder `belegt` besetzt sind; nur Figuren auf besetzten Feldern zählen."""
    o = 6 * farbe
    treffer = (_SPRUNG_N[s] & bb[o + SPRINGER]) | (_SPRUNG_K[s] & bb[o + KOENIG]) | (_BAUER[1 - farbe][s] & bb[o + BAUER])
    dame = bb[o + DAME]
    gerade = (bb[o + TURM] | dame) & _GERADEN[s]
    if gerade:
        treffer |= _turm(s, belegt) & gerade
    schraeg = (bb[o + LAEUFER] | dame) & _DIAGONALEN[s]
    if schraeg:
        treffer |= _laeufer(s, belegt) & schraeg
    return treffer & belegt


def _felder(maske: int):
    while maske:
        unten = maske & -maske
        yield unten.bit_length() - 1
        maske ^= unten


def _billigster(bb: list, farbe: int, maske: int) -> tuple[int, int]:
    """(Feld, Art) des billigsten Angreifers aus `maske`; bei gleichem Wert (Springer und Läufer) der auf dem kleinsten Feld."""
    o = 6 * farbe
    for gruppe, arten in ((bb[o], (BAUER,)), (bb[o + 1] | bb[o + 2], (SPRINGER, LAEUFER)), (bb[o + 3], (TURM,)), (bb[o + 4], (DAME,)), (bb[o + 5], (KOENIG,))):
        treffer = maske & gruppe
        if treffer:
            s = (treffer & -treffer).bit_length() - 1
            return s, arten[0] if len(arten) == 1 or bb[o + arten[0]] & BIT[s] else arten[1]
    raise ValueError("keine Figur in der Maske")


def _tausch(bb: list, belegt: int, von: int, nach: int, art: int, geschlagen: int, farbe: int) -> int:
    """Statische Abtauschbewertung (Swap-Verfahren) auf `nach`, nachdem die Figur von `von` dorthin gezogen ist: Materialgewinn der ziehenden Seite. `bb` ist die Stellung vor dem Zug."""
    gewinn = [geschlagen]
    belegt = (belegt & ~BIT[von]) | BIT[nach]
    auf_feld = WERT[art]
    seite = 1 - farbe
    for _ in range(32):
        maske = _angreifer(bb, seite, nach, belegt) & ~BIT[nach]
        if not maske:
            break
        s, a = _billigster(bb, seite, maske)
        if a == KOENIG and _angreifer(bb, 1 - seite, nach, belegt & ~BIT[s]) & ~BIT[nach]:
            break
        gewinn.append(auf_feld - gewinn[-1])
        auf_feld = WERT[a]
        belegt &= ~BIT[s]
        seite = 1 - seite
    for i in range(len(gewinn) - 1, 0, -1):
        gewinn[i - 1] = -max(-gewinn[i - 1], gewinn[i])
    return gewinn[0]


# Felder, deren Besetzung etwas daran ändern kann, wer s angreift oder deckt: alle Geraden und Diagonalen durch s (bis zum Rand) und die Springerfelder. Die Beziehung gilt in beide Richtungen.
_EINFLUSS = tuple(_maske(t for strahl in B.STRAHLEN["Q"][s] for t in strahl) | _SPRUNG_N[s] for s in range(64))


def _verlust(bb: list, belegt: int, farbe: int, s: int, wert: int) -> int:
    """Was die Figur vom Wert `wert` auf s durch Schlagen verlieren kann: alles, wenn sie angegriffen und ungedeckt ist, sonst den Abstand zu einem billigeren Angreifer."""
    gegner = 1 - farbe
    angriff = _angreifer(bb, gegner, s, belegt)
    if not angriff:
        return 0
    if not _angreifer(bb, farbe, s, belegt):
        return wert
    return max(0, wert - WERT[_billigster(bb, gegner, angriff)[1]])


def _stufe_tausch(t: int) -> int:
    return 0 if t <= -5 else 1 if t <= -3 else 2 if t < 0 else 3 if t == 0 else 4 if t <= 2 else 5 if t <= 4 else 6


def _abstand(a: int, b: int) -> int:
    return max(abs(a % 8 - b % 8), abs(a // 8 - b // 8))


# --------------------------------------------------------------------------- Merkmale
def merkmale(st: B.Stellung, zuege: list, letzter: B.Zug | None = None, davor: B.Zug | None = None) -> list[list[int]]:
    """Je Zug aus `zuege` die Nummern der zutreffenden Merkmale, aus Sicht der Seite am Zug. `letzter` ist der letzte Zug des Gegners, `davor` der eigene Zug davor."""
    ich = 0 if st.am_zug == "w" else 1
    gegner = 1 - ich
    bb = [0] * 12
    art_auf = [-1] * 64
    farbmaske = [0, 0]
    for s, (farbe, buchstabe) in st.figuren.items():
        f, a = (0 if farbe == "w" else 1), ARTEN.index(buchstabe)
        bb[6 * f + a] |= BIT[s]
        farbmaske[f] |= BIT[s]
        art_auf[s] = a
    belegt = farbmaske[0] | farbmaske[1]
    # je eigener Figur (ohne König): (Feld, Wert, was sie vor dem Zug verlieren kann), die größten Verluste zuerst
    vorher = [(s, WERT[art_auf[s]], _verlust(bb, belegt, ich, s, WERT[art_auf[s]])) for s in _felder(farbmaske[ich]) if art_auf[s] != KOENIG]
    vorher.sort(key=lambda f: -f[2])
    vorher_haengt = vorher[0][2] if vorher else 0
    eigene_rechte = any(c in st.rochade for c in ("KQ" if ich == 0 else "kq"))
    alle = []
    for z in zuege:
        von, nach = z.von, z.nach
        art = art_auf[von]
        neu_art = ARTEN.index(z.umw) if z.umw else art
        en_passant = art == BAUER and nach == st.ep and von % 8 != nach % 8 and art_auf[nach] < 0
        opfer = BAUER if en_passant else art_auf[nach]
        rochade = art == KOENIG and abs(nach - von) == 2
        merk = [START["figur"] + art]
        if opfer >= 0:
            merk.append(START["schlaegt"] + opfer)
        t = _tausch(bb, belegt, von, nach, neu_art, WERT[opfer] if opfer >= 0 else 0, ich)
        merk.append(START["tausch"] + _stufe_tausch(t) + (7 if opfer >= 0 else 0))
        angegriffen_vorher = _angreifer(bb, gegner, von, belegt)

        # Stellung nach dem Zug, nur als Masken
        nach_bb = bb.copy()
        nach_bb[6 * ich + art] &= ~BIT[von]
        nach_bb[6 * ich + neu_art] |= BIT[nach]
        eigene = (farbmaske[ich] & ~BIT[von]) | BIT[nach]
        fremde = farbmaske[gegner]
        betroffen = _EINFLUSS[von] | _EINFLUSS[nach]
        if opfer >= 0:
            weg = (nach - 8 if ich == 0 else nach + 8) if en_passant else nach
            nach_bb[6 * gegner + opfer] &= ~BIT[weg]
            fremde &= ~BIT[weg]
            betroffen |= _EINFLUSS[weg]
        turm_von = turm_nach = -1
        if rochade:
            turm_von, turm_nach = (nach + 1, nach - 1) if nach > von else (nach - 2, nach + 1)
            nach_bb[6 * ich + TURM] = (nach_bb[6 * ich + TURM] & ~BIT[turm_von]) | BIT[turm_nach]
            eigene = (eigene & ~BIT[turm_von]) | BIT[turm_nach]
            betroffen |= _EINFLUSS[turm_von] | _EINFLUSS[turm_nach]
        nach_belegt = eigene | fremde

        angriff = _angreifer(nach_bb, gegner, nach, nach_belegt)
        if angriff:
            if not _angreifer(nach_bb, ich, nach, nach_belegt):
                merk.append(START["ziel_angegriffen"] + art)
            if art != KOENIG and WERT[_billigster(nach_bb, gegner, angriff)[1]] < WERT[neu_art]:
                merk.append(START["ziel_billiger"] + art)
        elif angegriffen_vorher:
            merk.append(START["flieht"] + art)

        if neu_art == BAUER:
            reichweite = _BAUER[ich][nach]
        elif neu_art == SPRINGER:
            reichweite = _SPRUNG_N[nach]
        elif neu_art == KOENIG:
            reichweite = _SPRUNG_K[nach]
        else:
            reichweite = (_laeufer(nach, nach_belegt) if neu_art != TURM else 0) | (_turm(nach, nach_belegt) if neu_art != LAEUFER else 0)
        ziele = reichweite & fremde & ~nach_bb[6 * gegner + KOENIG]
        if ziele:
            o = 6 * gegner
            if any(WERT[a] > WERT[neu_art] and ziele & nach_bb[o + a] for a in (BAUER, SPRINGER, LAEUFER, TURM, DAME)):
                merk.append(START["droht"])
            if any(not _angreifer(nach_bb, gegner, s, nach_belegt) for s in _felder(ziele)):
                merk.append(START["droht"] + 1)

        # Größter Verlust einer anderen eigenen Figur nach dem Zug (die gezogene zählt nicht). Neu gerechnet wird nur, wo sich etwas geändert haben kann.
        danach = 0
        for s, wert, alt in vorher:
            if s == von:
                continue
            if s == turm_von:
                s = turm_nach
            elif not betroffen & BIT[s]:
                if alt > danach:
                    danach = alt
                continue
            if wert > danach:                          # sonst kann diese Figur den bisher größten Verlust nicht übertreffen
                v = _verlust(nach_bb, nach_belegt, ich, s, wert)
                if v > danach:
                    danach = v
        if danach > vorher_haengt:
            merk.append(START["laesst_haengen"] + (0 if danach <= 1 else 1 if danach <= 3 else 2 if danach <= 5 else 3))
        elif danach < vorher_haengt:
            merk.append(START["rettet_andere"])

        koenig = nach_bb[6 * gegner + KOENIG]
        if koenig and _angreifer(nach_bb, ich, koenig.bit_length() - 1, nach_belegt):
            if not st.ausfuehren(z).hat_legalen_zug():
                merk.append(START["schach"] + 2)
            else:
                merk.append(START["schach"] + (0 if not angriff else 1))

        if rochade:
            merk.append(START["rochade"] + (0 if nach % 8 > 4 else 1))
        if art in (KOENIG, TURM) and not rochade and eigene_rechte:
            merk.append(START["rochaderecht"])
        if z.umw:
            merk.append(START["umwandlung"] + (0 if z.umw == "Q" else 1))
        if letzter is not None:
            if opfer >= 0 and nach == letzter.nach:
                merk.append(START["wiedernehmen"])
            merk.append(START["abstand_gegner"] + min(3, _abstand(nach, letzter.nach)))
        n, v = (nach, von) if ich == 0 else (nach ^ 56, von ^ 56)              # Schwarz an der Mitte gespiegelt: beide Seiten teilen sich die Feldmerkmale
        merk.append(START["ziel_feld"] + art * 64 + n)
        merk.append(START["start_feld"] + art * 64 + v)
        if davor is not None and von == davor.nach:
            merk.append(START["gleiche_figur"] + (1 if nach == davor.von else 0))
        if st.zugnummer <= 10:
            if art in (SPRINGER, LAEUFER) and von // 8 == (0 if ich == 0 else 7):
                merk.append(START["eroeffnung"])
            if art == DAME:
                merk.append(START["eroeffnung"] + 1)
            if art == BAUER and nach % 8 in (3, 4):
                merk.append(START["eroeffnung"] + 2)
            if art == BAUER and nach % 8 in (0, 7):
                merk.append(START["eroeffnung"] + 3)
            if davor is not None and von == davor.nach:
                merk.append(START["eroeffnung"] + 4)
        alle.append(merk)
    return alle


# --------------------------------------------------------------------------- Bewertung
_gewichte: list | None = None


def gewichte() -> list:
    global _gewichte
    if _gewichte is None:
        w = np.load(GEWICHTE_DATEI, allow_pickle=False)
        if w.shape != (N_MERKMALE,):
            raise ValueError(f"{GEWICHTE_DATEI.name}: {w.shape} statt ({N_MERKMALE},) Gewichte; Merkmale und Gewichte passen nicht zusammen")
        _gewichte = w.tolist()
    return _gewichte


def log_wahrscheinlichkeiten(st: B.Stellung, zuege: list, letzter: B.Zug | None = None, davor: B.Zug | None = None) -> list[float]:
    """log P(Zug | Stellung) für jeden Zug aus `zuege` (alle legalen Züge; die Wahrscheinlichkeiten summieren sich zu 1)."""
    if not zuege:
        return []
    w = gewichte()
    punkte = [sum([w[i] for i in a]) for a in merkmale(st, zuege, letzter, davor)]
    hoechste = max(punkte)
    norm = hoechste + math.log(sum([math.exp(p - hoechste) for p in punkte]))
    return [p - norm for p in punkte]
