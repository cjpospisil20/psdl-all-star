"""Verification suite. Run before publishing: python3 scraper/verify.py

These assertions encode the rules that were hard to get right, and the two bugs that were
actually found and fixed during development. They exist to stop those bugs coming back.
"""
import collections, json, pathlib, re, sys
from decimal import Decimal, ROUND_DOWN, ROUND_HALF_UP

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import allstar, events, players


def _slug(text):
    return re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")

# The validated baseline. These totals were hand-checked against the rulebook for the 15
# matches of week 1, so they are a permanent regression guard on the scoring rules.
#
# The baseline is scoped to those 15 match IDs rather than to the whole season. Checking
# season-wide totals would have meant this suite failing every time a new week was archived
# -- and since the CI deploy is gated on it, a correct new week would have blocked the site.
WEEK1_MATCHES = {
    "6aa9d2dca9fb98f7d1de1b4f", "6aa9d7aea9fb98f7d1de299e", "6aa9d811a9fb98f7d1de2b0c",
    "6aa9d839a9fb98f7d1de2bb4", "6aa9d8a7a9fb98f7d1de2d45", "6aa9d96ba9fb98f7d1de3043",
    "6aa9d9aea9fb98f7d1de3129", "6aa9d9cca9fb98f7d1de319c", "6aa9da0ba9fb98f7d1de32be",
    "6aa9da46a9fb98f7d1de338e", "6aa9db0ea9fb98f7d1de36a4", "6aa9db7da9fb98f7d1de3838",
    "6aa9dc1da9fb98f7d1de3a6c", "6aa9de73a9fb98f7d1de436b", "6aa9e1ada9fb98f7d1de506b",
}
#
# EVERY expected value below must be scoped to those 15 matches. "top" is the week-1 leader and
# his week-1 total: a spot-check that one player's chips still decompose to the points shown
# above them. It was once asserted against his SEASON total, which grew with every new week and
# so blocked the deploy from 2026-09-21 to 2026-10-02.
EXPECTED_WEEK1 = {"players": 104, "points": 20326, "busts": 437, "top": ("Tom Lettieri", 835)}

failures = []


def check(name, condition, detail=""):
    print(f"  {'PASS' if condition else 'FAIL'}  {name}{'  -- ' + detail if detail and not condition else ''}")
    if not condition:
        failures.append(name)


def _busts_by_match(season):
    """Busts per match, so the week 1 baseline stays measurable as later weeks arrive."""
    out = {}
    for props in season["recaps"]:
        _hits, busts = allstar.score_match(props)
        out[props["matchInfo"]["id"]] = sum(busts.values())
    return out


# The season the week-1 baseline belongs to: Tuesday's Fall 2026 (ParkSDL). Pinned by id, so a new
# season becoming current can never make the baseline look missing.
BASELINE_SEASON = 25174


def check_baseline(season):
    hits = season["hits"]
    print("\n1. The hand-checked week 1 baseline still reproduces")
    archived = {m["id"] for m in season["matches"]}
    if not WEEK1_MATCHES <= archived:
        check("week 1 matches present", False,
              f"{len(WEEK1_MATCHES - archived)} of the baseline matches are not archived")
    else:
        w1 = [h for h in hits if h["match_id"] in WEEK1_MATCHES]
        w1_players = {h["player"] for h in w1}
        w1_busts = sum(c for mid, c in _busts_by_match(season).items() if mid in WEEK1_MATCHES)
        check("104 scoring players", len(w1_players) == EXPECTED_WEEK1["players"],
              f"got {len(w1_players)}")
        check("20,326 points", sum(h["points"] for h in w1) == EXPECTED_WEEK1["points"],
              f"got {sum(h['points'] for h in w1):,}")
        check("437 busts excluded", w1_busts == EXPECTED_WEEK1["busts"], f"got {w1_busts}")
        top_player, top_points = EXPECTED_WEEK1["top"]
        got = sum(h["points"] for h in w1 if h["player"] == top_player)
        check(f"{top_player}'s week 1 hits sum to {top_points}", got == top_points, f"got {got}")


