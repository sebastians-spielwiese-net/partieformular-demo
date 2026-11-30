"""Lernt die Gewichte für `pf_plausibel` (Softmax über die legalen Züge einer Stellung, linear in den Merkmalen) aus Partien der Lichess-Datenbank (CC0, https://database.lichess.org).

Auswahl: beide Spieler 1300 bis 2100, Grundbedenkzeit ab 10 Minuten (Rapid und Classical), mindestens 20 Halbzüge; je Partie jeder zweite Halbzug. Die ersten Partien dienen zum
Lernen, die folgenden nur zum Prüfen. Gebraucht werden python-chess (liest die Züge) und scipy; die App braucht beides nicht.

    python tools/plausibel_lernen.py PARTIEN.pgn.zst [--lernen 3500] [--pruefen 400] [--ziel data]

Die Datei darf abgeschnitten sein (nur der Anfang eines Monats): Gelesen wird, bis genug Partien da sind.
"""
import argparse
import io
import json
import re
import sys
import time
from array import array
from pathlib import Path

import chess
import numpy as np
from scipy import sparse
from scipy.optimize import minimize

try:
    from compression import zstd                                            # ab Python 3.14
    oeffnen = zstd.ZstdFile
except ImportError:
    import zstandard

    def oeffnen(pfad):
        return zstandard.ZstdDecompressor().stream_reader(open(pfad, "rb"))

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pf_brett as B  # noqa: E402
import pf_plausibel as PL  # noqa: E402

KOMMENTAR = re.compile(r"\{[^}]*\}|\d+\.(\.\.)?|[?!]+")
JEDER = 2                 # jeder zweite Halbzug jeder Partie
L2 = 1e-5
SCHRITTE = 150


def partien(pfad: Path):
    kopf = {}
    with oeffnen(pfad) as f:
        for zeile in io.TextIOWrapper(f, encoding="utf-8", errors="replace"):
            if zeile.startswith("["):
                k, _, v = zeile[1:].partition(" ")
                kopf[k] = v.strip().strip("]").strip('"')
            elif zeile.strip():
                yield kopf, zeile.strip()
                kopf = {}


def passt(kopf: dict) -> bool:
    try:
        a, b = int(kopf["WhiteElo"]), int(kopf["BlackElo"])
        basis = int(kopf["TimeControl"].split("+")[0])
    except (KeyError, ValueError):
        return False
    return 1300 <= a <= 2100 and 1300 <= b <= 2100 and basis >= 600


def stellungen(text: str, versatz: int):
    """[(Merkmale je legalem Zug, Nummer des gespielten Zugs)] einer Partie, None für zu kurze Partien."""
    sans = [t for t in KOMMENTAR.sub(" ", text).split() if t not in ("1-0", "0-1", "1/2-1/2", "*")]
    if len(sans) < 20:
        return None
    brett, st, verlauf, aus = chess.Board(), B.Stellung.start(), [], []
    for i, san in enumerate(sans):
        try:
            gespielt = brett.parse_san(san)
        except ValueError:
            break
        zug = B.zug_aus_uci(gespielt.uci())
        if i % JEDER == versatz:
            zuege = st.legale_zuege()
            if len(zuege) > 1:
                aus.append((PL.merkmale(st, zuege, verlauf[-1] if verlauf else None, verlauf[-2] if len(verlauf) > 1 else None), zuege.index(zug)))
        brett.push(gespielt)
        st = st.ausfuehren(zug)
        verlauf.append(zug)
    return aus


class Satz:
    def __init__(self):
        self.spalten, self.zeilenenden, self.gruppen, self.gewaehlt = array("i"), array("q", [0]), array("q", [0]), array("q")

    def dazu(self, merkmale, wahl):
        self.gewaehlt.append(self.gruppen[-1] + wahl)
        for a in merkmale:
            self.spalten.extend(sorted(a))
            self.zeilenenden.append(len(self.spalten))
        self.gruppen.append(self.gruppen[-1] + len(merkmale))

    def fertig(self):
        idx = np.frombuffer(self.spalten, dtype=np.int32)
        x = sparse.csr_matrix((np.ones(len(idx), dtype=np.float32), idx, np.asarray(self.zeilenenden, dtype=np.int64)), shape=(len(self.zeilenenden) - 1, PL.N_MERKMALE))
        return x, np.asarray(self.gruppen), np.asarray(self.gewaehlt)


