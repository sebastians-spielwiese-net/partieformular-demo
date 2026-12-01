"""Erkenner für Handschrift: Zellbild rein, Verteilung über die Zeichen je Bildspalte raus (`logp[t, c]`, siehe pf_ctc).

* `OnnxErkenner`: ein Modell nach der Architektur „chess-ocr-bilstm“ (CNN + BiLSTM + CTC, MIT) über onnxruntime. Das Modell der App ist mit dem Programm in `training/` nachtrainiert:
  32 Klassen (englische und deutsche Figurenbuchstaben), Temperatur und Log-Softmax stecken in der ONNX-Datei. Das Original (28 Klassen) liest der Erkenner ebenfalls, die
  deutschen Klassen haben dann die Wahrscheinlichkeit null.
* `SimulierterErkenner`: erzeugt aus bekannten Zügen Verteilungen mit einstellbarer Fehlerrate. Nur für Tests und zum Messen der Dekodierung, nie als Ersatz für ein Modell.
"""
from __future__ import annotations

import hashlib
import os
import time
from pathlib import Path

import numpy as np
from PIL import Image

import pf_ctc as C
import pf_raster as R

# Modell der App (nachtrainiert, 32 Klassen); Größe und Prüfsumme der ONNX-Datei
MODELL_QUELLE = "https://github.com/sebastians-spielwiese-net/partieformular-demo/releases/download/modell-1/chess_ocr_de.onnx"
MODELL_SHA256 = "17d722d65069d752ee0717e6f56e12271522d59b12dbb3d3f661bddefe0a9b3c"
MODELL_BYTES = 43276402
MODELL_ORDNER = Path(__file__).resolve().parent / "models"
MODELL_DATEI = MODELL_ORDNER / "chess_ocr_de.onnx"
# Original (28 Klassen, englisch): nur noch für Vergleichsmessungen in `tools/`
ORIGINAL_QUELLE = "https://huggingface.co/GerhardTrippen/chess-ocr-bilstm/resolve/main/chess_ocr.onnx"
ORIGINAL_SHA256 = "79b59131dc92eebba8d609ff950cd8af78de2214b037acc20432e904bbe96953"
ORIGINAL_BYTES = 43266310
# Test-Time-Augmentation: dieselbe Zelle leicht verschoben (Pixel) und gestreckt (Faktor) lesen, die Wahrscheinlichkeiten mitteln
TTA_VARIANTEN = [(0, 1.0), (-6, 1.0), (6, 1.0), (0, 0.92), (0, 1.08)]
STAPEL = 30                     # Bilder je Durchlauf durch das Modell; der Speicherbedarf wächst mit dieser Zahl (data/messung_speicher.json)


class Erkenner:
    """Schnittstelle. `schluessel` (der Halbzug der Zelle) wird vom Simulierten Erkenner gebraucht, ein echtes Modell ignoriert ihn."""

    zeichen = C.ZEICHEN

    def logp(self, zelle: Image.Image, schluessel: int | None = None) -> np.ndarray:
        raise NotImplementedError

    def logp_viele(self, zellen: list, schluessel: list) -> list[np.ndarray]:
        """Wie `logp` für jede Zelle; ein Erkenner, der mehrere Zellen auf einmal rechnen kann, überschreibt das."""
        return [self.logp(zelle, k) for zelle, k in zip(zellen, schluessel)]


def modell_vorhanden(pfad: Path = MODELL_DATEI) -> bool:
    return pfad.is_file() and pfad.stat().st_size == MODELL_BYTES


def onnxruntime_vorhanden() -> bool:
    try:
        import onnxruntime  # noqa: F401
    except ImportError:
        return False
    return True


def sha256(pfad: Path) -> str:
    h = hashlib.sha256()
    with open(pfad, "rb") as f:
        for stueck in iter(lambda: f.read(1 << 20), b""):
            h.update(stueck)
    return h.hexdigest()