def check_season(season):
    """Sections 1b-11, for one season. Every season in the archive gets all of them."""
    hits   = season["hits"]
    table  = players.division_table(hits, season["legs_by_player"])
    rows   = [r for rs in table.values() for r in rs]

    print(f"\n1b. Season to date: {len(rows)} players, "
          f"{sum(r['points'] for r in rows):,} points across "
          f"{len({h['match_id'] for h in hits})} matches")

    print("\n2. Every player's hits sum to their displayed total")
    by_player = collections.defaultdict(int)
    for h in hits:
        by_player[h["player"]] += h["points"]
    mismatched = [r["player"] for r in rows if by_player[r["player"]] != r["points"]]
    check(f"all {len(rows)} decompositions sum", not mismatched, f"{len(mismatched)} mismatched")

    print("\n3. Team mapping is complete and unambiguous")
    ambiguous = players.ambiguous_teams(season["sided_recaps"])
    check("no player on two teams", not ambiguous,
          f"{len(ambiguous)} players, e.g. {sorted(ambiguous)[:3]}")
    teamless = [r["player"] for r in rows if not r["team"]]
    check("every scoring player has a team", not teamless,
          f"{len(teamless)} without: {teamless[:3]}")
    known = players.standings_teams(season["standings"])
    unknown = {r["team"] for r in rows} - known
    check("all team names appear in standings", not unknown, str(sorted(unknown)))

    print("\n4. Scoring rules hold")
    # A bust must never produce a hit; DartConnect labels them explicitly.
    busted = [h for h in hits if h.get("detail") == "BUST"]
    check("no hit scored from a bust", not busted)
    # S90 applies to the side that gets ON, never a doubles partner's first turn.
    s90 = [h for h in hits if h["display"] == "S90"]
    check("S90 only in double-in games", all("Doubles" in h["segment"] or "Triples" in h["segment"]
                                             for h in s90), f"{len(s90)} S90 hits")
    # 180s and 171+ are labels on a 95+ hit -- they must never add points of their own.
    for h in hits:
        if h["display"] in ("180", "171+"):
            check(f"{h['display']} by {h['player']} scores its face value",
                  h["points"] == h["turn_value"], f"{h['points']} vs {h['turn_value']}")
    # Cricket values must come from the rulebook table.
    bad = [h for h in hits if h["code"].startswith("R")
           and h["points"] != allstar.PTS_ROUND.get(int(h["code"][1:]))]
    check("cricket round values match the rulebook", not bad, f"{len(bad)} wrong")

    print("\n5. Traceability")
    check("every hit links to its recap", all(h["recap"].startswith("https://recap.dartconnect.com/")
                                              for h in hits))
    check("every hit names its game and segment", all(h["game"] and h["segment"] for h in hits))

    print("\n6. Slug collisions")
    player_slugs = {}
    collisions = []
    for r in rows:
        s = _slug(r["player"])
        if s in player_slugs and player_slugs[s] != r["player"]:
            collisions.append(f"{r['player']!r} and {player_slugs[s]!r} -> {s}")
        player_slugs[s] = r["player"]
    check(f"all {len(player_slugs)} player slugs are unique", not collisions,
          f"{len(collisions)} collision(s): {collisions[:3]}")
    # Within one season, two names that are one players.identity() would be one person twice
    # (or two people the site cannot tell apart) -- never something to merge silently. Everyone
    # who threw, not only the scorers: a player's pages cover every season they threw a dart in
    # (2026-11-16), and build.plan_sections refuses to guess.
    same = collections.defaultdict(set)
    for name in season["legs_by_player"]:
        same[players.identity(name)].add(name)
    twice = sorted(str(sorted(n)) for n in same.values() if len(n) > 1)
    check(f"no two names among the {len(season['legs_by_player'])} who threw this season are one "
          "player", not twice, str(twice[:3]))
    team_slugs = {}
    team_collisions = []
    for r in rows:
        if not r["team"]:
            continue
        s = _slug(r["team"])
        if s in team_slugs and team_slugs[s] != r["team"]:
            team_collisions.append(f"{r['team']!r} and {team_slugs[s]!r} -> {s}")
        team_slugs[s] = r["team"]
    check(f"all {len(team_slugs)} team slugs are unique", not team_collisions,
          f"{len(team_collisions)} collision(s): {team_collisions[:3]}")

    print("\n7. Data completeness")
    check("no missing recap files", not season["missing"], str(season["missing"][:2]))
    # A forfeit is entered in DartConnect as an 11-0 match with no games. It scores nothing here:
    # forfeit all stars are credited by hand at season's end (Rulebook F.3). Listed so a
    # commissioner can see which matches need that credit.
    recap_of = {p["matchInfo"]["id"]: p for p in season["recaps"]}
    for m in season["matches"]:
        if not any(allstar.games(recap_of[m["id"]])):
            print(f"  NOTE  {m['date']} {m['division']}: {m['home']} v {m['away']} has no games "
                  f"on DartConnect (a forfeit?) -- no all stars can be derived from it")

    print("\n8. Awards hold their definitions")
    import awards as awards_mod
    award_data = awards_mod.compute_all(hits, table)

    club = award_data["171-plus"]
    expected_171 = [h for h in hits if h["display"] in ("171+", "180")]
    check("171+ club equals hits with display 171+/180",
          len(club) == len(expected_171),
          f"club has {len(club)}, hits have {len(expected_171)}")

    # The R9 Club was R8+ until 2026-11-11; the owner narrowed it, and the feed with it.
    r9 = award_data["r9"]
    expected_r9 = [h for h in hits if h["code"] == "R9"]
    check("R9 Club equals the R9 hits -- no R8",
          len(r9) == len(expected_r9) and all(h["code"] == "R9" for h in r9),
          f"club has {len(r9)} {sorted({h['code'] for h in r9})}, hits have {len(expected_r9)}")

    fish = award_data["big-fish"]
    bad_fish = [h for h in fish if h["code"] != "F90" or h["turn_value"] != 170]
    check("every Big Fish entry is an F90 of exactly 170", not bad_fish,
          f"{len(bad_fish)} wrong")

    for key in ("largest-checkout", "largest-checkin"):
        lb = award_data[key]
        if not lb:
            continue
        check(f"{key} has one row per player",
              len(lb) == len({h["player"] for h in lb}),
              "duplicate players")
        check(f"{key} is sorted descending",
              all(lb[i]["turn_value"] >= lb[i + 1]["turn_value"] for i in range(len(lb) - 1)))
        check(f"{key} rank 1 equals the maximum",
              lb[0]["rank"] == 1)
        for i in range(1, len(lb)):
            if lb[i]["turn_value"] == lb[i - 1]["turn_value"]:
                check(f"{key} ties share a rank at position {i}",
                      lb[i]["rank"] == lb[i - 1]["rank"])

    leaders = award_data["points-leader"]
    for division, div_rows in leaders.items():
        if div_rows:
            check(f"points leader in {division} is rank 1",
                  div_rows[0]["rank"] == 1,
                  f"rank is {div_rows[0]['rank']}")

    print("\n9. The ALL board's league table -- the one league-wide ranking")
    league = players.league_table(table)
    check(f"holds all {len(rows)} scoring players exactly once",
          sorted(r["player"] for r in league) == sorted(r["player"] for r in rows),
          f"{len(league)} rows for {len(rows)} players")
    check("runs highest points first",
          all(league[i]["points"] >= league[i + 1]["points"] for i in range(len(league) - 1)))
    check("is numbered 1..N", [r["league_rank"] for r in league] == list(range(1, len(league) + 1)))
    division_rank = {r["player"]: r["rank"] for r in rows}
    check("leaves every division rank as it was",
          all(r["rank"] == division_rank[r["player"]] for r in league)
          and not any("league_rank" in r for r in rows),
          "league_table renumbered or mutated the division table")


    print("\n10. The schedule -- fixtures still to play, from DartConnect's lineups feed")
    timezone = season["standings"]["leagueInfo"].get("timezone")
    check("the league plays on New York time, as the live window assumes",
          timezone == "America/New_York", repr(timezone))

    nights = season["fixtures"]
    known = set(events.divisions(season))
    competitors = set(players.canonical_teams(season["standings"]).values())
    dates = [n["date"] for n in nights]
    # app.js gilds tonight in place, which only works if tonight is the first night.
    check("match nights run in date order, one entry per night",
          dates == sorted(set(dates)), str(dates))
    wrong = []
    for night in nights:
        for f in night["fixtures"]:
            teams = [f["bye"]] if "bye" in f else [f["home"], f["away"]]
            if f["division"] not in known or not set(teams) <= competitors \
                    or len(set(teams)) != len(teams):
                wrong.append(f"{night['date']} {f}")
    check("every fixture is in a standings division, between standings teams",
          not wrong, str(wrong[:2]))

    print("\n11. Nights played (GP), legs played (PPL), and playoff eligibility")
    check("the rulebook's examples hold: 10 nights need 4, 14 need 6, 15 need 7",
          [players.playoff_minimum(n) for n in (10, 14, 15)] == [4, 6, 7])
    played = season["nights_by_player"]
    unplayed = sorted(p for p in season["teams"] if not played.get(p))
    check(f"all {len(season['teams'])} rostered players have played at least one night",
          not unplayed, str(unplayed[:3]))
    # What catches GP regressing to each leg's opener: in doubles and triples the partners
    # alternate, and 14 scorers hit an all star on a night they never opened a leg.
    missed = sorted(p for p, dates in season["hit_nights_by_player"].items()
                    if not dates <= played.get(p, set()))
    check("every night with an all star hit counts as a night played", not missed,
          str(missed[:3]))
    team_nights = collections.defaultdict(set)
    for m in season["matches"]:
        for team in m["teams"].values():
            team_nights[team].add(m["date"])
    stray = sorted(p for p, dates in played.items()
                   if not dates <= team_nights[season["teams"].get(p)])
    check("nobody is credited with a night their team did not play", not stray, str(stray[:3]))
    # Legs played: what PPL, points per leg, divides by (players.legs_played).
    legs = season["legs_by_player"]
    legless = sorted(r["player"] for r in rows if r["ppl"] is None)
    check(f"all {len(rows)} scorers have played at least one leg, so every PPL is defined",
          not legless, str(legless[:3]))
    short = sorted(p for p, dates in played.items() if legs.get(p, 0) < len(dates))
    check("nobody has played fewer legs than nights", not short, str(short[:3]))
    # What catches legs regressing to each leg's opener, as the check above does for nights: a
    # doubles partner who hit an all star in a leg they never opened. DartConnect's set and game
    # numbers repeat in two archived matches (players.legs_played), which can only make the legs
    # counted here fewer -- so this check can pass too easily, but never fail falsely.
    hit_legs = collections.defaultdict(set)
    for h in hits:
        hit_legs[h["player"]].add((h["match_id"], h["set_index"], h["game_number"]))
    over = sorted(p for p, ids in hit_legs.items() if len(ids) > legs.get(p, 0))
    check("nobody hit an all star in more legs than they are credited with", not over,
          str(over[:3]))
    lengths = season["season_nights"]
    if lengths:
        # A typo'd division would silently drop its check marks.
        check("the season length names exactly the standings divisions",
              set(lengths) == set(events.divisions(season)), str(sorted(lengths)))
        check("every season length is a whole number of nights",
              all(isinstance(n, int) and n > 0 for n in lengths.values()), str(lengths))
    elif season["current"]:
        print("  NOTE  no season length in players.SEASON_NIGHTS for this season -- team pages "
              "show GP without playoff check marks")

    check_every_leg(season)


