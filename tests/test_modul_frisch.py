"""modul_frisch: geänderte Hilfsmodule werden neu geladen, ungeänderte nicht; Abhängigkeiten werden zuerst neu geladen."""
import importlib
import os
import sys
import uuid

import pytest

import modul_frisch as MF


@pytest.fixture
def app_ordner(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(tmp_path))
    vorher = dict(MF._STAND)
    yield tmp_path
    for name in [n for n in sys.modules if n.startswith("mf_")]:
        del sys.modules[name]
    MF._STAND.clear()
    MF._STAND.update(vorher)


def schreibe(ordner, name, text, zeit=None):
    pfad = ordner / f"{name}.py"
    pfad.write_text(text, encoding="utf-8")
    if zeit is not None:
        os.utime(pfad, ns=(zeit, zeit))
    return pfad


def neue_namen():
    s = uuid.uuid4().hex[:8]
    return f"mf_basis_{s}", f"mf_ober_{s}"


def test_erster_aufruf_merkt_nur_den_stand(app_ordner):
    basis, ober = neue_namen()
    schreibe(app_ordner, basis, "WERT = 1\n", 10**18)
    importlib.import_module(basis)
    assert MF.aktualisieren(str(app_ordner / "app.py")) == []
    assert basis in MF._STAND


def test_geaenderte_datei_wird_neu_geladen(app_ordner):
    basis, _ = neue_namen()
    schreibe(app_ordner, basis, "WERT = 1\n", 10**18)
    m = importlib.import_module(basis)
    MF.aktualisieren(str(app_ordner / "app.py"))
    schreibe(app_ordner, basis, "WERT = 2\n", 10**18 + 5_000_000_000)
    assert m.WERT == 1
    assert MF.aktualisieren(str(app_ordner / "app.py")) == [basis]
    assert m.WERT == 2                                       # dasselbe Modulobjekt, neu ausgeführt: `import x as y` im Skript sieht den neuen Stand


def test_ungeaenderte_module_werden_nicht_neu_geladen(app_ordner):
    basis, _ = neue_namen()
    schreibe(app_ordner, basis, "import itertools\nZAEHLER = next(itertools.count())\nGELADEN = []\nGELADEN.append(1)\n", 10**18)
    m = importlib.import_module(basis)
    MF.aktualisieren(str(app_ordner / "app.py"))
    m.GELADEN.append("marke")
    assert MF.aktualisieren(str(app_ordner / "app.py")) == []
    assert m.GELADEN == [1, "marke"]                         # ein Neuladen hätte die Liste zurückgesetzt


def test_abhaengigkeit_wird_vor_dem_abhaengigen_neu_geladen(app_ordner):
    basis, ober = neue_namen()
    schreibe(app_ordner, basis, "WERT = 1\n", 10**18)
    schreibe(app_ordner, ober, f"import {basis} as B\nABGELEITET = B.WERT * 10\n", 10**18)
    o = importlib.import_module(ober)
    MF.aktualisieren(str(app_ordner / "app.py"))
    assert o.ABGELEITET == 10
    schreibe(app_ordner, basis, "WERT = 3\n", 10**18 + 5_000_000_000)
    assert MF.aktualisieren(str(app_ordner / "app.py")) == [basis]
    assert o.ABGELEITET == 30                                # der Abhängige wurde nach der Basis neu ausgeführt


def test_module_ausserhalb_des_app_ordners_bleiben_unberuehrt(app_ordner, tmp_path_factory):
    fremd = tmp_path_factory.mktemp("fremd")
    s = uuid.uuid4().hex[:8]
    name = f"mf_fremd_{s}"
    schreibe(fremd, name, "WERT = 1\n", 10**18)
    sys.path.insert(0, str(fremd))
    try:
        importlib.import_module(name)
        assert name not in MF.lokale_module(str(app_ordner / "app.py"))
    finally:
        sys.path.remove(str(fremd))


def test_eigenes_modul_wird_nie_neu_geladen(app_ordner):
    import pathlib
    assert "modul_frisch" not in MF.lokale_module(str(pathlib.Path(MF.__file__).parent / "app.py"))


def test_from_import_wird_durch_neues_laden_des_abhaengigen_aktualisiert(app_ordner):
    basis, ober = neue_namen()
    schreibe(app_ordner, basis, "def f():\n    return 1\n", 10**18)
    schreibe(app_ordner, ober, f"from {basis} import f\nERGEBNIS = f()\n", 10**18)
    o = importlib.import_module(ober)
    MF.aktualisieren(str(app_ordner / "app.py"))
    schreibe(app_ordner, basis, "def f():\n    return 2\n", 10**18 + 5_000_000_000)
    assert MF.aktualisieren(str(app_ordner / "app.py")) == [basis]
    assert o.ERGEBNIS == 2 and MF.reihenfolge(MF.lokale_module(str(app_ordner / "app.py"))).index(basis) < MF.reihenfolge(MF.lokale_module(str(app_ordner / "app.py"))).index(ober)