def modell_holen(pfad: Path = MODELL_DATEI, quelle: str = MODELL_QUELLE) -> Path:
    """Lädt das Modell von Hugging Face (43 MB) und prüft Größe und SHA-256. Wird nur auf Wunsch des Nutzers aufgerufen. Ein Fehler löscht die Teildatei."""
    import urllib.request
    pfad.parent.mkdir(parents=True, exist_ok=True)
    teil = pfad.with_suffix(".teil")
    try:
        with urllib.request.urlopen(quelle, timeout=60) as r, open(teil, "wb") as f:
            while stueck := r.read(1 << 20):
                f.write(stueck)
        if teil.stat().st_size != MODELL_BYTES or sha256(teil) != MODELL_SHA256:
            raise ValueError("Die geladene Modelldatei hat nicht die erwartete Größe oder Prüfsumme.")
        teil.replace(pfad)
    finally:
        teil.unlink(missing_ok=True)
    return pfad


def verschieben(x: np.ndarray, dx: int, faktor: float) -> np.ndarray:
    """x [1, 1, 64, 256]: um dx Pixel nach rechts schieben und waagerecht um `faktor` um die Mitte strecken; der Rand wird mit der Randspalte aufgefüllt."""
    bild = x[0, 0]
    breite = bild.shape[1]
    if faktor != 1.0:
        neu_b = max(8, round(breite * faktor))
        klein = np.asarray(Image.fromarray(bild.astype(np.float32), mode="F").resize((neu_b, bild.shape[0]), Image.BILINEAR))
        if neu_b >= breite:
            links = (neu_b - breite) // 2
            bild = klein[:, links:links + breite]
        else:
            links = (breite - neu_b) // 2
            bild = np.pad(klein, ((0, 0), (links, breite - neu_b - links)), mode="edge")
    if dx:
        bild = np.pad(bild, ((0, 0), (abs(dx), abs(dx))), mode="edge")
        bild = bild[:, abs(dx) - dx:abs(dx) - dx + breite]
    return bild[None, None].astype(np.float32)


_zuletzt_gemeldet: str | None = None       # die letzte Protokollzeile zu den Rechengrenzen (ohne Zeitstempel)


def _lies(datei: Path) -> str | None:
    try:
        return datei.read_text().strip()
    except OSError:
        return None


def rechengrenzen(cgroup: Path = Path("/sys/fs/cgroup")) -> dict:
    """Was dem Prozess an Rechenkernen und Speicher zusteht. `cpu_grenze` (in Kernen) und `speicher_grenze_mb` kommen aus den Linux-Kontrollgruppen (v2, sonst v1):
    eine Zahl, "keine" oder None, wenn nichts lesbar ist (etwa unter Windows). Ein Container kann mehr Kerne melden, als er nutzen darf."""
    cpu = speicher = None
    zeile = _lies(cgroup / "cpu.max")                                      # v2: "<Anteil> <Zeitraum>" oder "max <Zeitraum>"
    if zeile is None:
        anteil, zeitraum = _lies(cgroup / "cpu" / "cpu.cfs_quota_us"), _lies(cgroup / "cpu" / "cpu.cfs_period_us")
        zeile = f"{'max' if anteil == '-1' else anteil} {zeitraum}" if anteil and zeitraum else None
    grenze = _lies(cgroup / "memory.max") or _lies(cgroup / "memory" / "memory.limit_in_bytes")
    try:
        if zeile:
            anteil, zeitraum = zeile.split()
            cpu = "keine" if anteil == "max" else round(int(anteil) / int(zeitraum), 2)
        if grenze:
            speicher = "keine" if grenze == "max" or int(grenze) >= 1 << 60 else round(int(grenze) / 2**20)
    except (ValueError, ZeroDivisionError):
        pass                                                               # unbekanntes Format: lieber „nicht lesbar“ als ein Fehler beim Laden des Modells
    zugeteilt = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else None
    return {"kerne_gemeldet": os.cpu_count(), "kerne_zugeteilt": zugeteilt, "cpu_grenze": cpu, "speicher_grenze_mb": speicher}


def threadzahl(g: dict) -> int:
    """So viele Rechenfäden bekommt das Modell; 0 heißt Voreinstellung von onnxruntime. Gesetzt wird nur, wenn dem Prozess höchstens die Hälfte der gemeldeten Kerne zusteht
    (CPU-Grenze der Kontrollgruppe oder zugeteilte Kerne): Dann startet onnxruntime sonst zu viele Fäden, die sich gegenseitig ausbremsen (data/messung_threads.json)."""
    grenzen = []
    if isinstance(g.get("cpu_grenze"), (int, float)):
        grenzen.append(max(1, int(g["cpu_grenze"])))                        # angebrochene Kerne abrunden: lieber ein Faden zu wenig als einer, der nur wartet
    if g.get("kerne_zugeteilt"):
        grenzen.append(g["kerne_zugeteilt"])
    gemeldet = g.get("kerne_gemeldet")
    if not grenzen or not gemeldet:
        return 0
    n = min(grenzen)
    return n if 2 * n <= gemeldet else 0


