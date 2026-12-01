"""Zwei Formulare derselben Partie gemeinsam entschlüsseln (optional; mit einem Formular gilt `pf_lesen.Dekodierer`).

Meist schreiben beide Spieler mit. Je Halbzug zählen die Bilder beider Zellen: Was auf einem Blatt unleserlich ist, steht oft auf dem anderen klar da. Das geht nur, solange beide
Zellen denselben Zug meinen. Fehlt auf einem Blatt ein Zug oder steht einer doppelt, rutschen ab dort die Zeilen gegeneinander, und das Ergebnis wird schlechter als mit dem
heilen Blatt allein. Deshalb führt jede Hypothese der Suche je Blatt einen **Versatz** o (Halbzug p liest dort die Zelle p + o). Je Halbzug darf sie ihn ändern:

* „fehlt“: dem Blatt fehlt dieser Zug; es sagt hier nichts, o sinkt um 1;
* „doppelt“: das Blatt hat eine Zelle zu viel; sie wird übersprungen, o steigt um 1;
* beiden Blättern fehlt derselbe Zug (zwei Änderungen auf einmal).

Jede Änderung kostet `VERSATZ_STRAFE`; die Suche nimmt sie nur an, wenn die Zellen dahinter dadurch viel besser passen. Der Bildwert einer Zelle ist log P(Zug) minus log P ihres
wahrscheinlichsten Zeichenpfads: So sind Hypothesen vergleichbar, die verschiedene Zellen lesen. Deckel und Zugbewertung wirken wie bei einem Blatt.
Die Länge der Partie ist unbekannt: Eine Hypothese ist zu Ende, wenn beide Blätter aufgebraucht sind. Sie darf auch früher enden, dann kostet jede übrige Zelle `VERSATZ_STRAFE`.
Ein Blatt, das früher aufhört, sagt danach nichts mehr und kostet nichts (wer in Zeitnot nicht mehr mitschreibt, macht keinen Versatzfehler). Messung: data/messung_zwei.json.
"""
from __future__ import annotations

import heapq

import numpy as np

import pf_brett as B
import pf_lesen as LS

VERSATZ_STRAFE = 12.0         # Abzug je angenommenem Fehler auf einem Blatt (data/messung_zwei.json)
MAX_VERSATZ = 2               # so weit dürfen die Zeilen eines Blatts gegen die Partie verrutschen
MAX_AENDERUNGEN = 4           # so viele Fehler nimmt die Suche höchstens an
LAGEN_RESERVE = 3             # zusätzliche Plätze je Versatzlage, damit eine teure Annahme nicht ausscheidet, bevor die Zellen dahinter sie bestätigen
BLATTNAMEN = ("erstes Blatt", "zweites Blatt")
MIN_UEBEREINSTIMMUNG = 0.65   # seltener ist der Zug der gemeinsamen Partie auf einem Blatt der bildlich beste: vermutlich eine andere Partie (data/messung_zwei.json)

# Ein Schritt ändert nichts oder nennt je betroffenem Blatt (Nummer, Art)
SCHRITTE = ((),) + tuple(((x, art),) for x in (0, 1) for art in ("fehlt", "doppelt")) + (((0, "fehlt"), (1, "fehlt")),)


class _Blatt:
    """Die Zellen eines Formulars mit ihren normierten Bildwerten (je Zelle und Zug einmal gerechnet)."""

    def __init__(self, lesung: LS.FormularLesung):
        self.zellen = LS.Dekodierer(lesung, gewicht=0.0).zellen            # bis zur ersten leeren Zelle, die nicht frei ist
        self.n = len(self.zellen)
        self.bester = [0.0 if z.frei else float(z.logp.max(axis=1).sum()) for z in self.zellen]
        self.punkte: dict[tuple[int, str], float] = {}

    def liest(self, i: int | None) -> bool:
        return i is not None and 0 <= i < self.n and not self.zellen[i].frei

    def rechne(self, i: int, namen) -> None:
        offen = sorted(s for s in set(namen) if (i, s) not in self.punkte)
        if offen:
            for s, w in zip(offen, LS.zug_logwahrscheinlichkeiten(self.zellen[i].logp, offen)):
                self.punkte[(i, s)] = float(w)

    def werte(self, i: int, namen: tuple) -> np.ndarray:
        self.rechne(i, namen)
        return np.array([self.punkte[(i, s)] for s in namen]) - self.bester[i]


