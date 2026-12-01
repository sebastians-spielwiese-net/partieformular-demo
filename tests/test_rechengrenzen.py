"""Prozessor- und Speichergrenzen (`pf_erkenner.rechengrenzen`, mit nachgestellten Linux-Kontrollgruppen), die daraus abgeleitete Threadzahl und die Protokollzeile."""
import pytest

import pf_erkenner as E


def lege_an(wurzel, dateien: dict):
    for name, inhalt in dateien.items():
        (wurzel / name).parent.mkdir(parents=True, exist_ok=True)
        (wurzel / name).write_text(inhalt + "\n")
    return wurzel


@pytest.mark.parametrize("dateien,cpu,speicher", [
    ({"cpu.max": "200000 100000", "memory.max": "1073741824"}, 2.0, 1024),                       # v2 mit Grenzen
    ({"cpu.max": "max 100000", "memory.max": "max"}, "keine", "keine"),
    ({"cpu.max": "50000 100000"}, 0.5, None),
    ({"cpu/cpu.cfs_quota_us": "150000", "cpu/cpu.cfs_period_us": "100000", "memory/memory.limit_in_bytes": "2147483648"}, 1.5, 2048),      # v1
    ({"cpu/cpu.cfs_quota_us": "-1", "cpu/cpu.cfs_period_us": "100000", "memory/memory.limit_in_bytes": "9223372036854771712"}, "keine", "keine"),
    ({}, None, None),                                                                                                                     # nichts lesbar (etwa Windows)
    ({"cpu.max": "kaputt", "memory.max": "viel"}, None, None),                                                                            # unbekanntes Format: kein Fehler
    ({"cpu.max": "100000 0"}, None, None),
])
def test_grenzen_aus_den_kontrollgruppen(tmp_path, dateien, cpu, speicher):
    g = E.rechengrenzen(lege_an(tmp_path, dateien))
    assert (g["cpu_grenze"], g["speicher_grenze_mb"]) == (cpu, speicher)
    assert g["kerne_gemeldet"] >= 1 and (g["kerne_zugeteilt"] is None or g["kerne_zugeteilt"] >= 1)


def test_zeile_unterscheidet_zahl_keine_und_nicht_lesbar():
    zeile = E.grenzen_zeile({"kerne_gemeldet": 16, "kerne_zugeteilt": None, "cpu_grenze": 2.0, "speicher_grenze_mb": "keine"}, "1.2.3")
    assert zeile == ("Rechengrenzen: Kerne gemeldet 16, dem Prozess zugeteilt nicht lesbar, CPU-Grenze 2.0 Kerne, Speichergrenze keine; "
                     "onnxruntime 1.2.3, Threadzahl: Voreinstellung")


def test_die_zeile_erscheint_beim_ersten_laden_des_modells_genau_einmal(monkeypatch, capsys):
    import sys
    import types
    sitzung = types.SimpleNamespace(get_inputs=lambda: [types.SimpleNamespace(name="bild")])
    monkeypatch.setitem(sys.modules, "onnxruntime", types.SimpleNamespace(__version__="9.9.9", InferenceSession=lambda *a, **k: sitzung))
    monkeypatch.setattr(E, "_zuletzt_gemeldet", None)
    E.OnnxErkenner(tta=True)
    E.OnnxErkenner(tta=False)
    ausgabe = capsys.readouterr().out
    assert ausgabe.count("Rechengrenzen:") == 1 and "onnxruntime 9.9.9" in ausgabe


@pytest.mark.parametrize("ohne_version,fehler", [(True, False), (False, True)])
def test_die_protokollzeile_verhindert_das_laden_nie(monkeypatch, capsys, ohne_version, fehler):
    import sys
    import types
    sitzung = types.SimpleNamespace(get_inputs=lambda: [types.SimpleNamespace(name="bild")])
    ort = types.SimpleNamespace(InferenceSession=lambda *a, **k: sitzung, **({} if ohne_version else {"__version__": "9.9.9"}))
    monkeypatch.setitem(sys.modules, "onnxruntime", ort)
    monkeypatch.setattr(E, "_zuletzt_gemeldet", None)
    if fehler:
        def kaputt():
            raise PermissionError("gesperrt")
        monkeypatch.setattr(E, "rechengrenzen", kaputt)
    assert E.OnnxErkenner().eingabe == "bild"
    ausgabe = capsys.readouterr().out
    assert ("nicht ermittelt (PermissionError)" if fehler else "onnxruntime unbekannt") in ausgabe


@pytest.mark.parametrize("gemeldet,zugeteilt,cpu,erwartet", [
    (16, 16, 2.0, 2),            # die öffentliche Fassung: 16 gemeldet, 2 erlaubt
    (16, 2, "keine", 2),         # auf zwei Kerne festgelegt
    (16, 4, 2.5, 2),             # die engere Grenze gilt, angebrochene Kerne zählen nicht
    (16, 16, 0.5, 1),            # weniger als ein Kern: ein Faden
    (4, 4, 2.0, 2),              # genau die Hälfte
    (16, 16, "keine", 0),        # keine Grenze: Voreinstellung
    (16, 16, 12.0, 0),           # kaum begrenzt: Voreinstellung
    (4, 4, 3.0, 0),
    (16, None, None, 0),         # nichts lesbar (Windows)
    (1, 1, "keine", 0),
    (None, 2, 2.0, 0),
])
def test_threadzahl_folgt_nur_einer_deutlichen_grenze(gemeldet, zugeteilt, cpu, erwartet):
    assert E.threadzahl({"kerne_gemeldet": gemeldet, "kerne_zugeteilt": zugeteilt, "cpu_grenze": cpu, "speicher_grenze_mb": None}) == erwartet


