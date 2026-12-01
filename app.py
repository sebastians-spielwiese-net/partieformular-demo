"""
Partieformular → PGN: Züge vom Formular abschreiben, gegen die Schachregeln prüfen, Unklarheiten klären, PGN für die Datenbank erzeugen.
Sebastians Spielwiese - Demo C der Schach-Linie

Die App liest jede Zelle tolerant (deutsche und englische Buchstaben, ausführliche Schreibweise, fehlende Zeichen, unleserliche Stellen), spielt die Partie nach,
prüft jeden Zug gegen die Regeln und sagt bei Unklarheiten und Regelverstößen, was nicht stimmt und was in Frage kommt. Handschrift erkennt sie nicht.

Lauffähig mit: streamlit run app.py
"""
import io
import time

import pandas as pd
import streamlit as st
from PIL import Image

# ruff: noqa: E402  (die Hilfsimporte stehen absichtlich hinter dem ersten Aufruf von modul_frisch)
import modul_frisch

modul_frisch.aktualisieren(__file__)      # vor den Hilfsimporten: nach einem Update neu laden, bevor einzelne Namen importiert werden

import pf_ansicht as AN
import pf_brett as B
import pf_constants as C
import pf_erkenner as ER
import pf_lesen as LS
import pf_logik as L
import pf_pgn as G
import pf_pruefung as P
import pf_raster as R
import pf_schwaerzen as SW
import pf_zwei as ZW

modul_frisch.aktualisieren(__file__)      # zweiter Aufruf: Stand der eben erst geladenen Hilfsmodule merken

st.set_page_config(page_title="Partieformular → PGN – Sebastians Spielwiese", layout="wide")

KOPF_FELDER = ["Event", "Site", "Date", "Round", "White", "Black", "Result", "WhiteElo", "BlackElo"]
MAX_PROBLEME = 5
MAX_PRUEF_KNOEPFE = 4          # Züge zum Anklicken je unsicherer Zelle


# ------------------------------------------------------------------------------------------------- Zustand
def _kopf_setzen(kopf: dict) -> None:
    for k in KOPF_FELDER:
        st.session_state[f"kopf_{k}"] = kopf.get(k, "")


def _zeilen_setzen(zeilen: list) -> None:
    z = [list(r) for r in zeilen]
    while len(z) < C.ZEILEN_LEER:
        z.append(["", ""])
    st.session_state["pf_zeilen"] = z
    st.session_state["pf_basis"] = z
    st.session_state["pf_v"] = st.session_state.get("pf_v", 0) + 1


def _setze_zelle(ply: int, text: str) -> None:
    _zeilen_setzen(L.zelle_setzen(st.session_state["pf_zeilen"], ply, text))


def _zelle_aus_feld(ply: int, key: str) -> None:
    _setze_zelle(ply, st.session_state.get(key, "") or "")


def _zelle_aus_liste(ply: int, key: str) -> None:
    wahl = st.session_state.get(key)
    if wahl:
        _setze_zelle(ply, wahl)


def _loesche_ab(ply: int) -> None:
    _zeilen_setzen(L.ab_ply_loeschen(st.session_state["pf_zeilen"], ply))


if "pf_v" not in st.session_state:
    _kopf_setzen({})
    _zeilen_setzen([])

RASTER_STANDARD = {"pf_r_drehung": 0.0, "pf_r_links": 0, "pf_r_oben": 0, "pf_r_rechts": 100, "pf_r_unten": 100, "pf_r_zeilen": 30, "pf_r_bloecke": 2,
                   "pf_r_nr": 10, "pf_r_weiss": 45, "pf_r_schwarz": 45, "pf_r_einrasten": True, "pf_r_ecken": None, "pf_r_vorlage": None}
ZWEITES = "pf_r2_"             # dieselben Regler für das zweite Formular; ohne Zusatz („pf_r_“) gehören sie zum ersten
for _k, _v in RASTER_STANDARD.items():
    st.session_state.setdefault(_k, _v)
    st.session_state.setdefault(_k.replace("pf_r_", ZWEITES), _v)


def _bild_laden(foto, ziel: str = "pf_bild") -> Image.Image:
    """Dekodiert das Foto einmal je Upload und hält es nur in dieser Sitzung (session_state). Kein sitzungsübergreifender Cache: `st.cache_data` würde das Bild
    für andere Sitzungen im Arbeitsspeicher des Servers behalten."""
    s = st.session_state
    if s.get(f"{ziel}_id") != foto.file_id:
        s[ziel] = R.verkleinern(R.vorbereiten(Image.open(io.BytesIO(foto.getvalue()))))
        s[f"{ziel}_id"] = foto.file_id
    return s[ziel]


def _bild_vergessen() -> None:
    for k in ("pf_bild", "pf_bild_id", "pf_auto_id", "pf_bewerter", "pf_entschluesselt", "pf_dekodierer", "pf_fest", "pf_unsicher", "pf_auto_zeilen", "pf_formular_verlauf", "pf_formular_meldung", "pf_vorschau", "pf_vorschau_schluessel",
              "pf_lesung1", "pf_lesung2", "pf_zweit_id", "pf_zweit_meldung", "pf_zwei_aktiv", "pf_bild2", "pf_bild2_id", "pf_vorschau2", "pf_vorschau2_schluessel"):
        st.session_state.pop(k, None)


@st.cache_resource(show_spinner=False)
def _erkenner_zur_klasse(klasse: int, tta: bool) -> ER.Erkenner:
    return ER.OnnxErkenner(tta=tta)


def _erkenner(tta: bool = False) -> ER.Erkenner:
    """Das Modell je Prozess nur einmal laden. Der Schlüssel enthält die Klasse: Lädt `modul_frisch` nach einem Update `pf_erkenner` neu, entsteht ein neues Objekt.
    Ohne das bliebe das alte im Cache, und ihm fehlen neue Methoden. Vor jedem Lesen wird die Kerngrenze des Servers neu geprüft (`OnnxErkenner.anpassen`)."""
    erkenner = _erkenner_zur_klasse(id(ER.OnnxErkenner), tta)
    if hasattr(erkenner, "anpassen"):
        erkenner.anpassen()
    return erkenner


def _raster(p: str = "pf_r_") -> R.Raster:
    s = st.session_state
    vorlage = s.get(f"{p}vorlage")                    # gedruckte Lage eines Linienformulars (pf_vorlage); gilt nur, solange Zeilen und Blöcke so eingestellt sind
    if vorlage is not None and vorlage["zeilen"] == int(s[f"{p}zeilen"]) and vorlage["bloecke"] == int(s[f"{p}bloecke"]) and s.get(f"{p}ecken") is None:
        return R.Raster(drehung=0.0 if vorlage["ecken"] is not None else s[f"{p}drehung"], ecken=vorlage["ecken"], zeilen=vorlage["zeilen"], bloecke=vorlage["bloecke"], einrasten=False, spaltenlage=vorlage["spaltenlage"],
                        zeilenlinien=vorlage["zeilenlinien"], bereinigen=vorlage["bereinigen"])
    return R.Raster(s[f"{p}links"] / 100, s[f"{p}oben"] / 100, s[f"{p}rechts"] / 100, s[f"{p}unten"] / 100, s[f"{p}drehung"], int(s[f"{p}zeilen"]),
                    int(s[f"{p}bloecke"]), (s[f"{p}nr"], s[f"{p}weiss"], s[f"{p}schwarz"]), bool(s[f"{p}einrasten"]), s.get(f"{p}ecken"))


def _vorschau(bild: Image.Image, raster: R.Raster, ziel: str = "pf_vorschau", bild_id: str = "pf_bild_id") -> Image.Image:
    """Die Raster-Vorschau nur neu zeichnen, wenn sich Foto oder Raster ändern: Streamlit baut bei jedem Klick die ganze Seite neu auf, auch den zugeklappten Bereich."""
    s = st.session_state
    schluessel = (s.get(bild_id), repr(raster))
    if s.get(f"{ziel}_schluessel") != schluessel:
        s[ziel], s[f"{ziel}_schluessel"] = R.vorschau(bild, raster), schluessel
    return s[ziel]


