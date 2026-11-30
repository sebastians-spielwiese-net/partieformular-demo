"""Die Protokollzeile zu Prozessor- und Speichergrenzen (`pf_erkenner.rechengrenzen`), mit nachgestellten Linux-Kontrollgruppen."""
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
    monkeypatch.setattr(E, "_grenzen_protokolliert", False)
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
    monkeypatch.setattr(E, "_grenzen_protokolliert", False)
    if fehler:
        def kaputt():
            raise PermissionError("gesperrt")
        monkeypatch.setattr(E, "rechengrenzen", kaputt)
    assert E.OnnxErkenner().eingabe == "bild"
    ausgabe = capsys.readouterr().out
    assert ("nicht ermittelt (PermissionError)" if fehler else "onnxruntime unbekannt") in ausgabe
