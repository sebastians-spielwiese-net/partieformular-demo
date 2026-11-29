"""Formulare mit gedruckten Zeilenlinien, aber ohne senkrechte Linien finden (Pillow und numpy).

Viele Ligaformulare haben keine Tabellenränder: Zu jeder Zelle gehört nur eine gedruckte Linie unter der Schrift, Weiß und Schwarz stehen nebeneinander (Schwarz oft hinterlegt),
und drei Blöcke zu je 20 Zügen füllen die Seite. Der Raster-Finder `pf_entzerren` sucht senkrechte Linien und scheitert hier. Dieses Modul liest die Struktur aus den Zeilenlinien:

1. Das Bild wird gerade gerichtet (`pf_raster.schaetze_drehung`) und auf eine feste Breite gebracht, damit die Pixelschwellen nicht von der Auflösung des Fotos abhängen.
   Laufen die Zeilenlinien fächerförmig zusammen (seitlich gekipptes Foto), wird statt der Drehung die Perspektive entzerrt (`schaetze_faecher`, `faecher_ecken`).
2. Waagerechte Linien: Pixelzeilen mit einem langen dunklen Lauf; gleichmäßig verteilte Linien geben den ungefähren Zeilenabstand.
3. Spalten: Auf jeder Zeilenlinie stehen kurze Linienstücke, eines je Zelle. Stücke gleicher Lage bilden eine Spalte; zwei benachbarte Spalten sind Weiß und Schwarz eines Blocks.
4. Zeilen: Links neben jedem Block stehen die gedruckten Zugnummern. Sie werden nicht gelesen, sondern gezählt: eine gleichmäßige Reihe kleiner, gleich hoher Zeichengruppen.
   Anzahl und Lage der Zeilen kommen daraus, die Linien dienen zum genauen Einrasten. Allein aus den Linien fehlten Zeilen am Anfang oder Ende, sobald auf einer Linie zu wenige
   getrennte Stücke übrig waren. Finden sich keine übereinstimmenden Nummern, gilt die Linienfolge.

Das Ergebnis ist ein `Raster` mit `zeilenlinien` und `spaltenlage`, die genau diese Lage festhalten (Blöcke dürfen Abstand haben, Zeilenlinien liegen, wo sie gedruckt sind).
`bereinigen` bleibt aus: Die Zellbereinigung (`pf_raster.bereinige_zelle`: Papierton abziehen, Linien löschen, Schrift aufrichten) verbesserte das Lesen mit dem jetzigen Modell nicht
(Beispielscan, 95 Zellen: ohne Bereinigung 15 exakt gelesen und der wahre Zug bei 71 % auf Rang 1, mit Papier und Linien 13 bis 14, mit allem 10 und 53 %).
Nur die gedruckte Linie zu entfernen, ohne den Kontrast zu ändern, half dagegen; diese Fassung geht zusammen mit der unveränderten und einer breiteren in ein Mittel ein (`pf_raster.zellvarianten`).
"""
from __future__ import annotations

import numpy as np
from PIL import Image

import pf_raster as R
from pf_entzerren import entzerrt, tinte

MIN_ZEILEN = 8
ANALYSE_BREITE = 1200
FAECHER_BREITE = 600            # Breite, bei der die Neigung der Linien geschätzt wird
FAECHER_MIN = 0.01              # Unterschied der Linienneigung zwischen oben und unten, ab dem die Perspektive entzerrt wird ...
FAECHER_GEWINN = 1.1            # ... wenn die Zeilen damit um diesen Faktor schärfer werden als durch Drehen allein (an einem flachen Scan: 1,01)
NUMMERN_HINWEIS = "Zeilen nach den gedruckten Zugnummern gezählt"
MIN_LAUF_ANTEIL = 0.05          # Anteil der Bildbreite, den ein Lauf mindestens haben muss, um zur Zeilenlinie zu zählen (eine Zellenlinie ist etwa 11 % breit)
LAUF_TOLERANZ = 12              # Pixel: Abstand, bis zu dem Stücke gleicher Spalte zusammengehören


def _laeufe(zeile: np.ndarray, mindest: int) -> list[tuple[int, int]]:
    """Läufe von True (x0, x1) mit mindestens `mindest` Pixeln; Lücken bis zwei Pixel werden überbrückt."""
    z = zeile.astype(np.int8)
    d = np.diff(np.concatenate(([0], z, [0])))
    starts, ends = np.where(d == 1)[0], np.where(d == -1)[0] - 1
    out: list[tuple[int, int]] = []
    for a, b in zip(starts, ends):
        if out and a - out[-1][1] <= 3:
            out[-1] = (out[-1][0], int(b))
        else:
            out.append((int(a), int(b)))
    return [(a, b) for a, b in out if b - a + 1 >= mindest]


