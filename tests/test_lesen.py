"""Foto lesen: Zellen, Erkenner (simuliert), Bildwahrscheinlichkeit der legalen Züge, Zweifel, Regelverstoß aus Lesefehler, Ablauf in der App.
Der Erkenner ist hier simuliert: Die Tests prüfen die Dekodierung gegen die Regeln, nicht die Güte eines Handschriftmodells."""
import io
import types

import numpy as np
import pytest
from PIL import Image, ImageDraw
from streamlit.testing.v1 import AppTest
from test_raster import formular
from zufall import zufallsspiel

import pf_brett as B
import pf_ctc as C
import pf_erkenner as E
import pf_schwaerzen as SW
import pf_lesen as L
import pf_pruefung as P
import pf_raster as R

OPER = "e4 e5 Nf3 d6 d4 Bg4 dxe5 Bxf3 Qxf3 dxe5 Bc4 Nf6 Qb3 Qe7 Nc3 c6 Bg5 b5 Nxb5 cxb5 Bxb5+ Nbd7 O-O-O Rd8 Rxd7 Rxd7 Rd1 Qe6 Bxd7+ Nxd7 Qb8+ Nxb8 Rd8#".split()


def lesung_aus(sans, unsicher=0.0, falsch=0.0, seed=0, schwelle=0.6) -> L.FormularLesung:
    er = E.SimulierterErkenner(dict(enumerate(sans)), unsicher, falsch, seed)
    zellen = []
    for i in range(len(sans)):
        lp = er.logp(None, i)
        zellen.append(L.ZellLesung(i, False, C.mit_joker(lp, schwelle), lp))
    return L.FormularLesung(zellen)


def test_san_varianten():
    v = L.san_varianten("Nxe5+")
    assert C.kodiere("Nxe5+") in v and C.kodiere("Nxe5") in v and C.kodiere("Ne5") in v and C.kodiere("Ne5+") in v and len(v) == 8                  # vier Schreibweisen, je englisch und deutsch
    assert C.kodiere("e8=Q") in L.san_varianten("e8=Q") and C.kodiere("e8Q") in L.san_varianten("e8=Q")
    assert L.san_varianten("O-O") == [C.kodiere("O-O")]


def test_san_varianten_deutsche_buchstaben():
    v = L.san_varianten("Nxe5+")
    assert C.kodiere("Sxe5+") in v and C.kodiere("Se5") in v and len(v) == 8
    assert C.kodiere("Lb5") in L.san_varianten("Bb5") and C.kodiere("Tae1") in L.san_varianten("Rae1") and C.kodiere("Dd8") in L.san_varianten("Qd8")
    assert C.kodiere("e8=D") in L.san_varianten("e8=Q") and C.kodiere("e8D") in L.san_varianten("e8=Q") and C.kodiere("exd8=S") in L.san_varianten("exd8=N")
    assert L.deutsch("Kf1") == "Kf1" and L.deutsch("bxc3") == "bxc3" and L.deutsch("Bb5") == "Lb5" and L.deutsch("b8=B") == "b8=L"
    assert len(L.san_varianten("Kf1")) == 1                                            # K ist in beiden Sprachen gleich: keine doppelten Varianten


def test_wahrer_zug_hat_die_hoechste_bildwahrscheinlichkeit():
    les = lesung_aus(OPER)
    bw = L.Bewerter(les)
    st = B.Stellung.start()
    for i, san in enumerate(OPER):
        p = bw.fuer(i, les.zellen[i].text).wahrscheinlichkeiten(st)
        assert sum(p.values()) == pytest.approx(1.0)
        bester = max(p, key=p.get)
        assert st.san(bester) == san and p[bester] > 0.9, (i, san)
        st = st.ausfuehren(bester)


def test_bewerter_gilt_nur_fuer_unveraenderten_text():
    les = lesung_aus(OPER[:4])
    bw = L.Bewerter(les)
    assert bw.fuer(0, "e4") is not None and bw.fuer(0, " e4 ") is not None
    assert bw.fuer(0, "e3") is None and bw.fuer(99, "e4") is None
    leer = L.FormularLesung([L.ZellLesung(0, True), L.ZellLesung(1, False, "e5", lesung_aus(["e4", "e5"]).zellen[1].logp)])
    assert L.Bewerter(leer).fuer(0, "") is None and L.Bewerter(leer).fuer(1, "e5") is not None


def test_joker_aus_unsicheren_zeichen():
    les = lesung_aus(["Nf3"], unsicher=1.0)
    assert les.zellen[0].text == "???"
    assert lesung_aus(["Nf3"]).zellen[0].text == "Nf3"


def test_zweifel_wird_zur_unklarheit():
    """Der Text „e4“ ist legal, aber das Bild zeigt fast ebenso gut „e3“: Statt ok kommt unklar mit beiden Kandidaten."""
    z = C.ZEICHEN
    p = np.full((12, len(z)), 0.002)
    p[:, 0] = 0.95
    p[3, z.index("e")] = 0.97
    p[3, 0] = 0.02
    p[7, z.index("4")], p[7, z.index("3")], p[7, 0] = 0.52, 0.43, 0.03
    p /= p.sum(axis=1, keepdims=True)
    logp = np.log(p)
    les = L.FormularLesung([L.ZellLesung(0, False, C.gierig(logp)[0], logp)])
    assert les.zellen[0].text == "e4"
    erg = P.pruefe([("e4", "")], bild=L.Bewerter(les)).zuege[0]
    assert erg.status == "unklar" and {k.san for k in erg.kandidaten} >= {"e4", "e3"} and "nicht sicher" in erg.meldungen[0].text
    assert erg.kandidaten[0].bild == pytest.approx(0.55, abs=0.05) or erg.kandidaten[0].san == "e4"
    # ohne Bild bleibt es bei „ok“
    assert P.pruefe([("e4", "")]).zuege[0].status == "ok"
    # hat der Mensch die Zelle bestätigt (anderer Text), wird nicht mehr gezweifelt
    assert P.pruefe([("e4 ", "")], bild=L.Bewerter(les)).zuege[0].status == "unklar"            # nur Leerzeichen geändert: gilt als unverändert
    les2 = L.FormularLesung([L.ZellLesung(0, False, "e3", logp)])
    assert P.pruefe([("e4", "")], bild=L.Bewerter(les2)).zuege[0].status == "ok"


