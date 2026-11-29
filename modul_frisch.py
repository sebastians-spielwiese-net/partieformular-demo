"""Hilfsmodule der Demo neu laden, wenn sich ihre Datei geändert hat (nur Standardbibliothek).

Hintergrund: Die Streamlit Community Cloud führt `app.py` bei jedem Lauf neu aus, behält aber die Hilfsmodule, die der Prozess einmal importiert hat. Nach einem Push
mit geänderten Hilfsmodulen lief die App deshalb mit neuer `app.py` und alten Modulen weiter, bis jemand sie im Dashboard neu startete. `aktualisieren(__file__)` lädt die Module
des App-Ordners neu, sobald eines geändert ist (Abhängigkeiten nach den neuen Quelldateien zuerst), ohne den Prozess neu zu starten.

In `app.py` steht der Aufruf zweimal, vor und nach den Importen der Hilfsmodule. Der erste lädt neu, bevor `app.py` oder ein neues Modul einzelne Namen importiert (sonst „cannot
import name“ bis zum Neustart). Der zweite merkt sich den Stand der Module, die beim ersten Lauf erst durch diese Importe geladen wurden (sonst entginge ihm ein Update direkt danach).

Nach einem Neuladen leert `aktualisieren` auch `st.cache_data` und `st.cache_resource`. Streamlit behält deren Einträge, solange sich die gecachte Funktion selbst nicht ändert, sie
stammen dann aber von den alten Modulen: alte Ergebnisse, dicts ohne neue Schlüssel, Objekte alter Klassen ohne neue Methoden oder Felder.

Grenzen: Zustand auf Modulebene geht beim Neuladen verloren. Ändern sich
nur Datendateien, wird nichts neu geladen und kein Cache geleert. Objekte in `st.session_state` offener Sitzungen bleiben, wie sie sind. Diese Datei selbst wird nie neu geladen:
Eine neue Fassung von ihr wirkt erst nach einem Neustart der App.
"""
from __future__ import annotations

import ast
import importlib
import sys
from pathlib import Path

_STAND: dict[str, int] = {}          # Modulname -> Änderungszeit (ns) der Datei beim letzten Lauf


def lokale_module(app_datei: str) -> dict:
    """Modulname -> (Modul, Änderungszeit) aller bereits importierten Module, die als .py-Datei im Ordner der App liegen."""
    ordner = Path(app_datei).resolve().parent
    eigen = Path(__file__).resolve().name
    gefunden = {}
    for name, modul in list(sys.modules.items()):
        datei = getattr(modul, "__file__", None)
        if not datei or name == "__main__":
            continue
        try:
            pfad = Path(datei).resolve()
            if pfad.parent == ordner and pfad.suffix == ".py" and pfad.name != eigen:
                gefunden[name] = (modul, pfad.stat().st_mtime_ns)
        except OSError:
            continue
    return gefunden


def importe(datei: Path) -> set[str]:
    """Namen aller Module, die die Quelldatei importiert (auch innerhalb von Funktionen)."""
    namen: set[str] = set()
    for k in ast.walk(ast.parse(datei.read_bytes())):
        if isinstance(k, ast.Import):
            namen.update(a.name for a in k.names)
        elif isinstance(k, ast.ImportFrom) and k.module and k.level == 0:
            namen.add(k.module)
    return namen


def reihenfolge(module: dict) -> list[str]:
    """Modulnamen so geordnet, dass jedes Modul nach den Modulen kommt, die es laut seiner Quelldatei importiert, auch über Dateien, die noch nicht geladen sind.
    Gelesen wird der neue Stand auf der Platte: Der Namensraum im Speicher zeigt den alten und verrät bei importierten Zahlen oder Texten nicht, woher sie stammen."""
    def abhaengig(name: str) -> set[str]:
        datei = Path(module[name][0].__file__)
        offen, gesehen, ziele = [datei], set(), set()
        while offen:
            for z in importe(offen.pop()):
                if z in module:
                    ziele.add(z)
                elif z not in gesehen:
                    gesehen.add(z)
                    neue = datei.parent / f"{z}.py"
                    if neue.is_file():                                    # neues Modul: seine Importe zählen mit
                        offen.append(neue)
        ziele.discard(name)
        return ziele

    kanten = {n: abhaengig(n) for n in module}
    fertig: list[str] = []
    besucht: set[str] = set()

    def besuche(n: str) -> None:
        if n in besucht:
            return
        besucht.add(n)                                                    # Zyklen: nicht erneut hineinlaufen
        for z in sorted(kanten[n]):
            besuche(z)
        fertig.append(n)

    for n in sorted(module):
        besuche(n)
    return fertig


def caches_leeren() -> None:
    """Leert Streamlits Daten- und Ressourcen-Cache, falls Streamlit geladen ist."""
    st = sys.modules.get("streamlit")
    if st is not None:
        st.cache_data.clear()
        st.cache_resource.clear()


def aktualisieren(app_datei: str) -> list[str]:
    """Lädt die geänderten Module des App-Ordners neu und nennt ihre Namen. Beim ersten Aufruf wird nur der Stand gemerkt."""
    module = lokale_module(app_datei)
    geaendert = [n for n, (_, t) in module.items() if n in _STAND and _STAND[n] != t]
    if geaendert:
        for name in reihenfolge(module):
            importlib.reload(module[name][0])
        caches_leeren()
    for name, (_, t) in module.items():
        _STAND[name] = t
    return geaendert
