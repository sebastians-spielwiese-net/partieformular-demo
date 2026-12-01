"""Ein Formularbild lesen: Zellen schneiden, den Erkenner auf jede beschriebene Zelle anwenden, den Text mit „?“ bei unsicheren Zeichen liefern und
für jede Zelle die Wahrscheinlichkeit jedes legalen Zugs berechnen (Dekodierung gegen die Regeln, `Bewerter`).

Zwei Wege führen vom Bild zum Zug, und beide laufen in `pf_pruefung` zusammen:
* der **Text** der Zelle (gieriges Ergebnis des Erkenners, unsichere Zeichen als „?“) geht wie abgetippter Text durch die Lese- und Prüfregeln;
* die **Bildwahrscheinlichkeit** jedes legalen Zugs (CTC-Vorwärtsverfahren auf der Verteilung des Erkenners) ordnet Kandidaten bei Gleichstand, schlägt bei Regelverstößen
  Züge vor und meldet Zweifel, wenn ein legaler Zug zwar zum Text passt, aber ein anderer legaler Zug dem Bild fast ebenso gut entspricht.
"""
from __future__ import annotations

import heapq
import io
from dataclasses import dataclass, field, replace

import numpy as np
from PIL import Image

import pf_brett as B
import pf_ctc as C
import pf_plausibel as PL
import pf_raster as R
from pf_erkenner import Erkenner

ZELLEN_JE_SCHRITT = 8         # Halbzüge, die der Erkenner beim Lesen eines Formulars auf einmal bekommt (dazwischen rückt der Fortschrittsbalken vor)
SCHWELLE_ZEICHEN = 0.6       # Zeichen mit geringerer Sicherheit werden zu „?“
SCHWELLE_PASSUNG = -3.0       # Passung (log P des Zugs zum Zellbild minus log P des besten Zeichenpfads) darunter: der Zug passt schlecht zur Zelle
SCHWELLE_UNSICHER = 0.7      # unsicher ist ein Zug, den das Bild der Zelle allein UND Bild mit Plausibilität zusammen mit weniger Anteil unter den legalen Zügen sehen (`Entscheidung.unsicher`)
SCHWELLE_SUCHE = 0.99        # unsicher ist auch ein Zug, den weniger als dieser Anteil der Hypothesen am Ende der Suche an dieser Stelle hat
PLAUSIBEL_GEWICHT = 0.5      # so stark zählt log P(Zug | Stellung) aus `pf_plausibel` neben dem Bildwert; gewählt an Blättern, die das Modell nie sah (data/messung_plausibilitaet.json)
NACH_LUECKE = 2               # so viele beschriebene Zellen müssen auf eine einzelne leere folgen, damit sie als Lücke in der Partie gilt und nicht als ihr Ende


@dataclass
class ZellLesung:
    ply: int
    leer: bool
    text: str = ""
    logp: np.ndarray | None = field(default=None, repr=False)
    png: bytes = b""
    frei: bool = False            # ein Halbzug ohne lesbaren Eintrag: überbrückte leere Zelle oder vom Menschen eingefügt; die Suche wählt jeden legalen Zug ohne Abzug


def freie_zelle(ply: int, png: bytes = b"") -> ZellLesung:
    return ZellLesung(ply, True, logp=np.zeros((1, len(C.ZEICHEN))), png=png, frei=True)


@dataclass
class FormularLesung:
    zellen: list                 # eine ZellLesung je Halbzug, in Partiereihenfolge (Weiß, Schwarz, Weiß, …)

    def zeilen(self) -> list[list[str]]:
        z = []
        for i in range(0, len(self.zellen), 2):
            z.append([self.zellen[i].text, self.zellen[i + 1].text if i + 1 < len(self.zellen) else ""])
        return z

    def beschrieben(self) -> int:
        return sum(1 for c in self.zellen if not c.leer)

    def mit_freier_zelle(self, ply: int) -> "FormularLesung":
        """Neue Lesung mit einem Halbzug, der auf dem Formular fehlt: vor die Zelle `ply` eingefügt, alles ab dort rückt um einen Halbzug nach hinten."""
        return _neu_gezaehlt(self.zellen[:ply] + [freie_zelle(ply)] + self.zellen[ply:])

    def ohne_zelle(self, ply: int) -> "FormularLesung":
        """Neue Lesung ohne die Zelle `ply` (doppelt notiert oder kein Zug): alles dahinter rückt um einen Halbzug nach vorn."""
        return _neu_gezaehlt(self.zellen[:ply] + self.zellen[ply + 1:])