def zeilenlinien_finden(maske: np.ndarray) -> list[tuple[float, list[tuple[int, int]]]]:
    """Waagerechte Linien als (y-Mitte, Linienstücke) von oben nach unten: Pixelzeilen mit mindestens einem Lauf von 5 % der Bildbreite, in Gruppen zusammengefasst.
    Die Stücke (x0, x1) stammen aus der Pixelzeile der Gruppe mit den meisten Stücken."""
    h, w = maske.shape
    mindest = max(40, int(MIN_LAUF_ANTEIL * w))
    gruppen: list[list[int]] = []
    laeufe = {}
    for y in range(h):
        stuecke = _laeufe(maske[y], mindest)
        if stuecke:
            laeufe[y] = stuecke
            if gruppen and y - gruppen[-1][-1] <= 3:
                gruppen[-1].append(y)
            else:
                gruppen.append([y])
    out = []
    for g in gruppen:
        beste = max(g, key=lambda y: len(laeufe[y]))
        out.append((float(np.mean(g)), laeufe[beste]))
    return out


def gleichmaessige_folge(ys: list[float], toleranz: float = 0.07, mindest: int = MIN_ZEILEN) -> list[float]:
    """Die längste Folge gleich weit voneinander entfernter Linien (Schritt p, jede Linie höchstens `toleranz` * p neben dem erwarteten Ort)."""
    bester: list[float] = []
    n = len(ys)
    for i in range(n - 1):
        for j in range(i + 1, min(n, i + 6)):
            p = ys[j] - ys[i]
            if p < 12:
                continue
            folge = [ys[i]]
            erwartet = ys[i]
            while True:
                erwartet += p
                nah = [y for y in ys if abs(y - erwartet) <= toleranz * p]
                if not nah:
                    break
                y = min(nah, key=lambda v: abs(v - erwartet))
                folge.append(y)
                erwartet = y
                p = (folge[-1] - folge[0]) / (len(folge) - 1)
            if len(folge) > len(bester):
                bester = folge
    return bester if len(bester) >= mindest else []


def _spaltenenden(maske: np.ndarray, linien: list[float]) -> list[float]:
    """Rechte Enden der Linienstücke auf den Zeilenlinien, zu Spalten zusammengefasst (x1 je Spalte). Das rechte Ende bleibt an jeder Zeile gleich; der Anfang einer blassen Linie
    reißt dort ab, wo Schrift darüber liegt, und ein Strich über Weiß und Schwarz hat gar keine Lücke dazwischen. Gebraucht werden Enden auf mindestens einem Viertel der Linien."""
    h, w = maske.shape
    mindest = max(30, int(0.04 * w))
    enden: list[int] = []
    for y in linien:
        yi = int(round(y))
        band = maske[max(0, yi - 4):yi + 5].any(axis=0)
        enden += [b for _, b in _laeufe(band, mindest)]
    cluster: list[list[int]] = []
    for e in sorted(enden):
        if cluster and e - cluster[-1][-1] <= 0.7 * LAUF_TOLERANZ:
            cluster[-1].append(e)
        else:
            cluster.append([e])
    return [float(np.median(c)) for c in cluster if len(c) >= max(3, 0.25 * len(linien))]


def _bloecke(enden: list[float]) -> tuple[list[tuple[float, float]], float]:
    """Weiß und Schwarz eines Blocks sind zwei Spalten im Abstand einer Zellenbreite (die kleinste Differenz benachbarter Enden). Rückgabe: Paare (Ende Weiß, Ende Schwarz) und die Zellenbreite."""
    if len(enden) < 2:
        return [], 0.0
    diffs = [b - a for a, b in zip(enden, enden[1:])]
    pitch = min(diffs)
    paare = []
    i = 0
    while i < len(enden) - 1:
        if abs((enden[i + 1] - enden[i]) - pitch) <= 0.2 * pitch:
            paare.append((enden[i], enden[i + 1]))
            i += 2
        else:
            i += 1
    return paare, pitch


def _abschnitte(zeilen: np.ndarray) -> list[tuple[int, int]]:
    """Zusammenhängende True-Abschnitte eines Zeilenprofils, ohne Lücken zu überbrücken."""
    d = np.diff(np.concatenate(([0], zeilen.astype(np.int8), [0])))
    return [(int(a), int(b)) for a, b in zip(np.where(d == 1)[0], np.where(d == -1)[0] - 1)]


