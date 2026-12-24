"""Generate the PSDL All Star site into public/.

    python3 site/build.py

Reads only what fetch.py has archived, so builds are reproducible and work offline.
"""
import collections, datetime, pathlib, re, shutil, sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scraper"))
sys.path.insert(0, str(ROOT / "site"))

import allstar, awards, events, feed, fixtures, players  # noqa: E402
import components as C, tokens                       # noqa: E402
from components import esc, icon                     # noqa: E402

OUT = ROOT / "public"

# How many players per division make All Star. The league has not set this yet; until they do,
# the cut line is omitted rather than shipped as a bracketed placeholder.
ALL_STAR_CUT = None

PREVIEW_ROWS = 10          # rows before "show all"
# A season's hits on a player page before the rest fold away behind "N MORE HITS" (owner,
# 2026-11-12). The fold is a <details>, so every hit is still in the markup and it opens with
# JavaScript off.
TOP_HITS = 3

# The logo assets the pages use. design/assets/ also holds the reversed wordmark, which only the
# first-180 celebration screen used. That screen was retired on 2026-11-12 -- the Feed and Awards
# celebrate 180s now -- so the wordmark stays in design/ but is not shipped: check.py fails a build
# that ships an asset no page references.
SHIPPED_ASSETS = ("psdl-mark.png",)


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")


# ---------------------------------------------------------------- seasons, boards and links
#
# The archive holds every season of both nights (events.load_all). The Tuesday league's current
# season is the "home" season: it keeps the URLs the site has always had (index.html,
# division-N.html, all.html). Every other season's boards are all-stars-<season key>[-division].html,
# and All Time is all-stars-all-time.html. Every link and every write goes through these helpers,
# so a link can never point at a page the build did not write.

ALL_TIME = "all-time"

# A player's page covers every season they have thrown a dart in, once they have an all star hit
# in any season (owner, 2026-11-16): one page per season, picked from a SEASON menu at its top,
# and All Time when there are two or more. A player is a players.identity(), so a player whose
# Monday and Tuesday names differ only in spacing, punctuation or capitals has one set of pages.
# Filled by plan_sections() before any page that links a player is built:
#   SECTIONS  identity -> the player's season keys, in display order. The first is the season
#             player/<page>.html opens on: the current Tuesday season when they threw in it, then
#             the current Monday season, then their newest.
#   SPELLING  (identity, season key) -> the name exactly as DartConnect has it that season
#   PAGE      identity -> the page's file name, from the name in its first season
SECTIONS, SPELLING, PAGE = {}, {}, {}

RECOMPUTED = (" A finished season is recomputed from DartConnect by this site&rsquo;s rules, so "
              "its points may differ from what the league awarded at the time.")

# NOT FINAL YET (owner, 2026-12-24): a match DartConnect lists as played but has not closed counts
# at once, from its open/ copy (fetch.archive_season). Its hits and Feed cards carry the tag
# (components.not_final), and every page whose figures count such a match says so once, in its
# closing caption -- open_matches says which, not_final_note says how many and what the tag means.


def open_matches(season, division=None):
    """The matches of a season DartConnect has not closed, in one division or all of them."""
    return [m for m in season["matches"]
            if m["provisional"] and (division is None or m["division"] == division)]


# A page of totals -- a board, a team, a player's All Time -- carries no tag of its own, so its
# note says where the tagged hits are.
ON_PLAYER_PAGES = " on each player&rsquo;s page"


def not_final_note(count, whose, where=""):
    """A sentence for a page whose figures count `count` of `whose` ("this season&rsquo;s
    matches") that DartConnect has not closed, or nothing when there are none. A page that lists
    the hits or Feed cards themselves leaves `where` out, since its own rows carry the tag; a
    page of totals says where they are (ON_PLAYER_PAGES). It opens with a space, to follow a
    caption's last sentence."""
    if not count:
        return ""
    one = count == 1
    what = (f"{'its' if one else 'their'} hits are" if where
            else f"what comes from {'it' if one else 'them'} is")
    return (f" DartConnect hasn&rsquo;t closed {'one' if one else count} of {whose} yet. "
            f"{'It counts' if one else 'They count'} already: {what} marked "
            f"{C.NOT_FINAL}{where}, and if DartConnect changes {'it' if one else 'one'} before "
            "closing it, this site follows.")


# What PPL means, said once on every page that shows it, as a team page spells out GP. PPL
# replaced PPW, points per week, on 2026-11-13 (owner), so it is new to every reader.
# players.legs_played counts the legs.
PPL_NOTE = "PPL is points per leg played &mdash; singles, doubles and triples alike."


def is_home(season):
    """The Tuesday league's current season -- the one the site has always shown."""
    return bool(season) and season["primary"] and season["current"]


def board_href(season, division=None, up=""):
    """An All-Stars board. `season` None is All Time; `division` None is the season's ALL board,
    or its only board when it has a single division."""
    if season is None:
        return f"{up}all-stars-all-time.html"
    if is_home(season):
        return f"{up}{slug(division)}.html" if division else f"{up}all.html"
    if division is None or len(season["divisions"]) == 1:
        return f"{up}all-stars-{season['key']}.html"
    return f"{up}all-stars-{season['key']}-{slug(division)}.html"


def standings_href(season, division=None, up=""):
    """A league's standings page, for its current season. The Tuesday league keeps the names it
    always had (standings.html for Division 1, standings-division-N.html); another night's are
    standings-<night>.html, plus standings-<night>-<division>.html if it has several divisions."""
    if season["primary"]:
        return f"{up}standings-{slug(division)}.html" if division else f"{up}standings.html"
    base = f"standings-{season['night'].lower()}"
    if division is None or len(season["divisions"]) == 1:
        return f"{up}{base}.html"
    return f"{up}{base}-{slug(division)}.html"


def schedule_href(season, up=""):
    """A league's Schedule: schedule.html for Tuesday, schedule-<night>.html for another night."""
    return (f"{up}schedule.html" if season["primary"]
            else f"{up}schedule-{season['night'].lower()}.html")


def team_href(team, season, up=""):
    """Where a team's page lives. The standings link and the page write both come through here,
    so a link can never point at a file the build did not write. Another night's teams are
    prefixed with it (team/monday-…), so a team playing both nights under one name keeps two
    pages -- one per league, as DartConnect has it."""
    prefix = "" if season["primary"] else f"{season['night'].lower()}-"
    return f"{up}team/{prefix}{slug(team)}.html"


def league_picker(leagues, here, division, href):
    """The league picker on Standings and the Schedule: one option per night, each that league's
    current season. The current option is the page itself; the other opens that league's first
    page."""
    options = [(f"{s['night']} night", href(s, division if s is here else None), s is here)
               for s in leagues]
    return C.picker("LEAGUE", "League", here["night"].lower(), options)


def player_view(who, key):
    """Where one of a player's pages lives, from the site root: player/<page>.html for the season
    it opens on, player/<page>/<season key>.html for each other season, and
    player/<page>/all-time.html for All Time -- or, for a player with one season, that season's
    page. The links and the writes both come through here, so a link can never point at a page
    the build did not write; a season the player did not play raises."""
    keys = SECTIONS[who]
    if key == ALL_TIME:
        view = ALL_TIME if len(keys) > 1 else None
    elif key in keys:
        view = None if key == keys[0] else key
    else:
        raise KeyError(f"player/{PAGE[who]} has no page for season {key!r}")
    return f"player/{PAGE[who]}.html" if view is None else f"player/{PAGE[who]}/{view}.html"


def has_page(name):
    """Whether a player has pages: an all star hit in any season (plan_sections)."""
    return players.identity(name) in SECTIONS


def player_href(name, key, up=""):
    """A link to a player's page for season `key`, or ALL_TIME. A player with no page raises."""
    return up + player_view(players.identity(name), key)


