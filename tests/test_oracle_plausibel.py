"""Die Zugmerkmale der App (`pf_plausibel`, eigener Schachcode) gegen die Referenz mit python-chess (`plausibel_referenz`): Die Gewichte wurden an der Referenz gelernt und gelten
nur, wenn beide für jeden legalen Zug dasselbe liefern."""
import random

import chess
import numpy as np
import pytest

import pf_brett as B
import pf_plausibel as PL
import plausibel_referenz as REF

# Stellungen mit seltenen Fällen: en passant, Rochade in alle Richtungen, Umwandlung mit und ohne Schlag, Schach durch Rochade und Abzug, Matt, Abtauschketten mit Röntgenwirkung und König
SONDERFAELLE = [
    "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1",
    "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R b KQkq - 0 1",
    "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1",
    "r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1",
    "rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8",
    "5k2/8/8/8/8/8/8/4K2R w K - 0 1",
    "3k4/8/8/8/8/8/8/R3K3 w Q - 0 12",
    "rnbqkbnr/ppp1p1pp/8/3pPp2/8/8/PPPP1PPP/RNBQKBNR w KQkq f6 0 3",
    "6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 30",
    "4r1k1/4q3/4r3/4p3/8/4R3/4Q3/4R1K1 w - - 0 25",
    "8/8/3bk3/3p4/2K1P3/8/6B1/8 w - - 0 40",
    "8/PPPk4/8/8/8/8/4Kppp/1r4R1 b - - 0 1",
]


def _gleich(st: B.Stellung, board: chess.Board, letzter, davor, gesehen: set | None = None):
    zuege = st.legale_zuege()
    erwartet = REF.merkmale(board, letzter[1] if letzter else None, davor[1] if davor else None)
    ist = {z.uci: sorted(a) for z, a in zip(zuege, PL.merkmale(st, zuege, letzter[0] if letzter else None, davor[0] if davor else None))}
    assert ist.keys() == erwartet.keys(), board.fen()
    for uci in erwartet:
        assert ist[uci] == erwartet[uci], (board.fen(), uci, ist[uci], erwartet[uci])
        if gesehen is not None:
            gesehen.update(erwartet[uci])
    return len(erwartet)


@pytest.mark.parametrize("fen", SONDERFAELLE)
def test_sonderfaelle_und_alle_folgezuege(fen):
    board, st = chess.Board(fen), B.Stellung.aus_fen(fen)
    _gleich(st, board, None, None)
    for zug in st.legale_zuege():                                    # eine Ebene tiefer, mit dem Zug davor als „letzter Zug des Gegners“
        nach_brett = board.copy()
        m = chess.Move.from_uci(zug.uci)
        nach_brett.push(m)
        _gleich(st.ausfuehren(zug), nach_brett, (zug, m), None)


def test_zufallspartien():
    zufall = random.Random(11)
    geprueft, gesehen = 0, set()
    for _ in range(60):
        board, st, verlauf = chess.Board(), B.Stellung.start(), []
        for _ in range(140):
            if board.is_game_over():
                break
            geprueft += _gleich(st, board, verlauf[-1] if verlauf else None, verlauf[-2] if len(verlauf) > 1 else None, gesehen)
            zuege = st.legale_zuege()
            besondere = [z for z in zuege if z.umw or st.ist_schlag(z) or (st.figuren[z.von][1] == "K" and abs(z.nach - z.von) == 2)]
            zug = zufall.choice(besondere if besondere and zufall.random() < 0.5 else zuege)          # öfter schlagen, umwandeln, rochieren: sonst bleiben die Fälle selten
            m = chess.Move.from_uci(zug.uci)
            board.push(m)
            st = st.ausfuehren(zug)
            verlauf.append((zug, m))
    assert geprueft > 100_000
    ohne_felder = set(range(PL.START["ziel_feld"])) | set(range(PL.START["gleiche_figur"], PL.N_MERKMALE))
    # Ein Gleichstand sagt nur etwas, wenn die Merkmale auch vorkommen. Nie zutreffen kann: einen König schlagen, mit dem König auf ein angegriffenes oder von Billigerem bedrohtes Feld
    # ziehen, einen Bauern mit etwas Billigerem angreifen, ohne Schlag beim Abtausch gewinnen (Stufen 4 bis 6) und der dritte Platz im Block „rochade“ (nie vergeben)
    unmoeglich = {PL.START["schlaegt"] + PL.KOENIG, PL.START["ziel_angegriffen"] + PL.KOENIG, PL.START["ziel_billiger"] + PL.KOENIG, PL.START["ziel_billiger"] + PL.BAUER,
                  PL.START["tausch"] + 4, PL.START["tausch"] + 5, PL.START["tausch"] + 6, PL.START["rochade"] + 2}
    assert ohne_felder - gesehen <= unmoeglich, sorted(ohne_felder - gesehen - unmoeglich)


def test_gewichte_passen_und_die_wahrscheinlichkeiten_summieren_sich_zu_eins():
    assert PL.N_MERKMALE == REF.N_MERKMALE == len(PL.gewichte())
    st = B.Stellung.start()
    p = np.exp(PL.log_wahrscheinlichkeiten(st, st.legale_zuege()))
    assert abs(p.sum() - 1) < 1e-9 and (p > 0).all()
    namen = [st.san(z) for z in st.legale_zuege()]
    rang = [s for _, s in sorted(zip(p, namen), reverse=True)]
    assert {"e4", "d4"} <= set(rang[:4]), "die häufigsten ersten Züge müssen vorn liegen"
    assert PL.log_wahrscheinlichkeiten(st, []) == []