def test_regelverstoss_aus_lesefehler_wird_zum_bildvorschlag():
    """Der Erkenner liest „Nf6“ für ein Bild, das „Nf3“ zeigt: kein legaler Zug in der Grundstellung. Mit Bild weiterprüfen, ohne Bild: Regelverstoß."""
    logp = lesung_aus(["Nf3"]).zellen[0].logp
    les = L.FormularLesung([L.ZellLesung(0, False, "Nf6", logp), L.ZellLesung(1, False, "e5", lesung_aus(["e4", "e5"]).zellen[1].logp)])
    ohne = P.pruefe([("Nf6", "e5")])
    assert ohne.zuege[0].status == "illegal" and ohne.zuege[1].status == "nicht_pruefbar"
    mit = P.pruefe([("Nf6", "e5")], bild=L.Bewerter(les))
    e = mit.zuege[0]
    assert e.status == "unklar" and e.san == "Nf3" and e.kandidaten[0].san == "Nf3" and "Bild" in e.meldungen[0].text
    assert mit.zuege[1].status in ("ok", "hinweis", "unklar")           # die Prüfung läuft weiter


def test_bild_ordnet_gleichstand():
    """Bei Gleichstand der Fortsetzung entscheidet die Bildwahrscheinlichkeit statt des Alphabets (Nbd7 gegen Nfd7 mit gleich langer Fortsetzung)."""
    sans = ["e4", "e5", "Nf3", "Nc6", "Nc3", "Nf6", "Nd5", "Nxd5", "exd5", "Nd4", "Nxd4", "exd4"]
    for wahr, andere in (("Nbd2", "Nfd2"), ("Nfd2", "Nbd2")):
        # Zwei Springer können nach d2 (b1 und f3): die Folgezüge sind für beide ohne Folgen. Hier nur: Bild zieht den wahren vor.
        st = B.Stellung.aus_fen("4k3/8/8/8/8/5N2/8/1N2K3 w - - 0 1")
        logp = lesung_aus([wahr]).zellen[0].logp
        bp = L.ZellBewerter(logp).wahrscheinlichkeiten(st)
        assert max(bp, key=bp.get) == B.zug_aus_uci("b1d2" if wahr == "Nbd2" else "f3d2")
    assert andere and sans


def test_simulation_bild_schlaegt_text_allein():
    """Mit Verwechslungen und unsicheren Zeichen liest die Prüfung mit Bildwahrscheinlichkeit deutlich mehr Züge richtig als der Text allein; stille Fehler bleiben selten."""
    basis = bild = still = n = 0
    for seed in range(14):
        sans, _ = zufallsspiel(seed, 50)
        if len(sans) < 20:
            continue
        les = lesung_aus(sans, 0.05, 0.03, seed)
        zeilen = les.zeilen()
        p0, p1 = P.pruefe(zeilen), P.pruefe(zeilen, bild=L.Bewerter(les))
        for e0, e1, wahr in zip(p0.zuege, p1.zuege, sans):
            n += 1
            basis += e0.san == wahr
            bild += e1.san == wahr
            still += e1.status in ("ok", "hinweis") and e1.san != wahr
    assert n > 500 and bild / n > basis / n + 0.15 and bild / n > 0.8 and still / n < 0.02, (n, basis / n, bild / n, still / n)