def season_name(season):
    return f"{esc(season['label'])} &middot; {season['night']}"


def season_status(season):
    """The status bar: the latest week while a season is live, FINAL once DartConnect closes it --
    unless a match of it is still open on DartConnect, which no past season has had."""
    if season["active"]:
        return f"WEEK {season['latest_week']} · {events._pretty_date(season['latest_date'])}"
    final = C.NOT_FINAL if open_matches(season) else "FINAL"
    return f"{season['label'].upper()} · {season['night'].upper()} · {final}"


def plan_sections(seasons):
    """Who has player pages, which seasons they cover, and what DartConnect called the player in
    each. A player has pages once they have an all star hit in any season -- that is what puts
    them on a board to tap. The pages then cover every season they threw a dart in, hit or not
    (owner, 2026-11-16), in display order. One identity under two names in ONE season would be two
    people or one person twice -- verify.py fails that, and the build refuses to guess which."""
    SECTIONS.clear(), SPELLING.clear(), PAGE.clear()
    scorers = {players.identity(h["player"]) for s in seasons for h in s["hits"]}
    for s in seasons:
        for name in s["legs_by_player"]:
            who = players.identity(name)
            if who not in scorers:
                continue
            if (who, s["key"]) in SPELLING:
                raise RuntimeError(f"{name!r} and {SPELLING[(who, s['key'])]!r} are one player "
                                   f"twice in {s['label']} {s['night']}")
            SPELLING[(who, s["key"])] = name
            SECTIONS.setdefault(who, []).append(s["key"])
            PAGE.setdefault(who, slug(name))


def picker_order(seasons):
    """The season picker's order: newest season first, Tuesday before Monday inside each
    season. Delegates to events.season_order (the owner's order, 2026-11-12)."""
    return events.season_order(seasons)


def season_picker(seasons, here, division):
    """The All-Stars season picker for a board showing `here` (None: All Time) and `division`
    (None: an ALL board or All Time). Each option keeps the division when the other season has it,
    and otherwise opens that season's ALL board (or its only board)."""
    def target(season):
        if season is here:
            return board_href(here, division)
        if season is not None and division in season["divisions"]:
            return board_href(season, division)
        return board_href(season)

    options = [("All Time", target(None), here is None)]
    options += [(season_name(s), target(s), s is here) for s in picker_order(seasons)]
    return C.picker("SEASON", "Season", here["key"] if here else ALL_TIME, options)


# ---------------------------------------------------------------- all-stars

def find_box():
    return f"""  <label for="find" class="vh">Find a player</label>
  <div class="search">{icon("search", size=17)}
    <input id="find" type="search" placeholder="Find a player" autocomplete="off">
  </div>
"""


def show_all_button(label):
    return (f'  <button class="btn" id="show-all" type="button" hidden>{label}'
            f'{icon("chevron", tokens.COLOURS["gold"], 15)}</button>\n')


def build_all_stars(seasons, career):
    """Every season's boards, then All Time. The season picker on each links them all."""
    for season in seasons:
        build_season_boards(season, seasons)
    build_all_time(seasons, career)


def build_season_boards(season, seasons):
    """One season's boards: one per division, ranked within it, and -- when there is more than
    one division -- the ALL board. A one-division season (Monday's) is a single board."""
    table, divisions = season["table"], season["divisions"]
    several = len(divisions) > 1
    when = "this week" if season["active"] else "this season"
    recomputed = "" if season["active"] else RECOMPUTED
    named = "" if is_home(season) else f", {season['label']} {season['night']}"

    def top(current):
        parts = [C.header("ALL STAR POINTS"), C.statusbar(season_status(season)),
                 season_picker(seasons, season, current)]
        if several:
            parts.append(C.division_nav(divisions, current, lambda d: board_href(season, d),
                                        all_href=board_href(season)))
        return parts

    for division in divisions:
        rows = table.get(division, [])
        body = top(division)

        body.append(f"""  <div class="headline">
    <span><h1>{esc(division.upper())}</h1>
    <p>{len(rows)} player{'s' if len(rows) != 1 else ''} on the board {when}</p></span>
    <span class="note">RANKED WITHIN<br>DIVISION ONLY</span>
  </div>
""")
        body.append(find_box())

        for row in rows:
            if row["rank"] == 1:
                body.append(leader_card(row, key=season["key"]))
            else:
                body.append(player_row(row, extra=row["rank"] > PREVIEW_ROWS, key=season["key"]))
            if ALL_STAR_CUT and row["rank"] == ALL_STAR_CUT:
                body.append('  <div class="cutline"><b>ALL STAR CUT LINE</b><i></i></div>\n')

        body.append('  <p class="caption" id="no-match" hidden>No player by that name on the '
                    f'{esc(division)} board {when}.</p>\n')
        if len(rows) > PREVIEW_ROWS:
            body.append(show_all_button(f"SHOW ALL {len(rows)} IN {esc(division.upper())}"))

        ranked = ("This board ranks players against their own division only. " if several
                  else "")
        unclosed = not_final_note(len(open_matches(season, division)),
                                  "this division&rsquo;s matches" if several
                                  else "this season&rsquo;s matches", ON_PLAYER_PAGES)
        body.append(f'  <p class="caption">{ranked}{PPL_NOTE} Tap any player to see the turns '
                    f'behind the number.{recomputed}{unclosed}</p>\n')

        page = C.page(f"PSDL All Star — {division}{named}", "".join(body), "all-stars")
        write(board_href(season, division), page)
        if is_home(season) and division == divisions[0]:
            write("index.html", page)

    if not several:
        return

    # The ALL board: the one place a season's players are ranked across divisions, because the
    # owner asked for it. So it crowns nobody -- no leader card, no gold top three -- and every
    # row names its division, so a Division 1 total is never mistaken for a Division 5 one.
    everyone = players.league_table(table)
    body = top(None)
    body.append(f"""  <div class="headline">
    <span><h1>ALL DIVISIONS</h1>
    <p>{len(everyone)} player{'s' if len(everyone) != 1 else ''} on the board {when}</p></span>
    <span class="note">RANKED ACROSS<br>ALL DIVISIONS</span>
  </div>
""")
    body.append(find_box())
    for row in everyone:
        body.append(player_row(row, extra=row["league_rank"] > PREVIEW_ROWS,
                               rank="league", division=True, key=season["key"]))
    body.append('  <p class="caption" id="no-match" hidden>No player by that name on the '
                f'board {when}.</p>\n')
    if len(everyone) > PREVIEW_ROWS:
        body.append(show_all_button(f"SHOW ALL {len(everyone)} PLAYERS"))
    unclosed = not_final_note(len(open_matches(season)), "this season&rsquo;s matches",
                              ON_PLAYER_PAGES)
    body.append('  <p class="caption">Every division on one board, highest points first. '
                'A league rank says as much about a player&rsquo;s division as about the player '
                f'&mdash; pick a division above to compare like with like. {PPL_NOTE} Tap any '
                f'player to see the turns behind the number.{recomputed}{unclosed}</p>\n')
    write(board_href(season), C.page(f"PSDL All Star — All divisions{named}", "".join(body),
                                     "all-stars"))