def _neu_gezaehlt(zellen: list) -> FormularLesung:
    return FormularLesung([c if c.ply == i else replace(c, ply=i) for i, c in enumerate(zellen)])


def ueberbruecke(zellen: list) -> list:
    """Eine einzelne leere Zelle zwischen beschriebenen wird zur freien Zelle, wenn mindestens `NACH_LUECKE` beschriebene folgen; ohne das endet die Partie an der ersten leeren Zelle.
    Zwei oder mehr leere Zellen nacheinander bleiben das Ende: Dahinter stehen auf Formularen oft Uhrzeiten, Ergebnis oder Unterschriften."""
    out = list(zellen)
    for i, c in enumerate(zellen):
        danach = zellen[i + 1:i + 1 + NACH_LUECKE]
        if c.leer and i > 0 and not zellen[i - 1].leer and len(danach) == NACH_LUECKE and not any(d.leer for d in danach):
            out[i] = freie_zelle(c.ply, c.png)
    return out


def als_png(bild: Image.Image, max_breite: int = 360) -> bytes:
    b = bild.convert("L")
    if b.width > max_breite:
        b = b.resize((max_breite, max(1, round(b.height * max_breite / b.width))), Image.BILINEAR)
    puffer = io.BytesIO()
    b.save(puffer, format="PNG")
    return puffer.getvalue()


def mittel_logp(werte: list[np.ndarray]) -> np.ndarray:
    """Mittel der Wahrscheinlichkeiten mehrerer Verteilungen über dieselben Zeichen, wieder als Logarithmus. Bei nur einer bleibt sie unverändert."""
    if len(werte) == 1:
        return werte[0]
    return np.log(np.maximum(sum(np.exp(w) for w in werte) / len(werte), 1e-12))


def lese_formular(bild: Image.Image, raster: R.Raster, erkenner: Erkenner, schwelle: float = SCHWELLE_ZEICHEN, fortschritt=None) -> FormularLesung:
    """Schneidet das Formular nach `raster` und liest jede nicht leere Zelle. Gibt es mehrere Fassungen der Zelle (`pf_raster.zellvarianten`), werden ihre Wahrscheinlichkeiten
    gemittelt. Ob die Zelle leer ist und welches Bild die Prüfung zeigt, bestimmt die erste Fassung. Der Erkenner bekommt je `ZELLEN_JE_SCHRITT` Halbzüge auf einmal;
    `fortschritt(i, n)` wird danach für jede Zelle einzeln aufgerufen."""
    varianten = R.zellvarianten(R.vorbereiten(bild), raster)
    paare = varianten[0]
    n = 2 * len(paare)
    orte = [(zug, spalte) for zug in range(len(paare)) for spalte in range(len(paare[zug]))]
    out: list[ZellLesung] = []
    for anfang in range(0, len(orte), ZELLEN_JE_SCHRITT):
        schritt = orte[anfang:anfang + ZELLEN_JE_SCHRITT]
        beschrieben = [(zug, spalte) for zug, spalte in schritt if not R.ist_leer(paare[zug][spalte])]
        werte = erkenner.logp_viele([v[zug][spalte] for zug, spalte in beschrieben for v in varianten],
                                    [2 * zug + spalte for zug, spalte in beschrieben for _ in varianten])
        k = len(varianten)
        verteilung = {ort: mittel_logp(werte[i * k:(i + 1) * k]) for i, ort in enumerate(beschrieben)}
        for zug, spalte in schritt:
            ply = 2 * zug + spalte
            zelle, logp = paare[zug][spalte], verteilung.get((zug, spalte))
            if logp is None:
                out.append(ZellLesung(ply, True, png=als_png(zelle)))
            else:
                out.append(ZellLesung(ply, False, C.mit_joker(logp, schwelle, erkenner.zeichen), logp, als_png(zelle)))
            if fortschritt:
                fortschritt(ply + 1, n)
    while out and out[-1].leer:
        out.pop()
    return FormularLesung(ueberbruecke(out))


