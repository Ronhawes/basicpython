import random
from itertools import combinations, groupby
from psycopg2.extras import RealDictCursor
from db import connection, run, fetch_all

LETTERS = "ABCD"

# crossover: group winners meet runners-up, same-group teams are on opposite halves
BRACKETS = {
    4: [("QF1", "A1", "B2"), ("QF2", "C1", "D2"), ("QF3", "B1", "A2"),
        ("QF4", "D1", "C2"), ("SF1", None, None), ("SF2", None, None),
        ("F", None, None)],
    2: [("SF1", "A1", "B2"), ("SF2", "B1", "A2"), ("F", None, None)],
}
NEXT = {"QF1": ("SF1", "team1_id"), "QF2": ("SF1", "team2_id"),
        "QF3": ("SF2", "team1_id"), "QF4": ("SF2", "team2_id"),
        "SF1": ("F", "team1_id"), "SF2": ("F", "team2_id")}


def _stage(slot):
    return "QF" if slot.startswith("QF") else "SF" if slot.startswith("SF") else "F"


def parse_score(score):
    """'6-4 3-6 10-8' -> (sets1, sets2, games1, games2)"""
    s1 = s2 = g1 = g2 = 0
    for part in (score or "").split():
        try:
            a, b = (int(x.split("(")[0]) for x in part.split("-"))
        except ValueError:
            continue
        g1 += a
        g2 += b
        if a > b:
            s1 += 1
        elif b > a:
            s2 += 1
    return s1, s2, g1, g2


def score_winner(score):
    """1 or 2 for the side that won (sets, then games); None if no clear winner."""
    s1, s2, g1, g2 = parse_score(score)
    if (s1, g1) > (s2, g2):
        return 1
    if (s2, g2) > (s1, g1):
        return 2
    return None


def make_draw(level_id, n_groups=4):
    """Snake-seeds the teams into groups, then creates the group matches
    and the empty knockout matches."""
    if n_groups not in BRACKETS:
        raise ValueError("n_groups must be 2 or 4")
    with connection() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT 1 FROM matches WHERE level_id=%s "
                        "AND status <> 'scheduled'", (level_id,))
            if cur.fetchone():
                raise RuntimeError("Matches already played, draw not changed")
            cur.execute("SELECT tournament_id FROM levels WHERE id=%s", (level_id,))
            tid = cur.fetchone()["tournament_id"]
            cur.execute("DELETE FROM matches WHERE level_id=%s", (level_id,))
            cur.execute("SELECT id, seed FROM teams WHERE level_id=%s", (level_id,))
            teams = cur.fetchall()
            if len(teams) < n_groups * 2:
                raise RuntimeError(f"Need at least {n_groups * 2} teams")

            random.shuffle(teams)  # unseeded teams stay random
            teams.sort(key=lambda t: (t["seed"] is None, t["seed"] or 0))

            groups = {L: [] for L in LETTERS[:n_groups]}
            for i, t in enumerate(teams):
                row, col = divmod(i, n_groups)
                if row % 2:
                    col = n_groups - 1 - col  # snake order
                g = LETTERS[col]
                groups[g].append(t["id"])
                cur.execute("UPDATE teams SET group_name=%s WHERE id=%s",
                            (g, t["id"]))

            for g, ids in groups.items():
                for a, b in combinations(ids, 2):  # round robin
                    cur.execute(
                        "INSERT INTO matches (tournament_id, level_id, stage, "
                        "group_name, team1_id, team2_id) "
                        "VALUES (%s,%s,'group',%s,%s,%s)", (tid, level_id, g, a, b))

            for slot, _, _ in BRACKETS[n_groups]:
                cur.execute(
                    "INSERT INTO matches (tournament_id, level_id, stage, slot) "
                    "VALUES (%s,%s,%s,%s)", (tid, level_id, _stage(slot), slot))


def _h2h_winner(a_id, b_id, done):
    for m in done:
        if {m["team1_id"], m["team2_id"]} == {a_id, b_id}:
            w = score_winner(m["score"])
            return {1: m["team1_id"], 2: m["team2_id"]}.get(w)
    return None


def _rank(rows, done):
    rows = sorted(rows, key=lambda r: -r["w"])
    out = []
    for _, grp in groupby(rows, key=lambda r: r["w"]):
        grp = list(grp)
        if len(grp) == 2:  # two pairs tied: head-to-head decides
            win = _h2h_winner(grp[0]["id"], grp[1]["id"], done)
            if win is not None:
                grp.sort(key=lambda r: r["id"] != win)
                out.extend(grp)
                continue
        grp.sort(key=lambda r: (-r["gd"], -r["gf"]))
        out.extend(grp)
    return out