def build_all_time(seasons, career):
    """All Time: every player's points from every season of both nights, on one list.

    Asked for by the owner (2026-11-12) as the first option of the season picker. Like the ALL
    board it ranks across divisions -- and across seasons and nights -- so it crowns nobody, names
    each player's division, and says so. It has no division chips: divisions change from season
    to season and players move between them, so "all-time Division 1" has no single meaning.
    """
    since = min(seasons, key=lambda s: (s["start_date"] or "", s["id"]))["label"]
    body = [C.header("ALL STAR POINTS"),
            C.statusbar(f"ALL TIME · SINCE {since.upper()}"),
            season_picker(seasons, None, None),
            f"""  <div class="headline">
    <span><h1>ALL TIME</h1>
    <p>{len(career)} player{'s' if len(career) != 1 else ''} since {esc(since)}, both nights</p></span>
    <span class="note">ALL SEASONS<br>BOTH NIGHTS</span>
  </div>
""", find_box()]
    for row in career:
        body.append(player_row(row, extra=row["league_rank"] > PREVIEW_ROWS,
                               rank="league", division=True, key=ALL_TIME))
    body.append('  <p class="caption" id="no-match" hidden>No player by that name on the '
                'All Time list.</p>\n')
    if len(career) > PREVIEW_ROWS:
        body.append(show_all_button(f"SHOW ALL {len(career)} PLAYERS"))
    unclosed = not_final_note(sum(len(open_matches(s)) for s in seasons), "the matches here",
                              ON_PLAYER_PAGES)
    body.append(f'  <p class="caption">Every season since {esc(since)}, Monday and Tuesday nights '
                'together, highest points first. A player&rsquo;s points from both nights count '
                'together, under the name DartConnect has for them. A rank here says as much about '
                'a player&rsquo;s division as about the player &mdash; pick a season above to '
                f'compare a division like with like.{RECOMPUTED} {PPL_NOTE} Tap any player to see '
                f'the turns behind the number.{unclosed}</p>\n')
    write(board_href(None), C.page("PSDL All Star — All Time", "".join(body), "all-stars"))


def leader_card(row, up="", key=None):
    return f"""  <a class="leader" href="{player_href(row['player'], key, up)}"
     data-row="{esc(row['player'])} {esc(row['team'])}">
    <span class="leader-top">
      <span class="leader-rank num">{row['rank']}</span>
      <span class="leader-who">
        <b class="name">{esc(row['player'])}</b>
        <span class="name">{esc(row['team'])}</span>
      </span>
      <span class="leader-pts">
        <b class="num">{row['points']:,}</b>
        <span class="num">PPL {row['ppl']:g} &middot; AS {row['hits']}</span>
      </span>
    </span>
    <span class="chips">{C.chips_for(row['counts'], allstar.RARE)}</span>
  </a>
"""


def player_row(row, extra=False, up="", rank="division", division=False, key=None):
    """One leaderboard row.

    rank      what fills the rank column: "division" (the default; the top three are gold),
              "league" (the ALL board and All Time -- never gold, they crown nobody), or None to
              drop the column (the Awards index, where every row is a division leader).
    division  name the division beside the team, on any list that mixes divisions.
    key       the season the row is from, so the link opens that season's page of the player's
              pages; ALL_TIME (the All Time list) opens their All Time page.
    """
    rank_html = ""
    if rank == "division":
        top = " top" if row["rank"] <= 3 else ""
        rank_html = f'\n    <span class="row-rank num{top}">{row["rank"]}</span>'
    elif rank == "league":
        rank_html = f'\n    <span class="row-rank num wide">{row["league_rank"]}</span>'
    where = (f"{esc(row['division'])} &middot; {esc(row['team'])}" if division
             else esc(row["team"]))
    return f"""  <a class="row" href="{player_href(row['player'], key, up)}"
     data-row="{esc(row['player'])} {esc(row['team'])}"{' data-extra' if extra else ''}>{rank_html}
    <span class="row-main">
      <b class="name">{esc(row['player'])}</b>
      <small class="name">{where}</small>
      <span class="chips">{C.chips_for(row['counts'], allstar.RARE)}</span>
    </span>
    <span class="row-pts">
      <b class="num">{row['points']:,}</b>
      <span class="num">PPL {row['ppl']:g}</span>
    </span>
  </a>
"""


# ---------------------------------------------------------------- player

def build_players(seasons, career):
    """Every player's pages (plan_sections): one per season they threw a dart in, and All Time when
    there are two or more. The SEASON menu at the top of each moves between them (owner,
    2026-11-16), and player/<page>.html opens on the current season when the player is in it.

    Each page shows the player's averages and record over every leg of its season, their all star
    points and, on a season's page, its hits. A season in which they hit no all star says so,
    with no rank and no hits. All Time covers exactly the seasons in the menu.
    """
    by_key = {s["key"]: s for s in seasons}
    rows = {s["key"]: {r["player"]: r for rs in s["table"].values() for r in rs} for s in seasons}
    hits = collections.defaultdict(list)
    for s in seasons:
        for h in s["hits"]:
            hits[(h["player"], s["key"])].append(h)
    # Each season's raw sums, under the name DartConnect has that season. A season's figures are
    # divided from its own sums; All Time adds the seasons' sums up and divides once.
    sums = {s["key"]: players.form_sums(s["recaps"]) for s in seasons}
    totals = {r["identity"]: r for r in career}

    for who, keys in SECTIONS.items():
        views = []
        for key in keys:
            season, spelt = by_key[key], SPELLING[(who, key)]
            row = rows[key].get(spelt) or no_hits_row(season, spelt)
            views.append((season, spelt, row, by_points(hits[(spelt, key)]),
                          sums[key].get(spelt, {})))
        name = views[0][1]
        for view in views:
            write(player_view(who, view[0]["key"]), season_page(who, name, view, views))
        if len(views) > 1:
            write(player_view(who, ALL_TIME), all_time_page(who, name, views, totals[who]))


def no_hits_row(season, name):
    """The points of a season in which the player threw darts but hit no all star: none, and no
    rank, because they are not on that season's board."""
    team = season["teams"].get(name)
    return {"player": name, "team": team, "division": season["division_of"].get(team),
            "points": 0, "hits": 0, "ppl": 0.0, "legs": season["legs_by_player"].get(name, 0),
            "rank": None, "of": None, "counts": {}}


def by_points(hits):
    """A player's hits, most points first; among equal points the latest night first, and inside a
    night the order the turns were thrown. Newest-first is the order the page always showed, but
    only because DartConnect's matches.json happens to list dates that way -- and that file is
    refetched while a season is live. Pinned here to fields the archived recap fixes, so which
    hits make a season's top three cannot shift on a refetch. Three stable sorts, last key first.
    """
    ordered = sorted(hits, key=lambda h: (h["match_id"], h["set_index"] or 0,
                                          h["game_number"] or 0))
    ordered.sort(key=lambda h: h["date"], reverse=True)
    ordered.sort(key=lambda h: -h["points"])
    return ordered


# What the averages count, said once on every player page, on its darts card. They were singles
# only until 2026-11-16, on the grounds that a doubles side's darts belong to the pair. But every
# turn names its thrower, so a side's darts and points split exactly between its players
# (players.turns_thrown), and DartConnect's own team averages count every leg as well.
LEGS_NOTE = ("Averages count every leg &mdash; singles, doubles and triples &mdash; from the "
             "player&rsquo;s own turns, as DartConnect&rsquo;s team averages on Standings do. "
             "Checkout % counts turns taken with 170 or less remaining; that is our definition, "
             "not DartConnect&rsquo;s.")

# The RECORD card's formats, as players.FORMATS orders them.
FORMAT_LABELS = {("singles", "01"): "SINGLES &rsquo;01", ("singles", "cricket"): "SINGLES CRICKET",
                 ("doubles", "01"): "DOUBLES &rsquo;01", ("doubles", "cricket"): "DOUBLES CRICKET",
                 ("triples", "01"): "TRIPLES &rsquo;01", ("triples", "cricket"): "TRIPLES CRICKET"}