DEUTSCH = {"N": "S", "B": "L", "R": "T", "Q": "D"}


def deutsch(text: str) -> str:
    """Figurenbuchstaben deutsch: am Anfang (Figurenzug) und nach „=“ oder einer Ziffer (Umwandlung, auch ohne „=“). Das K bleibt, Bauernzüge beginnen mit einer Linie und ändern sich nicht."""
    z = list(text)
    for i, c in enumerate(z):
        if c in DEUTSCH and (i == 0 or z[i - 1] == "=" or z[i - 1].isdigit()):
            z[i] = DEUTSCH[c]
    return "".join(z)


def san_varianten(san: str) -> list[list[int]]:
    """Schreibweisen, in denen derselbe Zug auf dem Formular stehen kann (mit und ohne Schach- und Schlagzeichen, Umwandlung ohne „=“, englische und deutsche Figurenbuchstaben),
    als Klassennummern des Zeichensatzes."""
    kern = san.rstrip("+#")
    marken = san[len(kern):]
    ohne_x = kern.replace("x", "")
    texte = {san, kern, ohne_x, ohne_x + marken, kern.replace("=", ""), kern.replace("=", "") + marken}
    texte |= {deutsch(t) for t in texte}
    return [k for k in (C.kodiere(t) for t in sorted(texte)) if k]


def zug_logwahrscheinlichkeiten(logp: np.ndarray, sans: list[str]) -> list[float]:
    """log P(Bild zeigt diesen Zug) für jeden Zug: die Schreibweisen sind Alternativen für denselben Zug, ihre Wahrscheinlichkeiten werden addiert.
    Alle Schreibweisen aller Züge werden in einem Durchlauf gerechnet, gleiche nur einmal."""
    varianten = [[tuple(v) for v in san_varianten(s)] for s in sans]
    folgen = sorted({v for vs in varianten for v in vs})
    wert = dict(zip(folgen, C.logwahrscheinlichkeiten(logp, folgen).tolist()))
    return [float(np.logaddexp.reduce([wert[v] for v in vs])) if vs else C.NEG for vs in varianten]


def zug_logwahrscheinlichkeit(logp: np.ndarray, san: str) -> float:
    """Wie `zug_logwahrscheinlichkeiten` für einen einzelnen Zug."""
    return zug_logwahrscheinlichkeiten(logp, [san])[0]


class ZellBewerter:
    """Wahrscheinlichkeit jedes legalen Zugs einer Stellung für das Bild einer Zelle (normiert über die legalen Züge: das Bild zeigt einen davon)."""

    def __init__(self, logp: np.ndarray):
        self.logp = logp
        self._gemerkt: dict[str, dict[B.Zug, float]] = {}

    def wahrscheinlichkeiten(self, st: B.Stellung) -> dict[B.Zug, float]:
        schluessel = st.fen()
        if schluessel not in self._gemerkt:
            zuege = st.legale_zuege()
            werte = np.array(zug_logwahrscheinlichkeiten(self.logp, [st.san(z) for z in zuege])) if zuege else np.array([])
            if len(werte):
                werte = werte - np.logaddexp.reduce(werte)
            self._gemerkt[schluessel] = {z: float(np.exp(w)) for z, w in zip(zuege, werte)}
        return self._gemerkt[schluessel]


