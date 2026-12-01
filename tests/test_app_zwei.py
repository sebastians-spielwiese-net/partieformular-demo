"""Das optionale zweite Formular in der App (AppTest). Die beiden Lesungen sind simuliert und werden nach der Bildgröße zugeordnet; die Foto-Komponente liefert je Schlüssel ein eigenes Bild."""
from PIL import Image
from streamlit.testing.v1 import AppTest
from test_lesen import PFAD, png_bytes
from test_raster import formular
from test_zwei import OPER, blatt

import pf_erkenner as E
import pf_lesen as L
import pf_schwaerzen as SW

FREMD = "d4 d5 c4 e6 Nc3 Nf6 Bg5 Be7 e3 O-O Nf3 h6 Bh4 b6 cxd5 Nxd5 Bxe7 Qxe7 Nxd5 exd5 Rc1 Be6 Qa4 c5 Qa3 Rc8 Be2 Kf8 O-O a5 Rc3 Nd7 Rfc1".split()


def mit_bild(lesung: L.FormularLesung) -> L.FormularLesung:
    png = L.als_png(Image.new("L", (120, 40), 240))
    for c in lesung.zellen:
        c.png = png
    return lesung


def starte(monkeypatch, erste: L.FormularLesung, zweite: L.FormularLesung) -> tuple:
    """App mit erstem Foto; `zustand["zweites"]` steuert, ob die Komponente ein zweites Bild liefert."""
    import streamlit as st
    st.cache_resource.clear()
    monkeypatch.setattr(E, "onnxruntime_vorhanden", lambda: True)
    monkeypatch.setattr(E, "modell_vorhanden", lambda *a: True)
    monkeypatch.setattr(E, "OnnxErkenner", lambda **kw: E.SimulierterErkenner({}))
    bild1, _ = formular(texte={(i // 2 + 1, i % 2): s for i, s in enumerate(OPER)})
    bild2 = bild1.resize((bild1.width * 9 // 10, bild1.height * 9 // 10))
    from pf_raster import verkleinern, vorbereiten
    breite1 = verkleinern(vorbereiten(bild1)).width
    gelesen = []

    def lese(bild, raster, erkenner, schwelle=0.6, fortschritt=None):
        gelesen.append(bild.width)
        les = erste if bild.width == breite1 else zweite
        return L.FormularLesung(list(les.zellen))

    monkeypatch.setattr(L, "lese_formular", lese)
    zustand = {"zweites": True}
    fotos = {"pf_foto": SW.Foto(file_id="eins", daten=png_bytes(bild1)), "pf_foto2": SW.Foto(file_id="zwei", daten=png_bytes(bild2))}
    monkeypatch.setattr(SW, "foto_schwaerzen", lambda key: fotos[key] if key == "pf_foto" or zustand["zweites"] else None)
    at = AppTest.from_file(PFAD, default_timeout=180)
    at.run()
    at.checkbox(key="pf_foto_ok").check().run()
    assert not at.exception, [e.value for e in at.exception]
    return at, zustand, gelesen


def zuege(at):
    return [t for zeile in at.session_state["pf_zeilen"] for t in zeile if t]


def stimmen(at) -> int:
    return sum(t.rstrip("+#").translate(str.maketrans("SLTD", "NBRQ")) == s.rstrip("+#") for t, s in zip(zuege(at), OPER))


def test_ohne_schalter_bleibt_alles_wie_mit_einem_foto(monkeypatch):
    at, _, gelesen = starte(monkeypatch, mit_bild(blatt(1)), mit_bild(blatt(2)))
    assert [t.key for t in at.toggle][0] == "pf_zweites" and not at.toggle(key="pf_zweites").value
    assert len(gelesen) == 1 and at.session_state["pf_zwei_aktiv"] is False and at.session_state["pf_entschluesselt"].startswith("Strahlsuche: ")
    assert any(e.label.startswith("Ein Zug fehlt oder steht doppelt") for e in at.expander)


def test_zweites_formular_liest_beide_und_meldet_den_versatz(monkeypatch):
    at, _, gelesen = starte(monkeypatch, mit_bild(blatt(1)), mit_bild(blatt(2).ohne_zelle(12)))
    at.toggle(key="pf_zweites").set_value(True).run()
    assert not at.exception, [e.value for e in at.exception]
    assert len(gelesen) == 2 and at.session_state["pf_zwei_aktiv"] is True and at.session_state["pf_zweit_meldung"] == ""
    assert at.session_state["pf_entschluesselt"].startswith("Strahlsuche über beide Formulare: ")
    assert len(zuege(at)) == len(OPER) and stimmen(at) >= len(OPER) - 1
    assert any("Auf dem zweiten Blatt fehlt offenbar ein Zug" in w.value for w in at.warning)
    assert not any(e.label.startswith("Ein Zug fehlt oder steht doppelt") for e in at.expander), "bei zwei Blättern gleicht die Suche selbst aus"
    assert not any((b.key or "").startswith(("pf_fehlt_", "pf_weg_")) for b in at.button)
    at.run()
    assert len(gelesen) == 2, "ein neuer Durchlauf liest nicht noch einmal"


def test_zweites_formular_wieder_wegnehmen_ergibt_die_suche_mit_dem_ersten(monkeypatch):
    erste = mit_bild(blatt(1, unsicher=0.25, falsch=0.25))
    at, zustand, gelesen = starte(monkeypatch, erste, mit_bild(blatt(2)))
    vorher = zuege(at)
    at.toggle(key="pf_zweites").set_value(True).run()
    assert at.session_state["pf_zwei_aktiv"] is True
    at.toggle(key="pf_zweites").set_value(False).run()
    assert not at.exception and at.session_state["pf_zwei_aktiv"] is False and "pf_lesung2" not in at.session_state
    assert zuege(at) == vorher and len(gelesen) == 2, "das erste Bild wird dafür nicht neu gelesen"


def test_fremdes_zweites_formular_wird_nicht_verwendet(monkeypatch):
    at, _, _ = starte(monkeypatch, mit_bild(blatt(1)), mit_bild(blatt(2, sans=FREMD)))
    vorher = zuege(at)
    at.toggle(key="pf_zweites").set_value(True).run()
    assert not at.exception, [e.value for e in at.exception]
    assert at.session_state["pf_zwei_aktiv"] is False and zuege(at) == vorher
    assert any("passen nicht zu einer gemeinsamen Partie" in w.value and "nur das erste Bild" in w.value for w in at.warning)
    assert any(e.label.startswith("Ein Zug fehlt oder steht doppelt") for e in at.expander)


def test_pruefkarte_mit_zwei_formularen_fuehrt_zur_richtigen_partie(monkeypatch):
    stark = {"unsicher": 0.3, "falsch": 0.3}
    at, _, _ = starte(monkeypatch, mit_bild(blatt(1, **stark)), mit_bild(blatt(2, **stark)))
    at.toggle(key="pf_zweites").set_value(True).run()
    assert at.session_state["pf_zwei_aktiv"] is True
    karte = lambda: [b for b in at.button if (b.key or "").startswith("pf_u_")]  # noqa: E731
    richtig = lambda ply, text: text.rstrip("+#").translate(str.maketrans("SLTD", "NBRQ")) == OPER[ply].rstrip("+#")  # noqa: E731
    gefragt = 0
    for _ in range(len(OPER)):
        if not karte():
            break
        ply = int(karte()[0].key.split("_")[3])
        passend = [b for b in karte() if richtig(ply, b.label.removeprefix("✔ "))]
        if passend:
            passend[0].click().run()
        else:
            auswahl = next(s for s in at.selectbox if (s.key or "").startswith("pf_us_"))
            auswahl.set_value(next(o for o in auswahl.options if richtig(ply, o))).run()
        gefragt += 1
        assert not at.exception, [e.value for e in at.exception]
        assert at.session_state["pf_zwei_aktiv"] is True
    assert not karte() and stimmen(at) == len(OPER), (gefragt, stimmen(at))


def test_raster_des_zweiten_formulars_laesst_sich_einstellen_und_neu_lesen(monkeypatch):
    at, _, gelesen = starte(monkeypatch, mit_bild(blatt(1)), mit_bild(blatt(2)))
    assert not any((b.key or "").startswith("pf_r2_") for b in at.button), "ohne zweites Formular gibt es nur die Regler des ersten"
    at.toggle(key="pf_zweites").set_value(True).run()
    assert [r.label for r in at.tabs][-2:] == ["Erstes Formular", "Zweites Formular"]
    erstes = {k: at.session_state[f"pf_r_{k}"] for k in ("zeilen", "bloecke", "links", "rechts", "ecken")}
    if any(b.key == "pf_r2_k_verwerfen" for b in at.button):
        at.button(key="pf_r2_k_verwerfen").click().run()
    at.slider(key="pf_r2_links").set_value(3).run()
    assert len(gelesen) == 2, "Regler allein lesen noch nichts"
    at.button(key="pf_r2_k_neu").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert len(gelesen) == 3 and gelesen[-1] == gelesen[1] != gelesen[0], "nur das zweite Formular wird neu gelesen"
    assert at.session_state["pf_r2_links"] == 3 and at.session_state["pf_r2_ecken"] is None, "neu lesen sucht das Raster nicht noch einmal"
    assert {k: at.session_state[f"pf_r_{k}"] for k in erstes} == erstes and at.session_state["pf_zwei_aktiv"] is True


def test_ungueltiger_ausschnitt_beim_zweiten_formular_sperrt_nur_dessen_knopf(monkeypatch):
    at, _, gelesen = starte(monkeypatch, mit_bild(blatt(1)), mit_bild(blatt(2)))
    at.toggle(key="pf_zweites").set_value(True).run()
    if any(b.key == "pf_r2_k_verwerfen" for b in at.button):
        at.button(key="pf_r2_k_verwerfen").click().run()
    at.slider(key="pf_r2_links").set_value(80).run()
    at.slider(key="pf_r2_rechts").set_value(20).run()
    assert not at.exception and at.button(key="pf_r2_k_neu").disabled and not at.button(key="pf_r_k_neu").disabled
    assert len(gelesen) == 2 and at.session_state["pf_zwei_aktiv"] is True

