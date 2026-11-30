"""Referenz für die Zugmerkmale aus `pf_plausibel`, unabhängig mit python-chess gerechnet (nur für Tests). Aus diesem Stand stammen die gelernten Gewichte."""
import chess

WERT = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 100}


def _angreifer(board, farbe, feld, belegt):
    return board.attackers_mask(farbe, feld, belegt) & belegt


def _tausch(board, von, nach, figur_typ, geschlagen_wert, farbe):
    gewinn = [geschlagen_wert]
    belegt = board.occupied & ~chess.BB_SQUARES[von] | chess.BB_SQUARES[nach]
    auf_feld = WERT[figur_typ]
    seite = not farbe
    for _ in range(32):
        maske = _angreifer(board, seite, nach, belegt) & ~chess.BB_SQUARES[nach]
        if not maske:
            break
        feld = min(chess.scan_forward(maske), key=lambda f: WERT[board.piece_type_at(f)])
        typ = board.piece_type_at(feld)
        if typ == chess.KING and _angreifer(board, not seite, nach, belegt & ~chess.BB_SQUARES[feld]) & ~chess.BB_SQUARES[nach]:
            break
        gewinn.append(auf_feld - gewinn[-1])
        auf_feld = WERT[typ]
        belegt &= ~chess.BB_SQUARES[feld]
        seite = not seite
    for i in range(len(gewinn) - 1, 0, -1):
        gewinn[i - 1] = -max(-gewinn[i - 1], gewinn[i])
    return gewinn[0]


def _haengend(board, farbe, ausser=None):
    best = 0
    belegt = board.occupied
    gegner = not farbe
    for f in chess.scan_forward(board.occupied_co[farbe] & ~board.kings):
        if f == ausser:
            continue
        maske = _angreifer(board, gegner, f, belegt)
        if not maske:
            continue
        w = WERT[board.piece_type_at(f)]
        if not _angreifer(board, farbe, f, belegt):
            best = max(best, w)
        else:
            billigste = min(WERT[board.piece_type_at(a)] for a in chess.scan_forward(maske))
            if billigste < w:
                best = max(best, w - billigste)
    return best


_START = {}
N_MERKMALE = 0
for _name, _n in (("figur", 6), ("schlaegt", 6), ("tausch", 14), ("ziel_angegriffen", 6), ("ziel_billiger", 6), ("flieht", 6), ("droht", 2), ("laesst_haengen", 4),
                  ("rettet_andere", 1), ("schach", 3), ("rochade", 3), ("rochaderecht", 1), ("umwandlung", 2), ("wiedernehmen", 1), ("ziel_feld", 384), ("start_feld", 384),
                  ("gleiche_figur", 2), ("abstand_gegner", 4), ("eroeffnung", 5)):
    _START[_name] = N_MERKMALE
    N_MERKMALE += _n


def _stufe_tausch(t):
    return 0 if t <= -5 else 1 if t <= -3 else 2 if t < 0 else 3 if t == 0 else 4 if t <= 2 else 5 if t <= 4 else 6


def merkmale(board, letzter, davor):
    """{UCI: sortierte Merkmalsnummern} aller legalen Züge. `letzter` = letzter Zug des Gegners (chess.Move oder None), `davor` = eigener Zug davor."""
    ich = board.turn
    vorher_haengt = _haengend(board, ich)
    alle = {}
    for z in list(board.legal_moves):
        typ = board.piece_type_at(z.from_square)
        opfer = chess.PAWN if board.is_en_passant(z) else board.piece_type_at(z.to_square)
        a = [_START["figur"] + typ - 1]
        if opfer:
            a.append(_START["schlaegt"] + opfer - 1)
        t = _tausch(board, z.from_square, z.to_square, z.promotion or typ, WERT[opfer] if opfer else 0, ich)
        a.append(_START["tausch"] + _stufe_tausch(t) + (7 if opfer else 0))
        angegriffen_vorher = bool(board.attackers_mask(not ich, z.from_square))
        rochade = board.is_castling(z)
        verliert_recht = typ in (chess.KING, chess.ROOK) and not rochade and bool(board.castling_rights & (chess.BB_RANK_1 if ich else chess.BB_RANK_8))
        board.push(z)
        ang = board.attackers_mask(not ich, z.to_square)
        if ang:
            if not board.attackers_mask(ich, z.to_square):
                a.append(_START["ziel_angegriffen"] + typ - 1)
            if typ != chess.KING and min(WERT[board.piece_type_at(f)] for f in chess.scan_forward(ang)) < WERT[z.promotion or typ]:
                a.append(_START["ziel_billiger"] + typ - 1)
        elif angegriffen_vorher:
            a.append(_START["flieht"] + typ - 1)
        ziele = board.attacks_mask(z.to_square) & board.occupied_co[not ich]
        if ziele:
            if any(WERT[board.piece_type_at(f)] > WERT[z.promotion or typ] and board.piece_type_at(f) != chess.KING for f in chess.scan_forward(ziele)):
                a.append(_START["droht"])
            if any(board.piece_type_at(f) != chess.KING and not board.attackers_mask(not ich, f) for f in chess.scan_forward(ziele)):
                a.append(_START["droht"] + 1)
        danach = _haengend(board, ich, ausser=z.to_square)
        if danach > vorher_haengt:
            a.append(_START["laesst_haengen"] + (0 if danach <= 1 else 1 if danach <= 3 else 2 if danach <= 5 else 3))
        elif danach < vorher_haengt:
            a.append(_START["rettet_andere"])
        if board.is_check():
            if board.is_checkmate():
                a.append(_START["schach"] + 2)
            else:
                a.append(_START["schach"] + (0 if not ang else 1))
        board.pop()
        if rochade:
            a.append(_START["rochade"] + (0 if chess.square_file(z.to_square) > 4 else 1))
        if verliert_recht:
            a.append(_START["rochaderecht"])
        if z.promotion:
            a.append(_START["umwandlung"] + (0 if z.promotion == chess.QUEEN else 1))
        if letzter is not None:
            if opfer and z.to_square == letzter.to_square:
                a.append(_START["wiedernehmen"])
            a.append(_START["abstand_gegner"] + min(3, chess.square_distance(z.to_square, letzter.to_square)))
        n, v = (z.to_square, z.from_square) if ich else (chess.square_mirror(z.to_square), chess.square_mirror(z.from_square))
        a.append(_START["ziel_feld"] + (typ - 1) * 64 + n)
        a.append(_START["start_feld"] + (typ - 1) * 64 + v)
        if davor is not None and z.from_square == davor.to_square:
            a.append(_START["gleiche_figur"] + (1 if z.to_square == davor.from_square else 0))
        if board.fullmove_number <= 10:
            grund = chess.BB_RANK_1 if ich else chess.BB_RANK_8
            if typ in (chess.KNIGHT, chess.BISHOP) and chess.BB_SQUARES[z.from_square] & grund:
                a.append(_START["eroeffnung"])
            if typ == chess.QUEEN:
                a.append(_START["eroeffnung"] + 1)
            if typ == chess.PAWN and chess.square_file(z.to_square) in (3, 4):
                a.append(_START["eroeffnung"] + 2)
            if typ == chess.PAWN and chess.square_file(z.to_square) in (0, 7):
                a.append(_START["eroeffnung"] + 3)
            if davor is not None and z.from_square == davor.to_square:
                a.append(_START["eroeffnung"] + 4)
        alle[z.uci()] = sorted(a)
    return alle