def season_menu(who, here, views, up):
    """The SEASON menu at the top of a player's pages (owner, 2026-11-16): All Time when there are
    two or more seasons, then every season the player threw a dart in, in display order -- the
    same component as the All-Stars season picker. Every option is a plain link to a page the
    build writes, so it works with JavaScript off. `here` is the season key the page shows, or
    ALL_TIME; `up` climbs from this page to the site root."""
    options = []
    if len(views) > 1:
        options.append(("All Time", up + player_view(who, ALL_TIME), here == ALL_TIME))
    options += [(season_name(s), up + player_view(who, s["key"]), s["key"] == here)
                for s, *_rest in views]
    return C.picker("SEASON", "Season", here, options)


def player_top(who, name, here, views, up, back, line):
    """What every player page opens with: the back link (`back` is its label, link and the pages
    it returns to), the name, a line naming the division and team, and the SEASON menu."""
    label, href, back_from = back
    return [C.subheader(label, href, list(dict.fromkeys(back_from)), up=up),
            f"""  <div class="headline"><span>
    <h1 class="name">{esc(name)}</h1>
    <p class="name">{line}</p>
  </span></div>
""",
            season_menu(who, here, views, up)]


def season_page(who, name, view, views):
    """One season of a player's page: their averages and record over every leg of it, their all
    star points and rank, and the hits -- the best TOP_HITS, the rest folded behind "N MORE HITS".
    `view` is (season, the name DartConnect has that season, the division-table row, hits, sums)
    and `views` every season of the page. A season with no all star hit says so instead."""
    season, spelt, row, hits, sums = view
    up = "../" * player_view(who, season["key"]).count("/")
    division = row["division"]
    back_from = [board_href(season, division), board_href(season), "index.html"]
    if len(views) == 1:
        back_from.append(board_href(None))          # the All Time list opens this page
    # A season whose DartConnect name differs from the page's (spacing, punctuation, capitals)
    # says so, because that season's board shows it under that name.
    listed = f" &middot; listed as {esc(spelt)}" if spelt != name else ""
    body = player_top(who, name, season["key"], views, up,
                      (f"{division.upper()} ALL-STARS", board_href(season, division, up=up),
                       back_from),
                      f"{esc(division)} &middot; {esc(row['team'])}{listed}")

    title = "THE DARTS &middot; ALL LEGS" + (", SEASON TO DATE" if season["active"] else "")
    body.append(darts_card(title, players.form_figures(sums)))
    body.append(record_card(players.record(sums)))
    if row["rank"]:
        ranked = (f"{ordinal(row['rank'])} of {row['of']} in {esc(division)}. "
                  "Ranked within division only.")
    else:
        ranked = (f"No all star hits {'yet ' if season['active'] else ''}this season, so not on "
                  f"the {esc(division)} board.")
    # A match DartConnect hasn't closed counts in every figure above and below, so the note sits
    # in the points card's caption, ahead of the hits it explains.
    unclosed = not_final_note(len(season["open_by_player"].get(spelt, ())),
                              "this player&rsquo;s matches")
    body.append(points_card(row, f"{ranked} {PPL_NOTE}{unclosed}"))
    if hits:
        body.append(hit_list(hits))
    return C.page(f"PSDL All Star — {name}, {season['label']} {season['night']}", "".join(body),
                  "all-stars", depth=up.count("../"))


def all_time_page(who, name, views, total):
    """All Time on a player's page: their averages and record over every leg of every season in
    the menu, both nights, and their points as the All Time list has them (`total`, their
    career_table row). No hit list -- each season's page has its own."""
    up = "../" * player_view(who, ALL_TIME).count("/")
    nights = sorted({s["night"] for s, *_rest in views})
    together = (f"{' and '.join(nights)} nights together" if len(nights) > 1
                else "added together")
    sums = players.combine(view[4] for view in views)
    body = player_top(who, name, ALL_TIME, views, up,
                      ("ALL TIME ALL-STARS", board_href(None, up=up), [board_href(None)]),
                      f"{esc(total['division'])} &middot; {esc(total['team'])}")
    body.append(f"""  <div class="headline"><span>
    <h2 class="section">ALL TIME &middot; {len(views)} SEASONS</h2>
    <p>The {len(views)} seasons in the menu, {together}</p>
  </span></div>
""")
    body.append(darts_card("THE DARTS &middot; ALL LEGS, ALL TIME", players.form_figures(sums)))
    body.append(record_card(players.record(sums)))
    body.append(points_card(total, PPL_NOTE))
    unclosed = not_final_note(sum(len(s["open_by_player"].get(spelt, ()))
                                  for s, spelt, *_rest in views),
                              "this player&rsquo;s matches", " on the season&rsquo;s page")
    body.append('  <p class="caption">Pick a season above for its hits, each one linked to its '
                f'turn on DartConnect.{unclosed}</p>\n')
    return C.page(f"PSDL All Star — {name}, All Time", "".join(body), "all-stars",
                  depth=up.count("../"))


def darts_card(title, form):
    """A player's averages over every leg of a season, or of All Time, with LEGS_NOTE -- each page
    has one darts card, so the note appears once. A figure with nothing to divide (no '01 legs,
    say) is an em dash; LEG WINS always has legs, since every page's season has some."""
    # Fixed places, as DartConnect prints them and the team pages show them: 49.00, not 49.0.
    def stat(label, value, places, suffix=""):
        shown = "&mdash;" if value is None else f"{value:.{places}f}{suffix}"
        return f'<span class="stat"><b class="num">{shown}</b><small>{label}</small></span>'

    return f"""  <div class="card darts">
    <h2>{title}</h2>
    <div class="statgrid">
      {stat("3-DART AVG", form["three_dart_avg"], 2)}
      {stat("MARKS PER RD", form["mpr"], 2)}
      {stat("FIRST 9", form["first_nine"], 2)}
      {stat("CHECKOUT", form["checkout_pct"], 1, "%")}
      {stat("LEG WINS", form["leg_win_pct"], 1, "%")}
      {stat("OPP 3DA", form["opp_three_dart"], 2)}
    </div>
    <p class="caption" style="margin:12px 0 0">{LEGS_NOTE}</p>
  </div>
"""


def record_card(record):
    """Legs won and lost in each format the player has a leg in, in match order (owner,
    2026-11-16) -- players.record. A format with no legs is left out rather than shown as 0-0."""
    stats = "\n      ".join(f'<span class="stat"><b class="num">{won}&ndash;{lost}</b>'
                            f'<small>{FORMAT_LABELS[fmt]}</small></span>'
                            for fmt, won, lost in record)
    return f"""  <div class="card record">
    <h2>RECORD &middot; LEGS WON&ndash;LOST</h2>
    <div class="statgrid">
      {stats}
    </div>
  </div>
"""


def points_card(row, caption=""):
    """All star points, hits and PPL: a season's division-table row, or a career_table row."""
    if caption:
        caption = f'\n    <p class="caption" style="margin:12px 0 0">{caption}</p>'
    return f"""  <div class="card">
    <h2>ALL STAR POINTS</h2>
    <div class="statgrid three">
      <span class="stat"><b class="num">{row['points']:,}</b><small>POINTS</small></span>
      <span class="stat"><b class="num">{row['hits']}</b><small>HITS (AS)</small></span>
      <span class="stat"><b class="num">{row['ppl']:g}</b><small>PPL</small></span>
    </div>{caption}
  </div>
"""