class Bewerter:
    """Hält die Verteilungen aller Zellen eines gelesenen Formulars. `fuer(ply, roh)` gibt den ZellBewerter nur zurück, solange in der Zelle noch der vom Erkenner gelesene
    Text steht: Hat der Mensch die Zelle geändert, gilt seine Entscheidung und das Bild wird nicht mehr dagegen gehalten."""

    def __init__(self, lesung: FormularLesung):
        self.lesung = lesung
        self._zellen = {c.ply: ZellBewerter(c.logp) for c in lesung.zellen if not c.leer and c.logp is not None}
        self._texte = {c.ply: c.text for c in lesung.zellen}

    def fuer(self, ply: int, roh: str) -> ZellBewerter | None:
        if ply in self._zellen and (roh or "").strip() == self._texte.get(ply, "").strip():
            return self._zellen[ply]
        return None

    def png(self, ply: int) -> bytes:
        return self.lesung.zellen[ply].png if ply < len(self.lesung.zellen) else b""


# --------------------------------------------------------------------------- Raster suchen
def zell_guete(logp: np.ndarray) -> float:
    """Wie gut liest der Erkenner diese Zelle? Mittlere Sicherheit der Zeichen, aber nur wenn der gierige Text als Zug lesbar ist, sonst 0.
    Schlecht ausgerichtete Zellen (halbe Zeile, abgeschnittene Schrift) ergeben Zeichensalat, der nicht als Zug lesbar ist."""
    from pf_notation import lese
    text, sicher = C.gierig(logp)
    if not text or lese(text).art not in ("zug", "rochade"):
        return 0.0
    return float(np.mean(sicher))


def raster_guete(bild: Image.Image, raster: R.Raster, erkenner: Erkenner, proben: int = 12) -> float:
    """Güte eines Rasters aus den ersten `proben` Zeilen: Länge des regelkonformen Anfangs der gelesenen Züge (ein um eine Zeile verschobenes Raster liest lauter
    sichere, aber an der Stelle unmögliche Züge) plus mittlere Zellgüte (kleiner als 1) als Feinwertung."""
    import pf_pruefung as P
    texte, werte = [], []
    for zug, paar in enumerate(R.zellen(R.vorbereiten(bild), raster)[:proben]):
        for spalte, zelle in enumerate(paar):
            if R.ist_leer(zelle):
                texte.append("")
                continue
            logp = erkenner.logp(zelle, 2 * zug + spalte)
            texte.append(C.gierig(logp)[0])
            werte.append(zell_guete(logp))
    if not werte:
        return 0.0
    anfang = 0
    for e in P.pruefe([texte[i:i + 2] for i in range(0, len(texte), 2)]).zuege:
        if e.status not in ("ok", "hinweis"):
            break
        anfang += 1
    return anfang + float(np.mean(werte)) * 0.99


def suche_raster(bild: Image.Image, raster: R.Raster, erkenner: Erkenner, oben=(0.0, 0.01, 0.02, 0.03, 0.04), unten=(0.95, 0.97, 0.99, 1.0),
                 proben: int = 12) -> tuple[R.Raster, list[tuple[float, float, float]]]:
    """Probiert für die senkrechte Lage des Rasters (oben, unten) Werte durch und nimmt die mit der besten Zellgüte. Alles andere (Drehung, Zeilen, Blöcke, Spalten, links, rechts)
    bleibt, wie es ist. Gibt das Raster und alle Bewertungen (Güte, oben, unten) zurück, beste zuerst."""
    from dataclasses import replace
    bewertungen = []
    for o in oben:
        for u in unten:
            if u - o > 0.5:
                bewertungen.append((raster_guete(bild, replace(raster, oben=o, unten=u), erkenner, proben), o, u))
    bewertungen.sort(reverse=True)
    _, o, u = bewertungen[0]
    return replace(raster, oben=o, unten=u), bewertungen