def test_nach_dem_neuladen_sind_streamlits_caches_leer(app_ordner):
    """Cache-Einträge stammen von den alten Modulen; ohne Leeren sähe die neue app.py alte Zahlen, dicts ohne neue Schlüssel und Objekte der alten Klasse."""
    import streamlit as st

    basis, _ = neue_namen()
    schreibe(app_ordner, basis, "class K:\n    pass\ndef werte():\n    return {'a': 1}\n", 10**18)
    m = importlib.import_module(basis)
    MF.aktualisieren(str(app_ordner / "app.py"))

    @st.cache_data
    def daten():
        return m.werte()

    @st.cache_resource
    def objekt():
        return m.K()

    st.cache_data.clear()
    st.cache_resource.clear()
    try:
        erstes = objekt()
        assert daten() == {"a": 1}
        assert MF.aktualisieren(str(app_ordner / "app.py")) == []
        assert objekt() is erstes                            # ohne Änderung bleibt der Cache
        schreibe(app_ordner, basis, "class K:\n    def neu(self):\n        return 2\ndef werte():\n    return {'a': 1, 'b': 2}\n", 10**18 + 5_000_000_000)
        assert daten() == {"a": 1}                           # die geänderte Datei allein leert nichts
        assert MF.aktualisieren(str(app_ordner / "app.py")) == [basis]
        assert daten() == {"a": 1, "b": 2}
        assert objekt() is not erstes and objekt().neu() == 2
    finally:
        st.cache_data.clear()
        st.cache_resource.clear()


def test_ohne_geladenes_streamlit_laeuft_das_neuladen(app_ordner, monkeypatch):
    basis, _ = neue_namen()
    schreibe(app_ordner, basis, "WERT = 1\n", 10**18)
    m = importlib.import_module(basis)
    MF.aktualisieren(str(app_ordner / "app.py"))
    monkeypatch.setitem(sys.modules, "streamlit", None)
    schreibe(app_ordner, basis, "WERT = 2\n", 10**18 + 5_000_000_000)
    assert MF.aktualisieren(str(app_ordner / "app.py")) == [basis] and m.WERT == 2


def paar(app_ordner, alt_a, alt_b):
    """Zwei Module, deren Namen in der Sortierung a vor b stehen. -> (Name a, Name b, Modul a, Modul b)"""
    s = uuid.uuid4().hex[:8]
    a, b = f"mf_a_{s}", f"mf_b_{s}"
    schreibe(app_ordner, a, alt_a.format(b=b), 10**18)
    schreibe(app_ordner, b, alt_b, 10**18)
    ma, mb = importlib.import_module(a), importlib.import_module(b)
    MF.aktualisieren(str(app_ordner / "app.py"))
    return a, b, ma, mb


def test_neue_abhaengigkeit_zwischen_hilfsmodulen(app_ordner):
    """a braucht erst seit dem Update einen neuen Namen aus b: Die Reihenfolge muss aus den neuen Dateien kommen, sonst scheitert der Import bei jedem Lauf."""
    a, b, ma, _ = paar(app_ordner, "def zeige():\n    return 'alt'\n", "ALT = 'alt'\n")
    schreibe(app_ordner, a, f"from {b} import NEU\ndef zeige():\n    return NEU\n", 10**18 + 5_000_000_000)
    schreibe(app_ordner, b, "ALT = 'alt'\nNEU = 'neu'\n", 10**18 + 5_000_000_000)
    assert sorted(MF.aktualisieren(str(app_ordner / "app.py"))) == [a, b]
    assert ma.zeige() == "neu"


def test_importierte_konstante_zaehlt_als_abhaengigkeit(app_ordner):
    """Eine Zahl oder ein Text nennt keine Herkunft; am Namensraum allein ist die Abhängigkeit nicht zu erkennen, und a behielte still den alten Wert."""
    _, b, ma, _ = paar(app_ordner, "from {b} import GRENZE\nDOPPELT = 2 * GRENZE\n", "GRENZE = 1\n")
    schreibe(app_ordner, b, "GRENZE = 5\n", 10**18 + 5_000_000_000)
    assert MF.aktualisieren(str(app_ordner / "app.py")) == [b]
    assert ma.DOPPELT == 10


def test_abhaengigkeit_ueber_ein_noch_nicht_geladenes_modul(app_ordner):
    """a importiert seit dem Update ein neues Modul c, das einen neuen Namen aus b braucht: b muss vor a dran sein."""
    a, b, ma, _ = paar(app_ordner, "def zeige():\n    return 'alt'\n", "ALT = 'alt'\n")
    c = a.replace("mf_a_", "mf_c_")
    schreibe(app_ordner, c, f"from {b} import NEU\nWEITER = NEU\n", 10**18 + 5_000_000_000)
    schreibe(app_ordner, b, "ALT = 'alt'\nNEU = 'neu'\n", 10**18 + 5_000_000_000)
    schreibe(app_ordner, a, f"import {c} as C\ndef zeige():\n    return C.WEITER\n", 10**18 + 5_000_000_000)
    importlib.invalidate_caches()
    assert sorted(MF.aktualisieren(str(app_ordner / "app.py"))) == [a, b]
    assert ma.zeige() == "neu"