def hit_list(hits):
    """A season's hits, most points first (by_points): the best TOP_HITS, the rest folded into a
    <details>, so every one is still in the markup and opens without JavaScript."""
    body = [f'  <div class="headline"><span><h2 class="section">THE {len(hits)} HIT'
            f'{"S" if len(hits) != 1 else ""}</h2>'
            f'<p>Tap any hit for the turn behind it</p></span></div>\n']

    best = max((h["turn_value"] for h in hits if h["game"] != "Cricket"), default=None)
    flagged = False
    rows = []
    for h in hits:
        detail = h["detail"]
        if not flagged and best and h["turn_value"] == best and h["game"] != "Cricket":
            detail, flagged = "Best turn of the season", True
        rows.append(f"""  <div class="hit">
    <span class="chip{' rare' if h['rare'] else ''}">{esc(h['display'])}</span>
    <span class="hit-main">
      <b>{esc(detail)}</b>
      <small>{esc(h['game'])} &middot; {esc(events._pretty_date(h['date']))} &middot;
      {C.recap_link(h)}{C.not_final(h)}</small>
    </span>
    <span class="hit-val num">{h['points']}</span>
  </div>
""")
    body.extend(rows[:TOP_HITS])
    rest = len(rows) - TOP_HITS
    if rest > 0:
        body.append(f'  <details class="more-hits">\n    <summary>{rest} MORE HIT'
                    f'{"S" if rest != 1 else ""}{icon("chevron", tokens.COLOURS["gold"], 15)}'
                    f'</summary>\n')
        body.extend(rows[TOP_HITS:])
        body.append("  </details>\n")
    return "".join(body)


def ordinal(n):
    if 10 <= n % 100 <= 20:
        return f"{n}th"
    return f"{n}{ {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th') }"


# ---------------------------------------------------------------- schedule

def build_schedule(season, leagues):
    """The Schedule tab for one night's league: every match night still to come, from
    DartConnect's lineups feed. Tuesday's is schedule.html, Monday's schedule-monday.html, and
    the league picker at the top switches between them (owner, 2026-11-12).

    Complete with JavaScript off -- every night and every fixture is in the markup, in date order.
    app.js adds the division and team filters, and works out from the clock which night is live
    (fixtures.py explains why a static build cannot know). Tonight is always the first night on
    the page, so a live night is already at the top: the script only gilds it, and hides nights
    that are over. That gilded first night is where a "watch live" link will go.

    Tuesday's is written to matches.html too, so links to the old Match tab still land somewhere
    useful. A one-division league keeps its division menu: app.js's filters hang on it.
    """
    nights = season["fixtures"]
    divisions = season["divisions"]
    to_play = sum(1 for night in nights for f in night["fixtures"] if "bye" not in f)
    picker = league_picker(leagues, season, None, lambda s, _d: schedule_href(s))
    # Each league's menu remembers its own last choice on this phone.
    store = "" if season["primary"] else f' data-store="psdl-schedule-division-{season["night"].lower()}"'

    def team_link(label, team, cls="fx-team"):
        return (f'<a class="{cls}" href="{team_href(team, season)}"><b class="name">{esc(team)}</b>'
                f'<small>{label}</small></a>')

    # Home on the left, away on the right, as on a scoreboard. Each team links to its page.
    def fixture_row(f):
        attrs = f'data-division="{slug(f["division"])}"'
        division = f'<small class="fx-div">{esc(f["division"].upper())}</small>'
        if "bye" in f:
            return (f'  <div class="fixture bye" {attrs} data-row="{esc(f["bye"])}">\n'
                    f'    {division}\n'
                    f'    <span class="fx-teams">{team_link("BYE", f["bye"])}</span>\n  </div>\n')
        return (f'  <div class="fixture" {attrs} data-row="{esc(f["home"])} {esc(f["away"])}">\n'
                f'    {division}\n'
                f'    <span class="fx-teams">{team_link("HOME", f["home"])}<span class="fx-v">v</span>'
                f'{team_link("AWAY", f["away"], "fx-team away")}</span>\n  </div>\n')

    if not nights:
        body = [C.header("MATCH SCHEDULE"),
                C.statusbar(season["standings"]["leagueInfo"]["season_label"].upper()),
                picker,
                '  <div class="headline"><span><h1>UPCOMING</h1>'
                '<p>No upcoming matches on the DartConnect schedule.</p></span></div>\n']
    else:
        first = nights[0]
        options = "\n      ".join(
            ['<option value="">All divisions</option>'] +
            [f'<option value="{slug(d)}">{esc(d)}</option>' for d in divisions])
        body = [C.header("MATCH SCHEDULE"),
                C.statusbar(f"NEXT · {events._pretty_date(first['date'])}"),
                picker,
                f"""  <div class="sched-controls" hidden>
  <div class="filter">
    <label for="division" class="vh">Division</label>
    <select id="division"{store}>
      {options}
    </select>
    <span class="chevron">{icon("chevron", tokens.COLOURS["muted"], 16)}</span>
  </div>
  <label for="team-find" class="vh">Find a team</label>
  <div class="search">{icon("search", size=17)}
    <input id="team-find" type="search" placeholder="Find a team" autocomplete="off">
  </div>
  </div>
  <div class="headline"><span><h1>UPCOMING</h1>
    <p><span id="fx-count" class="num">{to_play}</span> <span id="fx-noun">{"match" if to_play == 1 else "matches"}</span> still to play</p></span></div>
"""]
        for night in nights:
            when = fixtures.clock(night["time"])
            if night["week"]:
                when = f"WEEK {night['week']} &middot; {when}"
            body.append(f"""  <section class="night" data-start="{night['start']}">
  <div class="headline">
    <span><h2 class="section">{esc(events._pretty_date(night['date']))}</h2><p>{when}</p></span>
    <span class="note live-tag" hidden>LIVE NOW</span>
  </div>
""")
            body.extend(fixture_row(f) for f in night["fixtures"])
            body.append("  </section>\n")
        body.append('  <p class="caption" id="no-fixtures" hidden>No upcoming matches for that '
                    'selection.</p>\n')
        body.append('  <p class="caption">Straight from DartConnect&rsquo;s schedule. Home is the '
                    'team DartConnect lists first. Times are New York time. On match night, '
                    'tonight&rsquo;s matches turn gold from first darts until midnight. Tap a team '
                    'for its players.</p>\n')

    named = "" if season["primary"] else f", {season['night']}"
    page = C.page(f"PSDL All Star — Schedule{named}", "".join(body), "schedule")
    write(schedule_href(season), page)
    if season["primary"]:
        write("matches.html", page)


# ---------------------------------------------------------------- team

def build_teams(season, table, form):
    """One page per standings competitor of one night's current season, reached by tapping its
    row on that league's Standings.

    The list comes from standings (CLAUDE.md data rule 6), not from who has scored, so every
    standings row has a page to open -- including a team with no all star hits yet.

    Every roster row shows GP, the league nights the player has played, and a gold check mark
    once that reaches the playoff minimum for the division (players.playoff_minimum).
    """
    scored = {r["player"]: r for rows in table.values() for r in rows}

    # The roster is everyone who has thrown for the team, scorers or not. season["teams"] already
    # resolves renamed teams through DartConnect's id and leaves out the -SHORT- marker.
    team_of = dict(season["teams"])
    for player, row in scored.items():
        team_of.setdefault(player, row["team"])
    roster = collections.defaultdict(list)
    for player, team in team_of.items():
        roster[team].append(player)

    # Each team's matches DartConnect has not closed, by DartConnect's team id (data rule 7).
    unclosed = collections.Counter()
    open_ids = {m["id"] for m in open_matches(season)}
    for _division, _date, m in events.fetch.iter_matches(season["schedule"]):
        if m["dc_match_id"] in open_ids:
            for side in (m.get("left") or {}, m.get("right") or {}):
                unclosed[side.get("id")] += 1

    for c in season["standings"]["competitors"]:
        team = players.clean_team(c["team_name"])
        names = roster.get(team, [])
        rows = sorted((scored[p] for p in names if p in scored),
                      key=lambda r: (-r["points"], r["player"]))
        zero = sorted(p for p in names if p not in scored)
        played = {p: len(season["nights_by_player"].get(p, ())) for p in names}
        write(team_href(team, season), team_page(team, c["division"], rows, zero, form, played,
                                                 season["season_nights"].get(c["division"]),
                                                 season, unclosed[c["id"]]))