def group_standings(level_id):
    """{'A': [rows, best first], ...}. Groups with played matches are calculated
    (wins, head-to-head, game difference, games won). Groups with only an imported
    table use that table as it was given."""
    teams = fetch_all(
        "SELECT id, player1, player2, group_name FROM teams "
        "WHERE level_id=%s AND group_name IS NOT NULL", (level_id,))
    done = fetch_all(
        "SELECT team1_id, team2_id, score, group_name FROM matches "
        "WHERE level_id=%s AND stage='group' AND status='finished'", (level_id,))
    imp = {r["team_id"]: r for r in fetch_all(
        "SELECT i.* FROM imported_standings i JOIN teams t ON t.id = i.team_id "
        "WHERE t.level_id=%s", (level_id,))}
    return standings_from(teams, done, imp)


def tournament_standings(tournament_id):
    """{level_id: group_standings(level_id)} for a whole tournament in 3 queries."""
    teams = fetch_all(
        "SELECT t.id, t.player1, t.player2, t.group_name, t.level_id FROM teams t "
        "JOIN levels l ON l.id = t.level_id "
        "WHERE l.tournament_id=%s AND t.group_name IS NOT NULL", (tournament_id,))
    done = fetch_all(
        "SELECT team1_id, team2_id, score, group_name, level_id FROM matches "
        "WHERE tournament_id=%s AND stage='group' AND status='finished'",
        (tournament_id,))
    imp = {r["team_id"]: r for r in fetch_all(
        "SELECT i.* FROM imported_standings i JOIN teams t ON t.id = i.team_id "
        "JOIN levels l ON l.id = t.level_id WHERE l.tournament_id=%s",
        (tournament_id,))}
    out = {}
    for lid in {t["level_id"] for t in teams}:
        out[lid] = standings_from([t for t in teams if t["level_id"] == lid],
                                  [m for m in done if m["level_id"] == lid], imp)
    return out


def standings_from(teams, done, imp):
    """Builds the group tables from already-fetched rows."""
    table = {t["id"]: {"id": t["id"], "group": t["group_name"],
                       "team": f'{t["player1"]} / {t["player2"]}',
                       "p": 0, "w": 0, "l": 0, "gf": 0, "ga": 0}
             for t in teams}
    for m in done:
        s1, s2, g1, g2 = parse_score(m["score"])
        a, b = table[m["team1_id"]], table[m["team2_id"]]
        a["p"] += 1; b["p"] += 1
        a["gf"] += g1; a["ga"] += g2
        b["gf"] += g2; b["ga"] += g1
        w = score_winner(m["score"])
        if w == 1:
            a["w"] += 1; b["l"] += 1
        elif w == 2:
            b["w"] += 1; a["l"] += 1

    by_group = {}
    for r in table.values():
        r["gd"] = r["gf"] - r["ga"]
        by_group.setdefault(r["group"], []).append(r)

    result = {}
    for g in sorted(by_group):
        rows = by_group[g]
        if not any(r["p"] for r in rows) and all(r["id"] in imp for r in rows):
            out = []
            for r in sorted(rows, key=lambda r: imp[r["id"]]["pos"]):
                i = imp[r["id"]]
                r.update(p=i["p"], w=i["w"], l=i["l"], gf=i["gf"], ga=i["ga"],
                         gd=i["gf"] - i["ga"], q=i["qualified"], imported=True)
                out.append(r)
            result[g] = out
        else:
            ranked = _rank(rows, [m for m in done if m["group_name"] == g])
            for idx, r in enumerate(ranked):
                r["q"] = idx < 2
            result[g] = ranked
    return result


def fill_knockouts(level_id):
    st = group_standings(level_id)
    if any(len(rows) < 2 for rows in st.values()):
        return  # every group needs a winner and a runner-up
    for slot, a, b in BRACKETS.get(len(st), []):
        if not a:
            continue
        ids = [st[x[0]][int(x[1]) - 1]["id"] for x in (a, b)]
        run("UPDATE matches SET team1_id=%s, team2_id=%s "
            "WHERE level_id=%s AND slot=%s", (ids[0], ids[1], level_id, slot))


def finish_match(match_id, score):
    """Saves the score. When the last group match ends, the knockouts are
    filled in. When a knockout match ends, the winner moves to the next round."""
    rows = fetch_all("SELECT * FROM matches WHERE id=%s", (match_id,))
    if not rows:
        raise ValueError(f"No match with id {match_id}")
    m = rows[0]
    w = score_winner(score)
    if w is None:
        raise ValueError(f"Score {score!r} has no clear winner")
    run("UPDATE matches SET score=%s, status='finished' WHERE id=%s",
        (score, match_id))

    if m["stage"] == "group":
        left = fetch_all("SELECT 1 FROM matches WHERE level_id=%s "
                         "AND stage='group' AND status <> 'finished'",
                         (m["level_id"],))
        if not left:
            fill_knockouts(m["level_id"])
        return

    winner = m["team1_id"] if w == 1 else m["team2_id"]
    nxt = NEXT.get(m["slot"])
    if nxt:
        slot, col = nxt
        run(f"UPDATE matches SET {col}=%s WHERE level_id=%s AND slot=%s",
            (winner, m["level_id"], slot))