def _raster_automatisch(bild: Image.Image, p: str = "pf_r_") -> None:
    """Als Callback oder vor den Reglern: Raster samt Perspektive aus den gedruckten Linien bestimmen und in die Regler eintragen."""
    s = st.session_state
    raster, hinweise = R.raster_finden(bild, int(s[f"{p}zeilen"]))
    s[f"{p}hinweise"] = hinweise
    s[f"{p}ecken"] = None
    s[f"{p}vorlage"] = None
    if raster.spaltenlage is not None:                 # Linienformular: Lage und Drehung aus den gedruckten Zeilenlinien
        s[f"{p}vorlage"] = {"ecken": raster.ecken, "zeilen": raster.zeilen, "bloecke": raster.bloecke, "spaltenlage": raster.spaltenlage, "zeilenlinien": raster.zeilenlinien, "bereinigen": raster.bereinigen}
        s[f"{p}zeilen"], s[f"{p}bloecke"], s[f"{p}drehung"] = raster.zeilen, raster.bloecke, raster.drehung
    elif raster.ecken is not None:                    # Tabellenformular: entzerrt aus den vier Ecken
        s[f"{p}ecken"] = raster.ecken
        s[f"{p}zeilen"], s[f"{p}bloecke"] = raster.zeilen, raster.bloecke
        s[f"{p}nr"], s[f"{p}weiss"], s[f"{p}schwarz"] = (max(1, round(100 * x)) for x in raster.spalten)