def roster_stats(nights, form):
    """GP, then the '01 average and cricket MPR over every leg -- labelled and formatted as on the
    standings rows a captain has just tapped through from (two decimals, as DartConnect prints
    them). Those team averages count every leg too, and a team's players add up to them.

    GP is league nights played, and always present: the roster and the count come from the same
    turn records. The averages are omitted when neither is known; a single unknown (a player who
    has thrown only cricket, say) is an em dash.
    """
    parts = [f"GP {nights}"]
    form = form or {}
    three, mpr = form.get("three_dart_avg"), form.get("mpr")
    if three is not None or mpr is not None:
        shown = lambda v: "&mdash;" if v is None else f"{v:.2f}"
        parts += [f"&rsquo;01 {shown(three)}", f"CRK {shown(mpr)}"]
    return f'\n      <small class="num">{" &middot; ".join(parts)}</small>'


def eligible_mark(nights, need):
    """The gold check mark after a playoff-eligible player's name, or nothing.

    Nothing at all while the season length is unknown (`need` is None) -- never a guessed one.
    The SVG is decoration; the words are for screen readers.
    """
    if need is None or nights < need:
        return ""
    return (f'<span class="eligible">{icon("check", tokens.COLOURS["gold"], 16)}'
            f'<span class="vh">, playoff eligible</span></span>')


def team_page(team, division, rows, zero, form, played, season_nights, season, unclosed=0):
    """`played` maps each player on the roster to league nights played; `season_nights` is how
    many nights each team in the division plays this season, or None if nobody has said;
    `season` is the night's current season -- its standings are the back link, and each name
    with player pages opens that season's page. `unclosed` counts the team's matches DartConnect
    has not closed, which its figures already include."""
    key = season["key"]
    need = players.playoff_minimum(season_nights) if season_nights else None
    total = sum(r["points"] for r in rows)
    hits  = sum(r["hits"] for r in rows)
    standings = standings_href(season, division)
    back_from = [standings] + [p for p in (standings_href(season),) if p != standings]
    body = [C.subheader(f"{division.upper()} STANDINGS", f"../{standings}",
                        back_from, up="../"),
            f"""  <div class="headline"><span>
    <h1 class="name">{esc(team)}</h1>
    <p>{esc(division)} &middot; captain&rsquo;s roll-up</p>
  </span></div>
  <div class="card"><div class="statgrid three">
    <span class="stat"><b class="num">{total:,}</b><small>TEAM PTS</small></span>
    <span class="stat"><b class="num">{hits}</b><small>HITS</small></span>
    <span class="stat"><b class="num">{len(rows)}</b><small>SCORED</small></span>
  </div></div>
"""]
    for r in rows:
        body.append(f"""  <a class="row" href="{player_href(r['player'], key, '../')}">
    <span class="row-rank num ordinal">{ordinal(r['rank'])}</span>
    <span class="row-main"><b class="name">{esc(r['player'])}{eligible_mark(played[r['player']], need)}</b>{roster_stats(played[r['player']], form.get(r['player']))}
      <span class="chips">{C.chips_for(r['counts'], allstar.RARE)}</span>
    </span>
    <span class="row-pts"><b class="num">{r['points']:,}</b><span>PTS</span></span>
  </a>
""")
    # Teammates who have thrown but not yet hit an all star this season. One with an all star in
    # another season has pages, and this season is one of them (plan_sections), so the row opens
    # it; for anyone else no player page exists, and the row is not a link.
    for name in zero:
        tag, href = (("a", f' href="{player_href(name, key, "../")}"') if has_page(name)
                     else ("div", ""))
        body.append(f"""  <{tag} class="row"{href}>
    <span class="row-rank num ordinal">&mdash;</span>
    <span class="row-main"><b class="name">{esc(name)}{eligible_mark(played[name], need)}</b>{roster_stats(played[name], form.get(name))}
      <small>No all star hits yet</small>
    </span>
    <span class="row-pts"><b class="num">0</b><span>PTS</span></span>
  </{tag}>
""")
    if rows or zero:
        eligible = ""
        if need is not None:
            mark = f'<span class="eligible">{icon("check", tokens.COLOURS["gold"], 13)}</span>'
            eligible = (f' A gold check mark {mark} means '
                        f'playoff eligible: played at least {need} of the {season_nights} nights '
                        f'each {esc(division)} team plays (Rulebook &sect;H.2).')
        body.append(f'  <p class="caption">Ranks are within {esc(division)}. GP is league nights '
                    f'played &mdash; one game in a night counts.{eligible} &rsquo;01 and CRK '
                    'average every leg &mdash; singles, doubles and triples &mdash; from each '
                    'player&rsquo;s own turns, as the team averages on Standings do. Tap a name '
                    'for the turns behind the total.'
                    f'{not_final_note(unclosed, "this team&rsquo;s matches", ON_PLAYER_PAGES)}'
                    '</p>\n')
    else:
        body.append('  <p class="caption">Nobody has thrown for this team yet.</p>\n')
    return C.page(f"PSDL All Star — {team}", "".join(body), "standings", depth=1)


# ---------------------------------------------------------------- standings

def dash(value):
    """A DartConnect figure, or an em dash when it is missing. The dash is markup, so it must not
    pass through esc() -- that would print a literal '&mdash;' on a team that has yet to play."""
    return esc(value) if value not in (None, "") else "&mdash;"


def build_standings(leagues):
    """Standings for the current season of each night. The league picker at the top switches
    between them (owner, 2026-11-12); Tuesday's are the pages the tab has always opened."""
    for season in leagues:
        build_league_standings(season, leagues)


def build_league_standings(season, leagues):
    competitors = season["standings"]["competitors"]
    div_meta = {d["division"]: d for d in season["standings"].get("leagueDivisions", [])}
    divisions = season["divisions"]

    for division in divisions:
        teams = sorted([c for c in competitors if c["division"] == division],
                       key=lambda c: c["rank"])
        meta = div_meta.get(division, {})
        body = [C.header("LEAGUE STANDINGS"),
                C.statusbar(f"{season['standings']['leagueInfo']['season_label'].upper()} "
                            f"· {season['night'].upper()}"),
                league_picker(leagues, season, division, standings_href)]
        if len(divisions) > 1:
            body.append(C.division_nav(divisions, division,
                                       lambda d: standings_href(season, d)))
        body.append(f"""  <div class="headline">
    <span><h1>{esc(division.upper())}</h1>
    <p>{len(teams)} teams</p></span>
    <span class="note">DIVISION AVERAGE<br>&rsquo;01 {dash(meta.get('ppr'))}
    &middot; CRK {dash(meta.get('mpr'))}</span>
  </div>
""")
        for c in teams:
            diff = c["leg_wins"] * 2 - c["leg_count"]
            played = c["matches"]
            team = players.clean_team(c["team_name"])
            body.append(f"""  <a class="row" href="{team_href(team, season)}">
    <span class="row-rank num{' top' if c['rank'] <= 3 else ''}">{c['rank']}</span>
    <span class="row-main">
      <b class="name">{esc(team)}</b>
      <small>MP {played} &middot; MW {c['win']} &middot;
      {f"LW {c['leg_win_perc']}% &middot; L {diff:+d}" if played else "yet to play"}</small>
      <small>&rsquo;01 {dash(c['ppr'])} &middot; CRK {dash(c['mpr'])}</small>
    </span>
    <span class="row-pts"><b class="num">{c['league_points']}</b><span>PTS</span></span>
  </a>
""")
        body.append('  <p class="caption">PTS league points &middot; MP matches played &middot; '
                    'MW matches won &middot; LW leg win rate &middot; L leg differential &middot; '
                    '&rsquo;01 and CRK are the team&rsquo;s scoring averages. '
                    'Straight from DartConnect. Tap a team to see its players.</p>\n')
        page = C.page(f"PSDL All Star — {division} standings", "".join(body), "standings")
        write(standings_href(season, division), page)
        # The league's own address -- standings.html for Tuesday -- is its first division.
        landing = standings_href(season)
        if division == divisions[0] and landing != standings_href(season, division):
            write(landing, page)