def nummern_kandidaten(streifen: np.ndarray, schritt: float) -> list[tuple[float, int]]:
    """Zeichengruppen im Nummernstreifen als (y-Mitte, Höhe). Eine gedruckte Zugnummer ist deutlich niedriger als eine Zeile und füllt den Streifen nicht in der Breite;
    Linien, Kopftext und Schwärzungen reichen oft über fast den ganzen Streifen."""
    breite = streifen.shape[1]
    out = []
    for a, b in _abschnitte(streifen.sum(axis=1) >= 2):
        hoehe = b - a + 1
        if not 0.2 * schritt <= hoehe <= 0.75 * schritt:
            continue
        spalten = np.where(streifen[a:b + 1].any(axis=0))[0]
        if spalten[-1] - spalten[0] + 1 > 0.8 * breite:
            continue
        out.append(((a + b) / 2, hoehe))
    return out


def nummernreihe(kandidaten: list[tuple[float, int]], schritt: float) -> list[float]:
    """Die längste Reihe gleich hoher Zeichengruppen im Abstand einer Zeile (`schritt` aus den Linien, auf 15 % genau). Eine einzelne verdeckte Nummer wird überbrückt
    (ihr Platz wird eingesetzt), zwei hintereinander beenden die Reihe. Leer, wenn weniger als `MIN_ZEILEN` Nummern wirklich gefunden wurden."""
    beste: list[float] = []
    beste_echt = 0
    for i, (start, hoehe) in enumerate(kandidaten):
        gleich = [y for y, h in kandidaten[i:] if 0.7 * hoehe <= h <= 1.35 * hoehe]
        folge, echt, p, luecke = [start], 1, schritt, False
        while True:
            erwartet = folge[-1] + p
            nah = [y for y in gleich if abs(y - erwartet) <= 0.15 * p]
            if nah:
                folge.append(min(nah, key=lambda v: abs(v - erwartet)))
                neu = (folge[-1] - folge[0]) / (len(folge) - 1)
                if not 0.85 * schritt <= neu <= 1.15 * schritt:
                    folge.pop()
                    break
                p, echt, luecke = neu, echt + 1, False
            elif not luecke and gleich and erwartet < gleich[-1]:
                folge.append(erwartet)
                luecke = True
            else:
                break
        if luecke:
            folge.pop()
        if echt > beste_echt:
            beste, beste_echt = folge, echt
    return beste if beste_echt >= MIN_ZEILEN else []


def zeilen_aus_nummern(maske: np.ndarray, bloecke: list[tuple[float, float]], pitch: float, schritt: float) -> tuple[list[float], int] | None:
    """y-Mitten der Zugnummern, eine je Zeile, gemittelt über die Blöcke mit übereinstimmender Reihe (gleiche Anzahl, erste Nummer auf gleicher Höhe). Bei mehreren Blöcken
    müssen mindestens zwei übereinstimmen, damit Kopftext oder eine Unterschrift neben einem Block keine Zeile erfindet. Rückgabe: (Mitten, Zahl dieser Blöcke) oder None."""
    reihen = []
    ende_davor = 0.0
    for ende_weiss, ende_schwarz in bloecke:
        weiss_links = ende_weiss - pitch
        x0 = int(max(ende_davor + 0.1 * pitch, weiss_links - 0.62 * pitch, 0))
        x1 = int(weiss_links - 0.05 * pitch)
        ende_davor = ende_schwarz
        if x1 - x0 >= 0.2 * pitch:
            reihe = nummernreihe(nummern_kandidaten(maske[:, x0:x1], schritt), schritt)
            if reihe:
                reihen.append(reihe)
    if not reihen:
        return None
    gruppen = [[b for b in reihen if len(b) == len(a) and abs(b[0] - a[0]) <= 0.4 * schritt] for a in reihen]
    beste = max(gruppen, key=lambda g: (len(g), len(g[0])))
    if len(beste) < min(2, len(bloecke)):
        return None
    return [float(v) for v in np.mean(np.array(beste), axis=0)], len(beste)


def linien_zu_nummern(nummern: list[float], linien_ys: list[float]) -> list[float]:
    """Die zeilen + 1 Zeilengrenzen zu den Nummern. Der Abstand von einer Nummer zu der Linie unter ihrer Zeile ist auf dem ganzen Blatt etwa gleich (Median über alle Zeilen).
    Liegt eine erkannte Linie nahe am erwarteten Ort, gilt sie, sonst der erwartete Ort: So fehlt keine Zeile, wenn eine Linie nicht erkannt wird."""
    schritt = (nummern[-1] - nummern[0]) / (len(nummern) - 1)
    versaetze = []
    for y in nummern:
        darunter = [v - y for v in linien_ys if 0 < v - y <= 0.6 * schritt]
        if darunter:
            versaetze.append(min(darunter))
    versatz = float(np.median(versaetze)) if versaetze else 0.35 * schritt
    unter = []
    for y in nummern:
        erwartet = y + versatz
        nah = [v for v in linien_ys if abs(v - erwartet) <= 0.15 * schritt]
        unter.append(min(nah, key=lambda v: abs(v - erwartet)) if nah else erwartet)
    return [max(0.0, unter[0] - schritt)] + unter