def _as_printed(exact, printed):
    """Whether `printed`, a figure as DartConnect prints it ("2.1", "1.31", "45.38"), is `exact`
    (a Decimal) as DartConnect rounds. It is not consistent: some figures are rounded half-up,
    some truncated, and some rounded to two places first and then to the one it prints."""
    printed = str(printed)
    step = Decimal(1).scaleb(-(len(printed.split(".")[1]) if "." in printed else 0))
    shown = set()
    for first in (None, ROUND_HALF_UP, ROUND_DOWN):
        value = exact if first is None else exact.quantize(Decimal("0.01"), rounding=first)
        for last in (ROUND_HALF_UP, ROUND_DOWN):
            shown.add(value.quantize(step, rounding=last))
    return Decimal(printed) in shown


def check_every_leg(season):
    """Section 11b: the player pages' averages and records count every leg -- singles, doubles and
    triples -- with each turn credited to whoever threw it (owner, 2026-11-16;
    players.turns_thrown). These checks are what make that honest: the turns of a side add up to
    the side, the marks are counted as DartConnect counts them, the record and PPL count the same
    legs, and a team's players add up to the averages DartConnect shows on Standings."""
    print("\n11b. Averages and records -- every leg, each turn credited to whoever threw it")
    sums = players.form_sums(season["recaps"])
    legs = season["legs_by_player"]

    # The record and PPL count the same legs, so a player's W-L can never disagree with the legs
    # their PPL divides by.
    off = sorted(p for p in set(legs) | set(sums)
                 if sum(c["legs"] for c in sums.get(p, {}).values()) != legs.get(p, 0))
    over = sorted(p for p, by_format in sums.items()
                  for c in by_format.values() if c["wins"] > c["legs"])
    check(f"all {len(legs)} players' legs, format by format, add up to the legs PPL divides by",
          not off and not over, f"{off[:3]} {over[:3]}")

    # What each team's players are credited with, against the team's own sides, leg by leg. This
    # is what fails if a doubles partner is credited the side's darts and points instead of their
    # own turns. The -SHORT- marker is no player, but DartConnect counts its SKIP turns as darts.
    side, short = collections.defaultdict(collections.Counter), collections.defaultdict(collections.Counter)
    won, played = collections.Counter(), collections.Counter()
    flags = flagged = 0
    mpr_sides, mpr_off = 0, []
    for props, sides in season["sided_recaps"]:
        for g in allstar.games(props):
            for i, s in enumerate(("home", "away")):
                played[sides.get(s)] += 1
                won[sides.get(s)] += int(g.get("winner_index") == i)
            if not g["turns"]:
                continue
            game = "01" if g["score_type"] == "P" else "cricket"
            for s in ("home", "away"):
                side[sides.get(s)][f"{game} darts"] += players._darts_thrown(g, s, g["turns"])
                if game == "01":
                    side[sides.get(s)]["01 points"] += sum(
                        t[s]["turn_score"] for t in g["turns"]
                        if isinstance(t[s].get("turn_score"), int) and t[s].get("color") != "BUST")
            marks, darts = collections.Counter(), collections.Counter()
            for t in players.turns_thrown(g):
                if t["name"] in players.SENTINEL_PLAYERS:
                    short[sides.get(t["side"])][f"{game} darts"] += t["darts"]
                    short[sides.get(t["side"])]["01 points"] += t.get("points", 0)
                if game == "cricket":
                    marks[t["side"]] += t["marks"]
                    darts[t["side"]] += t["darts"]
                    found = re.fullmatch(r"(\d+)M", str(t["notable"] or ""))
                    if found:
                        flagged += 1
                        flags += int(found.group(1)) == t["marks"]
            for s in ("home", "away"):
                printed = g[s].get("mpr")
                if game != "cricket" or printed in (None, "") or not darts[s]:
                    continue
                mpr_sides += 1
                if not _as_printed(Decimal(marks[s] * 3) / Decimal(darts[s]), printed):
                    mpr_off.append(f"{props['matchInfo']['id']} set {g.get('set_index')} {s}: "
                                   f"DartConnect {printed}, counted {marks[s] * 3 / darts[s]:.2f}")

    credited = collections.defaultdict(collections.Counter)
    for name, by_format in sums.items():
        team = season["teams"].get(name)
        for (_size, game), c in by_format.items():
            if game == "01":
                credited[team]["01 darts"] += c["darts"]
                credited[team]["01 points"] += c["points"]
            else:
                credited[team]["cricket darts"] += c["marks_darts"]
                credited[team]["marks"] += c["marks"]
    split = sorted(str(team) for team, totals in side.items()
                   if any(credited[team][k] + short[team][k] != totals[k] for k in totals))
    check(f"all {len(side)} teams: the darts and points credited to their players, turn by turn, "
          "add up to the team's own sides, leg by leg", not split, str(split[:3]))

    # DartConnect's own counts of the marks that counted: its flag on a big turn ("5M"), and its
    # marks per round for each side of each leg. One leg in the archive has an MPR of 0.00 with
    # marks on the board; a stray like that is a NOTE, but more than 1% disagreeing would mean the
    # counting itself is wrong (the order of throwing, say).
    check(f"all {flagged:,} turns DartConnect flags as 5+ marks have that many counted marks",
          flags == flagged, f"{flagged - flags} differ")
    for note in mpr_off:
        print(f"  NOTE  MPR differs from DartConnect's: {note}")
    check(f"{mpr_sides - len(mpr_off):,} of {mpr_sides:,} cricket sides' marks per round match "
          "DartConnect's", mpr_sides and len(mpr_off) <= mpr_sides / 100,
          f"{len(mpr_off)} differ, e.g. {mpr_off[:2]}")

    # A leg is won by one side, DartConnect's winner_index -- the result the record shows. Every
    # team's legs from the recaps must fit inside its standings: DartConnect sometimes awards a
    # leg that has no game recorded, and that can only leave the recaps short.
    beyond, awarded = [], []
    for c in season["standings"]["competitors"]:
        team = players.clean_team(c["team_name"])
        if won[team] > c["leg_wins"] or played[team] - won[team] > c["leg_count"] - c["leg_wins"]:
            beyond.append(f"{team}: {won[team]}-{played[team] - won[team]}")
        elif (won[team], played[team]) != (c["leg_wins"], c["leg_count"]):
            awarded.append(f"{team} {c['leg_wins'] - won[team]}-"
                           f"{c['leg_count'] - c['leg_wins'] - (played[team] - won[team])}")
    check("no team has won or lost more legs in the recaps than its standings say",
          not beyond, str(beyond[:3]))
    if awarded:
        print(f"  NOTE  legs on standings with no game in the recaps (won-lost): {', '.join(awarded)}")

    # The team averages DartConnect shows on Standings count every leg too, so a team's players,
    # added up, should give them -- the team page says so. Rounding and DartConnect's own oddities
    # leave a few '01 figures a little off; only a gross difference fails.
    #
    # DartConnect's averages count every match it has started, and the site holds the turns of
    # every played match -- closed ones archived, unclosed ones ('A') from their open/ copy
    # (2026-12-24). Before that copy existed, one unclosed match put Boats & Hoes' '01 0.6 off and
    # blocked the 2026-11-19 and 2026-11-24 deploys. A team is set aside only while DartConnect
    # counts legs the site cannot hold: a match still being played (_live_matches), or one with
    # no copy yet (_not_loaded) -- a failed fetch, picked up by the next run.
    unarchived = _live_matches(season)[1] | _not_loaded(season)[1]
    exact, wide, teams, aside = 0, [], 0, []
    for c in season["standings"]["competitors"]:
        team = players.clean_team(c["team_name"])
        darts01 = credited[team]["01 darts"] + short[team]["01 darts"]
        darts_crk = credited[team]["cricket darts"] + short[team]["cricket darts"]
        if not darts01 or not darts_crk or c.get("ppr") in (None, "") or c.get("mpr") in (None, ""):
            continue
        if c["id"] in unarchived:
            aside.append(team)
            continue
        teams += 1
        three = Decimal(credited[team]["01 points"] * 3) / Decimal(darts01)
        mpr = Decimal(credited[team]["marks"] * 3) / Decimal(darts_crk)
        exact += _as_printed(three, c["ppr"]) and _as_printed(mpr, c["mpr"])
        if abs(three - Decimal(str(c["ppr"]))) > Decimal("0.5") \
                or abs(mpr - Decimal(str(c["mpr"]))) > Decimal("0.05"):
            wide.append(f"{team}: '01 {three:.2f} v {c['ppr']}, CRK {mpr:.2f} v {c['mpr']}")
    if aside:
        print(f"  NOTE  set aside from the team averages, which count a match whose turns the "
              f"site does not hold yet: {', '.join(aside)}")
    print(f"  NOTE  {exact} of {teams} teams' players add up exactly to DartConnect's '01 and CRK")
    check(f"all {teams} teams' players add up to DartConnect's team averages, near enough",
          not wide, str(wide[:3]))