# ---------------------------------------------------------------- awards

def awards_href(season, up=""):
    """The Awards index for a night: awards.html for Tuesday, awards-monday.html for Monday."""
    if season["primary"]:
        return f"{up}awards.html"
    return f"{up}awards-{season['night'].lower()}.html"


def award_detail_href(season, key, up=""):
    """A single award's detail page: award/<key>.html for Tuesday, award/monday-<key>.html."""
    if season["primary"]:
        return f"{up}award/{key}.html"
    return f"{up}award/{season['night'].lower()}-{key}.html"


def award_hit(h, up="", lead="", extra=False):
    """One award entry: who threw it, for which team, the turn's value, and the recap behind it.

    `lead` sits left of the name -- a rank on a ranked table, a chip on a club list, or nothing.
    """
    return f"""  <div class="hit"{' data-extra' if extra else ''}>{lead}
    <span class="hit-main">
      <a href="{player_href(h['player'], h.get('season'), up)}"><b class="name">{esc(h['player'])}</b></a>
      <small class="name">{esc(h.get('team', ''))} &middot; {esc(h.get('division', ''))}</small>
      <small>{esc(h['game'])} &middot; {esc(events._pretty_date(h['date']))} &middot;
      {C.recap_link(h)}{C.not_final(h)}</small>
    </span>
    <span class="hit-val num">{h['turn_value']}</span>
  </div>
"""


def rank_lead(h):
    return f'\n    <span class="row-rank num{" top" if h["rank"] <= 3 else ""}">{h["rank"]}</span>'


def chip_lead(h):
    return f'\n    <span class="chip rare">{esc(h["display"])}</span>'


def both_nights(leagues):
    """The status bar for a page about both nights' current seasons: 'FALL 2026 · BOTH NIGHTS'."""
    labels = []
    for s in leagues:
        if s["label"].upper() not in labels:
            labels.append(s["label"].upper())
    return f"{' / '.join(labels)} · BOTH NIGHTS"


def build_awards(leagues):
    """The Awards tab: one page per night, behind the LEAGUE picker (owner, 2026-11-12).

    Each night's Awards page shows that night's holders only. Largest Check-In and Largest
    Checkout are awarded separately per night. The Awards tab opens Tuesday's page.
    """
    for season in leagues:
        build_league_awards(season, leagues)


def build_league_awards(season, leagues):
    """Awards index and detail pages for one night."""
    data = awards.compute_all(season["hits"], season["table"])
    leaders = [(season, d, season["table"].get(d, [])[:5]) for d in season["divisions"]]
    picker = league_picker(leagues, season, None, lambda s, _d: awards_href(s))

    body = [C.header("AWARDS"),
            C.statusbar(f"{season['label'].upper()} · {season['night'].upper()}"),
            picker,
            f'  <div class="headline"><span><h1>AWARDS</h1>'
            f'<p>Who holds each award, season to date &middot; all from '
            f'DartConnect</p></span></div>\n']

    shows_ppl = False
    for award in awards.AWARDS:
        key, kind, entries = award["key"], award["kind"], data[award["key"]]
        body.append(f'  <div class="headline"><span>'
                    f'<h2 class="section">{esc(award["title"].upper())}</h2>'
                    f'<p>{esc(award["blurb"])}</p></span></div>\n')
        holders, more = [], None
        if kind == "division":
            holders = [player_row(rows[0], rank=None, division=True, key=season["key"])
                       for _s, _d, rows in leaders if rows]
            shows_ppl = shows_ppl or bool(holders)
            depth = max((len(rows) for _s, _d, rows in leaders), default=0)
            if depth > 1:
                more = f"TOP {depth} IN EACH DIVISION"
        elif kind == "one":
            first = [h for h in entries if h["rank"] == 1]
            holders = [award_hit(h) for h in first]
            if len(entries) > len(first):
                more = "FULL LEAGUE TABLE"
        elif kind == "many":
            holders = [award_hit(h, lead=chip_lead(h)) for h in entries]

        if not holders:
            body.append('  <p class="caption">Nobody yet this season.</p>\n')
            continue
        body.extend(holders)
        if more:
            body.append(f'  <a class="btn" href="{award_detail_href(season, key)}">{more}'
                        f'{icon("chevron", tokens.COLOURS["gold"], 15)}</a>\n')

    # The division leaders' rows carry a PPL, so the page says what it is.
    ppl = f" {PPL_NOTE}" if shows_ppl else ""
    unclosed = not_final_note(len(open_matches(season)), "this season&rsquo;s matches")
    body.append('  <p class="caption">Every number traces back to DartConnect &mdash; tap a '
                'name for the player&rsquo;s turns, or a set and game to open the match '
                f'recap.{ppl}{unclosed}</p>\n')
    named = "" if season["primary"] else f", {season['night']}"
    write(awards_href(season),
          C.page(f"PSDL All Star — Awards{named}", "".join(body), "awards"))

    for award in awards.AWARDS:
        key = award["key"]
        write(award_detail_href(season, key),
              award_page(award, data[key], leaders, season, leagues))


def award_page(award, entries, leaders, season, leagues):
    key = award["key"]
    kind = award["kind"]

    index = awards_href(season, up="../")
    back_from = [awards_href(s) for s in leagues]
    body = [C.subheader("AWARDS", index, back_from, up="../"),
            league_picker(leagues, season, None,
                          lambda s, _d: award_detail_href(s, key, up="../"))]

    if kind == "division":
        body.append(f'  <div class="headline"><span><h1>{esc(award["title"].upper())}</h1>'
                    f'<p>{esc(award["blurb"])}</p></span></div>\n')
        for _s, division, rows in leaders:
            body.append(f'  <div class="headline"><span>'
                        f'<h2 class="section">{esc(division.upper())}</h2>'
                        f'</span></div>\n')
            if not rows:
                body.append('  <p class="caption">No scores yet in this division.</p>\n')
                continue
            for row in rows:
                if row["rank"] == 1:
                    body.append(leader_card(row, up="../", key=season["key"]))
                else:
                    body.append(player_row(row, up="../", key=season["key"]))
            full = season["table"].get(division, [])
            if len(full) > len(rows):
                body.append(f'  <a class="btn" href="{board_href(season, division, up="../")}">'
                            f'FULL {esc(division.upper())} TABLE'
                            f'{icon("chevron", tokens.COLOURS["gold"], 15)}</a>\n')
        if any(rows for _s, _d, rows in leaders):
            body.append(f'  <p class="caption">{PPL_NOTE}</p>\n')
    elif kind == "many":
        body.append(f'  <div class="headline"><span><h1>{esc(award["title"].upper())}</h1>'
                    f'<p>{esc(award["blurb"])}</p></span></div>\n')
        if not entries:
            body.append('  <p class="caption">Nobody yet this season. '
                        'Check back after more match nights.</p>\n')
        else:
            body.append(f'  <div class="headline"><span>'
                        f'<p>{len(entries)} qualifying hit{"s" if len(entries) != 1 else ""}</p>'
                        f'</span></div>\n')
            for h in entries:
                body.append(award_hit(h, up="../", lead=chip_lead(h)))
    elif kind == "one":
        body.append(f'  <div class="headline"><span><h1>{esc(award["title"].upper())}</h1>'
                    f'<p>{esc(award["blurb"])}</p></span></div>\n')
        if not entries:
            body.append('  <p class="caption">Nobody yet this season. '
                        'Check back after more match nights.</p>\n')
        else:
            body.append(f'  <p class="caption">Ranked across every {season["night"]} division '
                        '&mdash; each night awards its own. Ties share a place.</p>\n')
            for i, h in enumerate(entries):
                body.append(award_hit(h, up="../", lead=rank_lead(h), extra=i >= PREVIEW_ROWS))
            if len(entries) > PREVIEW_ROWS:
                body.append(show_all_button(f"SHOW ALL {len(entries)}"))

    unclosed = not_final_note(len(open_matches(season)), "this season&rsquo;s matches")
    if unclosed:
        body.append(f'  <p class="caption">{unclosed.strip()}</p>\n')
    named = "" if season["primary"] else f", {season['night']}"
    return C.page(f"PSDL All Star — {award['title']}{named}", "".join(body), "awards", depth=1)