def verlust(w, x, gruppen, gewaehlt):
    s = x @ w
    start, groesse = gruppen[:-1], np.diff(gruppen)
    spitze = np.maximum.reduceat(s, start)
    e = np.exp(s - np.repeat(spitze, groesse))
    summe = np.add.reduceat(e, start)
    n = len(gewaehlt)
    f = -(s[gewaehlt] - spitze - np.log(summe)).sum() / n + 0.5 * L2 * float(w @ w)
    p = e / np.repeat(summe, groesse)
    p[gewaehlt] -= 1.0
    return f, x.T @ p / n + L2 * w


def guete(w, x, gruppen, gewaehlt) -> dict:
    s = x @ w
    ll, rang1, top3, gleich = [], 0, 0, []
    for g in range(len(gewaehlt)):
        a, b = gruppen[g], gruppen[g + 1]
        teil = s[a:b]
        c = gewaehlt[g] - a
        ll.append(teil[c] - np.logaddexp.reduce(teil))
        rang = int((teil > teil[c]).sum()) + 1
        rang1 += rang == 1
        top3 += rang <= 3
        gleich.append(-np.log(b - a))
    n = len(gewaehlt)
    return {"stellungen": n, "log_wahrscheinlichkeit": round(float(np.mean(ll)), 4), "ohne_wissen": round(float(np.mean(gleich)), 4),
            "rang1_prozent": round(100 * rang1 / n, 1), "top3_prozent": round(100 * top3 / n, 1)}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("partien", type=Path)
    ap.add_argument("--lernen", type=int, default=3500, help="Zahl der Partien zum Lernen")
    ap.add_argument("--pruefen", type=int, default=400, help="Zahl der Partien nur zum Prüfen")
    ap.add_argument("--ziel", type=Path, default=Path(__file__).resolve().parent.parent / "data")
    args = ap.parse_args()
    zufall = np.random.default_rng(1)
    t0 = time.time()
    lernen, pruefen, genommen = Satz(), Satz(), 0
    for kopf, text in partien(args.partien):
        if not passt(kopf):
            continue
        st = stellungen(text, int(zufall.integers(JEDER)))
        if not st:
            continue
        ziel = lernen if genommen < args.lernen else pruefen
        for merkmale, wahl in st:
            ziel.dazu(merkmale, wahl)
        genommen += 1
        if genommen % 500 == 0:
            print(f"{genommen} Partien, {len(lernen.gewaehlt)} Lernstellungen ({time.time() - t0:.0f} s)", flush=True)
        if genommen >= args.lernen + args.pruefen:
            break
    daten_l, daten_p = lernen.fertig(), pruefen.fertig()
    erg = minimize(verlust, np.zeros(PL.N_MERKMALE), args=daten_l, jac=True, method="L-BFGS-B", options={"maxiter": SCHRITTE})
    args.ziel.mkdir(parents=True, exist_ok=True)
    np.save(args.ziel / "zugplausibilitaet.npy", erg.x)
    bericht = {"quelle": "Lichess-Datenbank (CC0), Partien Oktober 2026", "auswahl": "beide Spieler 1300 bis 2100, Grundbedenkzeit ab 600 s, mindestens 20 Halbzüge, jeder zweite Halbzug",
               "merkmale": PL.N_MERKMALE, "partien_lernen": args.lernen, "partien_pruefen": args.pruefen, "schritte": int(erg.nit),
               "lernpartien": guete(erg.x, *daten_l), "pruefpartien": guete(erg.x, *daten_p)}
    (args.ziel / "zugplausibilitaet.json").write_text(json.dumps(bericht, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(bericht, indent=1, ensure_ascii=False))
    print(f"fertig ({time.time() - t0:.0f} s)")


if __name__ == "__main__":
    main()