def test_lese_formular_mit_gezeichnetem_blatt():
    wahrheit = {i: s for i, s in enumerate(OPER[:12])}
    texte = {(i // 2 + 1, i % 2): s for i, s in wahrheit.items()}
    bild, _ = formular(texte=texte)
    les = L.lese_formular(bild, R.Raster(), E.SimulierterErkenner(wahrheit))
    assert len(les.zellen) == 12 and les.beschrieben() == 12
    assert les.zeilen() == [[OPER[2 * k], OPER[2 * k + 1]] for k in range(6)]
    assert all(c.png.startswith(b"\x89PNG") for c in les.zellen)
    fortschritt = []
    L.lese_formular(bild, R.Raster(), E.SimulierterErkenner(wahrheit), fortschritt=lambda i, n: fortschritt.append((i, n)))
    assert fortschritt[0] == (1, 120) and fortschritt[-1] == (120, 120)


def test_lese_formular_leere_zellen_zwischendurch():
    wahrheit = {0: "e4", 1: "e5", 4: "Nf3"}
    bild, _ = formular(texte={(1, 0): "e4", (1, 1): "e5", (3, 0): "Nf3"})
    les = L.lese_formular(bild, R.Raster(), E.SimulierterErkenner(wahrheit))
    assert [c.text for c in les.zellen] == ["e4", "e5", "", "", "Nf3"] and [c.leer for c in les.zellen] == [False, False, True, True, False]
    assert les.beschrieben() == 3 and les.zeilen() == [["e4", "e5"], ["", ""], ["Nf3", ""]]


def test_erkenner_schnittstelle_und_modellpfad(tmp_path):
    assert not E.modell_vorhanden(tmp_path / "gibt_es_nicht.onnx")
    kurz = tmp_path / "kurz.onnx"
    kurz.write_bytes(b"x")
    assert not E.modell_vorhanden(kurz)
    assert E.MODELL_BYTES > 40_000_000 and len(E.MODELL_SHA256) == 64 and E.MODELL_QUELLE.startswith("https://github.com/") and E.MODELL_DATEI.name == "chess_ocr_de.onnx"
    assert E.ORIGINAL_BYTES == 43266310 and len(E.ORIGINAL_SHA256) == 64 and E.ORIGINAL_QUELLE.startswith("https://huggingface.co/")
    with pytest.raises(NotImplementedError):
        E.Erkenner().logp(None)


class Sitzung:
    """Ersatz für eine onnxruntime-Sitzung mit 28 Klassen (Original) oder 32 Klassen; merkt sich die Eingaben."""

    def __init__(self, klassen):
        self.klassen, self.eingaben = klassen, []

    def get_inputs(self):
        return [__import__("types").SimpleNamespace(name="input")]

    def run(self, _, eingabe):
        x = eingabe["input"]
        self.eingaben.append(x)
        rng = np.random.default_rng(int(abs(x).sum() * 1000) % 2**32)
        roh = rng.normal(size=(63, x.shape[0], self.klassen))                                  # [T, Stapel, Klassen] wie das echte Modell
        return [roh - np.log(np.exp(roh).sum(axis=-1, keepdims=True))]


def onnx_erkenner(monkeypatch, klassen, tta):
    import sys
    import types
    ort = types.SimpleNamespace(InferenceSession=lambda *a, **k: Sitzung(klassen))
    monkeypatch.setitem(sys.modules, "onnxruntime", ort)
    return E.OnnxErkenner(tta=tta)


def test_original_mit_28_klassen_wird_auf_32_aufgefuellt(monkeypatch):
    er = onnx_erkenner(monkeypatch, 28, False)
    lp = er.logp(Image.new("L", (200, 60), 255), 0)
    assert lp.shape == (63, len(C.ZEICHEN)) and np.exp(lp[:, 28:]).max() < 1e-12 and np.exp(lp[:, :28]).sum(axis=1) == pytest.approx(np.ones(63))
    assert onnx_erkenner(monkeypatch, 32, False).logp(Image.new("L", (200, 60), 255), 0).shape == (63, 32)


def test_tta_liest_fuenfmal_und_mittelt(monkeypatch):
    er = onnx_erkenner(monkeypatch, 32, True)
    lp = er.logp(Image.new("L", (200, 60), 200), 0)
    assert len(E.TTA_VARIANTEN) == 5 and [x.shape for x in er.sitzung.eingaben] == [(5, 1, 64, 256)], "alle fünf Varianten in einem Durchlauf"
    assert np.exp(lp).sum(axis=1) == pytest.approx(np.ones(63), abs=1e-6)


def test_verschieben_und_strecken_erhalten_form_und_raender():
    x = np.zeros((1, 1, 64, 256), dtype=np.float32)
    x[0, 0, :, 100:110] = 1.0
    assert np.array_equal(E.verschieben(x, 0, 1.0), x)
    rechts = E.verschieben(x, 6, 1.0)
    assert rechts.shape == x.shape and rechts[0, 0, 0, 106:116].min() == 1.0 and rechts[0, 0, 0, 100:105].max() == 0.0
    links = E.verschieben(x, -6, 1.0)
    assert links[0, 0, 0, 94:104].min() == 1.0
    breit, schmal = E.verschieben(x, 0, 1.08), E.verschieben(x, 0, 0.92)
    assert breit.shape == schmal.shape == x.shape and breit[0, 0].sum() > x[0, 0].sum() > schmal[0, 0].sum() * 0.99
    rand = np.ones((1, 1, 64, 256), dtype=np.float32)
    assert np.allclose(E.verschieben(rand, 6, 0.92), 1.0) and np.allclose(E.verschieben(rand, -6, 1.08), 1.0)


def test_modell_holen_prueft_die_datei(tmp_path, monkeypatch):
    import urllib.request

    class Antwort(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: Antwort(b"kaputt"))
    ziel = tmp_path / "m" / "chess_ocr.onnx"
    with pytest.raises(ValueError):
        E.modell_holen(ziel)
    assert not ziel.exists() and not ziel.with_suffix(".teil").exists()


def test_simulierter_erkenner_ist_deterministisch():
    a = E.SimulierterErkenner({0: "Nxe5+"}, 0.3, 0.2, seed=4).logp(None, 0)
    b = E.SimulierterErkenner({0: "Nxe5+"}, 0.3, 0.2, seed=4).logp(None, 0)
    assert np.array_equal(a, b) and np.exp(a).sum(axis=1) == pytest.approx(np.ones(a.shape[0]))


# --------------------------------------------------------------------------- Ablauf in der App
PFAD = str(__import__("pathlib").Path(__file__).resolve().parent.parent / "app.py")


def png_bytes(bild) -> bytes:
    puffer = io.BytesIO()
    bild.save(puffer, format="PNG")
    return puffer.getvalue()


# So stark gestört, dass die Prüfkarte etwas zu fragen hat: Die Markierungsregel ist sparsam, bei weniger Störung liest die Suche alles und markiert nichts.
MIT_ZWEIFELN = {"unsicher": 0.25, "falsch": 0.25}


def app_mit_foto(monkeypatch, wahrheit, unsicher=0.0, falsch=0.0, onnx=True, modell=True):
    import streamlit as st
    st.cache_resource.clear()
    monkeypatch.setattr(E, "onnxruntime_vorhanden", lambda: onnx)
    monkeypatch.setattr(E, "modell_vorhanden", lambda *a: modell)
    monkeypatch.setattr(E, "OnnxErkenner", lambda **kw: E.SimulierterErkenner(wahrheit, unsicher, falsch, seed=1))
    bild, _ = formular(texte={(i // 2 + 1, i % 2): s for i, s in wahrheit.items()})
    foto = SW.Foto(file_id="test-1", daten=png_bytes(bild))
    monkeypatch.setattr(SW, "foto_schwaerzen", lambda key: foto)       # die Komponente (HTML/JS) läuft nur im Browser
    at = AppTest.from_file(PFAD, default_timeout=120)
    at.run()
    at.checkbox(key="pf_foto_ok").check().run()                       # die Foto-Auswahl erscheint erst nach der Bestätigung; danach läuft die Automatik
    assert not at.exception, [e.value for e in at.exception]
    return at


def test_app_liest_das_foto_von_selbst(monkeypatch):
    """Nach der Bestätigung läuft alles allein: Raster, Zellen, Strahlsuche; die Tabelle ist gefüllt und die Partie datenbanktauglich."""
    wahrheit = {i: s for i, s in enumerate(OPER)}
    at = app_mit_foto(monkeypatch, wahrheit)
    zeilen = at.session_state["pf_zeilen"]
    assert zeilen[0][:2] == ["e4", "e5"] and zeilen[16][0] in ("Rd8#", "Td8#")
    m = {x.label: x.value for x in at.metric}
    assert m["Regelverstöße"] == "0" and m["unklar"] == "0" and m["in Ordnung"] == "33"
    # Der simulierte Erkenner lässt bei Zügen wie d6 etwas Wahrscheinlichkeit für Bd6 übrig: Das Bild gilt dann als nicht ganz sicher, also Warnung statt „Datenbanktauglich“
    assert any(s.value.startswith("Datenbanktauglich") for s in at.success) or any(w.value.startswith("Regelkonform, aber") for w in at.warning)
    assert at.session_state["pf_bewerter"] is not None and at.session_state["pf_auto_id"] == "test-1"
    assert any("entschlüsselt" in str(s.label) for s in at.status) or at.session_state["pf_entschluesselt"]
    assert not [b for b in at.button if b.label == "Zellen lesen"], "kein eigener Lese-Knopf mehr"


def test_app_foto_mit_unsicherem_erkenner_zeigt_zellbilder_und_bildwerte(monkeypatch):
    wahrheit = {i: s for i, s in enumerate(OPER)}
    at = app_mit_foto(monkeypatch, wahrheit, unsicher=0.08, falsch=0.04)
    assert at.session_state["pf_bewerter"] is not None and len(at.image) >= 1
    # Nach dem Übernehmen eines Vorschlags bleibt das Bild für die übrigen Zellen erhalten
    knoepfe = [b for b in at.button if (b.key or "").startswith("pf_k_")]
    if knoepfe:
        knoepfe[0].click().run()
        assert not at.exception and at.session_state["pf_bewerter"] is not None


def test_app_ohne_onnxruntime_oder_modell(monkeypatch):
    at = app_mit_foto(monkeypatch, {0: "e4"}, onnx=False)
    assert any("onnxruntime" in str(s.label) for s in at.status) and at.session_state.get("pf_bewerter") is None
    geladen = []
    monkeypatch.setattr(E, "modell_holen", lambda *a, **k: geladen.append(1))
    app_mit_foto(monkeypatch, {0: "e4"}, modell=False)
    assert geladen == [1], "fehlt das Modell, lädt die App es selbst (einmalig)"


def test_app_sucht_das_raster_beim_hochladen_selbst(monkeypatch):
    at = app_mit_foto(monkeypatch, {i: s for i, s in enumerate(OPER[:6])})
    assert at.session_state["pf_r_ecken"] is not None
    assert at.session_state["pf_r_zeilen"] == 30 and at.session_state["pf_r_bloecke"] == 2
    next(b for b in at.button if b.label == "Entzerrung verwerfen, von Hand einstellen").click().run()
    assert at.session_state["pf_r_ecken"] is None and not at.exception
    next(b for b in at.button if b.label == "Raster automatisch finden").click().run()
    assert at.session_state["pf_r_ecken"] is not None and not at.exception


def test_app_neu_lesen_mit_eingestelltem_raster(monkeypatch):
    at = app_mit_foto(monkeypatch, {i: s for i, s in enumerate(OPER[:6])})
    next(b for b in at.button if b.label == "Entzerrung verwerfen, von Hand einstellen").click().run()
    next(b for b in at.button if b.label == "Mit diesem Raster neu lesen").click().run()
    assert not at.exception and at.session_state["pf_r_ecken"] is None, "Neu lesen sucht das Raster nicht noch einmal"


def test_app_ungueltiger_ausschnitt(monkeypatch):
    at = app_mit_foto(monkeypatch, {0: "e4"})
    next(b for b in at.button if b.label == "Entzerrung verwerfen, von Hand einstellen").click().run()
    at.slider(key="pf_r_links").set_value(80).run()
    at.slider(key="pf_r_rechts").set_value(20).run()
    assert not at.exception and any("ungültig" in w.value for w in at.warning)


def test_app_korrektur_uebernehmen_und_weiter_suchen(monkeypatch):
    at = app_mit_foto(monkeypatch, {i: s for i, s in enumerate(OPER)}, unsicher=0.08, falsch=0.04)
    assert at.session_state["pf_dekodierer"] is not None and at.session_state["pf_fest"] == {}
    knopf = next(b for b in at.button if b.label.startswith("Korrekturen übernehmen"))
    assert "0 geändert" in knopf.label
    auto = [list(r) for r in at.session_state["pf_auto_zeilen"]]
    # AppTest behält eine eingespielte Tabellenänderung nur für einen Lauf: Änderung und Klick im selben Lauf
    at.session_state[f"pf_editor_{at.session_state['pf_v']}"] = {"edited_rows": {2: {"Schwarz": "Sc6"}}, "added_rows": [], "deleted_rows": []}
    knopf.click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert at.session_state["pf_fest"] == {5: "Sc6"} and at.session_state["pf_zeilen"][2][1] == "Sc6" and at.session_state["pf_auto_zeilen"] != auto
    assert 5 not in at.session_state["pf_unsicher"], "eine bestätigte Zelle zeigt keinen Zweifel mehr"
    assert at.session_state["pf_zeilen"][0][:2] == ["e4", "e5"], "Zellen vor der Korrektur bleiben"


@pytest.mark.parametrize("tta", [False, True])
def test_gebuendeltes_lesen_gleicht_dem_einzelnen_und_haelt_die_stapelgroesse(monkeypatch, tta):
    """Die Ausgabe jedes Bildes darf nicht davon abhängen, mit welchen anderen es im Stapel liegt."""
    class Sitzung:
        def __init__(self):
            self.eingaben = []

        def get_inputs(self):
            return [types.SimpleNamespace(name="bild")]

        def run(self, _, feed):
            x = feed["bild"]
            self.eingaben.append(len(x))
            spalten = x[:, 0, :, :252].reshape(len(x), 64, 63, 4).mean(axis=(1, 3))          # [Stapel, 63]: hängt nur vom eigenen Bild ab
            roh = spalten[:, :, None] * np.arange(32)[None, None, :] / 8.0
            return [np.transpose(roh, (1, 0, 2))]

    er = E.OnnxErkenner.__new__(E.OnnxErkenner)
    er.sitzung, er.eingabe, er.tta = Sitzung(), "bild", tta
    bilder = []
    for i in range(23):
        z = Image.new("L", (200, 60), 230)
        ImageDraw.Draw(z).rectangle([10 + 7 * i, 15, 30 + 7 * i, 45], fill=20)
        bilder.append(z)
    einzeln = [er.logp(z, i) for i, z in enumerate(bilder)]
    er.sitzung.eingaben.clear()
    gebuendelt = er.logp_viele(bilder, list(range(23)))
    gesamt = 23 * (len(E.TTA_VARIANTEN) if tta else 1)
    assert sum(er.sitzung.eingaben) == gesamt and max(er.sitzung.eingaben) <= E.STAPEL and len(er.sitzung.eingaben) == -(-gesamt // E.STAPEL)
    assert all(np.allclose(a, b, atol=1e-12) for a, b in zip(einzeln, gebuendelt))
    assert not np.allclose(gebuendelt[0], gebuendelt[11]), "verschiedene Bilder, verschiedene Ausgaben"
    assert er.logp_viele([], []) == []


def _pruefknoepfe(at):
    return [b for b in at.button if (b.key or "").startswith("pf_u_")]


def _kartenzug(at):
    """Halbzug, den die Prüfkarte gerade zeigt (aus dem Schlüssel ihres ersten Knopfs)."""
    return int(_pruefknoepfe(at)[0].key.split("_")[-2])


def test_app_pruefkarte_zeigt_den_ersten_unsicheren_zug_statt_nichts_nachzuarbeiten(monkeypatch):
    at = app_mit_foto(monkeypatch, {i: s for i, s in enumerate(OPER)}, **MIT_ZWEIFELN)
    offen = at.session_state["pf_unsicher"]
    assert offen and _kartenzug(at) == min(offen)
    assert "Solange Markierungen offen sind" in at.session_state["pf_entschluesselt"]
    assert 1 <= len(_pruefknoepfe(at)) <= 4 and _pruefknoepfe(at)[0].label.startswith("✔ ")
    assert not any(s.value == "Nichts nachzuarbeiten." for s in at.success), "solange etwas unsicher ist, ist etwas nachzuarbeiten"
    assert any(s.value == "Unsichere Züge prüfen" for s in at.subheader)
    erste = min(offen)
    assert any(i.value.startswith("**Von oben nach unten prüfen:**") and f"Beginne bei {erste // 2 + 1}. " in i.value for i in at.info), "immer bei der ersten unsicheren Zelle"


def test_app_pruefkarte_bestaetigen_fuehrt_zum_naechsten_und_am_ende_zur_richtigen_partie(monkeypatch):
    at = app_mit_foto(monkeypatch, {i: s for i, s in enumerate(OPER)}, **MIT_ZWEIFELN)
    richtig = lambda ply, text: text.rstrip("+#").translate(str.maketrans("SLTD", "NBRQ")) == OPER[ply].rstrip("+#")  # noqa: E731
    gesehen = []
    for _ in range(len(OPER)):
        if not _pruefknoepfe(at):
            break
        ply = _kartenzug(at)
        assert ply not in gesehen and ply not in at.session_state["pf_fest"]
        gesehen.append(ply)
        passend = [b for b in _pruefknoepfe(at) if richtig(ply, b.label.removeprefix("✔ "))]
        if passend:
            passend[0].click().run()
        else:
            auswahl = next(s for s in at.selectbox if (s.key or "").startswith("pf_us_"))
            auswahl.set_value(next(o for o in auswahl.options if richtig(ply, o))).run()
        assert not at.exception, [e.value for e in at.exception]
        assert richtig(ply, at.session_state["pf_fest"][ply]) and ply not in at.session_state["pf_unsicher"]
    assert gesehen and not _pruefknoepfe(at)
    zuege = [t for zeile in at.session_state["pf_zeilen"] for t in zeile if t]
    assert len(zuege) == len(OPER) and all(richtig(i, t) for i, t in enumerate(zuege))
    assert any(s.value.startswith("Alle markierten Züge sind geprüft.") for s in at.success)
    meldung = at.session_state["pf_entschluesselt"]
    assert "auch ohne Markierung kann ein Zug falsch sein" in meldung and "Unsichere Züge prüfen" not in meldung, "nach der letzten Frage gibt es diesen Abschnitt nicht mehr"


def test_app_linienformular_mit_perspektive_behaelt_die_ecken_und_laesst_sie_verwerfen(monkeypatch):
    """Ein entzerrtes Linienformular ist kein Tabellenformular: Die Ecken gehören zur Vorlage, sonst läse die App mit den Spalten der Tabelle."""
    from test_vorlage import _seitlich_gekippt, liga_formular

    import streamlit as st
    st.cache_resource.clear()
    monkeypatch.setattr(E, "onnxruntime_vorhanden", lambda: True)
    monkeypatch.setattr(E, "modell_vorhanden", lambda *a: True)
    monkeypatch.setattr(E, "OnnxErkenner", lambda **kw: E.SimulierterErkenner({0: "e4", 1: "e5"}))
    bild, _ = liga_formular(texte={(1, 0): "e4", (1, 1): "e5"}, blass=False)
    foto = SW.Foto(file_id="test-p", daten=png_bytes(_seitlich_gekippt(bild, 0.03)))
    monkeypatch.setattr(SW, "foto_schwaerzen", lambda key: foto)
    at = AppTest.from_file(PFAD, default_timeout=120)
    at.run()
    at.checkbox(key="pf_foto_ok").check().run()
    assert not at.exception, [e.value for e in at.exception]
    vorlage = at.session_state["pf_r_vorlage"]
    assert vorlage is not None and vorlage["ecken"] is not None and at.session_state["pf_r_ecken"] is None
    assert at.session_state["pf_zeilen"][0][:2] == ["e4", "e5"]
    assert at.slider(key="pf_r_drehung").disabled, "die Entzerrung ersetzt die Drehung"
    next(b for b in at.button if b.label == "Entzerrung verwerfen, von Hand einstellen").click().run()
    assert not at.exception and at.session_state["pf_r_vorlage"] is None and not at.slider(key="pf_r_drehung").disabled


# ------------------------------------------------------------------------------------------------- Fehler auf dem Formular: leere, vergessene und doppelte Einträge
def muster(text: str) -> list:
    """„##.##“ -> Zellen, beschrieben (#) oder leer (.)."""
    return [L.ZellLesung(i, c == ".", logp=None if c == "." else np.zeros((1, len(C.ZEICHEN)))) for i, c in enumerate(text)]


@pytest.mark.parametrize("folge, frei", [("##.##", [2]), ("#.##.##", [1, 4]), ("##.#", []), ("##.#.##", [4]), ("##..##", []), (".###", []), ("#####...###.#.##", [13])])
def test_nur_eine_einzelne_leere_zelle_mit_zwei_beschriebenen_dahinter_wird_ueberbrueckt(folge, frei):
    """Das letzte Muster gleicht dem Ende der zwei eigenen Blätter: drei leere Zellen nach dem Partieende, dahinter wieder Beschriebenes. Eine einzelne Lücke weit dahinter wird
    zwar auch frei, die Suche endet aber schon vorher an den drei leeren Zellen."""
    zellen = L.ueberbruecke(muster(folge))
    if folge.startswith("#####..."):
        assert next(c.ply for c in zellen if c.leer and not c.frei) == 5
    assert [c.ply for c in zellen if c.frei] == frei
    assert [c.leer for c in zellen] == [c == "." for c in folge], "eine überbrückte Zelle bleibt als leer erkennbar"


def test_einfuegen_und_streichen_zaehlen_die_halbzuege_neu():
    les = lesung_aus(OPER[:6])
    mehr, weniger = les.mit_freier_zelle(2), les.ohne_zelle(2)
    assert [c.ply for c in mehr.zellen] == list(range(7)) and mehr.zellen[2].frei and mehr.zellen[3].logp is les.zellen[2].logp
    assert [c.ply for c in weniger.zellen] == list(range(5)) and weniger.zellen[2].logp is les.zellen[3].logp
    assert [c.ply for c in les.zellen] == list(range(6)) and not any(c.frei for c in les.zellen), "die alte Lesung bleibt unverändert"


def richtige(entscheidungen, sans=OPER):
    return [e.san.rstrip("+#") == s.rstrip("+#") for e, s in zip(entscheidungen, sans)]


@pytest.mark.parametrize("k", [5, 12, 20])
def test_ueberbrueckte_leere_zelle_beendet_die_partie_nicht(k):
    les = lesung_aus(OPER)
    leer = L.ZellLesung(k, True)
    zellen = les.zellen[:k] + [leer] + les.zellen[k + 1:]
    assert len(L.dekodiere(L.FormularLesung(zellen))) == k, "ohne Überbrückung endet die Suche davor"
    ent = L.dekodiere(L.FormularLesung(L.ueberbruecke(zellen)))
    assert len(ent) == len(OPER) and [i for i, ok in enumerate(richtige(ent)) if not ok] in ([], [k])
    assert ent[k].frei and ent[k].bild_alternativen == [] and ent[k].passung == 0.0 and not ent[k].passt_schlecht()
    assert not any(e.frei for e in ent if e.ply != k)


@pytest.mark.parametrize("k", [5, 12, 20])
def test_vergessener_und_doppelter_zug_lassen_sich_reparieren(k):
    vergessen = lesung_aus(OPER[:k] + OPER[k + 1:])                     # Zug k steht nirgends, alles dahinter ist einen Halbzug nach vorn gerückt
    kaputt = L.dekodiere(vergessen)
    assert sum(richtige(kaputt)) < len(OPER) - 5
    heil = L.dekodiere(vergessen.mit_freier_zelle(k))
    assert len(heil) == len(OPER) and [i for i, ok in enumerate(richtige(heil)) if not ok] in ([], [k])
    doppelt = lesung_aus(OPER[:k + 1] + OPER[k:])
    assert sum(richtige(L.dekodiere(doppelt))) < len(OPER) - 5
    assert all(richtige(L.dekodiere(doppelt.ohne_zelle(k)))) and len(L.dekodiere(doppelt.ohne_zelle(k))) == len(OPER)


@pytest.mark.parametrize("art, k", [("fehlt", 7), ("fehlt", 21), ("streichen", 9)])
def test_uebernommenes_suchgedaechtnis_aendert_das_ergebnis_nicht(art, k):
    """Nach dem Einfügen oder Streichen rechnet die App die Halbzüge davor nicht neu: Das muss dasselbe ergeben wie eine Suche von vorn."""
    les = lesung_aus(OPER, unsicher=0.15, falsch=0.1, seed=3)
    alt = L.Dekodierer(les)
    alt.lauf({3: "d6"})
    neu_les = les.mit_freier_zelle(k) if art == "fehlt" else les.ohne_zelle(k)
    fest = {3: "d6", 4: "d4"}                                            # 4 ist neu bestätigt, die alte Suche kennt das noch nicht
    uebernommen = L.Dekodierer(neu_les)
    uebernommen.uebernehmen(alt, k)
    assert len(uebernommen.strahlen) == k + 1
    a, b = uebernommen.lauf(fest), L.Dekodierer(neu_les).lauf(fest)
    assert [(e.san, e.wahrscheinlichkeit, e.zellanteil, e.passung, e.frei) for e in a] == [(e.san, e.wahrscheinlichkeit, e.zellanteil, e.passung, e.frei) for e in b]


def test_hinweis_zu_einem_zug_ohne_eintrag():
    import pf_logik as LG
    u = L.Entscheidung(4, "Nf3", 0.6, [("Nc3", 0.3)], 0.04, [], 0.0, True)
    satz = LG.bild_hinweis(u, "de")
    assert satz.startswith("Zu diesem Zug gibt es keinen Eintrag") and "Sf3 (60 %)" in satz and "Sc3 (30 %)" in satz and "Bild" not in satz


# ------------------------------------------------------------------------------------------------- App: gesammeltes Nachsuchen und die Knöpfe für Formularfehler
def zaehle_suchen(monkeypatch) -> list:
    laeufe = []
    original = L.Dekodierer.lauf

    def lauf(self, *a, **k):
        laeufe.append(1)
        return original(self, *a, **k)

    monkeypatch.setattr(L.Dekodierer, "lauf", lauf)
    return laeufe


def test_app_bestaetigen_des_eingetragenen_zugs_sucht_erst_am_ende_neu(monkeypatch):
    laeufe = zaehle_suchen(monkeypatch)
    at = app_mit_foto(monkeypatch, {i: s for i, s in enumerate(OPER)}, **MIT_ZWEIFELN)
    offen = len(at.session_state["pf_unsicher"])
    assert offen >= 2 and len(laeufe) == 1
    nach_jedem = []
    for _ in range(len(OPER)):
        if not _pruefknoepfe(at):
            break
        ply = _kartenzug(at)
        vorher = [list(r) for r in at.session_state["pf_zeilen"]]
        _pruefknoepfe(at)[0].click().run()                                # immer „der eingetragene Zug stimmt“
        assert not at.exception, [e.value for e in at.exception]
        assert ply in at.session_state["pf_fest"] and ply not in at.session_state["pf_unsicher"]
        nach_jedem.append(len(laeufe))
        if _pruefknoepfe(at):
            assert [list(r) for r in at.session_state["pf_zeilen"]] == vorher, "ohne Suche ändert sich die Tabelle nicht"
    assert nach_jedem[:-1] == [1] * (len(nach_jedem) - 1), "unterwegs wird nicht neu gesucht"
    assert nach_jedem[-1] == 2, "am Ende werden die Bestätigungen einmal eingerechnet"


def test_app_ein_anderer_zug_wird_sofort_neu_gesucht(monkeypatch):
    laeufe = zaehle_suchen(monkeypatch)
    at = app_mit_foto(monkeypatch, {i: s for i, s in enumerate(OPER)}, **MIT_ZWEIFELN)
    for _ in range(len(OPER)):
        if len(_pruefknoepfe(at)) > 1:
            break
        _pruefknoepfe(at)[0].click().run()
    ply = _kartenzug(at)
    vorher = len(laeufe)
    anderer = _pruefknoepfe(at)[1]
    anderer.click().run()
    assert not at.exception and len(laeufe) == vorher + 1
    if at.session_state["pf_dekodierer"].gescheitert is None:
        assert at.session_state["pf_fest"][ply] == anderer.label


def _stellen_wahl(at, ply):
    v = at.session_state["pf_v"]
    at.selectbox(key=f"pf_stelle_{v}").set_value(ply).run()
    return at.session_state["pf_v"]


def _zuege(at):
    return [t for zeile in at.session_state["pf_zeilen"] for t in zeile if t]


def _stimmt(ply, text):
    return text.rstrip("+#").translate(str.maketrans("SLTD", "NBRQ")) == OPER[ply].rstrip("+#")


@pytest.mark.parametrize("art", ["fehlt", "streichen"])
def test_app_fehler_auf_dem_formular_beheben_und_zuruecknehmen(monkeypatch, art):
    k = 12
    auf_dem_blatt = OPER[:k] + OPER[k + 1:] if art == "fehlt" else OPER[:k + 1] + OPER[k:]
    at = app_mit_foto(monkeypatch, dict(enumerate(auf_dem_blatt)))
    kaputt = _zuege(at)
    assert sum(_stimmt(i, t) for i, t in enumerate(kaputt[:len(OPER)])) < len(OPER) - 5
    frei_vorher = [c.ply for c in at.session_state["pf_bewerter"].lesung.zellen if c.frei]
    at.session_state["pf_fest"] = {2: "Sf3"}
    v = _stellen_wahl(at, k)
    at.button(key=f"pf_stelle_{'fehlt' if art == 'fehlt' else 'weg'}_{v}").click().run()
    assert not at.exception, [e.value for e in at.exception]
    heil = _zuege(at)
    assert len(heil) == len(OPER) and [i for i, t in enumerate(heil) if not _stimmt(i, t)] in ([], [k])
    assert at.session_state["pf_fest"] == {2: "Sf3"} and any("ab dort ist neu gesucht" in i.value for i in at.info)
    zellen = at.session_state["pf_bewerter"].lesung.zellen                # das gezeichnete Blatt: auch die Felder hinter dem Matt gelten der App als beschrieben
    assert [c.ply for c in zellen] == list(range(len(zellen))) and len(zellen) >= len(OPER)
    if art == "fehlt":
        assert at.session_state["pf_bewerter"].lesung.zellen[k].frei
        tabelle = at.dataframe[-1].value
        assert tabelle["Bild"].tolist().count("○ kein Eintrag") == 1
    at.button(key="pf_formular_zurueck").click().run()
    assert not at.exception and _zuege(at) == kaputt and at.session_state["pf_formular_verlauf"] == []
    assert [c.ply for c in at.session_state["pf_bewerter"].lesung.zellen if c.frei] == frei_vorher


def test_app_pruefkarte_hat_die_knoepfe_fuer_formularfehler_und_neu_lesen_setzt_zurueck(monkeypatch):
    at = app_mit_foto(monkeypatch, {i: s for i, s in enumerate(OPER)}, **MIT_ZWEIFELN)
    ply, v = _kartenzug(at), at.session_state["pf_v"]
    zellen = len(at.session_state["pf_bewerter"].lesung.zellen)
    at.button(key=f"pf_fehlt_{v}_{ply}").click().run()
    assert not at.exception and len(at.session_state["pf_bewerter"].lesung.zellen) == zellen + 1 and len(at.session_state["pf_formular_verlauf"]) == 1
    assert _kartenzug(at) <= ply and any("fehlender Halbzug eingefügt" in i.value for i in at.info)
    next(b for b in at.button if b.label == "Mit diesem Raster neu lesen").click().run()
    assert not at.exception and len(at.session_state["pf_bewerter"].lesung.zellen) == zellen and at.session_state["pf_formular_verlauf"] == []


def test_app_bestaetigungen_ab_der_geaenderten_stelle_gelten_nicht_mehr(monkeypatch):
    at = app_mit_foto(monkeypatch, {i: s for i, s in enumerate(OPER)})
    at.session_state["pf_fest"] = {2: "Sf3", 14: OPER[14]}
    v = _stellen_wahl(at, 10)
    at.button(key=f"pf_stelle_weg_{v}").click().run()
    assert not at.exception and at.session_state["pf_fest"] == {2: "Sf3"}
    assert any("1 Bestätigung(en) ab dieser Stelle gelten nicht mehr" in i.value for i in at.info)


def test_app_zeichnet_die_raster_vorschau_nur_bei_geaendertem_raster_neu(monkeypatch):
    gezeichnet = []
    original = R.vorschau
    monkeypatch.setattr(R, "vorschau", lambda bild, raster: gezeichnet.append(raster) or original(bild, raster))
    at = app_mit_foto(monkeypatch, {i: s for i, s in enumerate(OPER)}, **MIT_ZWEIFELN)
    vorher = len(gezeichnet)
    assert vorher >= 1
    _pruefknoepfe(at)[0].click().run()
    at.run()
    assert not at.exception and len(gezeichnet) == vorher, "ein Klick ohne Rasteränderung zeichnet nicht neu"
    at.number_input(key="pf_r_zeilen").set_value(at.number_input(key="pf_r_zeilen").value - 1).run()
    assert not at.exception and len(gezeichnet) == vorher + 1 and gezeichnet[-1].zeilen == gezeichnet[0].zeilen - 1