# ---------------------------------------------------------------- feed

def feed_card(evt):
    href = evt["link_href"]
    is_external = href.startswith("http")
    target = ' target="_blank" rel="noopener"' if is_external else ""

    if evt["icon_type"] == "chip":
        rare = evt["icon_name"] in allstar.RARE
        icon_html = (f'\n    <span class="chip{" rare" if rare else ""}">'
                     f'{esc(evt["icon_name"])}</span>')
    else:
        icon_html = f'\n    {icon(evt["icon_name"], tokens.COLOURS["gold"], 20)}'

    div_label = f"{esc(evt['division'])}" if evt.get("division") else ""

    return f"""  <a class="feed-card" href="{href}"{target}>{icon_html}
    <span class="feed-body">
      <b>{esc(evt['headline'])}</b>
      <span>{esc(evt['body'])}</span>
      <small>{div_label}{C.not_final(evt)}</small>
    </span>
  </a>
"""


def build_feed(leagues):
    """The Feed: the league at large -- the current season of both nights, grouped by night
    (owner, 2026-11-12). Leader cards link the right night's board and standings."""
    feed_events = feed.generate_events(
        leagues, board_href=lambda s, d: board_href(s, d),
        standings_href=lambda s, d: standings_href(s, d),
        award_href=lambda s, key: award_detail_href(s, key))

    body = [C.header("NEWS FEED"),
            C.statusbar(both_nights(leagues)),
            f'  <div class="headline"><span><h1>NEWS FEED</h1>'
            f'<p>{len(feed_events)} events this season, Monday and Tuesday</p>'
            f'</span></div>\n']

    if not feed_events:
        body.append('  <p class="caption">Nothing posted yet.</p>\n')
    else:
        current_group = None
        for evt in feed_events:
            group = (evt["date"], evt["night"])
            if group != current_group:
                current_group = group
                night_label = f"{evt['night'].upper()} NIGHT"
                date_label = events._pretty_date(evt["date"])
                week_label = f"Week {evt['week']}"
                actual_day = feed.weekday_name(evt["date"])
                if actual_day and actual_day != evt["night"]:
                    week_label += f" &middot; played on {actual_day}"
                body.append(f'  <div class="headline"><span>'
                            f'<h2 class="section">{night_label} &middot; '
                            f'{esc(date_label)}</h2>'
                            f'<p>{week_label}</p></span></div>\n')
            body.append(feed_card(evt))

    unclosed = not_final_note(sum(len(open_matches(s)) for s in leagues),
                              "this season&rsquo;s matches")
    body.append('  <p class="caption">Every event is computed from DartConnect data. '
                'Achievement cards link to the turn behind them; leader changes link '
                f'to the leaderboard.{unclosed}</p>\n')
    write("feed.html", C.page("PSDL All Star — Feed", "".join(body), "feed"))


# ---------------------------------------------------------------- output

_written = []


def write(relpath, content):
    """Write one page. A path written twice means two pages collided -- two players or teams whose
    names slug alike, or two seasons with one key -- and one would silently replace the other."""
    if relpath in _written:
        raise RuntimeError(f"{relpath} would be written twice -- two pages share a file name")
    path = OUT / relpath
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    _written.append(relpath)


def main():
    if OUT.exists():
        shutil.rmtree(OUT)                      # keeps builds byte-reproducible
    OUT.mkdir(parents=True)

    C.BUILD_DATE = datetime.date.today().isoformat()

    # Every season of both nights, the Tuesday league's current season first. That one is the
    # home season: the Schedule, Standings, team pages, Awards and the Feed show it.
    seasons = events.load_all()
    season = seasons[0]
    if not is_home(season):
        raise RuntimeError(f"expected the Tuesday league's current season first, got "
                           f"{season['label']} {season['night']}")
    for s in seasons:
        if s["missing"]:
            print(f"  ! {len(s['missing'])} match recaps missing from {s['label']} "
                  f"{s['night']} -- run scraper/fetch.py", file=sys.stderr)
        s["table"] = players.division_table(s["hits"], s["legs_by_player"])
        s["divisions"] = events.divisions(s)
    career = players.career_table(seasons)
    plan_sections(seasons)

    # The current season of each night -- Tuesday first. Standings, the Schedule and team pages
    # are per night (with a league picker); Awards and the Feed take both together.
    league_rank = {league: i for i, (league, _night) in enumerate(events.fetch.LEAGUES)}
    leagues = sorted((s for s in seasons if s["current"]),
                     key=lambda s: league_rank.get(s["league"], len(league_rank)))
    for s in leagues:
        if not s["season_nights"]:
            print(f"  ! no season length for {s['label']} {s['night']} in "
                  f"players.SEASON_NIGHTS -- its team pages show GP without playoff check marks",
                  file=sys.stderr)

    (OUT / "app.css").write_text(tokens.stylesheet(), encoding="utf-8")
    shutil.copy(ROOT / "site" / "app.js", OUT / "app.js")
    (OUT / "assets").mkdir()
    for asset in SHIPPED_ASSETS:
        shutil.copy(ROOT / "design" / "assets" / asset, OUT / "assets" / asset)

    build_all_stars(seasons, career)
    build_players(seasons, career)
    for s in leagues:
        build_schedule(s, leagues)
        build_teams(s, s["table"], players.form_stats(s["recaps"]))
    build_standings(leagues)
    build_awards(leagues)
    build_feed(leagues)

    # A bracketed placeholder must never reach a real page.
    leftovers = []
    for path in OUT.rglob("*.html"):
        text = path.read_text(encoding="utf-8")
        for marker in ("[TEAM NAME]", "[OPPONENT TEAM]", "[MPR]", "[ALL STAR CUT]"):
            if marker in text:
                leftovers.append(f"{path.relative_to(OUT)}: {marker}")
        if re.search(r"(?<![A-Za-z0-9])None(?![A-Za-z0-9])", text):
            leftovers.append(f"{path.relative_to(OUT)}: None")
    if leftovers:
        print("\n  ! placeholders left in output:", file=sys.stderr)
        for item in leftovers[:10]:
            print(f"      {item}", file=sys.stderr)
        return 1

    print(f"built {len(_written)} pages into {OUT}")
    print(f"  {len(SECTIONS)} players on {len([r for r in _written if r.startswith('player/')])} "
          f"player pages, "
          f"{len([r for r in _written if r.startswith('team/')])} teams, "
          f"{len([r for r in _written if r.startswith('award/')])} awards")
    for s in leagues:
        upcoming = [f for night in s["fixtures"] for f in night["fixtures"] if "bye" not in f]
        print(f"  {s['night']} schedule: {len(upcoming)} upcoming matches over "
              f"{len(s['fixtures'])} nights")
    print(f"  all-stars: {len(seasons)} seasons, "
          f"{len([r for r in _written if r.startswith('all-stars-')])} past-season and All Time "
          f"boards, {len(career)} players all time")
    return 0


if __name__ == "__main__":
    sys.exit(main())