def _waagerechte_punkte(maske: np.ndarray, lauf: int = 12) -> tuple[np.ndarray, np.ndarray]:
    """(y, x) der Tintenpunkte, von denen aus es `lauf` Pixel weit nahezu waagerecht weitergeht (je Schritt höchstens eine Zeile hoch oder tief): Linien, kaum Schrift."""
    m = maske.copy()
    for k in range(1, lauf):
        weiter = maske[:, k:] | np.roll(maske, 1, 0)[:, k:] | np.roll(maske, -1, 0)[:, k:]
        m[:, :-k] &= weiter
    return np.nonzero(m)


def _zeilenschaerfe(ys: np.ndarray, xs: np.ndarray, h: int, w: int, neigung: float, faecher: float) -> float:
    """Wie scharf fallen die Punkte in Zeilen zusammen, wenn eine Linie in Höhe Y (Bildmitte) die Steigung neigung + faecher * (Y / h - 1/2) hat? Quadratsumme des Zeilenprofils."""
    dx = xs - w / 2
    ziel = (ys - (neigung - faecher / 2) * dx) / (1 + faecher / h * dx)
    z = np.rint(ziel).astype(int) + h
    z = z[(z >= 0) & (z < 3 * h)]
    p = np.bincount(z, minlength=3 * h).astype(float)
    return float((p * p).sum())


def schaetze_faecher(bild: Image.Image) -> tuple[float, float, float]:
    """Steigung der Zeilenlinien in der Bildmitte, ihr Unterschied zwischen unterem und oberem Bildrand und der Gewinn an Zeilenschärfe gegenüber reinem Drehen.
    Laufen die Linien in einem gemeinsamen Fluchtpunkt zusammen, ändert sich die Steigung gleichmäßig mit der Höhe: Diese beiden Zahlen beschreiben dann alle Linien."""
    g = bild.convert("L")
    g = g.resize((FAECHER_BREITE, max(1, round(g.height * FAECHER_BREITE / g.width))), Image.BILINEAR)
    maske = tinte(g, 8, 10)
    h, w = maske.shape
    ys, xs = _waagerechte_punkte(maske)
    if len(ys) < 200:
        return 0.0, 0.0, 1.0
    beste = (-1.0, 0.0, 0.0)
    for a in np.arange(-0.12, 0.1201, 0.008):                      # grob, dann zweimal fein um den besten Wert
        for d in np.arange(-0.16, 0.1601, 0.01):
            s = _zeilenschaerfe(ys, xs, h, w, a, d)
            if s > beste[0]:
                beste = (s, float(a), float(d))
    for schritt_a, schritt_d in ((0.002, 0.0025), (0.0005, 0.0007)):
        _, a0, d0 = beste
        for a in a0 + schritt_a * np.arange(-4, 5):
            for d in d0 + schritt_d * np.arange(-4, 5):
                s = _zeilenschaerfe(ys, xs, h, w, a, d)
                if s > beste[0]:
                    beste = (s, float(a), float(d))
    nur_drehung = max(_zeilenschaerfe(ys, xs, h, w, a, 0.0) for a in np.arange(-0.12, 0.1201, 0.001))
    return beste[1], beste[2], beste[0] / max(nur_drehung, 1.0)


def faecher_ecken(neigung: float, faecher: float, breite: int, hoehe: int) -> tuple:
    """Vier Ecken (Anteile des Bildes) für `pf_entzerren.entzerrt`: oben und unten Kanten mit der dortigen Linienneigung, links und rechts senkrecht. Das Viereck umschließt das
    ganze Bild. Weil beide Kanten durch den Fluchtpunkt der Zeilenlinien gehen, liegen nach dem Entzerren alle Linien dieses Fächers waagerecht."""
    def steigung(y: float) -> float:
        return neigung - faecher / 2 + faecher * y / hoehe

    oben, unten = 0.0, float(hoehe)
    for _ in range(8):
        oben = -abs(steigung(oben)) * breite / 2
        unten = hoehe + abs(steigung(unten)) * breite / 2
    punkte = ((0, oben - steigung(oben) * breite / 2), (breite, oben + steigung(oben) * breite / 2),
              (breite, unten + steigung(unten) * breite / 2), (0, unten - steigung(unten) * breite / 2))
    return tuple((float(x / breite), float(y / hoehe)) for x, y in punkte)