# --------------------------------------------------------------------------- Partie aus dem Bild entschlüsseln
@dataclass
class Entscheidung:
    ply: int
    san: str
    wahrscheinlichkeit: float                          # Anteil der Hypothesen am Ende der Suche, die diesen Zug an dieser Stelle haben (nach `temperatur` abgeflacht)
    alternativen: list = field(default_factory=list)   # [(SAN, Wahrscheinlichkeit)] der nächsten Züge
    zellanteil: float = 1.0                            # Anteil des Zugs unter allen legalen Zügen der Stellung, wenn nur das Bild dieser Zelle zählt
    bild_alternativen: list = field(default_factory=list)   # [(SAN, Anteil)] die nächsten Züge nach dem Bild dieser Zelle allein
    passung: float = 0.0                               # log P(Zug | Zellbild) minus log P des wahrscheinlichsten Zeichenpfads der Zelle: nahe 0 heißt, der Zug ist genau das, was das Bild zeigt
    frei: bool = False                                 # zu diesem Halbzug gibt es keinen lesbaren Eintrag (`ZellLesung.frei`): der Zug folgt aus den Zellen davor und dahinter und aus der Plausibilität
    gesamtanteil: float = 1.0                          # wie `zellanteil`, aber Bildwert (mit Deckel) und gewichtete Plausibilität zusammen

    def passt_schlecht(self) -> bool:
        """Der gewählte Zug weicht deutlich von dem ab, was das Bild der Zelle zeigt. An einem eigenen Scan waren 4 von 5 so markierten Halbzügen falsch."""
        return self.passung < SCHWELLE_PASSUNG

    def unsicher(self) -> bool:
        """Zu markieren, wenn sich die Suche nicht fast einig ist (`SCHWELLE_SUCHE`) oder wenn weder das Bild der Zelle allein noch Bild und Plausibilität zusammen den Zug klar sehen
        (beide unter `SCHWELLE_UNSICHER`). Zu einem Halbzug ohne Eintrag gibt es kein Bild: Dort ist markiert, was nicht der einzige legale Zug ist.
        Gedacht ist die Markierung für die Prüfkarte, die nach jeder abweichenden Antwort neu sucht: VOR dem Durcharbeiten bleiben mehr falsche Züge unmarkiert als mit der früheren,
        strengeren Regel; durchgearbeitet braucht sie deutlich weniger Antworten (data/messung_markierung.json)."""
        if self.wahrscheinlichkeit < SCHWELLE_SUCHE:
            return True
        if self.frei:
            return self.zellanteil < SCHWELLE_UNSICHER
        return self.zellanteil < SCHWELLE_UNSICHER and self.gesamtanteil < SCHWELLE_UNSICHER


def _stellungsschluessel(st: B.Stellung) -> tuple:
    return (tuple(sorted(st.figuren.items())), st.am_zug, st.rochade, st.ep)