def _entschluesseln(neu: bool = True) -> None:
    """Strahlsuche über die gelesenen Zellen (`pf_lesen.Dekodierer`); die Tabelle zeigt danach den besten legalen Verlauf in der Schreibweise des Formulars.
    `neu=False`: mit dem Gedächtnis der letzten Suche und den bestätigten Zellen (`pf_fest`) nur ab der ersten geänderten Zelle neu suchen."""
    s = st.session_state
    bewerter = s.get("pf_bewerter")
    if bewerter is None:
        return
    frisch = neu or s.get("pf_dekodierer") is None
    if frisch:
        s["pf_zwei_aktiv"] = s.get("pf_lesung2") is not None
        if s["pf_zwei_aktiv"]:
            s["pf_dekodierer"] = ZW.ZweiDekodierer(s["pf_lesung1"], s["pf_lesung2"])
        else:
            s["pf_dekodierer"] = LS.Dekodierer(s.get("pf_lesung1") or bewerter.lesung)
        s["pf_fest"] = {}
        s["pf_formular_verlauf"], s["pf_formular_meldung"] = [], ""
    d, fest = s["pf_dekodierer"], s["pf_fest"]
    start = time.time()
    entscheidungen = d.lauf(fest)
    if frisch and s["pf_zwei_aktiv"]:
        if not entscheidungen or d.passt_nicht(entscheidungen):                # anderes Formular oder unlesbar: die gemeinsame Suche gilt nicht
            werte = [a for a in d.uebereinstimmung(entscheidungen) if a is not None] if entscheidungen else []
            s["pf_zweit_meldung"] = ("**Die beiden Bilder passen nicht zu einer gemeinsamen Partie**"
                                     + (f" (auf einem Blatt sieht der gemeinsame Zug nur in {pct(min(werte), 0)} der Zellen auch am ehesten so aus)" if werte else "")
                                     + ". Vielleicht zeigt das zweite eine andere Partie oder ist kaum lesbar. **Verwendet wird nur das erste Bild.** Ist das zweite das richtige, nimm es als erstes.")
            s["pf_zwei_aktiv"] = False
            s["pf_dekodierer"] = d = LS.Dekodierer(s["pf_lesung1"])
            s["pf_bewerter"] = LS.Bewerter(s["pf_lesung1"])
            entscheidungen = d.lauf(fest)
        else:
            s["pf_zweit_meldung"] = ""
    if d.gescheitert is not None:
        s["pf_entschluesselt"] = (f"Die bestätigte Zelle im Zug {d.gescheitert // 2 + 1} passt zu keiner regelkonformen Partie mit den Zellen davor. "
                                  "Prüfe sie, oder korrigiere eine frühere Zelle und suche noch einmal.")
        return
    if not entscheidungen:
        s["pf_entschluesselt"] = "Es gab keine lesbaren Zellen zum Entschlüsseln."
        return
    if s.get("pf_zwei_aktiv"):
        s["pf_bewerter"] = ZW.BewerterZwei(d.ausgerichtet())                    # Zellen je Halbzug der gefundenen Partie; die Zuordnung kann sich bei jeder Suche ändern
    zellen = ["" if i >= len(entscheidungen) else L.in_schreibweise(entscheidungen[i].san, "de") for i in range(2 * ((len(entscheidungen) + 1) // 2))]
    zeilen = [[zellen[i], zellen[i + 1]] for i in range(0, len(zellen), 2)]
    _zeilen_setzen(zeilen)
    s["pf_auto_zeilen"] = [list(r) for r in s["pf_zeilen"]]
    s["pf_unsicher"] = {e.ply: e for e in entscheidungen if e.unsicher() and e.ply not in fest}
    s["pf_halbzuege"] = len(entscheidungen)
    _meldung(time.time() - start)


def _meldung(dauer: float | None = None) -> None:
    """Der Satz zum Stand der Suche über der Tabelle; `dauer` nur direkt nach einer Suche."""
    s = st.session_state
    fest = s.get("pf_fest", {})
    anfang = "Strahlsuche über beide Formulare" if s.get("pf_zwei_aktiv") else "Strahlsuche"
    s["pf_entschluesselt"] = (f"{anfang}: {s['pf_halbzuege']} Halbzüge eingetragen, {len(s['pf_unsicher'])} davon sind als unsicher markiert (Spalte „Bild“ in der Prüfung)"
                              + (f"; {len(fest)} Zelle(n) bestätigt" if fest else "") + (f" ({dauer:.0f} s)" if dauer is not None else "")
                              + (". Das sind Vorschläge: Prüfe sie unten unter „Unsichere Züge prüfen“ oder ändere falsche Zellen in der Tabelle und suche weiter. "
                                 "Solange Markierungen offen sind, können auch nicht markierte Züge falsch sein." if s["pf_unsicher"] else
                                 ". Das sind Vorschläge, auch ohne Markierung kann ein Zug falsch sein: Vergleiche sie mit Deinem Formular. Falsche Zellen kannst Du in der Tabelle ändern und weiter suchen."))


def _korrekturen() -> dict[int, str]:
    """Zellen, die Du in der Tabelle gegenüber dem letzten Suchergebnis geändert hast (Halbzug -> Text); leere Zellen zählen nicht."""
    s = st.session_state
    alt = s.get("pf_auto_zeilen") or []
    out = {}
    for i, zeile in enumerate(s["pf_zeilen"]):
        for j, text in enumerate(zeile):
            vorher = alt[i][j] if i < len(alt) else ""
            if text.strip() and text.strip() != vorher.strip():
                out[2 * i + j] = text.strip()
    return out


def _nachsuchen() -> None:
    """Die geänderten Zellen gelten ab jetzt als bestätigt; gesucht wird nur ab der ersten von ihnen neu."""
    s = st.session_state
    s["pf_fest"] = {**s.get("pf_fest", {}), **_korrekturen()}
    _entschluesseln(neu=False)


def _bestaetigen(ply: int, text: str, eingetragen: bool = False) -> None:
    """Knopf der Prüfkarte: Der Zug gilt als bestätigt (zusammen mit noch nicht übernommenen Änderungen aus der Tabelle). Ist es der eingetragene Zug (`eingetragen`),
    wird die Bestätigung nur gemerkt, ohne neu zu suchen: Gesucht wird erst wieder bei einem anderen Zug, bei Änderungen in der Tabelle oder wenn kein Zug mehr offen ist."""
    s = st.session_state
    vorher, offen_vorher = dict(s.get("pf_fest", {})), dict(s.get("pf_unsicher", {}))
    korrekturen = _korrekturen()
    s["pf_fest"] = {**vorher, **korrekturen, ply: text}
    if eingetragen and not korrekturen:
        s["pf_unsicher"] = {k: v for k, v in offen_vorher.items() if k != ply}
        if s["pf_unsicher"]:
            _meldung()
            return
    with st.spinner("Suche weiter …"):
        _entschluesseln(neu=False)
    if s["pf_dekodierer"].gescheitert is not None:      # passt zu keiner Partie: die Bestätigung zurücknehmen, die Meldung dazu steht über der Tabelle
        s["pf_fest"], s["pf_unsicher"] = vorher, offen_vorher


def _bestaetigen_aus_liste(ply: int, key: str, eingetragen: str) -> None:
    wahl = st.session_state.get(key)
    if wahl:
        _bestaetigen(ply, wahl, wahl == eingetragen)


def _stelle(ply: int) -> str:
    return f"{ply // 2 + 1}. {'Weiß' if ply % 2 == 0 else 'Schwarz'}"


def _neu_aufsetzen(lesung: LS.FormularLesung, fest: dict, ab: int) -> bool:
    """Sucht mit einer geänderten Zellfolge weiter; die Zellen vor `ab` sind dieselben, ihre Zwischenstände werden übernommen. Passt die neue Folge zu keiner Partie, bleibt alles wie vorher."""
    s = st.session_state
    vorher = {k: s.get(k) for k in ("pf_bewerter", "pf_dekodierer", "pf_fest")}
    suche = LS.Dekodierer(lesung)
    suche.uebernehmen(vorher["pf_dekodierer"], min(ab, len(suche.zellen)))
    s["pf_bewerter"], s["pf_dekodierer"], s["pf_fest"] = LS.Bewerter(lesung), suche, fest
    with st.spinner("Suche weiter …"):
        _entschluesseln(neu=False)
    if suche.gescheitert is not None:
        for k, v in vorher.items():
            s[k] = v
        return False
    return True


def _formular_aendern(art: str, ply: int) -> None:
    """Fehler auf dem Formular: `art` "fehlt" fügt vor der Zelle `ply` einen Halbzug ein, "streichen" nimmt die Zelle `ply` heraus. Alles dahinter rückt mit, auch die Zellbilder.
    Bestätigungen vor der Stelle bleiben; ab der Stelle gelten sie nicht mehr, weil sie zur verschobenen Zählung gehören."""
    s = st.session_state
    lesung = s["pf_bewerter"].lesung
    if ply >= len(lesung.zellen):
        return
    fest = {**s.get("pf_fest", {}), **_korrekturen()}
    behalten = {k: v for k, v in fest.items() if k < ply}
    neu = lesung.mit_freier_zelle(ply) if art == "fehlt" else lesung.ohne_zelle(ply)
    if _neu_aufsetzen(neu, behalten, ply):
        s["pf_formular_verlauf"] = s.get("pf_formular_verlauf", []) + [(lesung, fest)]
        text = f"Bei {_stelle(ply)} ist ein fehlender Halbzug eingefügt" if art == "fehlt" else f"Die Zelle bei {_stelle(ply)} ist gestrichen"
        weg = len(fest) - len(behalten)
        s["pf_formular_meldung"] = text + "; ab dort ist neu gesucht." + (f" {weg} Bestätigung(en) ab dieser Stelle gelten nicht mehr." if weg else "")


def _formular_aus_auswahl(art: str, key: str) -> None:
    wahl = st.session_state.get(key)
    if wahl is not None:
        _formular_aendern(art, wahl)


def _formular_zuruecknehmen() -> None:
    s = st.session_state
    verlauf = s.get("pf_formular_verlauf") or []
    if not verlauf:
        return
    lesung, fest = verlauf[-1]
    jetzt = s["pf_bewerter"].lesung.zellen
    ab = next((i for i, (x, y) in enumerate(zip(lesung.zellen, jetzt)) if x.logp is not y.logp), min(len(lesung.zellen), len(jetzt)))
    if _neu_aufsetzen(lesung, fest, ab):
        s["pf_formular_verlauf"] = verlauf[:-1]
        s["pf_formular_meldung"] = "Die letzte Änderung am Formular ist zurückgenommen."


def _pruefkarte(offen: dict, zug, bewerter) -> None:
    """Der erste unsichere Zug von oben: Stellung davor, Bild der Zelle und die wahrscheinlichsten Züge zum Anklicken. `offen`: Halbzug -> Entscheidung, `zug`: Prüfergebnis dieses Halbzugs."""
    ply = zug.ply
    u = offen[ply]
    v = st.session_state["pf_v"]
    legal = {zug.vor.san(z): z for z in zug.vor.legale_zuege()}
    if u.san not in legal:                              # die Tabelle davor wurde geändert, ohne neu zu suchen: die Vorschläge gehören zu einer anderen Stellung
        st.caption("Du hast weiter oben etwas geändert: Klick zuerst bei der Tabelle auf „Korrekturen übernehmen und weiter suchen“.")
        return
    anteile = {} if u.frei else {**dict(u.bild_alternativen), u.san: u.zellanteil}      # ohne Eintrag auf dem Formular gibt es keine Bildwerte
    kandidaten = list(dict.fromkeys([u.san] + [s for s, _ in u.bild_alternativen] + [s for s, _ in u.alternativen]))
    kandidaten = [s for s in kandidaten if s in legal][:MAX_PRUEF_KNOEPFE]
    with st.container(border=True):
        rest = "noch 1 unsicherer Zug" if len(offen) == 1 else f"noch {len(offen)} unsichere Züge"
        st.markdown(f"**⚠ {zug.beschriftung}: {'Welcher Zug wurde hier gespielt?' if u.frei else 'Welcher Zug steht hier?'}** · {rest}")
        zwei = bool(st.session_state.get("pf_zwei_aktiv"))
        if u.frei:
            st.caption(("Zu diesem Zug hat keines der Blätter einen lesbaren Eintrag." if zwei else "Zu diesem Zug gibt es keinen lesbaren Eintrag.")
                       + " Der Vorschlag folgt aus den Zellen davor und dahinter und daraus, welche Züge in so einer Stellung üblich sind.")
        brett, steuer = st.columns([2, 3])
        with brett:
            zuege = [legal[s] for s in kandidaten]
            st.markdown(AN.brett_svg(zug.vor.figuren, [(z.von, z.nach) for z in zuege[:1]], [z.nach for z in zuege], None,
                                     label=f"Stellung vor {zug.beschriftung}", flip=zug.vor.am_zug == "b"), unsafe_allow_html=True)
            st.caption(f"Stellung vor dem Zug, {B.SEITENNAMEN[zug.vor.am_zug]} ist am Zug. Pfeil: der eingetragene Zug, Ringe: die Zielfelder der Knöpfe.")
        with steuer:
            if zwei:
                for spalte, (nr, png) in zip(st.columns(2), st.session_state["pf_dekodierer"].bilder(ply)):
                    with spalte:
                        if png:
                            st.image(png, caption=f"Blatt {nr + 1}")
                        else:
                            st.caption(f"Blatt {nr + 1}: keine Zelle zu diesem Zug")
            elif bewerter is not None and bewerter.png(ply):
                st.image(bewerter.png(ply), caption="Diese Zelle sieht leer aus" if u.frei else "So sieht die Zelle im Foto aus")
            for spalte, (i, san) in zip(st.columns(len(kandidaten)), enumerate(kandidaten)):
                spalte.button(f"{'✔ ' if i == 0 else ''}{formular_san(san)}", key=f"pf_u_{v}_{ply}_{i}", type="primary" if i == 0 else "secondary", width="stretch",
                              on_click=_bestaetigen, args=(ply, formular_san(san), san == u.san),
                              help=f"{'Nach den Bildern beider Zellen' if zwei else 'Nach dem Bild dieser Zelle'} {pct(anteile[san], 0)}." if san in anteile else "Ein Vorschlag aus der Suche.")
            st.caption("Der erste Knopf (✔) ist der eingetragene Zug: Stimmt er, klick ihn an, dann kommt sofort der nächste. Wählst Du einen anderen Zug, sucht die App von dort neu. "
                       "Sind alle geprüft, rechnet sie Deine Bestätigungen gemeinsam ein; dabei können einzelne Züge neu markiert werden.")
            st.selectbox("Keiner davon? Anderen Zug wählen", sorted((formular_san(s) for s in legal), key=lambda s: (s[0].isupper() is False, s)), index=None,
                         placeholder=f"{len(legal)} legale Züge", key=f"pf_us_{v}_{ply}", on_change=_bestaetigen_aus_liste, args=(ply, f"pf_us_{v}_{ply}", formular_san(u.san)))
        if not zwei and bewerter is not None and ply < len(bewerter.lesung.zellen):
            st.markdown("Passt ab hier nichts mehr zum Foto? Dann ist auf dem Formular oft ein Zug vergessen oder doppelt notiert:")
            a, b = st.columns(2)
            a.button("Hier fehlt ein Zug", key=f"pf_fehlt_{v}_{ply}", on_click=_formular_aendern, args=("fehlt", ply), width="stretch",
                     help="Vor dieser Zelle wurde ein Zug nicht notiert: Die Zelle gehört erst zum nächsten Halbzug. Die App fügt davor einen Halbzug ein und erschließt ihn aus den Nachbarzellen.")
            b.button("Diese Zelle streichen", key=f"pf_weg_{v}_{ply}", on_click=_formular_aendern, args=("streichen", ply), width="stretch",
                     help="Die Zelle ist doppelt notiert, durchgestrichen oder kein Zug: Die folgenden Zellen rücken um einen Halbzug nach vorn.")
        st.caption("**Beantworte die Fragen bis zum Ende.** Nach abweichenden Antworten sucht die App neu, und dabei können sich auch Züge ändern, die nicht markiert waren. Erst danach sind die Markierungen aussagekräftig.")
        st.caption("Geh von oben nach unten vor: Ein falscher Zug zieht oft die folgenden mit. Steht weiter oben ein falscher Zug, der nicht markiert ist, kannst Du ihn in der Tabelle ändern.")


def _entzerrung_verwerfen(p: str = "pf_r_") -> None:
    st.session_state[f"{p}ecken"] = None
    st.session_state[f"{p}vorlage"] = None


def _gerade_richten(bild: Image.Image, p: str = "pf_r_") -> None:
    st.session_state[f"{p}drehung"] = R.schaetze_drehung(bild)


def _raster_zuruecksetzen(p: str = "pf_r_") -> None:
    for k, v in RASTER_STANDARD.items():
        st.session_state[k.replace("pf_r_", p)] = v


def _zweites_lesen(foto, raster_suchen: bool = True) -> None:
    """Das zweite Formular lesen und mit dem ersten zusammen neu suchen. Das Raster wird wie beim ersten gesucht; seine Regler stehen unter „Erweitert“.
    `raster_suchen=False`: mit dem dort eingestellten Raster neu lesen."""
    s = st.session_state
    with st.status("Lese das zweite Formular …", expanded=True) as status:
        bild = _bild_laden(foto, "pf_bild2")
        if raster_suchen:
            status.write("Suche das Raster …")
            s[f"{ZWEITES}zeilen"] = RASTER_STANDARD["pf_r_zeilen"]
            _raster_automatisch(bild, ZWEITES)
        raster = _raster(ZWEITES)
        s["pf_zweit_id"] = foto.file_id
        try:
            raster.pruefe()
        except ValueError:
            s["pf_zweit_meldung"] = "**Der Ausschnitt für das zweite Formular ist ungültig:** Links muss kleiner sein als Rechts, Oben kleiner als Unten."
            status.update(label="Der Ausschnitt für das zweite Formular ist ungültig.", state="error")
            return
        status.write("Lese die Zellen …")
        balken = st.progress(0.0)
        lesung = LS.lese_formular(bild, raster, _erkenner(tta=True), fortschritt=lambda i, n: balken.progress(i / n, text=f"Zelle {i} von {n}"))
        balken.empty()
        if not lesung.zellen:
            s["pf_zweit_meldung"] = ("**Im zweiten Bild wurde keine Schrift gefunden.** Verwendet wird nur das erste. Stelle sein Raster unter „Erweitert“ ein, "
                                     "oder fotografiere das Blatt gerade und vollständig, mit den gedruckten Zeilenlinien.")
            status.update(label="Im zweiten Formular wurde keine Schrift gefunden.", state="error")
            if s.pop("pf_lesung2", None) is not None:
                _nur_erstes()
            return
        s["pf_lesung2"] = lesung
        status.write("Suche die wahrscheinlichste Partie, die zu beiden Formularen passt …")
        _entschluesseln()
        status.update(label=f"Zweites Formular: {lesung.beschrieben()} Zellen gelesen.", state="complete", expanded=False)


def _nur_erstes() -> None:
    """Zurück zur Suche mit dem ersten Formular allein (ohne es neu zu lesen)."""
    s = st.session_state
    if s.get("pf_lesung1") is not None:
        _zeilen_setzen(s["pf_lesung1"].zeilen())
        s["pf_bewerter"] = LS.Bewerter(s["pf_lesung1"])
        _entschluesseln()


def _zweites_entfernen() -> None:
    s = st.session_state
    hatte = s.pop("pf_lesung2", None) is not None
    for k in ("pf_zweit_id", "pf_bild2", "pf_bild2_id", "pf_vorschau2", "pf_vorschau2_schluessel"):
        s.pop(k, None)
    s["pf_zweit_meldung"] = ""
    if hatte:
        _nur_erstes()


def _automatisch(foto, raster_suchen: bool = True) -> None:
    """Alles in einem Zug, sobald ein neues Foto da ist: Modell laden, Raster suchen, Zellen lesen, wahrscheinlichste legale Partie suchen und in die Tabelle schreiben."""
    s = st.session_state
    bild = _bild_laden(foto)
    with st.status("Lese das Formular …", expanded=True) as status:
        if not ER.onnxruntime_vorhanden():
            status.update(label="Das Erkennungsmodell lässt sich hier nicht ausführen (onnxruntime fehlt).", state="error")
            return
        if not ER.modell_vorhanden():
            status.write("Lade das Erkennungsmodell (einmalig, etwa 43 MB; Dein Foto wird dabei nicht mitgeschickt) …")
            try:
                ER.modell_holen()
            except Exception as fehler:      # Netz, Prüfsumme, Schreibrecht: der Nutzer soll den Grund sehen
                status.update(label=f"Das Modell konnte nicht geladen werden: {fehler}", state="error")
                return
        if raster_suchen:
            status.write("Suche das Raster …")
            s["pf_r_zeilen"] = RASTER_STANDARD["pf_r_zeilen"]      # ein neues Foto beginnt mit der Standard-Zeilenzahl, nicht mit der des vorigen Formulars
            _raster_automatisch(bild)
        raster = _raster()
        try:
            raster.pruefe()
        except ValueError:
            status.update(label="Der Ausschnitt ist ungültig: Links muss kleiner sein als Rechts, Oben kleiner als Unten.", state="error")
            return
        status.write("Lese die Zellen …")
        balken = st.progress(0.0)
        lesung = LS.lese_formular(bild, raster, _erkenner(tta=True), fortschritt=lambda i, n: balken.progress(i / n, text=f"Zelle {i} von {n}"))
        balken.empty()
        if not lesung.zellen:
            status.update(label="Im Raster wurde keine Schrift gefunden. Prüfe das Raster unter „Erweitert“.", state="error")
            s["pf_auto_id"] = foto.file_id
            return
        _zeilen_setzen(lesung.zeilen())
        s["pf_bewerter"], s["pf_lesung1"] = LS.Bewerter(lesung), lesung
        s["pf_lese_info"] = f"{lesung.beschrieben()} beschriebene Zellen gelesen."
        status.write("Suche die wahrscheinlichste regelkonforme Partie …")
        _entschluesseln()
        status.update(label=f"Fertig: {lesung.beschrieben()} Zellen gelesen und die Partie entschlüsselt.", state="complete", expanded=False)
    s["pf_auto_id"] = foto.file_id


def _neu_lesen(flagge: str = "pf_neu_lesen") -> None:
    st.session_state[flagge] = True


def pct(x: float, nd: int = 1) -> str:
    return f"{100 * x:.{nd}f} %".replace(".", ",")


# ------------------------------------------------------------------------------------------------- Kopf
st.title("📷 Partieformular → PGN")
st.markdown(
    """
Foto oder Scan Deines **Turnier-Partieformulars** hochladen, mehr nicht (wer auch das Formular des Gegners hat, kann es dazunehmen): Die App **findet das Raster selbst**, **liest die Zellen** mit einem kleinen Handschrift-Modell und sucht dazu die
**wahrscheinlichste Partie, in der jeder Zug nach den Schachregeln erlaubt ist**. Dann **prüft** sie jeden Zug, **zeigt unklare Stellen** und macht ein **PGN** für die Datenbank (Lichess, Scid, ChessBase).
Handschrift ist schwer: Auf Blättern, die das Modell nie sah, liest es oft weniger als jeden zweiten Zug richtig. Was die App nicht sicher weiß, bleibt Deine Entscheidung (Abschnitt „Nacharbeit“).
"""
)

# ------------------------------------------------------------------------------------------------- 1 Foto
st.header("1 · Foto")
zustimmung = st.checkbox("Ich bestätige: Ich schwärze die Namen auf den Fotos, oder die Spieler sind mit dem Hochladen einverstanden.", key="pf_foto_ok",
                         help="Ohne diese Bestätigung gibt es keine Foto-Auswahl.")
foto = None
if zustimmung:
    st.markdown("**Foto oder Scan des Formulars.** Das Foto wird nur in Deinem Browser gelesen. Du schwärzt dort die Namen; erst nach „Übernehmen“ geht das Bild mit den schwarzen Flächen an den Server dieser App.")
    foto = SW.foto_schwaerzen(key="pf_foto")
if foto is None:
    _bild_vergessen()
st.caption("**Datenschutz:** Das Original verlässt Deinen Browser nicht: Die Datei wird dort gelesen, Namen schwärzt Du dort, und nur das neu gezeichnete Bild (ohne Dateiname und Aufnahmedaten) geht an den Server, "
           "auf dem diese App läuft (bei der öffentlichen Fassung Streamlit Community Cloud). Die App speichert es nicht, hält es nur für diese Sitzung im Arbeitsspeicher und gibt es nicht weiter. "
           "Ob alle Namen geschwärzt sind, prüfst Du selbst: Die App kann es nicht erkennen. Für den Betrieb der Plattform gilt deren eigene Datenschutzerklärung.")
if foto is not None and (st.session_state.get("pf_auto_id") != foto.file_id or st.session_state.pop("pf_neu_lesen", False)):
    _automatisch(foto, raster_suchen=st.session_state.get("pf_auto_id") != foto.file_id)
elif foto is None:
    st.info("Bestätige oben, wähle ein Foto oder einen Scan Deines Partieformulars und schwärze die Namen. Danach läuft alles von selbst.")

foto2 = None
if foto is not None and st.session_state.get("pf_auto_id") == foto.file_id:
    if st.toggle("Zweites Formular derselben Partie dazunehmen (optional)", key="pf_zweites",
                 help="Meist schreiben beide Spieler mit. Was auf einem Blatt unleserlich ist, steht oft auf dem anderen. Beide Bilder müssen dieselbe Partie zeigen. Fehlt auf einem Blatt ein Zug oder steht einer doppelt, sucht die App den Versatz selbst."):
        st.markdown("**Zweites Formular.** Auch dieses Foto wird nur in Deinem Browser gelesen; schwärze die Namen, bevor Du auf „Übernehmen“ klickst. Es braucht dieselbe Art Bild wie das erste: gerade, vollständig, mit Zeilenlinien.")
        foto2 = SW.foto_schwaerzen(key="pf_foto2")
    neu2 = st.session_state.pop("pf_neu_lesen2", False)
    if foto2 is not None and st.session_state.get("pf_lesung1") is not None and (st.session_state.get("pf_zweit_id") != foto2.file_id or neu2):
        _zweites_lesen(foto2, raster_suchen=st.session_state.get("pf_zweit_id") != foto2.file_id)
    elif foto2 is None and st.session_state.get("pf_zweit_id") is not None:
        _zweites_entfernen()
    if st.session_state.get("pf_zweit_meldung"):
        st.warning(st.session_state["pf_zweit_meldung"])

with st.expander("Kopfdaten für das PGN (optional)"):
    c1, c2, c3 = st.columns(3)
    c1.text_input("Weiß", key="kopf_White", help="Name auf dem Formular. Datenbanken führen Namen als „Nachname, Vorname“.")
    c2.text_input("Schwarz", key="kopf_Black")
    c3.selectbox("Ergebnis", ["", "1-0", "0-1", "1/2-1/2", "*"], key="kopf_Result", format_func=lambda x: {"": "nicht angegeben", "*": "* (offen)"}.get(x, x))
    c4, c5, c6, c7 = st.columns(4)
    c4.text_input("Turnier / Anlass", key="kopf_Event")
    c5.text_input("Ort", key="kopf_Site")
    c6.text_input("Datum", key="kopf_Date", help="Zum Beispiel 15.11.2026, 2026-11-15 oder nur 2026. Fehlende Teile werden „??“.")  # lint-ok: doppelte-satzzeichen
    c7.text_input("Runde", key="kopf_Round", help="Zum Beispiel 3 oder 3.2.")
    c8, c9, _ = st.columns([1, 1, 2])
    c8.text_input("Elo Weiß (optional)", key="kopf_WhiteElo")
    c9.text_input("Elo Schwarz (optional)", key="kopf_BlackElo")
kopf_roh = {k: st.session_state.get(f"kopf_{k}", "") for k in KOPF_FELDER}
st.session_state.setdefault("pf_buchstaben", "auto")
st.session_state.setdefault("pf_nur_auffaellig", False)

# ------------------------------------------------------------------------------------------------- Tabelle zum Korrigieren
with st.expander("Gelesene Züge als Tabelle (zum Korrigieren)", expanded=foto is not None):
    links, rechts = st.columns([3, 2]) if foto is not None else (st.container(), None)
    with links:
        st.markdown("Jede Zeile ist ein Zug mit Weiß und Schwarz. Hier kannst Du Zellen ändern, die Prüfung unten läuft sofort neu.")
        basis = pd.DataFrame(st.session_state["pf_basis"], columns=["Weiß", "Schwarz"], index=range(1, len(st.session_state["pf_basis"]) + 1))
        bearbeitet = st.data_editor(basis, key=f"pf_editor_{st.session_state['pf_v']}", num_rows="dynamic", width="stretch", height=420,
                                    column_config={"Weiß": st.column_config.TextColumn("Weiß"), "Schwarz": st.column_config.TextColumn("Schwarz")})
        st.session_state["pf_zeilen"] = [["" if pd.isna(w) else str(w), "" if pd.isna(s) else str(s)] for w, s in bearbeitet.itertuples(index=False)]
        if st.session_state.get("pf_dekodierer") is not None:
            geaendert = _korrekturen()
            if st.button(f"Korrekturen übernehmen und weiter suchen ({len(geaendert)} geändert)", type="primary" if geaendert else "secondary", key="pf_nachsuchen",
                         help="Die geänderten Zellen gelten als bestätigt. Die Suche setzt bei der ersten von ihnen neu an (die Zellen davor bleiben, die Suche ist daher schneller als die erste) "
                              "und passt die Folgezüge an: Ein richtiger Zug macht oft die Zellen dahinter eindeutig."):
                if geaendert:
                    with st.spinner("Suche weiter …"):
                        _nachsuchen()
                    st.rerun()
                else:
                    st.caption("Keine Zelle geändert: Ändere in der Tabelle eine falsch gelesene Zelle, dann suche weiter.")
    if rechts is not None:
        with rechts:
            st.image(foto.getvalue(), caption="Dein Formular, wie es bei der App angekommen ist (zum Vergrößern auf das Bild klicken)", width="stretch")
            if foto2 is not None:
                st.image(foto2.getvalue(), caption="Das zweite Formular, wie es bei der App angekommen ist", width="stretch")
if st.session_state.get("pf_entschluesselt") and foto is not None:
    st.info(st.session_state["pf_entschluesselt"])
    if st.session_state.get("pf_zwei_aktiv"):
        fehler = ZW.beschreibe(st.session_state["pf_dekodierer"].aenderungen)
        if fehler:
            st.warning("**Die Zeilen der beiden Blätter laufen nicht gleich.** Die Suche nimmt an:\n\n" + "\n".join(f"* {f}" for f in fehler)
                       + "\n\nDie Stelle ist ungefähr. Prüfe die Züge dort besonders gegen beide Formulare.")

def _raster_bereich(foto, p: str, ziel: str, vorschau_ziel: str, flagge: str) -> None:
    """Regler, Vorschau und „neu lesen“ für ein Formular. `p`: Präfix seiner Regler."""
    s = st.session_state
    bild = _bild_laden(foto, ziel)
    st.caption("Die App sucht das Zeilenraster aus den gedruckten Linien und entzerrt dabei schiefe Aufnahmen. Prüfe in der Vorschau, dass die farbigen Felder auf den Zellen liegen "
               "(Blau ist Weiß, Rot ist Schwarz) und dass die erste Zeile Zug 1 ist.")
    vorlage = s.get(f"{p}vorlage")
    entzerrt = s.get(f"{p}ecken") is not None or (vorlage is not None and vorlage["ecken"] is not None)
    for hinweis in s.get(f"{p}hinweise", []):
        st.caption(f"ℹ️ {hinweis}")
    regler, vorschau = st.columns([2, 3])
    with regler:
        st.button("Raster automatisch finden", key=f"{p}k_auto", on_click=_raster_automatisch, args=(bild, p), type="primary" if not entzerrt else "secondary",
                  help="Bei Formularen ohne senkrechte Linien zählt die App die Zeilen an den gedruckten Zugnummern. Sonst sucht sie die Tabellenlinien (Zeilen je Block wie eingestellt), "
                       "entzerrt die Perspektive und bestimmt Blöcke und Spaltenbreiten.")
        if entzerrt:
            st.success("Raster gefunden und entzerrt.")
            st.button("Entzerrung verwerfen, von Hand einstellen", key=f"{p}k_verwerfen", on_click=_entzerrung_verwerfen, args=(p,))
        elif vorlage is not None:
            st.success("Raster aus den Zeilenlinien gefunden.")
        else:
            st.warning("Kein Raster gefunden oder verworfen: Stelle Ausschnitt und Drehung von Hand ein.")
        st.slider("Drehung (Grad)", -10.0, 10.0, step=0.25, key=f"{p}drehung", disabled=entzerrt, help="Dreht eine schiefe Aufnahme gerade (nur ohne Entzerrung).")
        st.button("Automatisch geraderichten", key=f"{p}k_gerade", on_click=_gerade_richten, args=(bild, p), disabled=entzerrt, help="Sucht den Winkel, bei dem die gedruckten Zeilenlinien waagerecht liegen.")
        a, b = st.columns(2)
        a.slider("Links (%)", 0, 90, key=f"{p}links", disabled=entzerrt)
        b.slider("Rechts (%)", 10, 100, key=f"{p}rechts", disabled=entzerrt)
        a.slider("Oben (%)", 0, 90, key=f"{p}oben", disabled=entzerrt)
        b.slider("Unten (%)", 10, 100, key=f"{p}unten", disabled=entzerrt)
        a.number_input("Zeilen je Block", 1, 60, key=f"{p}zeilen")
        b.selectbox("Blöcke nebeneinander", [1, 2, 3], key=f"{p}bloecke", help="Viele Formulare haben zwei Blöcke: Zug 1 bis 30 und 31 bis 60.")
        st.markdown("**Spaltenbreite im Block** (Nummer, Weiß, Schwarz)")
        a, b, c = st.columns(3)
        a.number_input("Nr.", 1, 90, key=f"{p}nr")
        b.number_input("Weiß", 1, 90, key=f"{p}weiss")
        c.number_input("Schwarz", 1, 90, key=f"{p}schwarz")
        st.checkbox("Zeilen auf die gedruckten Linien einrasten", key=f"{p}einrasten", help="Verschiebt die Zeilengrenzen auf die Linien, die im Bild zu finden sind.")
        st.button("Raster zurücksetzen", key=f"{p}k_zurueck", on_click=_raster_zuruecksetzen, args=(p,))
    raster = _raster(p)
    try:
        raster.pruefe()
        with vorschau:
            st.image(_vorschau(bild, raster, vorschau_ziel, f"{ziel}_id"), caption="Raster auf dem Formular", width="stretch")
    except ValueError:
        raster = None
        vorschau.warning("Der Ausschnitt ist ungültig: Links muss kleiner sein als Rechts, Oben kleiner als Unten.")
    st.button("Mit diesem Raster neu lesen", key=f"{p}k_neu", on_click=_neu_lesen, args=(flagge,), type="primary", help="Liest alle Zellen mit dem eingestellten Raster noch einmal und sucht die Partie neu. "
              "Eigene Änderungen in der Tabelle gehen dabei verloren.", disabled=raster is None)


with st.expander("Erweitert: Raster von Hand einstellen und neu lesen"):
    if foto is None:
        st.caption("Erst ein Foto übernehmen.")
    elif foto2 is None:
        _raster_bereich(foto, "pf_r_", "pf_bild", "pf_vorschau", "pf_neu_lesen")
    else:
        reiter_eins, reiter_zwei = st.tabs(["Erstes Formular", "Zweites Formular"])
        with reiter_eins:
            _raster_bereich(foto, "pf_r_", "pf_bild", "pf_vorschau", "pf_neu_lesen")
        with reiter_zwei:
            _raster_bereich(foto2, ZWEITES, "pf_bild2", "pf_vorschau2", "pf_neu_lesen2")

zeilen = st.session_state["pf_zeilen"]
buchstaben = st.session_state.get("pf_buchstaben", "auto")
bewerter = st.session_state.get("pf_bewerter")
p = L.pruefe_gemerkt(L.zellen_tupel(zeilen), buchstaben, bewerter)
schreibweise = L.schreibweise_des_formulars(p, buchstaben)


def formular_san(san: str) -> str:
    """Zug so, wie er ins Formular geschrieben wird (deutsche Buchstaben auf einem deutschen Formular)."""
    return L.in_schreibweise(san, schreibweise)


ergebnis_pgn, ergebnis_quelle = L.wirksames_ergebnis(kopf_roh.get("Result", ""), p)
kopf_norm, kopf_meldungen = G.normiere_kopf(kopf_roh)

# ------------------------------------------------------------------------------------------------- 2 Prüfung
st.header("2 · Prüfung gegen die Schachregeln")
z = p.zaehlen()
if not p.zuege:
    st.info("Noch keine Züge. Übernimm oben ein Foto, dann läuft alles von selbst.")
else:
    regelverstoesse = z["illegal"] + z["nach_ende"]
    unsicher_bild = {ply: e for ply, e in (st.session_state.get("pf_unsicher") or {}).items()
                     if ply < len(p.zuege) and st.session_state["pf_zeilen"][ply // 2][ply % 2] == st.session_state["pf_auto_zeilen"][ply // 2][ply % 2]}
    m = st.columns(6 if st.session_state.get("pf_unsicher") is not None else 5)
    m[0].metric("Halbzüge gelesen", p.halbzuege)
    m[1].metric("in Ordnung", z["ok"] + z["hinweis"], help="Genau ein legaler Zug passt. Davon sind so viele bereinigt: " + str(z["hinweis"]))
    m[2].metric("unklar", z["unklar"], help="Mehrere legale Züge passen, ein Zeichen ist unleserlich oder ein Zug fehlt.")
    m[3].metric("Regelverstöße", regelverstoesse, help="Kein legaler Zug passt, oder ein Zug steht nach dem Ende der Partie.")
    m[4].metric("nicht prüfbar", z["nicht_pruefbar"], help="Steht hinter einem Regelverstoß: die Stellung ist ab dort unbekannt.")
    if len(m) == 6:
        m[5].metric("unsicher", len(unsicher_bild), help="Markiert ist ein Zug, wenn die Suche ihn in weniger als 99 % ihrer Verläufe hat, oder wenn er nach dem Zellbild allein und auch nach Bild und Üblichkeit zusammen unter 70 % liegt. Gedacht für die Prüfkarte: Erst wenn Du sie durchgearbeitet hast, sind die Markierungen aussagekräftig.")
    befunde = P.ergebnis_befunde(p, G.normiere_ergebnis(kopf_roh.get("Result", ""))) + p.befunde
    if unsicher_bild:
        erste = unsicher_bild[min(unsicher_bild)]
        st.info(f"**Von oben nach unten prüfen:** Fehler ziehen spätere Züge mit. Beginne bei {erste.ply // 2 + 1}. {'Weiß' if erste.ply % 2 == 0 else 'Schwarz'}: "
                f"{L.bild_hinweis(erste, schreibweise)}")
    if p.datenbanktauglich() and unsicher_bild:
        st.warning(f"Regelkonform, aber {len(unsicher_bild)} Zelle(n) sind als unsicher markiert (Spalte „Bild“). Die Regeln lassen in diesen Stellungen auch andere Züge zu: Prüfe sie gegen das Foto, bevor Du das PGN benutzt. "
                   "Solange sie offen sind, können auch nicht markierte Züge falsch sein.")
    elif p.datenbanktauglich():
        st.success(f"Datenbanktauglich: alle {p.halbzuege} Halbzüge sind regelkonform und eindeutig" + (f", die Partie endet mit {'Matt' if p.ende == 'matt' else 'Patt' if p.ende == 'patt' else 'Remis'}." if p.ende else ".")
                   + (" Ob jeder Zug richtig gelesen ist, sagt das nicht: Vergleiche das PGN mit Deinem Formular." if st.session_state.get("pf_unsicher") is not None else ""))
    elif regelverstoesse or z["nicht_pruefbar"]:
        st.error("Mindestens ein Zug verstößt gegen die Regeln. Die Prüfung stoppt dort; alles dahinter ist erst nach dem Beheben prüfbar.")
    elif z["unklar"]:
        st.warning(f"{z['unklar']} Stelle(n) sind unklar. Die App hat vorläufig den wahrscheinlichsten Zug gewählt. Bestätige ihn oder wähle einen anderen.")
    for b in befunde + kopf_meldungen:
        if b.stufe == "fehler" or b.stufe == "warnung":
            st.markdown(f"{C.STUFE_ICON[b.stufe]} {b.text}")
    infos = [b for b in befunde if b.stufe == "info"]
    for b in infos:
        st.caption(f"{C.STUFE_ICON['info']} {b.text}")

    probleme = p.probleme()
    if st.session_state.get("pf_formular_meldung"):
        st.info(st.session_state["pf_formular_meldung"])
    if st.session_state.get("pf_formular_verlauf"):
        st.button("Letzte Änderung am Formular zurücknehmen", key="pf_formular_zurueck", on_click=_formular_zuruecknehmen)
    if unsicher_bild and not probleme:
        st.subheader("Unsichere Züge prüfen")
        _pruefkarte(unsicher_bild, p.zuege[min(unsicher_bild)], bewerter)
    elif st.session_state.get("pf_fest") and not probleme:
        st.success("Alle markierten Züge sind geprüft. Auch ein nicht markierter Zug kann falsch sein: Vergleiche das PGN mit Deinem Formular.")

    if bewerter is not None and st.session_state.get("pf_dekodierer") is not None and bewerter.lesung.zellen and not st.session_state.get("pf_zwei_aktiv"):
        with st.expander("Ein Zug fehlt oder steht doppelt auf dem Formular (beliebige Stelle)"):
            st.caption("Wähle die erste Stelle, an der die Zellen nicht mehr zur Partie passen.")
            v = st.session_state["pf_v"]
            anzahl = len(bewerter.lesung.zellen)
            stelle = st.selectbox("Stelle", range(anzahl), index=None, key=f"pf_stelle_{v}", placeholder="Zug wählen",
                                  format_func=lambda i: _stelle(i) + (f": {p.zuege[i].roh.strip()}" if i < len(p.zuege) and p.zuege[i].roh.strip() else ""))
            if stelle is not None:
                if bewerter.png(stelle):
                    st.image(bewerter.png(stelle), caption="Die Zelle an dieser Stelle")
                else:
                    st.caption("An dieser Stelle gibt es keine Zelle im Foto.")
            a, b = st.columns(2)
            a.button("Davor fehlt ein Zug", key=f"pf_stelle_fehlt_{v}", on_click=_formular_aus_auswahl, args=("fehlt", f"pf_stelle_{v}"), disabled=stelle is None, width="stretch")
            b.button("Diese Zelle ist zu viel", key=f"pf_stelle_weg_{v}", on_click=_formular_aus_auswahl, args=("streichen", f"pf_stelle_{v}"), disabled=stelle is None, width="stretch")

    st.toggle("Nur Auffälliges zeigen", key="pf_nur_auffaellig", help="Blendet Zellen aus, die in Ordnung und nicht als unsicher markiert sind.")
    zeilen_tab = []
    frei = {c.ply for c in bewerter.lesung.zellen if c.frei} if bewerter is not None else set()
    for e in p.zuege:
        if st.session_state.get("pf_nur_auffaellig") and e.status in ("ok", "ergebnis", "leer") and e.ply not in unsicher_bild and e.ply not in frei:
            continue
        icon, wort = C.STATUS[e.status]
        hinweis = " · ".join(x.text for x in e.meldungen if x.stufe != "info" or e.status in ("hinweis", "unklar"))
        eintrag = {"Zug": e.beschriftung, "Formular": e.roh.strip() or "(leer)", "Status": f"{icon} {wort}"}
        if st.session_state.get("pf_unsicher") is not None:
            u = unsicher_bild.get(e.ply)
            eintrag["Bild"] = "○ kein Eintrag" if e.ply in frei else ("✗ passt schlecht" if u.passt_schlecht() else "⚠ unsicher") if u else ""
            if u:
                hinweis = (hinweis + " · " if hinweis else "") + L.bild_hinweis(u, schreibweise)
        eintrag.update({"Hinweis": hinweis, "_s": e.status})
        zeilen_tab.append(eintrag)
    if zeilen_tab:
        df = pd.DataFrame(zeilen_tab)
        stile = df["_s"].map(C.FARBEN)
        sichtbar = df.drop(columns="_s")
        st.dataframe(sichtbar.style.apply(lambda r: [f"background-color: {stile[r.name]}"] * len(r), axis=1), hide_index=True, width="stretch",
                     height=min(38 * (len(sichtbar) + 1) + 2, 460))
        st.caption("Grün: in Ordnung · Blau: genau ein Zug passt, die Schreibweise wurde bereinigt · Gelb: unklar, vorläufig gewählt · Rot: Regelverstoß · Grau: nicht prüfbar.")
    else:
        st.caption("Alle Zellen sind in Ordnung.")

    # --------------------------------------------------------------------------------------------- Nacharbeit
    st.subheader("Nacharbeit")
    if not probleme and unsicher_bild:
        st.caption("Regelverstöße oder mehrdeutige Zellen gibt es nicht. Die unsicheren Züge prüfst Du oben unter „Unsichere Züge prüfen“.")
    elif not probleme:
        st.success("Nichts nachzuarbeiten.")
    else:
        st.caption("Die Stellen stehen in der Reihenfolge der Partie. Ein Vorschlag wird übernommen, indem sein Zug in die Zelle geschrieben wird; die Zelle kannst Du auch selbst ändern.")
    for e in probleme[:MAX_PROBLEME]:
        icon = C.STATUS[e.status][0]
        v = st.session_state["pf_v"]
        with st.container(border=True):
            st.markdown(f"**{icon} {e.beschriftung}: „{e.roh.strip() or '(leer)'}“**")
            brett, steuer = st.columns([2, 3])
            kand = e.kandidaten[:5]
            pfeile = [(k.zug.von, k.zug.nach) for k in kand]
            with brett:
                st.markdown(AN.brett_svg(e.vor.figuren, pfeile, [k.zug.nach for k in kand], None,
                                         label=f"Stellung vor {e.beschriftung}", flip=e.vor.am_zug == "b"), unsafe_allow_html=True)
                st.caption(f"Stellung vor dem Zug, {B.SEITENNAMEN[e.vor.am_zug]} ist am Zug." + (" Pfeile: die Kandidaten." if kand else ""))
            with steuer:
                if bewerter is not None and bewerter.png(e.ply):
                    st.image(bewerter.png(e.ply), caption=f"So sieht die Zelle im Foto aus (gelesen: „{e.roh.strip() or '?'}“)")
                for x in e.meldungen:
                    st.markdown(f"{C.STUFE_ICON[x.stufe]} {x.text}")
                if e.status == "nach_ende":
                    st.button("Diese Zelle und alle folgenden leeren", key=f"pf_del_{v}_{e.ply}", on_click=_loesche_ab, args=(e.ply,))
                for i, k in enumerate(e.kandidaten):
                    c_a, c_b = st.columns([1, 4])
                    c_a.button(f"✔ {formular_san(k.san)}", key=f"pf_k_{v}_{e.ply}_{i}", on_click=_setze_zelle, args=(e.ply, formular_san(k.san)), width="stretch",
                               help="Schreibt diesen Zug in die Zelle.")
                    c_b.caption(("danach bleibt die ganze übrige Partie regelkonform" if k.ganz else
                                 f"danach bleibt {k.fortsetzung} Folgezug regelkonform" if k.fortsetzung == 1 else
                                 f"danach bleiben {k.fortsetzung} Folgezüge regelkonform" if k.fortsetzung else "danach geht es nicht weiter")
                                + (f" · {k.grund}" if k.grund and k.grund != "passt" else "")
                                + (f" · Bild: {100 * k.bild:.0f} %" if k.bild is not None else ""))
                for j, k in e.frueher:
                    ej = p.zuege[j]
                    c_a, c_b = st.columns([1, 4])
                    c_a.button(f"↩ {formular_san(k.san)}", key=f"pf_f_{v}_{e.ply}_{j}_{k.san}", on_click=_setze_zelle, args=(j, formular_san(k.san)), width="stretch",
                               help="Ändert die frühere Zelle.")
                    c_b.caption(f"Mögliche frühere Ursache: {ej.beschriftung} „{ej.roh.strip()}“ statt {k.san}"
                                + (": danach hält die Partie bis zum Ende." if k.ganz else f": danach hält die Partie {k.fortsetzung + 1} Halbzüge weiter."))
                if e.status != "nach_ende":
                    with st.form(f"pf_form_{v}_{e.ply}", border=False):
                        st.text_input("Zelle selbst ändern", value=e.roh.strip(), key=f"pf_txt_{v}_{e.ply}")
                        st.form_submit_button("Zelle ändern", on_click=_zelle_aus_feld, args=(e.ply, f"pf_txt_{v}_{e.ply}"))
                    legal = sorted({formular_san(e.vor.san(zg)) for zg in e.vor.legale_zuege()}, key=lambda s: (s[0].isupper() is False, s))
                    st.selectbox("Oder einen legalen Zug wählen", legal, index=None, placeholder=f"{len(legal)} legale Züge", key=f"pf_sel_{v}_{e.ply}",
                                 on_change=_zelle_aus_liste, args=(e.ply, f"pf_sel_{v}_{e.ply}"))
    if len(probleme) > MAX_PROBLEME:
        st.caption(f"Es folgen noch {len(probleme) - MAX_PROBLEME} weitere Stelle(n).")

# ------------------------------------------------------------------------------------------------- 4 PGN
st.header("3 · PGN für die Datenbank")
modi = L.export_modi(p) if p.zuege else []
if not p.zuege:
    st.caption("Sobald Züge gelesen sind, erscheint hier das PGN.")
elif not modi:
    st.error("Es gibt noch keinen gesicherten Zug, aus dem ein PGN entstehen könnte. Klär zuerst die Stelle oben.")
else:
    if L.EXPORT_SAUBER in modi:
        modus = L.EXPORT_SAUBER
    else:
        namen = {L.EXPORT_TEIL: "Teil-PGN: nur die gesicherten Züge bis vor die erste offene Stelle",
                 L.EXPORT_VORLAEUFIG: "Vorläufiges PGN: auch die gewählten Vorschläge, unklare Stellen als Kommentar"}
        modus = st.radio("Was exportieren?", modi, format_func=namen.get, key="pf_export",
                         help="Ein Teil-PGN ist regelkonform, aber kurz. Ein vorläufiges PGN enthält Vermutungen und gehört nicht ungeprüft in eine Datenbank.")
    text, _ = L.pgn_text(kopf_roh, p, modus)
    st.markdown(f"Ergebnis im PGN: `{ergebnis_pgn if modus != L.EXPORT_TEIL else '*'}` ({ergebnis_quelle if modus != L.EXPORT_TEIL else 'Teil-PGN: Ergebnis offen'}).")
    st.code(text, language=None)
    st.download_button("⬇ PGN herunterladen", text.encode("utf-8"), file_name=L.dateiname(kopf_roh, modus), mime="application/x-chess-pgn", type="primary",
                       help="Datei in UTF-8. Lässt sich in Lichess (Import), Scid und ChessBase öffnen.")
    st.caption("Das PGN hat die sieben Pflichtzeilen in der Reihenfolge des Standards, Zugnummern und Zeilen von höchstens 80 Zeichen. Bewertungszeichen aus dem Formular stehen als NAG.")

# ------------------------------------------------------------------------------------------------- Erklärungen
with st.expander("📖 So arbeitet die App und wo sie an Grenzen kommt"):
    st.markdown(
        """
* **Raster:** Die App sucht die gedruckten Zeilenlinien (auch bei Formularen ohne senkrechte Linien, etwa drei Blöcke zu 20 Zügen) und schneidet jede Zelle aus.
* **Lesen:** Ein kleines Modell (CNN mit BiLSTM, auf Handschrift-Zellen und gerenderten Zügen trainiert) liest jede Zelle, englische und deutsche Figurenbuchstaben (S, L, T, D).
* **Entschlüsseln:** Eine Strahlsuche über die ganze Partie nimmt den wahrscheinlichsten Verlauf, in dem jeder Zug legal ist. Ein falsch gelesener Zug, der die Folgezellen unmöglich macht, verliert gegen den richtigen.
  Ein früher Fehler zieht aber spätere Züge mit. Unter „Unsichere Züge prüfen“ gehst Du die unsicheren Zellen von oben nach unten durch und klickst den richtigen Zug an. Bestätigst Du den eingetragenen Zug, geht es
  sofort weiter; wählst Du einen anderen, sucht die App von dort neu.
* **Markierungen:** Markiert wird sparsam, passend zur Prüfkarte: wenn sich die Suche nicht fast einig ist, oder wenn der Zug nach dem Bild und auch nach Bild und Üblichkeit unklar ist. Weil die App nach abweichenden Antworten neu sucht,
  korrigieren sich dabei oft auch unmarkierte Züge. **Wer die Karte nicht durcharbeitet, darf sich auf unmarkierte Züge nicht verlassen.** Auch danach ist Fehlerfreiheit nicht garantiert.
* **Übliche Züge:** Passen mehrere Züge ähnlich gut zum Bild, bevorzugt die Suche den, den Menschen in so einer Stellung eher spielen. Das hat sie aus Lichess-Partien von Spielern mit 1300 bis 2100 Wertungspunkten gelernt
  (ein kleines Modell, keine Schach-Engine: Es rechnet keine Züge voraus). Ein ungewöhnlicher Zug oder ein grober Fehler hat es deshalb schwerer; ist er undeutlich geschrieben, prüfe ihn.
* **Zwei Formulare (optional):** Mit dem zweiten Blatt derselben Partie zählen je Halbzug beide Zellbilder. Weil die Zeilen gegeneinander rutschen, wenn auf einem Blatt ein Zug fehlt oder doppelt steht, darf die Suche solche Fehler
  gegen einen Punktabzug annehmen und nennt sie dann. Passen die Bilder nicht zu einer gemeinsamen Partie, verwendet die App nur das erste. Wie viel das zweite Blatt bringt, ist vor allem **an einer einzigen Partie** gemessen.
* **Fehler auf dem Formular:** Eine einzelne leere Zelle zwischen beschriebenen überbrückt die App und erschließt den Zug aus den Nachbarzellen und aus dem, was üblich ist. Zwei leere Zellen nacheinander gelten als Ende der Partie.
  Ist ein Zug vergessen oder doppelt notiert, passt dahinter fast nichts mehr: Das sagst Du der App mit „Hier fehlt ein Zug“ oder „Diese Zelle streichen“. Von selbst erkennt sie es nicht.
* **Prüfen:** Jeder Zug wird gegen die Schachregeln geprüft (eigener Zuggenerator, gegen python-chess getestet). Mehrere mögliche Züge, ein unleserliches Zeichen oder ein Regelverstoß erscheinen unter „Nacharbeit“ mit Vorschlägen.
* **Grenzen:** Handschrift verlässlich lesen kann die App nicht. Bleistift, Schreibschrift und fremde Schreiber sind schwer; echte deutsche Ligabögen hat das Modell kaum gesehen. Varianten, Kommentare und Zeitangaben werden nicht übernommen,
  nur die normale Grundstellung, kein Schach960. Das PGN ist UTF-8 und lässt sich in Lichess, Scid und ChessBase öffnen (in ChessBase und Scid nicht geprüft).
"""
    )

st.markdown("---")
st.caption("Teil von [Sebastians Spielwiese](https://sebastians-spielwiese.net/) · Schachregeln und Prüfung im Repo, gegen python-chess getestet · Figuren: „cburnett“ von Colin M. L. Burnett (BSD).")