def stelle(ply: int) -> str:
    return f"{ply // 2 + 1}. {'Weiß' if ply % 2 == 0 else 'Schwarz'}"


def beschreibe(aenderungen: tuple) -> list[str]:
    """Die angenommenen Fehler in Worten, in der Reihenfolge der Partie. Die Stelle ist ungefähr (in der Messung höchstens zwei Halbzüge daneben)."""
    art_text = {"fehlt": "fehlt offenbar ein Zug", "doppelt": "steht offenbar eine Zelle zu viel (doppelt notiert oder kein Zug)"}
    return [f"Auf dem {('ersten', 'zweiten')[x]} Blatt {art_text[art]}, etwa bei {stelle(p)}." for x, art, p in sorted(aenderungen, key=lambda a: (a[2], a[0]))]


class BewerterZwei(LS.Bewerter):
    """Für die Prüfung gegen die Regeln bei zwei Blättern: Die Züge der Tabelle stammen aus beiden Bildern, ein einzelnes Zellbild soll sie nicht noch einmal anzweifeln."""

    def fuer(self, ply: int, roh: str):
        return None


class ZweiDekodierer(LS.Dekodierer):
    """Strahlsuche über zwei Formulare. Benutzt wie `pf_lesen.Dekodierer` (`lauf(fest)` mit Gedächtnis, `gescheitert`); `fest` meint Halbzüge der Partie.

    Eine Hypothese ist (Punktzahl, Stellung, Zugfolge, (letzter Zug, Zug davor), (Versatz je Blatt), Änderungen, Zellen je Halbzug).
    Änderungen: Tupel von (Blatt, "fehlt" oder "doppelt", Halbzug); Zellen je Halbzug: (Nummer auf Blatt 1 oder None, Nummer auf Blatt 2 oder None)."""

    def __init__(self, erste: LS.FormularLesung, zweite: LS.FormularLesung, strahl: int = 100, strafdeckel: float | None = 12.0, gewicht: float = LS.PLAUSIBEL_GEWICHT,
                 strafe: float = VERSATZ_STRAFE, max_aenderungen: int = MAX_AENDERUNGEN, reserve: int = LAGEN_RESERVE):
        super().__init__(erste, strahl, strafdeckel, gewicht)
        self.blaetter = (_Blatt(erste), _Blatt(zweite))
        self.strafe, self.max_aenderungen, self.reserve = strafe, max_aenderungen, reserve
        self.strahlen = [[(0.0, B.Stellung.start(), (), (None, None), (0, 0), (), ())]]
        self.enden: list = []                  # enden[p]: bestes Ende (Wert, Hypothese) unter den Hypothesen nach p Halbzügen, oder None
        self.aenderungen: tuple = ()           # die angenommenen Fehler der besten Partie
        self._namen: dict[int, tuple] = {}     # id(Zugliste) -> SAN-Namen; die Zuglisten bleiben in `_zuege` erhalten
        self._summen: dict[tuple, np.ndarray] = {}       # (Zellen, id(Zugliste)) -> gedeckelte Bildsumme; gilt nur innerhalb eines Halbzugs (sonst wächst der Speicher je Sitzung)
        self.benutzt: tuple = ()               # Zellen je Halbzug der besten Partie

    def uebernehmen(self, alt, bis: int) -> None:
        raise NotImplementedError("Bei zwei Blättern gleicht die Suche Fehler selbst aus; Zellen werden nicht von Hand verschoben.")

    # ------------------------------------------------------------------ Suche
    def _endwert(self, hyp: tuple, p: int) -> float:
        """Punktzahl, wenn die Partie hier endet: Jede noch nicht gelesene Zelle kostet wie ein Fehler."""
        return hyp[0] - self.strafe * sum(max(0, b.n - (p + o)) for b, o in zip(self.blaetter, hyp[4]))

    def _moegliche_schritte(self, versatz: tuple, p: int, zahl: int):
        for schritt in SCHRITTE:
            if zahl + len(schritt) > self.max_aenderungen:
                continue
            neu, zellen = list(versatz), [p + versatz[0], p + versatz[1]]
            for x, art in schritt:
                if art == "fehlt":
                    neu[x] -= 1
                    zellen[x] = None
                else:
                    neu[x] += 1
                    zellen[x] += 1
            if max(map(abs, neu)) <= MAX_VERSATZ:
                yield schritt, tuple(neu), tuple(i if i is not None and 0 <= i < b.n else None for i, b in zip(zellen, self.blaetter))

    def _namen_zu(self, zuege: list) -> tuple:
        namen = self._namen.get(id(zuege))
        if namen is None:
            namen = self._namen[id(zuege)] = tuple(s for s, _ in zuege)
        return namen

    def _gedeckelt(self, zellen: tuple, zuege: list) -> np.ndarray:
        """Bildsumme mit Deckel; je Zellenpaar und Stellung einmal gerechnet (viele Hypothesen und Schritte teilen sie sich)."""
        k = (zellen, id(zuege))
        bild = self._summen.get(k)
        if bild is None:
            bild = self._bild(zellen, self._namen_zu(zuege))
            if self.strafdeckel is not None:
                bild = np.maximum(bild, bild.max() - self.strafdeckel)
            self._summen[k] = bild
        return bild

    def _bild(self, zellen: tuple, namen: tuple) -> np.ndarray:
        bild = np.zeros(len(namen))
        for b, i in zip(self.blaetter, zellen):
            if b.liest(i):
                bild = bild + b.werte(i, namen)
        return bild

    def _schritt(self, hyp: list, p: int, fest: dict[int, str]) -> list:
        import pf_notation as N
        import pf_pruefung as P

        arbeit, gesucht = [], [dict() for _ in self.blaetter]          # gesucht[x][Zelle] = Züge, deren Bildwert gebraucht wird
        vorgemerkt = set()
        for h, (_, st, _, _, versatz, aend, _) in enumerate(hyp):
            if self.zu_ende(st) or all(p + o >= b.n for b, o in zip(self.blaetter, versatz)):
                continue                                             # Partie zu Ende oder beide Blätter aufgebraucht: nicht verlängern
            zuege = self.zuege(st)
            schritte = list(self._moegliche_schritte(versatz, p, len(aend)))
            arbeit.append((h, zuege, schritte))
            for _, _, zellen in schritte:
                for x, i in enumerate(zellen):
                    if (x, i, id(zuege)) not in vorgemerkt and self.blaetter[x].liest(i):
                        vorgemerkt.add((x, i, id(zuege)))
                        gesucht[x].setdefault(i, set()).update(self._namen_zu(zuege))
        for b, je_zelle in zip(self.blaetter, gesucht):
            for i, namen in je_zelle.items():
                b.rechne(i, namen)                                    # je Zelle ein gemeinsamer Durchlauf für alle Züge aller Hypothesen

        self._summen = {}
        werte, herkunft = [], []                                      # je (Hypothese, Schritt) ein Block Punktzahlen
        for h, zuege, schritte in arbeit:
            score, st, _, letzte, _, _, _ = hyp[h]
            zusatz = score + (self.gewicht * np.array(self.plausibel(st, letzte, zuege)) if self.gewicht else np.zeros(len(zuege)))
            erlaubt = None
            if p in fest:                                             # bestätigter Halbzug: nur Züge, die zum Text passen; die Bilder entscheiden weiter über den Versatz
                passend = set(P.passende(st, N.lese(fest[p]))[0])
                erlaubt = np.array([z in passend for _, z in zuege])
                if not erlaubt.any():
                    continue
            for schritt, versatz, zellen in schritte:
                gesamt = self._gedeckelt(zellen, zuege) + zusatz
                if schritt:
                    gesamt -= self.strafe * len(schritt)
                if erlaubt is not None:
                    gesamt = np.where(erlaubt, gesamt, -np.inf)
                werte.append(gesamt)
                herkunft.append((h, zuege, schritt, versatz, zellen))
        self._summen = {}
        if not werte:
            return []
        return self._waehle(hyp, p, np.concatenate(werte), np.array([len(w) for w in werte]), herkunft)

    def _waehle(self, hyp: list, p: int, alle: np.ndarray, laengen: np.ndarray, herkunft: list) -> list:
        """Die `strahl` besten Fortsetzungen (gleiche Züge mit gleichem Versatz nur einmal, in der besten Fassung), dazu je Versatzlage bis zu `reserve` Plätze: Ist der
        Strahl voll, kommen nur noch Kandidaten von Lagen dazu, die ihre Plätze noch nicht haben, der Reihe ihrer Punktzahl nach."""
        folge_ = np.argsort(-alle, kind="stable")
        folge_ = folge_[: int(np.count_nonzero(alle > -np.inf))]
        block = np.repeat(np.arange(len(laengen)), laengen)
        anfang = np.cumsum(laengen) - laengen
        lagen = list(dict.fromkeys(h[3] for h in herkunft))
        nummer = {v: n for n, v in enumerate(lagen)}
        je_lage = [0] * len(lagen)
        neu, gesehen = [], set()

        def nimm(k: int) -> int | None:
            """Hängt den Kandidaten k an, wenn er neu ist, und gibt seine Lage zurück."""
            b = block[k]
            h, zuege, schritt, versatz, zellen = herkunft[b]
            _, st, folge, letzte, _, aend, benutzt = hyp[h]
            san, zug = zuege[k - anfang[b]]
            kennung = (folge, san, versatz)
            if kennung in gesehen:
                return None
            gesehen.add(kennung)
            neu.append((float(alle[k]), st.ausfuehren(zug), folge + (san,), (zug, letzte[0]), versatz, aend + tuple((x, art, p) for x, art in schritt), benutzt + (zellen,)))
            je_lage[nummer[versatz]] += 1
            return nummer[versatz]

        rang = 0
        while rang < len(folge_) and len(neu) < self.strahl:
            nimm(int(folge_[rang]))
            rang += 1
        if self.reserve and rang < len(folge_):
            rest = folge_[rang:]
            lage_des_rests = np.array([nummer[h[3]] for h in herkunft])[block[rest]]
            warteschlangen = {n: np.flatnonzero(lage_des_rests == n) for n in range(len(lagen)) if je_lage[n] < self.reserve}
            naechste = [(int(w[0]), n, 0) for n, w in warteschlangen.items() if len(w)]
            heapq.heapify(naechste)
            while naechste:
                stelle, n, i = heapq.heappop(naechste)
                nimm(int(rest[stelle]))
                if je_lage[n] < self.reserve and i + 1 < len(warteschlangen[n]):
                    heapq.heappush(naechste, (int(warteschlangen[n][i + 1]), n, i + 1))
        return neu

    def lauf(self, fest: dict[int, str] | None = None, temperatur: float = 1.0) -> list:
        if not any(b.n for b in self.blaetter):
            return []
        fest = dict(fest or {})
        geaendert = [k for k in set(fest) | set(self._fest) if fest.get(k) != self._fest.get(k)]
        if geaendert:
            del self.strahlen[min(geaendert) + 1:]
        del self.enden[len(self.strahlen) - 1:]                        # die Enden ab der letzten behaltenen Ebene werden neu bestimmt
        self.gescheitert = None
        grenze = max(b.n for b in self.blaetter) + MAX_VERSATZ + 1
        while True:
            p = len(self.strahlen) - 1
            hyp = self.strahlen[p]
            self.enden.append(max(((self._endwert(h, p), i) for i, h in enumerate(hyp)), default=None, key=lambda e: (e[0], -e[1])))
            if p >= grenze:
                break
            neu = self._schritt(hyp, p, fest)
            if not neu:
                break
            self.strahlen.append(neu)
        self._fest = dict(fest)
        mindestens = max(fest, default=0) + 1                           # eine bestätigte Stelle muss in der Partie vorkommen
        moeglich = [(e[0], -p, e[1]) for p, e in enumerate(self.enden) if e is not None and p >= mindestens]
        if not moeglich:
            self.gescheitert = len(self.strahlen) - 1
            return []
        _, minus_p, i = max(moeglich)
        return self._entscheidungen_bei(-minus_p, i, temperatur)

    # ------------------------------------------------------------------ Ergebnis
    def _entscheidungen_bei(self, laenge: int, beste: int, temperatur: float) -> list:
        hyp = self.strahlen[laenge]
        werte = np.array([self._endwert(h, laenge) for h in hyp]) / temperatur
        gewichte = np.exp(werte - np.logaddexp.reduce(werte))
        _, _, folge, _, _, self.aenderungen, self.benutzt = hyp[beste]
        st, letzte, out = B.Stellung.start(), (None, None), []
        for ply, san in enumerate(folge):
            summen: dict[str, float] = {}
            for w, h in zip(gewichte, hyp):
                summen[h[2][ply]] = summen.get(h[2][ply], 0.0) + float(w)
            rang = sorted(summen.items(), key=lambda t: -t[1])
            zuege = self.zuege(st)
            namen = tuple(s for s, _ in zuege)
            i = namen.index(san)
            zellen = self.benutzt[ply]
            lesbar = [(b, z) for b, z in zip(self.blaetter, zellen) if b.liest(z)]
            bild = self._bild(zellen, namen)
            anteile = np.exp(bild - np.logaddexp.reduce(bild))
            gesamt = bild if self.strafdeckel is None else np.maximum(bild, bild.max() - self.strafdeckel)
            if self.gewicht:
                gesamt = gesamt + self.gewicht * np.array(self.plausibel(st, letzte, zuege))
            nach_bild = sorted(((s, float(a)) for s, a in zip(namen, anteile) if s != san), key=lambda t: -t[1])[:3] if lesbar else []
            passung = float(bild[i]) / len(lesbar) if lesbar else 0.0          # Mittel je gelesener Zelle: dieselbe Schwelle wie bei einem Blatt
            out.append(LS.Entscheidung(ply, san, summen.get(san, 0.0), [(s, p) for s, p in rang if s != san][:3], min(1.0, float(anteile[i])), nach_bild, passung, not lesbar,
                                       min(1.0, float(np.exp(gesamt[i] - np.logaddexp.reduce(gesamt))))))
            zug = zuege[i][1]
            st, letzte = st.ausfuehren(zug), (zug, letzte[0])
        return out

    def ausgerichtet(self) -> LS.FormularLesung:
        """Eine Lesung je Halbzug der besten Partie, für Tabelle und Prüfung: die Zelle des ersten Blatts, wo es eine hat, sonst die des zweiten, sonst eine freie Zelle."""
        out = []
        for ply, zellen in enumerate(self.benutzt):
            quelle = next((b.zellen[i] for b, i in zip(self.blaetter, zellen) if b.liest(i)), None)
            out.append(LS.freie_zelle(ply) if quelle is None else LS.ZellLesung(ply, False, quelle.text, quelle.logp, quelle.png))
        return LS.FormularLesung(out)

    def bilder(self, ply: int) -> list:
        """[(Blattnummer, Zellbild oder None)] für den Halbzug `ply` der besten Partie; None heißt: dieses Blatt hat dazu keine Zelle."""
        zellen = self.benutzt[ply] if ply < len(self.benutzt) else (None, None)
        return [(x, b.zellen[i].png if i is not None and i < b.n else None) for x, (b, i) in enumerate(zip(self.blaetter, zellen))]

    def passt_nicht(self, entscheidungen: list) -> bool:
        """True, wenn eines der Blätter so selten zur gemeinsamen Partie passt, dass es vermutlich eine andere Partie zeigt (oder unlesbar ist): dann gilt die gemeinsame Suche nicht."""
        werte = [a for a in self.uebereinstimmung(entscheidungen) if a is not None]
        return bool(werte) and min(werte) < MIN_UEBEREINSTIMMUNG

    def uebereinstimmung(self, entscheidungen: list) -> list:
        """Je Blatt: Anteil seiner gelesenen Zellen, in denen der Zug der gemeinsamen Partie nach dem Bild DIESES Blatts allein der beste legale Zug ist (None ohne gelesene Zelle)."""
        treffer, zahl = [0, 0], [0, 0]
        st = B.Stellung.start()
        for e in entscheidungen:
            zuege = self.zuege(st)
            namen = tuple(s for s, _ in zuege)
            for x, (b, i) in enumerate(zip(self.blaetter, self.benutzt[e.ply])):
                if b.liest(i):
                    zahl[x] += 1
                    treffer[x] += namen[int(np.argmax(b.werte(i, namen)))] == e.san
            st = st.ausfuehren(zuege[namen.index(e.san)][1])
        return [t / n if n else None for t, n in zip(treffer, zahl)]