# Every game format the rules engine knows how to score. A new one (a 301, say) would be scored as
# whatever it superficially resembles, so it must stop the build until someone looks.
KNOWN_FORMATS = {("P", "501 SIDO"), ("P", "501 DIDO"), ("P", "701 DIDO"), ("M", "Cricket")}


def check_both_nights(seasons):
    """Section 13: Awards are per night (owner, 2026-11-12), and the Feed is correct."""
    print("\n13. Awards and the Feed, per night")
    import awards as awards_mod, feed as feed_mod
    leagues = [s for s in seasons if s["current"]]
    check("both nights have a current season",
          sorted(s["night"] for s in leagues) == sorted(n for _l, n in events.fetch.LEAGUES),
          str([s["key"] for s in leagues]))
    all_hits = [h for s in leagues for h in s["hits"]]
    check("every current hit names its night",
          all(h.get("night") in ("Monday", "Tuesday") for h in all_hits))

    for season in leagues:
        data = awards_mod.compute_all(season["hits"], {})
        night = season["night"]
        for key, code in (("largest-checkout", "F90"), ("largest-checkin", "S90")):
            rows = data[key]
            who = [players.identity(h["player"]) for h in rows]
            check(f"{night} {key}: one row per player, highest first",
                  len(who) == len(set(who))
                  and all(rows[i]["turn_value"] >= rows[i + 1]["turn_value"]
                          for i in range(len(rows) - 1)),
                  f"{len(rows)} rows, {len(set(who))} players")
            best = max((h["turn_value"] for h in season["hits"] if h["code"] == code),
                       default=None)
            check(f"{night} {key}: rank 1 is that night's best",
                  not rows or (rows[0]["rank"] == 1 and rows[0]["turn_value"] == best),
                  f"{rows[0]['turn_value'] if rows else None} v {best}")
        expected = [h for h in season["hits"] if h["display"] in ("171+", "180")]
        check(f"{night} 171+ Club equals that night's hits",
              len(data["171-plus"]) == len(expected),
              f"{len(data['171-plus'])} v {len(expected)}")
        check(f"{night} R9 Club equals that night's R9 hits, no R8",
              len(data["r9"]) == sum(1 for h in season["hits"] if h["code"] == "R9")
              and all(h["code"] == "R9" for h in data["r9"]))

    feed_events = feed_mod.generate_events(leagues)
    check(f"all {len(feed_events)} Feed cards name their night",
          feed_events and all(e["night"] in ("Monday", "Tuesday") for e in feed_events))
    cards = [e["hit"]["code"] for e in feed_events
             if e["hit"] and e["hit"]["code"] in ("R8", "R9")]
    check("the Feed posts every R9 of both nights and no R8",
          cards.count("R9") == sum(1 for h in all_hits if h["code"] == "R9")
          and "R8" not in cards,
          f"{cards.count('R9')} R9 and {cards.count('R8')} R8 cards")
    dates = [e["date"] for e in feed_events]
    check("the Feed runs newest night first", dates == sorted(dates, reverse=True))
    for season in leagues:
        night = season["night"]
        data = awards_mod.compute_all(season["hits"], {})
        night_events = [e for e in feed_events if e["night"] == night]
        for kind, key in (("checkin", "largest-checkin"), ("checkout", "largest-checkout")):
            latest = next((e for e in night_events if e["type"] == f"{kind}-record"), None)
            holder = data[key][0] if data[key] else None
            check(f"{night} Feed's latest {kind} record = Awards holder",
                  (latest is None and holder is None)
                  or (latest and holder and latest["hit"]["player"] == holder["player"]
                      and latest["hit"]["turn_value"] == holder["turn_value"]),
                  f"feed {latest and (latest['hit']['player'], latest['hit']['turn_value'])}, "
                  f"awards {holder and (holder['player'], holder['turn_value'])}")
        check(f"every {night} Feed card names {night}",
              all(e["night"] == night for e in night_events))
    no_repeat = True
    for season in leagues:
        night = season["night"]
        night_events = [e for e in feed_events if e["night"] == night]
        for kind in ("standings-leader", "allstar-leader"):
            by_div = collections.defaultdict(list)
            for e in night_events:
                if e["type"] == kind:
                    by_div[e["division"]].append(e["headline"])
            for div, headlines in by_div.items():
                for i in range(1, len(headlines)):
                    if headlines[i] == headlines[i - 1]:
                        check(f"no repeated {kind} card in {night} {div}", False, headlines[i])
                        no_repeat = False
    if no_repeat:
        check("no leader card repeats the one before it for the same division", True)