def grenzen_zeile(g: dict, version: str, faeden: int = 0) -> str:
    wert = lambda x, einheit="": "nicht lesbar" if x is None else "keine" if x == "keine" else f"{x}{einheit}"  # noqa: E731
    return (f"Rechengrenzen: Kerne gemeldet {wert(g['kerne_gemeldet'])}, dem Prozess zugeteilt {wert(g['kerne_zugeteilt'])}, CPU-Grenze {wert(g['cpu_grenze'], ' Kerne')}, "
            f"Speichergrenze {wert(g['speicher_grenze_mb'], ' MB')}; onnxruntime {version}, Threadzahl: {faeden or 'Voreinstellung'}")


def pruefe_grenzen(version: str = "unbekannt") -> int:
    """Liest die Grenzen jetzt und gibt die passende Threadzahl zurück (0: Voreinstellung). Hat sich seit dem letzten Mal etwas geändert, kommt eine Zeile mit Uhrzeit ins
    Serverprotokoll (keine Nutzerdaten). Wirft nie: Was sich nicht ermitteln lässt, gilt als „keine Grenze“."""
    global _zuletzt_gemeldet
    try:
        grenzen = rechengrenzen()
        faeden = threadzahl(grenzen)
        zeile = grenzen_zeile(grenzen, version, faeden)
    except Exception as fehler:
        faeden, zeile = 0, f"Rechengrenzen: nicht ermittelt ({type(fehler).__name__})"
    if zeile != _zuletzt_gemeldet:
        _zuletzt_gemeldet = zeile
        print(f"{time.strftime('%Y-%m-%d %H:%M:%S', time.gmtime())} UTC {zeile}", flush=True)
    return faeden


class OnnxErkenner(Erkenner):
    """`tta=True` liest jede Zelle fünfmal (verschoben und gestreckt) und mittelt die Wahrscheinlichkeiten: gemessen etwas besser, aber fünfmal so langsam."""

    def __init__(self, pfad: Path = MODELL_DATEI, tta: bool = False):
        import onnxruntime as ort
        self.pfad = pfad
        self.faeden = pruefe_grenzen(getattr(ort, "__version__", "unbekannt"))
        self.sitzung = self._neue_sitzung(ort, self.faeden)
        self.eingabe = self.sitzung.get_inputs()[0].name
        self.tta = tta

    def _neue_sitzung(self, ort, faeden: int):
        optionen = {}
        if faeden:
            try:
                einstellungen = ort.SessionOptions()
                einstellungen.intra_op_num_threads = faeden
                optionen["sess_options"] = einstellungen
            except Exception as fehler:                                    # die Threadzahl darf das Laden des Modells nie verhindern
                print(f"Rechengrenzen: Threadzahl nicht gesetzt ({type(fehler).__name__})", flush=True)
        return ort.InferenceSession(str(self.pfad), providers=["CPUExecutionProvider"], **optionen)

    def anpassen(self) -> bool:
        """Vor einem Lesen: Hat sich die passende Threadzahl geändert, bekommt das Modell eine neue Rechensitzung (die Grenze kann auch erst nach dem Start des Servers
        gelten). Die alte wird erst ersetzt, wenn die neue steht; eine gerade laufende Rechnung läuft auf ihrer Sitzung zu Ende. True, wenn gewechselt wurde."""
        import onnxruntime as ort
        faeden = pruefe_grenzen(getattr(ort, "__version__", "unbekannt"))
        if faeden == self.faeden:
            return False
        try:
            neu = self._neue_sitzung(ort, faeden)
        except Exception as fehler:                                        # dann bleibt die bisherige Sitzung
            print(f"Rechengrenzen: neue Sitzung gescheitert ({type(fehler).__name__}); die bisherige bleibt", flush=True)
            return False
        self.sitzung, self.faeden = neu, faeden
        return True

    def logp(self, zelle: Image.Image, schluessel: int | None = None) -> np.ndarray:
        return self.logp_viele([zelle], [schluessel])[0]

    def logp_viele(self, zellen: list, schluessel: list | None = None) -> list[np.ndarray]:
        """Alle Zellen (mit `tta` je fünf Varianten) in Stapeln zu höchstens `STAPEL` Bildern durch das Modell: Die Ausgabe je Bild ist dieselbe wie einzeln,
        der Durchlauf aber deutlich schneller. Eine Ausgabe [T, Stapel, Klassen] wird vorausgesetzt."""
        if not zellen:
            return []
        varianten = TTA_VARIANTEN if self.tta else [(0, 1.0)]
        eingaben = []
        for zelle in zellen:
            x = R.modell_eingabe(zelle)
            eingaben += [verschieben(x, dx, f) for dx, f in varianten] if self.tta else [x]
        bilder = np.concatenate(eingaben, axis=0)
        roh = np.concatenate([self.sitzung.run(None, {self.eingabe: bilder[i:i + STAPEL]})[0] for i in range(0, len(bilder), STAPEL)], axis=1)
        n = len(varianten)
        out = []
        for k in range(len(zellen)):
            teile = [C.als_logp(roh[:, i:i + 1, :]) for i in range(k * n, (k + 1) * n)]
            logp = np.log(np.maximum(sum(np.exp(t) for t in teile) / n, 1e-12)) if self.tta else teile[0]
            if logp.shape[1] < len(C.ZEICHEN):                     # Original mit 28 Klassen: deutsche Klassen unmöglich
                logp = np.concatenate([logp, np.full((logp.shape[0], len(C.ZEICHEN) - logp.shape[1]), -30.0)], axis=1)
            out.append(logp)
        return out