class Dekodierer:
    """Strahlsuche über die Halbzüge (Beschreibung bei `dekodiere`) mit Gedächtnis, damit eine Nachsuche nach einer Korrektur schnell ist:
    * Die Strahlen aller Halbzüge bleiben erhalten; ändert sich eine bestätigte Zelle, setzt `lauf` beim Strahl vor dieser Zelle wieder an, alles davor wird nicht neu gerechnet.
    * Die legalen Züge samt SAN je Stellung, die Bildwerte je (Halbzug, Zug) und die Zugplausibilitäten je Stellung werden gemerkt und über alle Läufe wiederverwendet.
    `gewicht`: so stark zählt die Plausibilität des Zugs (`pf_plausibel`) neben dem Bildwert; 0 schaltet sie ab."""

    def __init__(self, lesung: FormularLesung, strahl: int = 100, strafdeckel: float | None = 12.0, gewicht: float = PLAUSIBEL_GEWICHT):
        self.zellen = []
        for c in lesung.zellen:
            if (c.leer and not c.frei) or c.logp is None:
                break
            self.zellen.append(c)
        if gewicht < 0:
            raise ValueError("gewicht darf nicht negativ sein")          # die Abkürzung in `_schritt` setzt voraus, dass die Plausibilität nie etwas hinzugibt
        self.strahl, self.strafdeckel, self.gewicht = strahl, strafdeckel, gewicht
        self._plausibel: dict[tuple, tuple] = {}
        self._punkte: dict[tuple[int, str], float] = {}
        self._zuege: dict[tuple, list] = {}
        self._leer: dict[int, float] = {}
        # strahlen[p]: Hypothesen (Punktzahl, Stellung, Zugfolge in SAN, (letzter Zug, Zug davor)) nach p Halbzügen
        self.strahlen: list[list] = [[(0.0, B.Stellung.start(), (), (None, None))]]
        self._fest: dict[int, str] = {}
        self.gescheitert: int | None = None                                # Halbzug, an dem eine bestätigte Zelle zu keiner Hypothese passte

    def uebernehmen(self, alt: "Dekodierer", bis: int) -> None:
        """Übernimmt das Gedächtnis einer Suche, deren Zellen vor `bis` dieselben sind (nach dem Einfügen oder Streichen einer Zelle bei `bis`): Die Strahlen davor
        werden nicht neu gerechnet. Was davon eine inzwischen geänderte Bestätigung betrifft, verwirft `lauf` wie sonst auch."""
        self.strahlen = alt.strahlen[:bis + 1]
        self._fest = {k: v for k, v in alt._fest.items() if k < len(self.strahlen) - 1}
        self._zuege, self._plausibel = alt._zuege, alt._plausibel
        self._punkte = {k: v for k, v in alt._punkte.items() if k[0] < bis}

    def punkte(self, ply: int, san: str) -> float:
        if self.zellen[ply].frei:
            return 0.0
        k = (ply, san)
        if k not in self._punkte:
            self._punkte[k] = zug_logwahrscheinlichkeit(self.zellen[ply].logp, san)
        return self._punkte[k]

    def vorrechnen(self, ply: int, stellungen: list) -> None:
        """Rechnet die noch fehlenden Bildwerte aller Züge dieser Stellungen für einen Halbzug gemeinsam; `punkte` findet sie dann vor."""
        if self.zellen[ply].frei:
            return
        offen = sorted({s for st in stellungen for s, _ in self.zuege(st) if (ply, s) not in self._punkte})
        if offen:
            for s, w in zip(offen, zug_logwahrscheinlichkeiten(self.zellen[ply].logp, offen)):
                self._punkte[(ply, s)] = w

    def zuege(self, st: B.Stellung) -> list:
        k = _stellungsschluessel(st)
        if k not in self._zuege:
            self._zuege[k] = [(st.san(z), z) for z in st.legale_zuege()]
        return self._zuege[k]

    def zu_ende(self, st: B.Stellung) -> bool:
        """Matt, Patt oder zu wenig Material: wie `st.ende() is not None`, aber mit den je Stellung gemerkten Zügen statt neu gerechneter."""
        return not self.zuege(st) or st.zu_wenig_material()

    def plausibel(self, st: B.Stellung, letzte: tuple, zuege: list) -> tuple:
        """log P(Zug | Stellung) aus `pf_plausibel` für jeden Eintrag von `zuege` (= `self.zuege(st)`), in dieser Reihenfolge; `letzte` = (letzter Zug, Zug davor).
        Als Schlüssel dient die Zugliste selbst: Es gibt je Stellung genau eine, und sie bleibt in `_zuege` erhalten. So wird die Stellung nicht ein zweites Mal gespeichert."""
        k = (id(zuege), letzte, st.zugnummer <= 10)
        werte = self._plausibel.get(k)
        if werte is None:
            werte = self._plausibel[k] = tuple(PL.log_wahrscheinlichkeiten(st, [z for _, z in zuege], *letzte))
        return werte

    def _schritt(self, hyp: list, ply: int, fest: dict[int, str]) -> list | None:
        """Die besten `strahl` Fortsetzungen um einen Halbzug. Punktzahl einer Fortsetzung: bisherige Punkte + Bildwert der Zelle + `gewicht` · log P(Zug | Stellung).
        Die Plausibilität ist nie positiv. Deshalb werden die Hypothesen in der Reihenfolge ihres besten Bildwerts bearbeitet; sobald selbst dieser nicht mehr unter die
        besten `strahl` kommt, kann keine der übrigen Hypothesen mehr etwas beitragen (das Ergebnis ist dasselbe wie ohne diese Abkürzung)."""
        import pf_notation as N
        import pf_pruefung as P

        if ply not in fest:
            self.vorrechnen(ply, [st for _, st, _, _ in hyp])
        offen = []                                          # (Obergrenze, Index der Hypothese, [(Nummer des Zugs, Zug, SAN, Punkte ohne Plausibilität)])
        for h, (score, st, _, _) in enumerate(hyp):
            if self.zu_ende(st):                            # die Partie ist zu Ende: eine weitere Zelle muss leer aussehen, sonst kostet sie die Hypothese Punkte
                if ply not in self._leer:
                    self._leer[ply] = C.logwahrscheinlichkeit(self.zellen[ply].logp, [])
                leer = self._leer[ply]
                wert = score + (max(leer, -self.strafdeckel) if self.strafdeckel is not None else leer)
                offen.append((wert, h, [(0, None, None, wert)]))
                continue
            zuege = self.zuege(st)
            if ply in fest:                                 # bestätigte Zelle: nur Züge, die zum Text passen, und die Zelle kostet nichts
                passend = set(P.passende(st, N.lese(fest[ply]))[0])
                reihe = [(i, z, s, score) for i, (s, z) in enumerate(zuege) if z in passend]
            else:
                werte = [self.punkte(ply, s) for s, _ in zuege]
                boden = (max(werte) - self.strafdeckel) if (self.strafdeckel is not None and werte) else None
                reihe = [(i, z, s, score + (max(w, boden) if boden is not None else w)) for i, ((s, z), w) in enumerate(zip(zuege, werte))]
            if reihe:
                offen.append((max(r[3] for r in reihe), h, reihe))
        if not offen:
            return None
        offen.sort(key=lambda o: (-o[0], o[1]))
        kandidaten, beste = [], []                          # (-Punktzahl, Index der Hypothese, Nummer des Zugs, Zug, SAN); `beste`: die `strahl` höchsten Punktzahlen bisher
        for grenze, h, reihe in offen:
            if len(beste) == self.strahl and grenze < beste[0]:
                break
            _, st, _, letzte = hyp[h]
            plaus = self.plausibel(st, letzte, self.zuege(st)) if self.gewicht and reihe[0][1] is not None else None
            for i, z, s, wert in reihe:
                if plaus is not None:
                    wert += self.gewicht * plaus[i]
                kandidaten.append((-wert, h, i, z, s))
                if len(beste) < self.strahl:
                    heapq.heappush(beste, wert)
                elif wert > beste[0]:
                    heapq.heapreplace(beste, wert)
        kandidaten.sort(key=lambda k: k[:3])                # bei gleicher Punktzahl: erst die frühere Hypothese, dann der frühere Zug
        neu = []
        for minus, h, _, z, s in kandidaten[:self.strahl]:
            _, st, folge, letzte = hyp[h]
            neu.append((-minus, st, folge, letzte) if z is None else (-minus, st.ausfuehren(z), folge + (s,), (z, letzte[0])))
        return neu

    def lauf(self, fest: dict[int, str] | None = None, temperatur: float = 1.0) -> list[Entscheidung]:
        """Sucht (weiter) mit den bestätigten Zellen `fest` (Halbzug -> Zelltext). Rückgabe: je Halbzug die Entscheidung der besten Hypothese."""
        if not self.zellen:
            return []
        fest = {k: v for k, v in (fest or {}).items() if k < len(self.zellen)}
        geaendert = [k for k in set(fest) | set(self._fest) if fest.get(k) != self._fest.get(k)]
        if geaendert:
            del self.strahlen[min(geaendert) + 1:]
        self.gescheitert = None
        for ply in range(len(self.strahlen) - 1, len(self.zellen)):
            neu = self._schritt(self.strahlen[ply], ply, fest)
            if neu is None:
                self.gescheitert = ply
                break
            self.strahlen.append(neu)
        self._fest = dict(fest)
        return self._entscheidungen(temperatur)

    def _entscheidungen(self, temperatur: float) -> list[Entscheidung]:
        hyp = self.strahlen[-1]
        scores = np.array([h[0] for h in hyp]) / temperatur
        w = np.exp(scores - np.logaddexp.reduce(scores))
        beste = hyp[int(np.argmax(scores))][2]
        st, letzte = B.Stellung.start(), (None, None)
        out = []
        for ply in range(len(beste)):
            summen: dict[str, float] = {}
            for wi, h in zip(w, hyp):
                if len(h[2]) > ply:
                    summen[h[2][ply]] = summen.get(h[2][ply], 0.0) + float(wi)
            rang = sorted(summen.items(), key=lambda t: -t[1])
            zuege = self.zuege(st)
            werte = np.array([self.punkte(ply, s) for s, _ in zuege]) if zuege else np.array([])
            anteil = float(np.exp(self.punkte(ply, beste[ply]) - np.logaddexp.reduce(werte))) if len(werte) else 1.0
            frei = self.zellen[ply].frei
            if len(werte) and not frei:
                nach_bild = sorted(((s, float(np.exp(wert - np.logaddexp.reduce(werte)))) for (s, _), wert in zip(zuege, werte) if s != beste[ply]), key=lambda t: -t[1])[:3]
            else:
                nach_bild = []
            passung = float(self.punkte(ply, beste[ply]) - self.zellen[ply].logp.max(axis=1).sum())
            i = next(i for i, (s, _) in enumerate(zuege) if s == beste[ply])
            gesamt = werte if self.strafdeckel is None else np.maximum(werte, werte.max() - self.strafdeckel)
            if self.gewicht:
                gesamt = gesamt + self.gewicht * np.array(self.plausibel(st, letzte, zuege))
            gesamtanteil = float(np.exp(gesamt[i] - np.logaddexp.reduce(gesamt)))
            out.append(Entscheidung(ply, beste[ply], summen.get(beste[ply], 0.0), [(s, p) for s, p in rang if s != beste[ply]][:3], min(1.0, anteil), nach_bild, passung, frei, min(1.0, gesamtanteil)))
            z = zuege[i][1]
            st, letzte = st.ausfuehren(z), (z, letzte[0])
        return out