def _other_status(season):
    """Matches on the schedule with a status other than played ('A') or closed ('C'), and what
    they add to DartConnect's standings. None has been seen; if one appears, its meaning is
    unknown, so it is taken back out of DartConnect's numbers rather than failing the gate.

    Returns ([label], {team_id: league points}, {team_id: matches}). A side counts exactly as in
    feed.standings_by_night: it has a team id and a `points` field.
    """
    import feed as feed_mod
    labels, pts, played = [], collections.Counter(), collections.Counter()
    for division, by_date in season["schedule"].get("reg", {}).items():
        for date, matches in by_date.items():
            for m in matches:
                if m.get("status") in feed_mod.PLAYED:
                    continue
                left, right = m.get("left") or {}, m.get("right") or {}
                labels.append(f"{division} {date} {players.clean_team(left.get('team_name'))} v "
                              f"{players.clean_team(right.get('team_name'))} "
                              f"(status={m.get('status')!r})")
                for side in (left, right):
                    if side.get("id") and side.get("points") is not None:
                        pts[side["id"]] += int(side["points"])
                        played[side["id"]] += 1
    return labels, pts, played


def _live_matches(season):
    """Matches DartConnect is still playing, which are in its standings but not yet its match list.

    Returns ([label], {team_id}). A match DartConnect has started has a dc_match_id on the
    lineups feed (fixtures.json), and its standings count it part-way: a match played, the league
    points and legs so far, and those legs in the team averages. matches.json lists it only once it
    is finished, so until then neither its points nor its legs can be known here. A run during a
    match night failed §11b and §14 over one on 2026-12-02 (DuckDown Darts v The Icelandic National
    Darts Team, at 11:34 PM), and a Wednesday make-up did it again on 2026-12-03. Only an active
    season's lineups feed is refreshed, so no other season's is read.
    """
    path = season["dir"] / "fixtures.json"
    if not season["active"] or not path.exists():
        return [], set()
    listed_ids, listed_dc = set(), set()
    for by_date in season["schedule"].get("reg", {}).values():
        for matches in by_date.values():
            for m in matches:
                listed_ids.add(m.get("id"))
                listed_dc.add(m.get("dc_match_id"))
    labels, teams = [], set()
    for f in json.loads(path.read_text(encoding="utf-8")).get("fixtures", []):
        if not f.get("dc_match_id") or f["dc_match_id"] in listed_dc or f.get("id") in listed_ids:
            continue
        left, right = f.get("left") or {}, f.get("right") or {}
        labels.append(f"{f.get('division')} {f.get('sched_date')} "
                      f"{players.clean_team(left.get('team_name'))} v "
                      f"{players.clean_team(right.get('team_name'))}")
        teams.update(side["id"] for side in (left, right) if side.get("id"))
    return labels, teams