def finde(bild: Image.Image) -> tuple[R.Raster, list[str]] | None:
    """Raster eines Linienformulars (siehe Modul), oder None, wenn die Struktur nicht passt. Das Raster gilt für `R.zugeschnitten(bild, raster)`: für das gedrehte oder,
    bei fächerförmigen Zeilenlinien, für das perspektivisch entzerrte Bild. Findet die Entzerrung keine Zeilen nach den Zugnummern, gilt der Weg über die Drehung."""
    neigung, faecher, gewinn = schaetze_faecher(bild)
    if abs(faecher) >= FAECHER_MIN and gewinn >= FAECHER_GEWINN:
        ecken = faecher_ecken(neigung, faecher, bild.width, bild.height)
        entzerrt_gefunden = _finde_in(bild, R.Raster(ecken=ecken), "Perspektive entzerrt (die Zeilenlinien liefen zusammen)")
        if entzerrt_gefunden is not None and any(h.startswith(NUMMERN_HINWEIS) for h in entzerrt_gefunden[1]):
            return entzerrt_gefunden
    dreh = R.schaetze_drehung(bild)
    return _finde_in(bild, R.Raster(drehung=dreh), f"Drehung {dreh:+.2f}°")


def _finde_in(bild: Image.Image, raster0: R.Raster, lage_text: str) -> tuple[R.Raster, list[str]] | None:
    """`finde` für eine feste Ausrichtung `raster0` (Drehung oder Ecken)."""
    hinweise: list[str] = []
    if raster0.ecken is not None:
        gerade = entzerrt(bild, raster0.ecken, fuellung=R.papierton(bild))
    else:
        gerade = R.zugeschnitten(bild, raster0)
    if gerade.width != ANALYSE_BREITE:                                                    # alle Rückgaben sind Anteile, gelten also auch für das Bild in voller Größe
        gerade = gerade.resize((ANALYSE_BREITE, max(1, round(gerade.height * ANALYSE_BREITE / gerade.width))), Image.LANCZOS)
    maske = tinte(gerade)
    h, w = maske.shape
    linien = zeilenlinien_finden(maske)
    if not linien:
        return None
    meiste = max(len(s) for _, s in linien)
    tabelle = [(y, s) for y, s in linien if len(s) >= max(4, 0.6 * meiste)]            # Zeilen der Tabelle: viele Stücke nebeneinander; Kopflinien haben ein oder zwei
    folge = gleichmaessige_folge([y for y, _ in tabelle])
    if not folge:
        return None
    bloecke, pitch = _bloecke(_spaltenenden(maske, folge))
    if not bloecke or len(bloecke) > 4 or pitch < 0.04 * w:
        return None
    schritt = (folge[-1] - folge[0]) / (len(folge) - 1)
    nummern = zeilen_aus_nummern(maske, bloecke, pitch, schritt)
    if nummern is None:
        zeilen_ys = [folge[0] - schritt] + folge                                          # jede Tabellenlinie ist die Linie unter einer Zeile
    else:
        zeilen_ys = linien_zu_nummern(nummern[0], [y for y, _ in linien])
    zeilen = len(zeilen_ys) - 1
    if zeilen < MIN_ZEILEN:
        return None
    lage = tuple(((ew - pitch + 3) / w, (ew - 1) / w, (es - pitch + 3) / w, (es - 1) / w) for ew, es in bloecke)
    linien = tuple(y / h for y in zeilen_ys)
    hinweise.append(f"Formular mit Zeilenlinien erkannt: {len(bloecke)} Blöcke zu {zeilen} Zeilen, {lage_text}.")
    if nummern is None:
        hinweise.append("Die gedruckten Zugnummern wurden nicht gefunden: Die Zeilen stammen nur aus den Linien. Prüfe in der Vorschau, dass die erste und die letzte Zeile dabei sind.")
    else:
        hinweise.append(f"{NUMMERN_HINWEIS}: {zeilen} je Block, übereinstimmend in {nummern[1]} von {len(bloecke)} Blöcken.")
    raster = R.Raster(drehung=raster0.drehung, ecken=raster0.ecken, zeilen=zeilen, bloecke=len(bloecke), einrasten=False, spaltenlage=lage, zeilenlinien=linien, bereinigen=False)
    return raster, hinweise