def dekodiere(lesung: FormularLesung, strahl: int = 100, strafdeckel: float | None = 12.0, temperatur: float = 1.0, fest: dict[int, str] | None = None,
              gewicht: float = PLAUSIBEL_GEWICHT) -> list[Entscheidung]:
    """Die wahrscheinlichste legale Partie zu den gelesenen Zellen: Strahlsuche über die Halbzüge. Jede Hypothese ist eine legale Zugfolge; ihre Punktzahl ist die Summe der
    Logwahrscheinlichkeiten, mit denen das Bild jeder Zelle zum jeweiligen Zug passt, dazu `gewicht` mal log P(Zug | Stellung) aus `pf_plausibel` (wie üblich der Zug in einer
    echten Partie ist; auch bei bestätigten und freien Zellen). Ein falsch gelesener Zug, der zu einer Stellung führt, in der die Folgezellen nicht mehr passen,
    verliert gegen den richtigen. `strafdeckel` begrenzt den Abzug für eine Zelle: Kein Zug wird in einer Stellung um mehr als diesen Wert schlechter gewertet als der beste Zug dort,
    damit eine unleserliche Zelle die Partie nicht abbricht und die Folgezellen den richtigen Zug bestimmen können (None: kein Deckel). Die Suche endet bei der ersten leeren Zelle, die nicht frei ist
    (`ueberbruecke`: eine einzelne leere Zelle zwischen beschriebenen ist frei, und an ihr ist jeder legale Zug ohne Abzug möglich);
    eine beendete Partie (Matt, Patt) bleibt im Rennen und zahlt für weitere nicht leere Zellen nur, was die Zelle als leer unwahrscheinlich ist; `strahl` Hypothesen bleiben je Halbzug erhalten.
    `fest` (Halbzug -> Zelltext): vom Nutzer bestätigte Zellen. Dort zählen nur Züge, die zum Text passen, und die Zelle kostet nichts. `temperatur` > 1 flacht die Anteile ab.
    Rückgabe: je Halbzug der Zug der besten Hypothese, sein Anteil an den Hypothesen am Ende und die stärksten Alternativen. Für mehrere Läufe nacheinander: `Dekodierer`."""
    return Dekodierer(lesung, strahl, strafdeckel, gewicht).lauf(fest, temperatur)