def _not_loaded(season):
    """Matches on the schedule whose turns the site does not hold: no archived recap and no open
    copy. DartConnect's team averages count their legs all the same. Returns ([label], {team_id}).
    """
    loaded = {m["id"] for m in season["matches"]}
    labels, teams = [], set()
    for division, date, m in events.fetch.iter_matches(season["schedule"]):
        if m["dc_match_id"] in loaded:
            continue
        left, right = m.get("left") or {}, m.get("right") or {}
        labels.append(f"{division} {date} {players.clean_team(left.get('team_name'))} v "
                      f"{players.clean_team(right.get('team_name'))} "
                      f"(status={m.get('status')!r})")
        teams.update(side["id"] for side in (left, right) if side.get("id"))
    return labels, teams


def check_feed_accuracy(seasons):
    """Section 14: the Feed's standings agree with DartConnect.

    The Feed's standings count every match DartConnect lists as played, closed ('C') or not yet
    closed ('A') -- as DartConnect's own standings do, and as the site counts them (2026-12-24).
    Every such match seen on Fall 2026's Tuesdays was in DartConnect's league points and matches
    played, so the two must agree exactly. (Until 2026-12-24 the Feed counted closed matches only
    and an 'A' match's points were taken back out of DartConnect's numbers first; counting them
    in full on one side only blocked the 2026-11-18 deploy.)

    A match still being played is in DartConnect's standings too, part-way, but not yet in its
    match list, so its points are unknown here (_live_matches). Its two teams sit out the exact
    comparison until it is listed -- for the few hours a match lasts -- and a NOTE names it. So
    does a match with a status nobody has explained (_other_status): never seen, and taken back
    out of DartConnect's numbers rather than failing the gate (ROADMAP Step 2).
    """
    print("\n14. The Feed agrees with DartConnect")
    import feed as feed_mod
    for season in seasons:
        night = f"{season['label']} · {season['night']}"
        cumulative = feed_mod.standings_by_night(season)
        if not cumulative:
            continue
        _date, final_pts, final_played = cumulative[-1]
        open_labels, open_pts, open_mp = _other_status(season)
        if open_labels:
            print(f"  NOTE  {night}: {len(open_labels)} match(es) with a status that is neither "
                  f"played nor closed, taken back out of DartConnect's numbers: "
                  f"{'; '.join(open_labels)}")
        live_labels, live_teams = _live_matches(season)
        if live_labels:
            print(f"  NOTE  {night}: {len(live_labels)} match(es) still being played, in "
                  f"DartConnect's standings part-way but not yet its match list; their teams sit "
                  f"out the next two checks: {'; '.join(live_labels)}")
        dc = {c["id"]: c for c in season["standings"]["competitors"] if c["id"] not in live_teams}
        wrong_pts, wrong_mp = [], []
        for c in dc.values():
            tid = c["id"]
            div = c["division"]
            expect_pts = int(c["league_points"]) - open_pts[tid]
            expect_mp = int(c["matches"]) - open_mp[tid]
            got_pts = final_pts.get(div, {}).get(tid, 0)
            got_mp = final_played.get(tid, 0)
            if got_pts != expect_pts:
                wrong_pts.append(f"{players.clean_team(c['team_name'])}: "
                                 f"computed {got_pts}, DC {c['league_points']}"
                                 + (f" less {open_pts[tid]} unexplained" if open_pts[tid] else ""))
            if got_mp != expect_mp:
                wrong_mp.append(f"{players.clean_team(c['team_name'])}: "
                                f"computed {got_mp}, DC {c['matches']}"
                                + (f" less {open_mp[tid]} unexplained" if open_mp[tid] else ""))
        check(f"{night}: league points match DartConnect for all "
              f"{len(dc)} teams", not wrong_pts, str(wrong_pts[:3]))
        check(f"{night}: matches played match DartConnect for all "
              f"{len(dc)} teams", not wrong_mp, str(wrong_mp[:3]))