def _ersatz_ort(aufrufe: list, **mehr):
    import types
    sitzung = types.SimpleNamespace(get_inputs=lambda: [types.SimpleNamespace(name="bild")])

    class Optionen:
        intra_op_num_threads = 0

    return types.SimpleNamespace(__version__="9.9.9", SessionOptions=Optionen, InferenceSession=lambda *a, **k: aufrufe.append(k) or sitzung, **mehr)


@pytest.mark.parametrize("cpu,erwartet", [(2.0, 2), ("keine", 0)])
def test_modell_bekommt_die_threadzahl_jedes_mal_die_zeile_nur_einmal(monkeypatch, capsys, cpu, erwartet):
    import sys
    aufrufe = []
    monkeypatch.setitem(sys.modules, "onnxruntime", _ersatz_ort(aufrufe))
    monkeypatch.setattr(E, "_zuletzt_gemeldet", None)
    monkeypatch.setattr(E, "rechengrenzen", lambda: {"kerne_gemeldet": 16, "kerne_zugeteilt": 16, "cpu_grenze": cpu, "speicher_grenze_mb": 3072})
    E.OnnxErkenner()
    E.OnnxErkenner(tta=True)
    threads = [k["sess_options"].intra_op_num_threads if "sess_options" in k else 0 for k in aufrufe]
    assert threads == [erwartet, erwartet], "jede neue Sitzung, auch nach der ersten"
    ausgabe = capsys.readouterr().out
    assert ausgabe.count("Rechengrenzen:") == 1 and f"Threadzahl: {erwartet or 'Voreinstellung'}" in ausgabe


def test_scheitern_die_einstellungen_laedt_das_modell_mit_der_voreinstellung(monkeypatch, capsys):
    import sys
    aufrufe = []

    def kaputt():
        raise RuntimeError("gibt es nicht")

    ort = _ersatz_ort(aufrufe)
    ort.SessionOptions = kaputt
    monkeypatch.setitem(sys.modules, "onnxruntime", ort)
    monkeypatch.setattr(E, "_zuletzt_gemeldet", None)
    monkeypatch.setattr(E, "rechengrenzen", lambda: {"kerne_gemeldet": 16, "kerne_zugeteilt": 16, "cpu_grenze": 2.0, "speicher_grenze_mb": None})
    assert E.OnnxErkenner().eingabe == "bild" and "sess_options" not in aufrufe[0]
    assert "Threadzahl nicht gesetzt (RuntimeError)" in capsys.readouterr().out


def _wandelbare_grenze(monkeypatch, aufrufe: list) -> dict:
    """Ersatz-onnxruntime und Grenzen, die der Test zwischendurch ändern kann."""
    import sys
    grenze = {"cpu": "keine"}
    monkeypatch.setitem(sys.modules, "onnxruntime", _ersatz_ort(aufrufe))
    monkeypatch.setattr(E, "_zuletzt_gemeldet", None)
    monkeypatch.setattr(E, "rechengrenzen", lambda: {"kerne_gemeldet": 16, "kerne_zugeteilt": 16, "cpu_grenze": grenze["cpu"], "speicher_grenze_mb": 3072})
    return grenze


def _faeden(aufrufe: list) -> list:
    return [k["sess_options"].intra_op_num_threads if "sess_options" in k else 0 for k in aufrufe]


def test_eine_spaeter_gesetzte_grenze_greift_vor_dem_naechsten_lesen(monkeypatch, capsys):
    aufrufe = []
    grenze = _wandelbare_grenze(monkeypatch, aufrufe)
    erkenner = E.OnnxErkenner(tta=True)
    assert erkenner.anpassen() is False and _faeden(aufrufe) == [0], "nichts geändert: keine neue Sitzung"
    grenze["cpu"] = 2.0
    assert erkenner.anpassen() is True and erkenner.faeden == 2 and _faeden(aufrufe) == [0, 2]
    assert erkenner.anpassen() is False and len(aufrufe) == 2
    grenze["cpu"] = "keine"
    assert erkenner.anpassen() is True and erkenner.faeden == 0 and _faeden(aufrufe) == [0, 2, 0], "fällt die Grenze weg, gilt wieder die Voreinstellung"
    zeilen = [z for z in capsys.readouterr().out.splitlines() if "Rechengrenzen:" in z]
    assert [z.rsplit("Threadzahl: ", 1)[1] for z in zeilen] == ["Voreinstellung", "2", "Voreinstellung"], "eine Zeile je Änderung, nicht je Lesen"
    assert all(z[4] == "-" and z[19:24] == " UTC " for z in zeilen), "mit Datum und Uhrzeit"


def test_scheitert_die_neue_sitzung_bleibt_die_alte(monkeypatch, capsys):
    import sys
    aufrufe = []
    grenze = _wandelbare_grenze(monkeypatch, aufrufe)
    erkenner = E.OnnxErkenner()
    alt = erkenner.sitzung

    def kaputt(*a, **k):
        raise MemoryError("kein Platz")

    sys.modules["onnxruntime"].InferenceSession = kaputt
    grenze["cpu"] = 2.0
    assert erkenner.anpassen() is False and erkenner.sitzung is alt and erkenner.faeden == 0
    assert "neue Sitzung gescheitert (MemoryError); die bisherige bleibt" in capsys.readouterr().out


def test_die_app_prueft_die_grenze_vor_jedem_lesen():
    from pathlib import Path
    text = (Path(__file__).resolve().parent.parent / "app.py").read_text(encoding="utf-8")
    funktion = text[text.index("def _erkenner(tta"):text.index("def _raster(")]
    assert "erkenner.anpassen()" in funktion and text.count("_erkenner(tta=True)") == 2, "beide Leseorte holen das Modell über _erkenner"