# Verwechslungen, die bei Handschrift vorkommen: Zeichen -> Zeichen, mit denen es der Erkenner verwechselt
VERWECHSLUNG = {"b": "h6", "h": "b", "e": "c", "c": "e", "a": "d", "d": "a", "g": "9", "1": "7", "7": "1", "3": "5", "5": "3", "6": "b", "8": "3", "4": "9",
                "2": "z", "N": "K", "B": "8", "R": "K", "Q": "O", "x": "+", "f": "t", "O": "0"}


class SimulierterErkenner(Erkenner):
    """Verteilungen für bekannte Texte. `wahrheit`: Halbzug -> Zeichenfolge, die in der Zelle steht. Je Zeichen wird (mit festem Zufalls-Seed je Halbzug) gezogen:
    sicher richtig (Wahrscheinlichkeit 0,97), unsicher (richtig 0,5, Verwechslung 0,3) oder falsch vorn (Verwechslung 0,5, richtig 0,35). Spaltenzahl T wie beim echten Modell nicht fest vorgegeben."""

    def __init__(self, wahrheit: dict[int, str], unsicher: float = 0.0, falsch: float = 0.0, seed: int = 0, T: int = 64):
        self.wahrheit, self.unsicher, self.falsch, self.seed, self.T = wahrheit, unsicher, falsch, seed, T

    def logp(self, zelle: Image.Image | None = None, schluessel: int | None = None) -> np.ndarray:
        text = "".join(c for c in self.wahrheit.get(schluessel, "") if c in C.ZEICHEN[1:])
        rng = np.random.default_rng([self.seed, schluessel])
        K = len(C.ZEICHEN)
        p = np.full((self.T, K), 0.002)
        p[:, 0] = 0.95
        n = len(text)
        positionen = [int((i + 0.5) * (self.T - 8) / n) + 4 for i in range(n)]
        for pos, ch in zip(positionen, text):
            richtig = C.ZEICHEN.index(ch)
            alt = C.ZEICHEN.index(VERWECHSLUNG.get(ch, "x")[0]) if VERWECHSLUNG.get(ch, "x")[0] in C.ZEICHEN else 22
            u = rng.random()
            zeile = np.full(K, 0.002)
            if u < self.falsch:
                zeile[alt], zeile[richtig], zeile[0] = 0.5, 0.35, 0.1
            elif u < self.falsch + self.unsicher:
                zeile[richtig], zeile[alt], zeile[0] = 0.5, 0.3, 0.15
            else:
                zeile[richtig], zeile[0] = 0.97, 0.02
            p[pos] = zeile
        p /= p.sum(axis=1, keepdims=True)
        return np.log(p)