def check_open_matches(seasons):
    """Section 15: matches DartConnect has not closed -- counted now, marked NOT FINAL YET.

    A match DartConnect lists as played but has not closed (status 'A') is kept in open/,
    refetched every run, and never archived until it closes (fetch.archive_season, 2026-12-24).
    So open/ must hold exactly those matches: a copy left behind after its match was archived, or
    after DartConnect stopped listing it, would put hits on the site that DartConnect no longer
    has. The one exception is a match that has closed but whose archiving failed this run: it
    keeps its copy, still NOT FINAL YET, until the next run archives it -- noted, not failed.
    And every hit and match from a copy is provisional, so the site can mark it, and no other is.
    """
    print("\n15. Matches DartConnect has not closed -- counted now, marked NOT FINAL YET")
    both, stale, flagged_wrong, counted, waiting, closing = [], [], [], 0, [], []
    for s in seasons:
        name = f"{s['label']} · {s['night']}"
        listed = {m["dc_match_id"]: (division, date, m)
                  for division, date, m in events.fetch.iter_matches(s["schedule"])}
        archived = {p.stem for p in (s["dir"] / "recaps").glob("*.json")}
        held = {p.stem for p in (s["dir"] / "open").glob("*.json")}
        both += [f"{name}: {mid}" for mid in sorted(held & archived)]
        for mid in sorted(held - archived):
            status = listed[mid][2].get("status") if mid in listed else None
            if status == "C":
                closing.append(f"{name}: {listed[mid][0]} {listed[mid][1]} {mid}")
            elif status != "A":
                stale.append(f"{name}: {mid} "
                             f"({'status ' + repr(status) if mid in listed else 'not listed'})")
        opened = held - archived
        flagged_wrong += [f"{name}: {h['player']} {h['code']} {h['date']}" for h in s["hits"]
                          if bool(h.get("provisional")) != (h["match_id"] in opened)]
        flagged_wrong += [f"{name}: match {m['id']}" for m in s["matches"]
                          if bool(m.get("provisional")) != (m["id"] in opened)]
        for m in sorted((m for m in s["matches"] if m["provisional"]),
                        key=lambda m: (m["date"], m["division"])):
            counted += 1
            print(f"  NOTE  {name}: counted, NOT FINAL YET -- {m['division']} {m['date']} "
                  f"{m['home']} v {m['away']}, {len(m['hits'])} all star hit(s)")
        waiting += [f"{name}: {division} {date} {mid}"
                    for mid, (division, date, m) in listed.items()
                    if m.get("status") == "A" and mid not in held and mid not in archived]
    check("no match is both archived and open", not both, str(both[:3]))
    check("every open copy is a match its season lists as played, and not archived yet",
          not stale, str(stale[:3]))
    check(f"every hit and match from the {counted} open match(es) is provisional, and no other is",
          not flagged_wrong, f"{len(flagged_wrong)} wrong, e.g. {flagged_wrong[:3]}")
    for line in closing:
        print(f"  NOTE  closed on DartConnect, but archiving it failed -- counted from its open "
              f"copy, NOT FINAL YET, until the next run archives it: {line}")
    for line in waiting:
        print(f"  NOTE  played but not closed, and no open copy yet, so not on the site until the "
              f"next run copies it: {line}")


def check_archive(seasons):
    """Section 12: the seasons agree with each other and with the registry."""
    print("\n12. The season archive -- every season, both leagues")
    registered = {e["id"] for e in events.registry()}
    on_disk = {int(p.name) for p in events.fetch.SEASONS.iterdir()
               if p.is_dir() and p.name.isdigit()}
    check("every season directory on disk is in data/seasons.json",
          on_disk <= registered, str(sorted(on_disk - registered)))

    # DartConnect's API ignores the league in its URLs, so every file must say which it is.
    wrong = []
    for s in seasons:
        info = s["standings"].get("leagueInfo") or {}
        if info.get("id") != s["league"] or info.get("season_id") != s["id"]:
            wrong.append(f"{s['key']}: standings say {info.get('id')} {info.get('season_id')}")
        for props in s["recaps"]:
            if props["matchInfo"].get("league_id") != s["league"]:
                wrong.append(f"{s['key']}: recap {props['matchInfo']['id']} is "
                             f"{props['matchInfo'].get('league_id')}")
    check(f"all {len(seasons)} seasons' standings and recaps belong to their own league",
          not wrong, str(wrong[:3]))

    seen, twice = {}, []
    for s in seasons:
        for m in s["matches"]:
            if m["id"] in seen:
                twice.append(f"{m['id']} in {seen[m['id']]} and {s['key']}")
            seen[m["id"]] = s["key"]
    check(f"each of the {len(seen)} matches is in exactly one season", not twice, str(twice[:3]))

    # ROADMAP finding 7: a recap on disk that no schedule lists would silently drop out.
    orphans = []
    for s in seasons:
        listed = {m["dc_match_id"] for _d, _date, m in events.fetch.iter_matches(s["schedule"])}
        orphans += [f"{s['key']}: {p.stem}" for p in (s["dir"] / "recaps").glob("*.json")
                    if p.stem not in listed]
    check("every archived recap is on its season's schedule", not orphans, str(orphans[:3]))

    stray = []
    for s in seasons:
        divisions = set(events.divisions(s))
        stray += [f"{s['key']}: {d}" for d in sorted({h["division"] for h in s["hits"]})
                  if d not in divisions]
    check("every hit sits in one of its season's standings divisions", not stray, str(stray[:3]))

    formats = collections.Counter()
    for s in seasons:
        for props in s["recaps"]:
            for g in allstar.games(props):
                formats[(g["score_type"], g["game_name"])] += 1
    unknown = sorted(f for f in formats if f not in KNOWN_FORMATS)
    check(f"all {sum(formats.values()):,} games are in a format the rules engine scores",
          not unknown, str(unknown))
    # And a format a player's record can name: singles, doubles or triples (players.leg_format).
    sized, unsized = collections.Counter(), []
    for s in seasons:
        for props in s["recaps"]:
            for g in allstar.games(props):
                try:
                    sized[players.leg_format(g)] += 1
                except ValueError as exc:
                    unsized.append(str(exc))
    check(f"all {sum(sized.values()):,} games are singles, doubles or triples: "
          + ", ".join(f"{size} {game} {n:,}" for (size, game), n in sorted(sized.items())),
          not unsized, str(sorted(set(unsized))[:3]))

    keys = [s["key"] for s in seasons]
    check("every season has its own key", len(keys) == len(set(keys)), str(keys))

    # A player's pages span every season, one set per players.identity() (owner, 2026-11-12):
    # names that differ only in spacing, punctuation or capitals are one player. Two DIFFERENT
    # identities that slug alike (José / Jose) would overwrite each other's pages. A player has
    # pages once they hit an all star, and they cover every season they threw in (2026-11-16).
    scorers = {players.identity(h["player"]) for s in seasons for h in s["hits"]}
    spellings = collections.defaultdict(set)
    for s in seasons:
        for name in s["legs_by_player"]:
            if players.identity(name) in scorers:
                spellings[players.identity(name)].add(name)
    pages = collections.defaultdict(set)
    for who, spelt in spellings.items():
        pages[_slug(sorted(spelt)[0])].add(who)
    clashes = sorted(f"{sorted(w)} -> {page}" for page, w in pages.items() if len(w) > 1)
    check(f"all {len(spellings)} players across every season have a page of their own",
          not clashes, str(clashes[:3]))
    for who, spelt in sorted(spellings.items()):
        if len(spelt) > 1:
            print(f"  NOTE  one player, spelt {len(spelt)} ways on DartConnect: "
                  f"{' / '.join(repr(n) for n in sorted(spelt))}")

    # All Time comes from the hits themselves (data rule 3), never from adding up season rows --
    # but the two must agree.
    tables = {s["key"]: players.division_table(s["hits"], s["legs_by_player"]) for s in seasons}
    career = players.career_table(seasons)
    season_sum = collections.Counter()
    for t in tables.values():
        for rows in t.values():
            for r in rows:
                season_sum[players.identity(r["player"])] += r["points"]
    hit_sum = collections.Counter()
    for s in seasons:
        for h in s["hits"]:
            hit_sum[players.identity(h["player"])] += h["points"]
    off = [r["player"] for r in career
           if not r["points"] == season_sum[r["identity"]] == hit_sum[r["identity"]]]
    check(f"all {len(career)} All Time totals equal their hits, and their seasons' totals",
          not off and len(career) == len(spellings), f"{len(off)} wrong: {off[:3]}")
    check("All Time is numbered 1..N, highest points first",
          [r["league_rank"] for r in career] == list(range(1, len(career) + 1))
          and all(career[i]["points"] >= career[i + 1]["points"] for i in range(len(career) - 1)))
    legless = [r["player"] for r in career if r["ppl"] is None]
    check(f"all {len(career)} All Time rows have legs to divide by, so every PPL is defined",
          not legless, str(legless[:3]))
    # All Time PPL divides by every leg of every season the player threw in, hit or not -- the
    # seasons their pages cover (2026-11-16).
    every_leg = collections.Counter()
    for s in seasons:
        for name, n in s["legs_by_player"].items():
            every_leg[players.identity(name)] += n
    short = [r["player"] for r in career if r["legs"] != every_leg[r["identity"]]]
    check(f"all {len(career)} All Time rows divide by every leg the player has thrown",
          not short, str(short[:3]))

    # A player's All Time averages and record (owner, 2026-11-12 and 2026-11-16) add up the raw
    # sums of every season they threw in, and divide once (players.combine) -- never an average of
    # season averages. So adding a player's per-season sums must equal one pass over all of those
    # seasons' legs together, however the seasons are split: this suite loads Monday's stages
    # separately, where the site merges them. A pooled pass knows a player by name, so this
    # covers everyone with one spelling. Every sum is a whole number, so they must agree exactly.
    sums = {s["key"]: players.form_sums(s["recaps"]) for s in seasons}
    by_key = {s["key"]: s for s in seasons}
    groups = collections.defaultdict(list)
    for r in career:
        if len(r["seasons"]) > 1 and len(spellings[r["identity"]]) == 1:
            groups[tuple(r["seasons"])].append(r["player"])
    wrong, compared = [], 0
    for keys, names in groups.items():
        pooled = players.form_sums([props for k in keys for props in by_key[k]["recaps"]])
        for name in names:
            compared += 1
            summed = players.combine(sums[k].get(name, {}) for k in keys)
            if players.form_figures(summed) != players.form_figures(pooled.get(name)) \
                    or players.record(summed) != players.record(pooled.get(name)):
                wrong.append(name)
    check(f"all {compared} multi-season players' All Time averages and records add up their "
          "seasons' legs, never averaging the averages", compared and not wrong,
          f"{len(wrong)} wrong: {wrong[:3]}")

    for league, night in events.fetch.LEAGUES:
        current = [s["key"] for s in seasons if s["league"] == league and s["current"]]
        if any(s["league"] == league for s in seasons):
            check(f"the {night} league has exactly one current season", len(current) == 1,
                  str(current))

    # Informational: why a week is a DartConnect round, not a date -- the WEEK N labels count
    # rounds, because make-up nights put more dates than rounds into a season.
    for s in seasons:
        dates = len({m["date"] for m in s["matches"]})
        rounds = len({m.get("round_seq") for _d, _date, m in events.fetch.iter_matches(s["schedule"])})
        print(f"  NOTE  {s['label']} · {s['night']}: {len(s['matches'])} matches over {dates} "
              f"dates and {rounds} rounds")


def main():
    print("\n0. Every season with archived recaps loads")
    seasons = []
    for entry in events.registry():
        if not events._has_recaps(entry["id"]):
            continue                      # listed by DartConnect, nothing played yet
        name = f"{entry['label']} · {entry['night']} (season {entry['id']})"
        try:
            seasons.append(events.load_season(entry["id"]))
            check(f"{name} loads", True)
        except Exception as exc:
            check(f"{name} loads", False, f"{type(exc).__name__}: {exc}")

    # New York's daylight-saving rule is hand-rolled (no zoneinfo on Windows), and the Schedule's
    # first-darts times hang on it. Pin both 2026 changeovers.
    import fixtures as fixtures_mod
    for day, offset in (("2026-03-07", "-05:00"), ("2026-03-08", "-04:00"),
                        ("2026-10-31", "-04:00"), ("2026-11-01", "-05:00"),
                        ("2026-11-17", "-05:00")):
        check(f"New York is UTC{offset} on {day}", fixtures_mod.eastern_offset(day) == offset,
              fixtures_mod.eastern_offset(day))

    baseline = [s for s in seasons if s["id"] == BASELINE_SEASON]
    if baseline:
        check_baseline(baseline[0])
    else:
        check(f"the baseline season {BASELINE_SEASON} is archived", False)

    for season in seasons:
        print(f"\n===== {season['label']} · {season['night']} (season {season['id']})"
              f"{' -- current' if season['current'] else ''} =====")
        check_season(season)

    check_both_nights(seasons)
    check_feed_accuracy(seasons)
    check_archive(seasons)
    check_open_matches(seasons)

    print(f"\n{'ALL CHECKS PASSED' if not failures else str(len(failures)) + ' CHECK(S) FAILED'}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
