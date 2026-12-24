# PSDL All Star Points — Project Summary

> **Living document.** Update this at the end of any working session. It is the handoff file for
> future agent sessions — read it first, before exploring the code.

**Last updated:** 2026-12-24
**Owner:** cjpospisil20@gmail.com
**Status:** Live at <https://psdartleague.com/>, rebuilt by GitHub Actions at 2 AM New York time
the morning after each match night — 1,169 static pages from 519 archived matches across six seasons of both nights (Monday
and Tuesday leagues, back to Fall 2025), plus each night's Schedule of match nights still to come.
Built for a phone; from 768px it opens out into a desktop layout. Not yet reconciled with the
commissioners. ROADMAP Steps 1–3 complete; Step 15's domain and HTTPS done early; part of Step 10
(the Schedule), Step 5's responsive shell and the Phase 2 season selector done early.

---

## What this project is

Automate All Star Points for the Park Slope Dart League (PSDL) and publish them on a PSDL-owned
dashboard, replacing 2–3 hours per week of manual commissioner data entry.

Full scope, impact numbers and timeline: **`brds/psdl-all-star-points-automation-2026-09-18.md`**.
The design contract for the app — colours, type, the stat vocabulary, the hard requirements:
**`DESIGN-SPEC.md`**, with six static mockup screens in `design/`. Project conventions: **`CLAUDE.md`**.

---

## Decisions already made — do not re-litigate these

| Decision | Detail |
|---|---|
| **Rebuild, don't integrate** | `yourleaguestats.com` is the legacy site being replaced. Do **not** pull data from it, migrate its data, or seek cooperation from whoever runs it. All its data originated in DartConnect anyway. It is referenced only as a model for column layout. |
| **DartConnect names are authoritative** | Whatever name DartConnect has is the name we use. **No** reconciliation, alias maps, or fuzzy matching against legacy names. Normalize display artifacts only (e.g. stray quoting in `Anaelechi "Lay""" Owunwanne`). |
| **No vendor relationship** | PSDL asked DartConnect for API access and was ghosted. The approach deliberately needs nothing from them. |
| **Paper sheets continue regardless** | The league runs them anyway, so parallel-running is free validation, not a cost. |
| **Owner approves and operates** | No board sign-off needed. Commissioner sign-off matters only at the reconciliation step. |
| **Go live ASAP**, mid-season Fall 2026 | Backfill of prior seasons is explicitly out of scope for launch. |

---

## How the data works

DartConnect's recap site is a **Laravel/Inertia app** — each page embeds its full match payload as
JSON in the root element's `data-page` attribute. This is *not* conventional screen scraping: there
are no CSS selectors or DOM structure to break when they restyle.

PSDL plays two nights, and DartConnect runs each as its own league: **Tuesday `ParkSDL`** and
**Monday `ParkSlopeDLM`**. Both go back to Fall 2025 on DartConnect and no further. The core public,
unauthenticated endpoints (`fetch.py`'s docstring lists all five):

```
GET  https://tv.dartconnect.com/league/{league}                      # the league's seasons
POST https://tv.dartconnect.com/api/league/{league}/matches/{season}  # schedule + dc_match_ids
GET  https://recap.dartconnect.com/games/{dc_match_id}                # full turn-by-turn detail
```

**DartConnect's API ignores `{league}`**: `/api/league/ParkSDL/matches/25432` returns Monday's
season 25432. `fetch.py` only asks for a season under the league whose page listed it, and checks
what comes back before writing it.

A turn record:

```json
{"name": "Josh Hollenberg", "turn_score": 125, "current_score": 219,
 "notable": 125, "color": "TON 25"}
```

### The two rules that matter most

**1. For 01 games, ignore DartConnect's `notable` flag — compute from `turn_score`.**
DartConnect flags 01 turns at **100+** ("TON"). PSDL's threshold is **95+**. Trusting their flag
silently drops every 95–99 all star in the league. `turn_score` exists on every turn, so we apply
PSDL's rules ourselves and are immune to changes in their highlighting.

**2. For cricket, do the opposite — trust `notable` completely.**
`notable` values like `5M` / `3B` are DartConnect's count of marks that **actually counted**, not
marks thrown. This exactly implements PSDL's "marks only count if they are included in the scoring"
rule, so we do not need our own open/closed state machine. Verified in both directions on real data:

- **Gerry Hernandez** threw `T19, T16` = 6 marks → flagged **`5M`**. The opponent already had a mark
  on 19, so only two of his three 19s counted.
- **CJ Pospisil** threw `T16, S15x2` = 5 marks → **not flagged at all**. His opponent closed 16
  earlier in the same round, leaving only 4 counting marks — below the threshold.

This discovery removed what had been the single largest piece of remaining build logic.

### Other data gotchas

- **Future fixtures live on the lineups feed, not `matches.json`.** `POST .../matches/{season}` only
  ever lists matches that have *started* (true of every committed version). `POST
  tv.dartconnect.com/api/league/ParkSDL/lineups/{season}` — the JSON behind DartConnect's Lineups
  page — lists every match *not yet complete*: the rest of the season (16 rows a night: Division 1's
  3 matches + 1 bye, 3 each in Divisions 2–5; Division 1 ends a week early), plus stale rows.
  `fetch.fetch_fixtures()` trims it to schedule fields → `data/fixtures.json`.
- **A bye is a row with one side null** (`is_bye: true`, the other side's `id`/`team_name` null). So
  every past Division 1 bye lingers in the lineups feed with status `P` forever.
- **Status `A` lingers after a match ends.** `P` pending → `A` started → `C` complete, but a finished
  match stays `A` until it is finalised. In Fall 2026 that was 22 of Tuesday's 222 matches, 19 of
  them in Division 5, for 0.6 to 21 days; Monday has had none. `A` alone is not "live".
  DartConnect's real live list is `POST .../matches/live/{season}` (empty off match night); unused.
  **DartConnect's standings count an `A` match** — its `league_points`, `matches`, legs and team
  averages — **and since 2026-12-24 so does the site.** `fetch.archive_season` keeps each `A` match
  in `data/seasons/<id>/open/`, refetched on every run, and archives it in `recaps/` only once it is
  `C`, deleting the copy. Everything from a copy is `provisional` and shows NOT FINAL YET. A copy is
  not the last word: 4 of Fall 2026's first 18 `A` matches gained points before they closed. Nor
  can a match's game count prove it complete, since Division 5's matches run to 17 or 19 games.
  The Feed and verify §11b and §14 count `A` and `C` alike (`feed.PLAYED`), exactly as DartConnect
  does, so no open match is taken out or set aside any more.
- **A match still being played is in DartConnect's standings but not in `matches.json`.** The lineups
  feed (`fixtures.json`) has it at `A` with a `dc_match_id`. `matches.json` lists a match only once it
  is finished. The standings count it part-way: a match played, and the points and legs so far. The
  site *does* rebuild during a match night: GitHub started Tuesday's 2 AM run at 11:34 PM on 12-01,
  and make-ups are played on other nights (The Drunken Sailors v W2D, Wednesday 12-02). Until such a
  match is listed, `verify._live_matches` finds it, and §14 and §11b leave its two teams out, with a
  NOTE (2026-12-02).
- **On the Schedule, HOME = `left`, by owner decision (2026-11-11).** DartConnect's own live view maps
  `home: left, away: right`. But the side recorded as home *on the night* matched `left` in only
  64 of 127 played matches, and some teams are `left` in 2 of 12 fixtures — so `left` is a scheduling
  label, not who the tablet called home. Never use it to label a played match (ROADMAP finding #8).
- **A postponed match vanishes from the Schedule** until the commissioners give it a new date in
  DartConnect: `fixtures.upcoming()` drops every row dated before today (New York). One Division 5
  match from 11-10 is in that state now.

- **Team count is 31**, and there are two wrong ways to get it. `schedule['teams']` is the filter
  dropdown (35) and includes non-competing entries (`E-Z Buttons (Denny's)`, `Farm.One`, `Lucky 7's`,
  `The H is O (Commish)`). Deriving from played matches undercounts (30) because Division 1 has 7
  teams, so somebody has a bye every week. **Use the standings competitors list** — `fetch.teams()`.
- **In doubles, a *side* gets ON once**, not each player. Crediting S90+ per player wrongly credits a
  partner's first turn. (This was a real bug, found and fixed.)
- `score_edits` exists on games — commissioners can amend scores after the fact, so processing must
  recompute rather than append.
- **Player → team comes free from the recaps.** A turn's side (`home` / `away`) *is* the player's team;
  `matchInfo.opponents[]` is in home/away order. `scraper/players.py:team_map()` does this.
  No roster file needed from the league.
- **Teams get renamed mid-season, and a recap keeps the old name forever.** The archive is immutable,
  so `matchInfo.opponents[i].name` is the name as of match night — and a recap carries **no team id**.
  `standings.json` and `matches.json` are refetched every run, so they carry today's name *plus* the
  stable `id`. Three teams were renamed between week 1 and week 3 of Fall 2026:
  `Eagle Fang Darts (Finn's)` → `Eagle Fang Darts` (395251), `The Tickle Tickles (Pumps)` →
  `The Tickle Tickles` (395224), `Paddy's 2 (George)` → `Dart Day Afternoon` (395266).
  **Never compare team names across feeds — resolve through the id.**
  `players.resolve_sides()` joins each recap to its schedule row and reads `left.id` / `right.id`,
  then `players.canonical_teams()` asks standings what that id is called now.
  Note it does *not* assume `left` is the recap's home side — it was home in only 6 of week 1's 15
  matches — it identifies the sides by exact name match, then by elimination, then by score.
- **`-SHORT-` is not a person.** It is DartConnect's marker for a side playing short-handed (46 turns
  so far), and it legitimately appears for whichever team was a player down, so it looks exactly like
  someone on two teams. `players.SENTINEL_PLAYERS` filters it.
- **The Inertia payload moves.** Inertia can embed a page's JSON two ways and DartConnect has used
  both: HTML-escaped in the root element's `data-page` **attribute**, or raw in the **body** of
  `<script data-page="app" type="application/json">`. `recap.dartconnect.com` switched to the second
  on or before 2026-10-28; `tv.dartconnect.com` (schedule, standings) was still on the first.
  The nasty part: on the new form the attribute still exists and holds the literal string `"app"`,
  so a regex over it **still matches** and then dies with
  `JSONDecodeError: Expecting value: line 1 column 1` — a message that says nothing about formats.
  `fetch._inertia_props()` collects both candidates and lets a successful parse decide.
  Only the attribute form is HTML-escaped: unescaping a raw script body would silently turn a team
  genuinely called `Foo &amp; Bar` into `Foo & Bar`.
- **DartConnect's player-card endpoint returns 403** without a login, so form stats (3-dart average,
  first 9, MPR, leg win %, checkout %, opponent 3DA) are **recomputed from turn data** in
  `players.py` (`turns_thrown` → `form_sums` → `form_figures`). Validated against DartConnect's own
  per-leg averages: 84 singles legs, mean delta 0.000; and since 2026-11-16 against its team
  averages on Standings (see below).
- **`ending_marks` on a cricket side is the POINTS total, not marks.** Computing MPR from it is wrong;
  DartConnect supplies `mpr` per side directly. (Real bug, found and fixed.)
- **`darts_thrown` is only recorded for the player who checked out.** The loser never finishes
  mid-turn, so their count is exactly 3 × turns taken.
- **A leg's first turn names only one partner.** In doubles and triples the partners alternate
  turns, so anything keyed off `turns[0]` sees only whoever threw first — by week 9 that left 45
  players short of nights they had played. `players.throwers()` reads every turn, and GP comes from
  it. (So did the player page's MATCHES until the owner removed that card on 2026-11-12.)
- **Averages count every leg, each turn credited to whoever threw it** (owner, 2026-11-16). They were
  singles-only until then, on the grounds that a doubles side's darts belong to the pair. But every
  turn record names its thrower, so a side's darts, points and marks split exactly between partners
  (`players.turns_thrown`), with nothing shared out — crediting the side's figures to each partner
  is what would inflate everyone, and verify §11b fails it. DartConnect's own team averages on
  Standings count every leg too: a team's players, added up, reproduce its CRK in 108 of 108
  team-seasons and its '01 in 101 of 108 (the rest within 0.2).
- **Cricket MPR needs the marks that counted, not the marks thrown.** A turn's `turn_score` lists the
  darts (`T20, S20`, `S19x2`, `SB`); a mark counts unless the thrower's side has closed that number
  and the other side has too. That depends on who throws first in a round —
  `starting_opponent_index`, which agrees with `is_starting_opponent` on all 7,530 legs. Counted
  this way, every turn DartConnect flags `kM` (3,222) has k marks, and each side's MPR matches
  DartConnect's `mpr` on 6,178 of 6,180 side-legs; the other two are one leg it records as 0.00.
  Raw marks thrown match only 4,603. DartConnect prints its figures inconsistently — some rounded
  half-up, some truncated (`1.318` → `1.31`), some rounded to two places and then one (`2.045` →
  `2.05` → `2.1`) — so compare against every way it rounds (`verify._as_printed`).
- **DartConnect's winner and the turns can disagree.** In two archived singles legs the player
  recorded as the loser is the one who reached zero. The record follows `winner_index` (it is what
  Standings counts — a team's legs from the recaps match its standings `leg_wins`/`leg_count`);
  checkout % follows the turns. And four Fall 2026 teams are one leg each short of their standings:
  legs DartConnect awarded with no game recorded (verify prints them as a NOTE).

---

## Scoring rules (PSDL Rulebook Fall 2025, Section F)

**01 games (501 / 701)** — points awarded at **face value** of the turn:

| Column | Rule |
|---|---|
| `95+` | Any scoring turn ≥ 95 → face value |
| `S90` | 90+ on the turn a **side** gets ON (double-in games, incl. 701 Triples) → face value |
| `F90` | 90+ checkout → value of the checkout |
| `171+` / `171+T` | Count of turns ≥ 171, and the sum of those scores — **descriptive only, no extra points** |
| `180` | Count of maximums — **descriptive only** |

**Cricket** — fixed values, read from `notable`:

| Rounds | | Corks | |
|---|---|---|---|
| R5 | 100 | C3 | 100 |
| R6 | 120 | C4 | 125 |
| R7 | 140 | C5 | 150 |
| R8 | 160 | C6 | 180 |
| R9 | 180 | | |

**Exclusions:** busts are void (§F.1). Forfeit credits are **not derivable** from DartConnect —
players on a signed forfeit sheet are credited at season end from their PPW average (§F.3) — the
rulebook's points per *week*. That stays a manual commissioner input, forever. The site has shown
points per *leg* (PPL) instead since 2026-11-13, so it no longer offers a weekly figure to work from.

---

## Current state of the code

Two layers, and the boundary between them matters: **`scraper/` touches the network exactly once**
(`fetch.py`), everything downstream reads only the archive on disk. So a build is offline,
reproducible, and safe to run as often as you like.

```
scraper/fetch.py       THE ONLY networked module. Season schedule + standings, and archives
                       each match recap to data/recaps/ on first fetch, never re-fetching.
scraper/allstar.py     rules engine — Section F applied to turn data. Emits INDIVIDUAL HITS;
                       totals are derived from them by aggregate(), never accumulated.
scraper/players.py     player → team from recaps; form stats recomputed from turns;
                       division_table() — the ranked all-star table, per division only,
                       with PPL: points per leg played, the legs from legs_played().
scraper/events.py      season assembly — load_season(): one pass over the archive, attaches
                       week/date, scores everything. The single entry point the site uses.
scraper/verify.py      assertion suite. Run before publishing. All checks passing.
scraper/standings.py   the debugging view of what the site renders   (--division, --csv, --top)

site/tokens.py         design tokens from DESIGN-SPEC → one stylesheet (public/app.css)
site/components.py     shared fragments: page shell, header, tab bar, chips, icons, recap links
site/app.js            progressive enhancement only — search filter, long-table collapse.
                       Every page is complete and usable with JS off.
site/build.py          renders all six screens into public/. Offline; no network.
site/check.py          output verification — asserts the HTML and CSS are right (contrast
                       maths, structure). verify.py checks the DATA; this checks the SITE.

public/                the generated site — 1,169 pages. Regenerated from scratch each build
                       (the directory is deleted first, so builds stay reproducible).
design/*.html          six static mockups — the visual contract. Not application code.
design/assets/         psdl-mark.png, psdl-wordmark-white.png — copied into public/assets/
DESIGN-SPEC.md         the design contract: palette, type, stat vocabulary, hard requirements
CLAUDE.md              project conventions — read before touching site/ or scraper/
README.md              outward-facing description and local run instructions
.github/workflows/build.yml   the rebuild — started at 2 AM New York time Tue + Wed by
                       cron-job.org; GitHub's own 07:17 UTC Tue/Wed/Thu cron is the backup

data/seasons.json      every season of both leagues (id, league, night, label, start date)
data/seasons/<id>/     one DartConnect season: recaps/*.json (the permanent archive),
                       matches.json, standings.json (the authoritative team list) and, while
                       active, fixtures.json. 25174 = Tuesday Fall 2026, 25432 = Monday Fall 2026.
data/allstar-standings.csv   latest computed standings export
docs/                  PSDL rulebook (PDF + extracted text)
docs/design-brief.md   self-contained brief for app/UI design sessions
docs/legacy/           stray legacy CSV files moved out of the way
brds/                  the Business Requirements Document
```

Run it:

```bash
python3 scraper/fetch.py                                  # pull any new matches (only networked step)
python3 scraper/verify.py                                 # assertion suite — run before publishing
python3 site/build.py                                     # regenerate public/ (offline)
python3 site/check.py                                     # verify the built HTML/CSS
python3 scraper/standings.py --top 25 --csv data/out.csv  # standings in the terminal
open public/index.html                                    # look at it
```

**Verified output, Week 1 (15 matches, all 5 divisions):**
104 players scored · 189 hits · 20,326 points · 437 busts correctly excluded · 76 get-on turns
identified across 38 double-in games (exactly two per game). `verify.py` asserts all of it — the
totals baseline, that every player's hits sum to their displayed total, that no player appears on two
teams, that a bust never produces a hit, that `171+` / `180` never pay more than their face value,
that cricket values match the rulebook table, and that every hit carries a recap link.

Top of the table: `Tom Lettieri (Div 1) — 835 pts: 95+ ×5, R5 ×1, C3 ×2`.

Division split — confirms higher divisions carry more of the load:
Div 1: 7,016 · Div 3: 4,001 · Div 2: 3,960 · Div 4: 3,420 · Div 5: 2,829 *(pre-cricket-fix figures;
re-measure after any rules change).*

Players on the board per division: Div 1: 22 · Div 2: 20 · Div 3: 24 · Div 4: 19 · Div 5: 19.

**Hit mix, Week 1** — the number that shaped the whole design. 189 hits, and they are not spread
evenly: `95+` ×101, `R5` ×52, `C3` ×13, `R6` ×10, `R7` ×9, then `R8` ×1, `171+` ×1, `180` ×1,
`F90` ×1, and `S90` ×0. Two codes carry 81% of everything. This is why a 29-column grid would be
almost entirely zeroes, and why hits render as chips.

**Build output, 7 match nights (as of 2026-10-28):** 390 pages — 238 player pages, 105 match pages,
31 team pages, 5 division leaderboards + 5 standings pages (plus `index.html` / `standings.html`
aliases to Division 1), a players index, a matches index, a teams index, and the rare-hit screen.
All 31 teams now have a page; with only Week 1 archived it was 30, because `The Craic` (Div 1) had
the bye. Rare-hit screen still shows Kevin O'Brien's 180 — it is billed as the *first* 180 of the
season, so it is a season-long landmark, not a weekly feature. Season to date: 238 players,
168,160 points across 105 matches, and four 180s now (O'Brien, Adam Feder, Caleb Newberg, Bill Jones).

---

## What's next

1. **Hosting** — **done.** Live at <https://psdartleague.com/> — GitHub Pages hosts it; the domain
   is registered at Vercel, which serves only its DNS (records in `README.md`). Published from
   `.github/workflows/build.yml`: `fetch.py` → commit the archive → `verify.py` → `build.py` →
   `check.py` → deploy, with the deploy job gated on the build job succeeding. Newly archived recaps
   are committed *before* verifying, so the archive survives a failed build.
   **Watch the Actions tab, not the site.** Because the archive is committed before the gate, a
   failing `verify.py` looks like nothing is wrong — data keeps accumulating in the repo while the
   published site silently freezes. That happened for 11 days (2026-09-21 to 10-02): four scheduled
   runs archived weeks 2 and 3 correctly and every one of them failed the gate, so the live site sat
   on its first build showing `MP 1`. `gh run list` is the fastest way to see it.
2. **Commissioner reconciliation** — two commissioners hand-score 3 matches (one per division tier)
   against system output. This is the gate before automated numbers become official. The per-match
   pages that were built for this were retired with the Match tab (2026-11-11); every hit on a
   player page still links to its DartConnect recap, naming set and game — and git history has
   `match_page()` if a commissioners-only per-match view is wanted back.
3. **Scheduled runs** — **done**, in `.github/workflows/build.yml`. cron-job.org starts it at 2 AM
   New York time every Tuesday and Wednesday (2026-11-18), because GitHub starts its own scheduled
   runs hours late. GitHub's 07:17 UTC Tuesday, Wednesday and Thursday runs stay as the backup and a
   second pass; `fetch.py` skips anything already archived. The order is `fetch.py` → `verify.py` → `build.py` → `check.py`; run it in that
   order by hand too, and never publish a build whose verify failed. The workflow runs
   `site/check.py` after the build; both gates fail the job and so block the deploy.
4. **Forfeit handling** — flag forfeited matches as *awaiting commissioner credit* so they can't be
   silently forgotten. Nothing in the app surfaces this yet.
5. **The All Star cut line** — `site/build.py:ALL_STAR_CUT` is `None`, so the cut line is simply
   omitted. Set it to a number once the league says how many per division make All Star; the dashed
   rule and its styling are already built and will appear.
6. **Persistent storage** — still unnecessary. Everything recomputes from the archived recaps on each
   run, which at ~180 matches/season takes seconds. Revisit only if that stops being true.
7. ~~**Player-page LEG WINS credits only each leg's opener, in every format.**~~ **Fixed
   2026-11-16:** `form_sums` now counts a leg for every player in its turns (the same legs as
   `legs_played`), and every figure on the card covers every format, so LEG WINS is no longer the odd
   one out. It equals the page's W–L record added up.

### Open questions

- Fall 2026 season length: **answered by the owner (2026-11-11)** — Divisions 2–5 play 15 nights;
  Division 1's seven teams play each other twice, 12 nights over 14 weeks with two byes each.
  DartConnect's lineups feed agrees exactly. It is `players.SEASON_NIGHTS` and drives the
  playoff-eligibility check marks (Rulebook §H.2 — earlier notes here said §G.2, which is wrong).
  **PPW is answered too: it is gone (owner, 2026-11-13).** It divided points by the weeks in which
  the player had hit an all star, which was neither nights played nor the season's length. The site
  now shows **PPL, points per leg played**: points ÷ every leg the player threw a turn in, in any
  format (`players.legs_played` → `legs_by_player`). See the 2026-11-13 PPL entry below.
- **How many players per division make All Star** — still unanswered, still the one design placeholder
  the league has to fill. See item 5 above.
- Whether `S90` should apply to 701 Triples: **answered — yes**, and implemented.
- Whether a 95+ turn awards face value: **answered — yes**, and implemented.
- Team rosters: **resolved without the league** — derived from the recaps (see gotchas above).
- Whether MPR comes through the export: **resolved** — DartConnect gives `mpr` per cricket side, and
  it is on the player pages. 120 players have one.

---

## Session log

### 2026-09-18 — Scoping and feasibility
- Wrote the BRD via the `/brd` skill. Read the Fall 2025 rulebook; extracted all of Section F.
- Discovered DartConnect serves structured JSON (Inertia), not scrape-only HTML — a much stronger
  foundation than the web scraper originally envisioned.
- Built a working rules engine and validated it against all 15 Week 1 matches.
- Found and fixed the doubles S90 bug (per-player → per-side).
- **Owner corrected 35 → 31 teams**; root cause was reading the filter dropdown instead of standings.
  A second variant of the same bug then surfaced (deriving teams from played matches gave 30, missing
  the Division 1 bye) and was fixed by sourcing from standings competitors.
  *Lesson: verify counts against standings before stating them.*
- **Owner identified that cricket `notable` already encodes marks-that-count** — eliminating the need
  to build an open/closed state machine, and removing the last blocker from the BRD.
- Confirmed: face value for 95+, S90 extends to 701 Triples, paper sheets run in parallel regardless.
- Moved prototype into the project folder as the build's starting point.
- Wrote `docs/design-brief.md` for designing the mobile app in a separate session. Key finding
  driving the design: **the median player has hits in exactly ONE stat column (max 4)**, so the
  legacy 29-column spreadsheet should not be reproduced — 95+ and R5 carry nearly everything, and
  R9/C4/C5/C6/S90 are near-zero. Division 1 scores ~2.5x Division 5, so never rank across divisions.

### 2026-09-18 — Building the app

Design work had happened in a separate folder; this session moved it in and built the real thing.

- **Moved the design in** from `~/Desktop/New Darts Bar/`: `DESIGN-SPEC.md`, `CLAUDE.md`, and
  `design/` (six mockup screens + the two logo assets). The mockups are the visual contract; they
  are not application code and nothing imports them.
- **Refactored `allstar.py` from counters to hits.** It used to accumulate per-player totals; it now
  emits one record per hit — player, team, division, code, display label, points, turn value, game,
  segment, set and game number, date, week, recap URL, rare flag — and `aggregate()` derives totals
  from those hits. Every screen needs the hits themselves (the player page lists each turn and links
  it back to its recap), and deriving totals means a displayed total can never drift from the hits
  shown beneath it. **Totals verified unchanged across the refactor: 104 players, 20,326 points,
  437 busts.**
- **Resolved `[TEAM NAME]`, the design spec's biggest placeholder, without asking the league.** It had
  been flagged as blocked on a roster nobody had. But a turn's side *is* the player's team, and
  `matchInfo.opponents[]` is in home/away order — so the mapping was already in the data we had
  archived. 174 players, zero ambiguous, every team name matching the standings list.
- **Recomputed the form stats, because DartConnect's player card is login-gated** (403). 3-dart
  average, first 9, MPR, leg win %, checkout % and opponent 3DA are now computed from turn data.
  Restricted to **singles legs only**: in doubles the darts belong to the pair and cannot be split
  fairly between partners, and DartConnect's own card is captioned "SINGLES 501 SIDO" for the same
  reason. Validated against DartConnect's per-leg averages across **84 singles legs, mean delta
  0.000** (max 0.01, rounding).
- **Two real bugs in those stats, both found by that validation:**
  - MPR was being computed from `ending_marks`, which turns out to be the **points** total, not marks.
    DartConnect supplies `mpr` per cricket side directly — use it.
  - "First 9" was being reported as the total points scored in 9 darts rather than as a 3-dart
    average, so it read roughly 3× too high beside every other average on the card.
- **New `scraper/events.py`** — `load_season()` assembles the season in one pass over the archive and
  is the single entry point the site build uses. **New `scraper/verify.py`** — the assertion suite,
  encoding the rules that were hard to get right and the bugs that were actually found, so they
  cannot come back silently.
- **Built `site/`** — `tokens.py` turns the DESIGN-SPEC palette and type into one stylesheet,
  `components.py` holds the shared fragments (page shell, header, tab bar, chips, icons, recap links),
  `build.py` renders all six screens. **165 pages**: 104 players, 15 matches, 30 teams, 5 division
  leaderboards, 5 standings pages, three indexes and the rare-hit screen. `build.py` fails the build
  if a bracketed placeholder ever reaches a real page. `app.js` adds the player-search filter and the
  long-table collapse as **progressive enhancement only** — every row is in the markup, so every page
  is complete with JavaScript off.
- **Found and fixed a contrast bug in the design spec itself.** DESIGN-SPEC listed the on-gold brown
  `#4A3A16` as 4.7:1. Measured, it is **4.20:1** — below the 4.5 AA floor for small text, and it
  carries the 8px `DIV` label on the *selected* division chip, which every screen with a division
  switcher shows. Changed to `#443112`, the same brown a shade darker, which measures **4.73:1** —
  what the original value was evidently reaching for. DESIGN-SPEC.md notes the correction.
- Set `ALL_STAR_CUT = None` rather than shipping `[ALL STAR CUT]` on a live page. The cut line's
  markup and styling exist; it appears the moment the league gives a number.

### 2026-09-18 (later) — Parallel hardening

Four workstreams ran concurrently: deployment/CI, documentation, an output QA suite, and the
site's interactive layer. What the QA pass turned up, all now fixed:

- **Heading structure.** Match pages carried three `<h1>` and player pages two; three index
  pages had none. Section headings are now `<h2 class="section">`; every one of the 165 pages
  has exactly one `<h1>`.
- **`white-space: pre-wrap` on `.name` was a trap.** It preserved the genuine double space in
  `Colin  Ratner`, but it *also* rendered the source indentation of any multi-line `.name`
  element as visible leading whitespace — which it was doing on the rare-hit screen. Removed.
  `components.esc()` already encodes the real double space as `&nbsp;`, which HTML cannot
  collapse, so the requirement is met without the hazard. **Assert the outcome (the `&nbsp;`
  survives), not the mechanism.**
- **A second whitespace bug, from DartConnect.** One team is stored as
  `'Prospect Darts and Chill '` with a trailing space, which collided with the following word
  and read as a double space. Both the recap feed and the standings feed are now normalised
  through `players.clean_team()` — they must be normalised identically or one team appears as
  two. This is *unrelated* to the deliberate internal double space above.
- **Contrast.** `#4A3A16` was documented as 4.7:1 but measures **4.20:1**, below the AA floor,
  on the 8px `DIV` label. Now `#443112` (4.73:1). `#1A1617` was in the mockups but missing from
  the spec's colour table; it is now the named `sunken` token. Verify any contrast formula
  against known pairs (`#FFFFFF`/`#000000` = 21.00, `#777777`/`#FFFFFF` = 4.48) before trusting it.
- **The reversed wordmark** (`psdl-wordmark-white.png`) was shipped but never referenced; the
  spec calls for it at the foot of the rare-hit screen. Now used.
- **`verify.py`'s baseline would have broken the automation.** It asserted season-wide totals
  of 104 players / 20,326 points, which grow every week — so the first week-2 match would have
  failed the check and blocked the deploy. The baseline is now scoped to the 15 week-1 match
  IDs, so it stays a permanent regression guard on the scoring rules without ever going stale.

**Search matching** was tested against real names in JavaScriptCore (no browser was available).
The first implementation missed `cam green` → `Cam "Jiminy" Green` and `obrien` →
`Kevin O'Brien`. It now matches per-token against two indexes, one punctuation-spaced and one
punctuation-stripped.

**Still outstanding:** nobody has viewed the site in a real browser. The Chrome extension did
not respond during this session. Everything above is static analysis and headless testing.

---

### 2026-10-02 — Unblocking the weekly publish

**Symptom the owner reported:** the live site looked out of date. It was — by two weeks.
`curl -sI .../standings-division-4.html` returned `last-modified: Sat, 19 Sep 2026 04:10:41 GMT`,
the very first build, and every standings row read `MP 1`.

**The data was never the problem.** The archive had kept up perfectly: 45 recaps over three match
nights (09-15, 09-22, 09-29), all `status: "C"`, because the workflow commits the archive *before*
it verifies. Every scheduled run since 2026-09-21 had failed the gate, so nothing published.

Three `verify.py` failures, two root causes.

**1. One assertion was never scoped to week 1.** `verify.py` documents its own rule at the top —
the baseline is scoped to the 15 week-1 match IDs precisely so new weeks can't break it — and
`verify.py:78` broke it: `check("Tom Lettieri's hits sum to 835", lettieri == 835)` where
`by_player` accumulated **all** hits. 835 was his week-1 total; his 3-week total is 1215. The number
now lives in `EXPECTED_WEEK1["top"]` and is computed from `w1` hits only, like everything else there.
*Lesson, for the second time: any hardcoded total in `verify.py` must be scoped to the baseline
matches, and the label string must come from the same constant so the two cannot drift.*

**2. Three teams were renamed on DartConnect mid-season** — see the gotcha above. This is the
interesting one. The two failures it caused looked unrelated (`no player on two teams`, and
`all team names appear in standings`) and the FAIL line understated both: `verify.py` truncated the
ambiguous list with `[:3]`, so it reported 3 players when there were **17**, and only 2 of the 3
renamed teams appeared at all.

That last part was luck, and worth understanding because it is the kind of bug that hides.
`matches.json`'s `reg` dict is newest-date-first, so `hits` runs week 3 → week 1, and
`players.division_table` does `meta.setdefault(...)` — first hit wins, i.e. whichever week the player
most recently scored in. Players who scored again in week 2 or 3 silently picked up the new team name;
players who scored **only in week 1** stayed frozen on the old one. No Tickle Tickles player had
scored exclusively in week 1, so that rename stayed invisible. Nothing was *handling* the rename —
the data just happened not to expose it.

Fixed by resolving team identity through DartConnect's stable numeric team `id` instead of its display
name (`players.resolve_sides` / `canonical_teams`, called from `events.load_season`, which already has
the recap and its schedule row in the same loop iteration). `allstar.score_match` gained a `teams=`
override so the canonical name is stamped on **every hit at score time** — which is what makes
`division_table`'s first-hit-wins ordering harmless: all weeks now agree. `team_map` and
`ambiguous_teams` take `(props, sides)` pairs so they see canonicalised teams too.

This is not an alias map and not fuzzy matching (CLAUDE.md data rule 5 stands): no name is compared
approximately, nothing is hand-coded, and a match it cannot identify raises rather than guesses.

**Relaxing the two team assertions was never an option.** `build.py` keys team pages off `r["team"]`,
so `Eagle Fang Darts` and `Eagle Fang Darts (Finn's)` would have rendered as two team pages with half
a roster each, while standings linked only to the new name — orphan pages, no inbound link.

**Also found:** `-SHORT-` is a DartConnect short-handed marker, not a player, and was one of the 17
ambiguous entries (`DuckDown Darts` ×27, `Farrell's` ×19). `players.SENTINEL_PLAYERS` filters it.

**Verified:** `verify.py` all checks pass, with the week-1 baseline still reproducing exactly
(104 players / 20,326 points / 437 busts / Lettieri 835). `build.py` → 280 pages. `check.py` all
checks pass — this was its first run at 3-week scale, and it needed no changes. 31 team pages, one
per standings competitor. The three week-1-only players on renamed teams (Zach Desantis-Salavarria,
Adam Caballero, Keenan Ferguson) all land on the current team on both their player page and the team
page. `grep` for `(Finn's)`, `Paddy's 2`, `(Pumps)` and `-SHORT-` across `public/` returns nothing.

**Not done, deliberately:** ROADMAP Steps 2 and 3 (pipeline hardening, season-scoped archive). Step 3
still matters before next season — bumping `SEASON` breaks the week-1 verify baseline.
`events.load_season` still labels schedule `left` as home, which is wrong in most matches (ROADMAP
finding #8); the rename fix deliberately does not depend on that orientation.

---

### 2026-10-28 — DartConnect moved the Inertia payload

**Symptom the owner reported:** a question, not a bug — "when does the website update?" Checking to
answer it turned up that **that morning's run had failed 20 minutes earlier.** The site was on
`WEEK 6 · TUE 20 OCT`, published 10-22. Two match nights (10-20, 10-27) were unpublished.

Exactly the silent-freeze pattern the last session documented, and a good argument for the
`gh run list` habit: the site looked a week behind, not broken.

**A different fault, in a different place.** Not the verify gate this time — `fetch.py` crashing:

```
File "scraper/fetch.py", line 59, in fetch_recap
  props = json.loads(html.unescape(m.group(1)))["props"]
json.decoder.JSONDecodeError: Expecting value: line 1 column 1 (char 0)
```

**Root cause: Inertia embeds the page payload two different ways, and `recap.dartconnect.com`
switched.** It used to be HTML-escaped JSON in the root element's `data-page` *attribute*. It is now
raw JSON in the *body* of `<script data-page="app" type="application/json">`.

What made this hard to read from the traceback: **the old regex still matched.** The attribute is
still on the page — it just holds the literal string `"app"` now. So the failure never surfaced as
"format changed"; it surfaced as a JSON decode error on a 3-character string.

A red herring on the way: the unfetched set included one match with `status: 'A'` rather than `'C'`
(`Boats & Hoes v Those Divas`, 1–10), which looked like the obvious culprit — ROADMAP finding #3 is
exactly about unfinished matches. It was not. Probing both an `'A'` and a `'C'` match returned the
*same* `data-page="app"`, which is what identified the real cause. For the record that match is
fully played — 11 games, 236 turns, 1,386 darts, a real 7:29–10:46 PM window, no `score_edits` — so
`'A'` is some administrative state, not an abandonment. It scores and renders fine. **What `'A'`
actually means is still unknown**, and `fetch.py` does not filter on status (ROADMAP Step 2).

**Fixed** with `fetch._inertia_props(page, source)`, used by both `fetch_recap` and
`fetch_standings`: collect both candidate locations, try to parse each, first one yielding a `props`
dict wins. Never infer the shape from the host — `tv.dartconnect.com` was *still on the old form* on
the same day, so the two endpoints genuinely disagreed. Whichever migrates next now costs nothing.

Only the attribute form gets `html.unescape`. On the raw script body unescaping is a no-op *by
luck* — verified the body carries raw `&`, not `&amp;` — but applying it would silently corrupt a
team genuinely named `Foo &amp; Bar`. Tested both directions.

The failure message now names what it tried and what it found, instead of surfacing a bare
`JSONDecodeError`.

**Verified:** 17 missing recaps fetched (105 archived total, complete through 10-27). `verify.py`
all checks pass with the week-1 baseline still reproducing exactly — the payload *structure* is
unchanged, only its location moved, so nothing downstream needed touching. `build.py` → 390 pages;
`check.py` passes; build is byte-for-byte reproducible. Homepage reads `WEEK 7 · TUE 27 OCT`,
Division 5 standings show `MP 7`, and the `status: 'A'` match page renders with both teams and its
9 hits. Helper unit-tested against both formats, both-present, and four failure modes.

**Still not done:** `fetch.py` aborts the whole run on the first unparseable match, so one bad recap
blocks the rest that night. The archive-before-verify commit means nothing fetched is lost (this run
had already saved 13 before dying), but the loop should be resilient — ROADMAP Step 2.

---

### 2026-11-09 — ROADMAP Step 2: Pipeline hardening

Six changes, all in service of making the weekly automation more robust.

**1. Status guard on `fetch.py`.** Only archives matches with `status == "C"`. Non-complete matches
are logged and skipped. `events.py` also only flags completed matches as missing, so a non-`C` match
won't fail the verify gate. Currently all 120 matches are `'C'`, but the guard prevents archiving a
mid-play match during a manual Tuesday-night run — the one real risk the ROADMAP identified.

**2. Resilient fetch loop.** `fetch.py` no longer aborts the run on the first bad match. Each fetch
is wrapped in try/except; failures are collected and reported at the end. The archive-before-verify
commit means nothing fetched is lost, and now the loop continues past a single failure to archive
everything it can.

**3. Cron moved off `:00`.** GitHub's scheduled-action queue is busiest at the top of each hour.
Changed from `0 7 * * 3,4` to `17 7 * * 3,4` — same effective time, lower queue contention.

**4. Build timestamp.** Every page now carries `<meta name="last-modified" content="YYYY-MM-DD">`
in the head. Set by `build.py` from `datetime.date.today()`, surfaced via `components.BUILD_DATE`.
The only deliberately non-reproducible element in the output — the ROADMAP's golden-build comparison
accounts for it.

**5. `None` check aligned with `check.py`.** `build.py`'s placeholder scan checked for the substring
`"None"` in raw HTML, which would false-positive on any word containing "None" or on CSS `none`
values. Now uses word boundaries (`r"(?<![A-Za-z0-9])None(?![A-Za-z0-9])"`) — the same approach
`check.py` uses on text nodes. The bracketed-placeholder checks (`[TEAM NAME]` etc.) are unchanged
since brackets are distinctive enough for substring matching.

**6. Slug collision check.** `verify.py` now checks that the `slug()` function produces unique
file paths for all 242 player names and all 31 team names. This guards against names that differ
only in characters stripped by slugification (e.g. `José` / `Jos` would both become `jos`). Both
pass today, but the check prevents a silent page overwrite if two colliding names ever appear.

**Also:** moved `Park Slope Dart League (PSDL) - Stats.csv` and `docs/allstar-standings.csv` to
`docs/legacy/` — they were stray files from the legacy era.

**Verified:** `verify.py` (all checks pass, including the new slug collision section), `build.py`
(409 pages), and `check.py` (all checks pass). Week-1 baseline still reproduces exactly.

### 2026-11-11 — Custom domain: psdartleague.com

CJ bought **psdartleague.com** on Vercel and asked for the site to move to it. That is ROADMAP Step 15's
domain and HTTPS items, brought forward at the owner's request; the rest of Step 15 (Twitch `parent`,
page titles, share tags, favicon) is still open. **No code changed.** Every link the build writes is
relative, `app.js`'s back link resolves against the page itself, and the workflow's environment URL
comes from `deploy-pages`, so the site works unchanged at the root of a new domain.

**Decision: Vercel holds the DNS, GitHub Pages keeps hosting.** ROADMAP §1 had already chosen Pages,
and moving the hosting would have added a Vercel token and the npm CLI to CI for no gain. The records
are in `README.md` → "Repository settings this depends on".

Gotchas worth keeping:
- **A `CNAME` file does nothing here.** GitHub ignores it on an Actions deploy. The domain lives only
  in Settings → Pages, or `gh api -X PUT repos/cjpospisil20/psdl-all-star/pages -f cname=…`.
- **Vercel DNS answers every name by default** — the apex, `www`, any made-up subdomain — with
  Vercel's own IPs. Those default records cannot be deleted; records you add override them. Check
  against the authoritative server, not your own resolver:
  `dig +short @ns1.vercel-dns.com psdartleague.com A` must return GitHub's four `185.199.x.153`.
- **CAA is already fine.** Vercel's default CAA records allow `letsencrypt.org`, which is where GitHub
  Pages gets its certificate.
- **The domain can go dark over paperwork.** If the registrant email differs from the Vercel account's,
  it must be verified within 15 days of purchase, or the registrar puts the domain on `clientHold` and
  DNS stops resolving. Auto-renew is on by default and needs a valid card on the Vercel account.
- **The domain verification belongs to CJ's personal GitHub account**, not to the repo, and it blocks
  every other owner — including a future PSDL organization — from publishing on the domain. Order for
  the org move: remove the verification → transfer the repo → re-verify under the org → repoint the
  `www` CNAME to `<org>.github.io`.
- **The machine you test from can lie for half an hour.** Anything that looked the domain up before
  the switch caches Vercel's default answer (TTL 1800 s). Here the Mac's system resolver kept returning
  Vercel's IPs — and Vercel's `DEPLOYMENT_NOT_FOUND` 404 — after every public resolver had moved on.
  Test with `curl --resolve psdartleague.com:443:185.199.108.153 https://psdartleague.com/` or
  `dig @1.1.1.1`, not a browser on that machine.
- **A Pages setting change needs a deploy to take effect.** The custom domain itself served at once,
  but after Enforce HTTPS was switched on, `http://` kept serving plain pages for 4½ minutes; a
  "Build and deploy" run applied it within 25 seconds of finishing. On an Actions-deployed site,
  re-run the workflow after changing anything in Settings → Pages.

**Cutover, same day (~16:00 UTC).** CJ verified the domain on the GitHub account and added the records
in Vercel. Both Vercel nameservers, 1.1.1.1 and 8.8.8.8 returned GitHub's IPs within minutes — Vercel's
defaults were overridden as documented. The custom domain was set through the Pages API; GitHub reported
it `verified`, its DNS health check passed for the apex and `www`, and the Let's Encrypt certificate
(both names, valid to 2027-02-09, renewed by GitHub) was approved within minutes. HTTPS enforced; the
repo's About link points at the domain.

**Verified:** `verify.py`, `build.py` (436 pages) and `check.py` pass unchanged. On the live domain,
every page type (division, player, match, team, award, standings) plus `app.css`, `app.js` and the
logo return 200, and a match page is byte-identical to the local build. `http://` → 301 to `https://`;
`www` → 301 to the apex; old `github.io` links land on the same path at `https://psdartleague.com`
(one or two hops — GitHub sometimes routes deep links via `http://` first). Run 43055123188 green.

### 2026-11-11 — Standings → team pages, Feed tab, the ALL board, award holders up front

Five changes the owner asked for, all in the generator (`site/`), plus one pure helper in
`players.py`. Not a ROADMAP step; done at the owner's request, like the Awards tab before it.

1. **Standings rows open the team page.** Every row is now a link. Team pages are built from the
   **standings competitors** (data rule 6), not from who has scored, so all 31 rows always have a
   page — this also settles ROADMAP finding #13. `build.team_href()` builds both the link and the
   file path, so they cannot drift. A team page lists the **whole roster**: scorers first (ordinal
   division rank, chips, points), then teammates who have thrown but have no all star hits yet
   (19 league-wide today) as plain, unlinked rows — no player page exists for them. Each row carries
   the singles `’01` average and MPR from `players.form_stats`, two decimals to match the standings
   rows. The back link returns to that team's division standings.
2. **Feed replaces Team in the tab bar** (Standings · All-Stars · Match · Feed · Awards). The Teams
   index (`teams.html`, `teams-division-N.html`) is gone — Standings is the way into a team now.
3. **The All-Stars ALL board** (`all.html`). Every scoring player, numbered 1–N league-wide, at the
   owner's explicit request — a second, documented exception to "never rank across divisions"
   (CLAUDE.md #3, DESIGN-SPEC hard requirement 2). It crowns nobody: no leader card, no gold top
   three, no rare-hit banner; every row names its division; the 2.5× gap is stated on screen.
   `players.league_table()` returns *copies* with a `league_rank`, so the division `rank` every other
   page shows can never be renumbered by it (verify.py asserts that).
4. **The Feed page** exists and says "Nothing posted yet." It cannot be literally blank: `check.py`
   requires exactly one `<h1>` per page.
5. **The Awards index names the holders**, in the owner's order: Points Leader → Largest Check-In →
   Largest Checkout → The Big Fish → 171+ Club. Division leaders are listed in division order, never
   by points (that would rank them across divisions — `check.py` asserts it). Ties show every holder
   (Largest Checkout is a 115 tie today). A club's holders are its whole membership. The detail pages
   are unchanged; the index links to them where they show more. The old index's "latest Brian Tuohy"
   was wrong — it took the *last item in value order*, not the latest by date — and is gone.

Gotchas worth keeping:
- **The 26px rank column only fits two digits.** Measured in Anton at 21px: `3rd` is 28px, `22nd`
  42px, `243` 31px. Team-page ordinals had always run into the names; `.row-rank.ordinal` (44px)
  and `.row-rank.wide` (32px, the ALL board) fix it — width only, no colour.
- **`esc(x or '&mdash;')` prints a literal `&mdash;`** — `esc()` escapes the fallback's ampersand.
  The standings rows and the division-average note did this for any team yet to play (invisible
  today, every team has played). `build.dash()` now emits the dash as markup.
- `.btn + .headline` / `.caption + .headline` get a 20px top margin so the five award sections read
  as five; the same rule loosens the points-leader detail page's division sections.

**Verified:** `verify.py` (new §9, the league table), `build.py` (432 pages = 436 − 6 team indexes +
`all.html` + `feed.html`) and `check.py` (new §11: tab bar on every page, every standings row links
a team page and every team page is reached, back links return to the right division, all 243
players on exactly one team page, the ALL board crowns nobody and runs 1..N by points, the awards
index names every holder, leaders in division order) all pass. Each new check was proved by
breaking a copy of the build nine different ways — all nine caught. Against the previous build, the
131 match pages, 6 match-night indexes, the rare-hit screen and 4 of 5 award detail pages are
byte-identical apart from the tab bar (the fifth differs only in the Check-In blurb). Walked in
Chrome: Standings → team → back, the ALL board's search and show-all, Feed, Awards; no console
errors.


### 2026-11-11 — The Match tab becomes the Schedule

At the owner's request (not a ROADMAP step in order — it delivers part of Step 10 early, and
corrects ROADMAP §2 finding 1 / §13 risk 1: DartConnect *does* publish future fixtures, on the lineups
feed). The owner didn't want all-star points per match; they wanted to see who plays whom next.
Decided with the owner: label DartConnect's first-listed team HOME, team names only (no bars — no
venue data exists); remove the per-match pages.

- **Removed:** the 131 `match/<id>.html` pages, the 6 match-night lists, `build_matches()` /
  `match_page()`, the week filter in `app.js`, the dartboard `match` icon. Every all-star hit is still
  traceable from player pages, each linking to its DartConnect recap.
- **`schedule.html`** (tab: SCHEDULE, calendar icon; also written to `matches.html` so old links
  land). Every match night from today on, in date order: `TUE 17 NOV · WEEK 10 · 7:30 PM`, then
  each fixture as home | v | away with HOME/AWAY under the names, both linking to their team pages,
  and Division 1's bye. A division menu and a team search (both `hidden` until `app.js` reveals them;
  the division is kept in `#division-N` and `localStorage`).
- **Live comes from the clock** (ROADMAP §7's decision): each night carries `data-start` with New
  York's offset (`2026-11-17T19:30:00-05:00`); from first darts until midnight (`LIVE_MS`, 4.5 h)
  `app.js` adds `.live` to that night — gold-bordered cards, gold `LIVE NOW` — and after midnight it
  hides the night. Tonight is always the first night, so live matches are already at the top. It
  re-checks every minute and when the phone returns to the page. `section.night.live` is the hook for
  ROADMAP Step 12's "watch live".
- **New York time by hand:** `fixtures.eastern_offset()` hard-codes the US DST rule (2nd Sunday of
  March → 1st Sunday of November) because `zoneinfo` needs `tzdata` on Windows; `league_today()`
  uses it so a manual Tuesday-night build (already Wednesday in UTC) keeps tonight's matches.
- **Week numbers on the Schedule are DartConnect's `round_seq`**, not the date position `week_of`
  uses: a make-up played on an off night keeps its round instead of shifting every later week. On
  regular nights they agree (round 9 = 11-10 = week 9).
- **The fixtures refresh never blocks archiving.** `fetch.py` runs it after the recap loop; a failure
  prints a GitHub `::warning::` and keeps the previous `fixtures.json`.

Gotchas: a local variable `schedule` (the `matches.json` dict) inside `load_season` shadowed a module
of the same name — hence `fixtures.py`. Headless Chrome won't render narrower than ~500px, so phone
screenshots go through a 390px iframe. `--dump-dom` needs script, so the JS-off state was checked as
the raw HTML (and screenshotted with `app.js` stripped).

**Verified:** `verify.py` (new §10: DST offsets at both 2026 changeovers, league timezone, nights in
order, every fixture between standings teams in a standings division), `build.py` (300 pages =
435 − 131 match pages − 6 lists + `schedule.html` + `matches.html`), `check.py` (new §12: the page
exists and `matches.html` matches it, nothing links a retired page, no night ships live, every
`data-start` has an offset, nights ascend, the menu is All + every standings division, all 92
fixtures link HOME then AWAY or one BYE to team pages) all pass; the new fixture check caught a real
markup change mid-session. In headless Chrome with a faked clock: 7:29 PM nothing live; 8:15 PM the
first night live; 12:30 AM it is gone (87 → 72 matches); `#division-3` → 18; "craic" → The Craic's
5; a nonsense search → the empty-state line.

### 2026-11-11 — GP and the playoff check mark on team pages

At the owner's request (not a ROADMAP step). Every roster row on a team page now reads
`GP 8 · ’01 51.24 · CRK 2.27`, and a gold check mark follows the name of every player who is playoff
eligible.

- **GP** is league nights played; one game in a night counts (Rulebook §H.2). `players.throwers()`
  reads every turn of every game, and `events.load_season` collects `nights_by_player` (sets of
  dates) beside `weeks_by_player` (nights with a hit).
- **The rule**, `players.playoff_minimum`: the largest whole number below half the nights a team
  plays. 10 → 4, 14 → 6, 15 → 7 are the rulebook's own examples, and `verify.py` asserts them. The
  owner's version ("half the nights, minus one"; "less than 7.5 is 7") is the same rule.
- **Season length**, `players.SEASON_NIGHTS`, keyed by season id. The owner confirmed 15 nights for
  Divisions 2–5 and 12 for Division 1 (seven teams × twice, over 14 weeks with two byes). Counting the
  nights a team *plays* gives Division 1 the rulebook's bye answer by itself: 14 weeks need 6, two
  byes count as one week, so 5 — and 12 nights give 5. The lineups feed that landed the same day
  agrees exactly: every Division 1 team has 12 fixtures and 2 byes, every other team 15. A season
  missing from the table shows GP with no marks and the build prints a note. It never guesses.
- **The mark** is an inline stroke SVG (check.py's emoji guard covers ✓), gold from the icon stroke,
  with visually hidden ", playoff eligible" for screen readers. The caption states the rule with the
  division's numbers. The UI says *eligible*, the rulebook's word: a player is eligible, but their
  team still has to make the playoffs.
- **Fixed: the player page's MATCHES undercounted 45 players.** `form_stats()["matches"]` counted
  only a leg's opener, so partners lost nights. Gerry Hernandez played 9 and was shown 5; Isaac
  Petroulis-Lessig played 5 and was shown 4; 3 players were not counted at all. MATCHES now reads
  `nights_by_player`, the same number as GP, and `form_stats` no longer returns `matches`. LEGS, DARTS
  and LEG WINS have the same bias and are left for later (What's next, item 7).

Worth knowing: the three 2026-11-10 matches still at status `'A'` (DuckDown Darts v The Monro Pub,
Commish 1 v Those Divas, Commish 2 v Bullseye Babes Double Trouble) are not archived yet, because of
Step 2's guard. Their six teams' players are one night short until DartConnect finalises them.

**Verified:** `verify.py` has a new §11: the rulebook examples hold, every rostered player has played
at least one night, every night with a hit counts as a night played, nobody is credited with a night
their team did not play, and the season length names exactly the standings divisions. `check.py`'s
§11 adds four checks: all 262 roster rows show GP, every stated minimum is (nights − 1) // 2, a row
is marked exactly when GP reaches it, and every mark is an SVG with words for screen readers. All
pass, and the build is still 300 pages. Against the previous build, only `app.css`, the 31 team
pages and the 36 player pages whose MATCHES was wrong changed. Six broken copies of the build were
all caught. Opener-only GP and a misspelt division both fail `verify.py`. An unknown season builds
clean with no marks. That Team marks CJ Pospisil (8), Chris Senior (9), Craig Hubler (8), Josh
Hollenberg (9) and Joe Bentham (7), but not Matt Knowlton (4) or Isaac Petroulis-Lessig (5). Every
Division 1 page states 5 of 12. In Chrome at phone width the mark sits after the name, and at 320px
it wraps with the last word of a long name; no console errors.


### 2026-11-11 — The R8+ award becomes the R9 Club

At the owner's request; not a ROADMAP step. The Awards page's **R8+** section listed every Cricket
turn of 8 or more marks. It is now the **R9 Club**, for perfect nine-mark rounds only. Asked whether
the Feed should follow the award, the owner said yes, so the Feed's cricket-round cards are R9-only too.

- `awards.club_r9()` replaces `club_r8()` and keeps `code == "R9"` only, earliest first like the Big
  Fish. Every entry is worth 9, so value order would mean nothing. The award key is `r9`, so the
  detail page is now `award/r9.html`. `award/r8-plus.html` is gone, and nothing linked to it: the
  index never links a club's detail page.
- Six players leave the list: Dave Bundren, Nick Hudak, Daniel Montoya, Ismael Cruz, Danny Kot and
  Lulu Bird. Each has an R8 and no R9. Four stay: Sam Masling, Josh Goldberg, Mack Diller and
  Stuart McCarthy.
- `feed._achievement_events()` posts R9s only (event type `r9`), so the Feed goes from 63 cards to 57.
- An R8 is still an all star hit worth 160 points. Leaderboards, player pages and team pages are
  unchanged.

Gotchas for phone screenshots in headless Chrome. `sips` ignores `--cropOffset` and always crops from
the centre, so centre the 390px iframe in the window and let the centre crop frame it. Calling
`scrollIntoView()` inside the iframe also scrolls the parent page, so set the iframe's `scrollTop`
instead. Wait for `document.fonts.ready` before scrolling, or the 8.5px tab labels sometimes don't
render.

**Verified:** `verify.py` §8 has two new checks: the R9 Club is exactly the R9 hits, and the feed
posts every R9 and no R8. Each was proved by letting the R8s back in on a scratch copy, and both
breaks were caught. `verify.py`, `build.py` (still 300 pages) and `check.py` all pass. Against the
previous build only `awards.html` and `feed.html` changed, plus `award/r8-plus.html` → `award/r9.html`.
Both pages were checked in headless Chrome at phone width.

### 2026-11-12 — The first-180 screen and the 2.5× caption are retired

At the owner's request, the first of four PRs from one planning session (the others: the
season-scoped archive, the All-Stars season history, and both nights on Standings, Schedule,
Awards and Feed — see the entries that follow).

- **The first-180 screen is gone.** `rare-hit.html` celebrated the season's first 180 / R9 / C6 and
  was reached only from a gold banner on that player's division board. The owner retired it: the
  Feed and Awards celebrate those hits now. `build_rare_hit`, the banner and
  `events.first_rare_hit` are deleted. The reversed wordmark was used only on that screen, so it
  stays in `design/assets/` but is no longer shipped — `build.SHIPPED_ASSETS` lists what is, and
  check.py's unreferenced-asset check would fail a build that shipped it unused.
- **"Division 1 scores roughly 2.5× Division 5" is gone from every page** (the division boards,
  the ALL board, every player page). It was a week-1 figure; by week 9 the season-to-date gap was
  nearer 3.2× (mean points per scoring player, 1,543 v 487). The ALL board keeps a ratio-free
  warning that a league rank reflects the division as much as the player.
- check.py: the rare-hit wordmark check is replaced by one that the retired screen is gone and
  nothing links it; the ALL board's `2.5&times;` check now asserts the ratio-free warning, and a
  new site-wide check fails any page that quotes the 2.5× figure again.

**Verified:** `verify.py`, `build.py` (299 pages) and `check.py` pass. Against the previous build
only the five division boards (and `index.html`), `all.html` and the 244 player pages changed — each
by exactly the caption, plus the banner on Division 3 — and `rare-hit.html` and the wordmark are
gone.

### 2026-11-12 — ROADMAP Step 3: the season-scoped archive, both leagues, every season

The second of the four PRs. No visible change: it is the foundation the season picker, All Time
and the Monday pages stand on. The owner asked for it via those features; Step 3 was next anyway.

**PSDL plays two nights, and DartConnect runs them as two leagues** — Tuesday `ParkSDL` and Monday
`ParkSlopeDLM` ("Park Slope Dart League - Monday", since Spring 2026). Searching DartConnect's league
list, past leagues included, finds no other Park Slope league: **history starts at Fall 2025.** Six
seasons, all now archived (519 recaps, 48 MB, 8,423 hits):

| Season | id | Recaps | Divisions | Scorers |
|---|---|---|---|---|
| Fall 2026 · Tuesday | 25174 | 134 | 5 | 244 |
| Fall 2026 · Monday | 25432 | 27 | PS Monday | 61 |
| Spring 2026 · Tuesday | 21724 | 130 | 5 | 217 |
| Spring 2026 Stage 2 · Monday | 22129 | 12 | Monday D1, D2 | 53 |
| Spring 2026 Stage 1 · Monday | 21994 | 27 | PS Monday | 68 |
| Fall 2025 · Tuesday | 16922 | 189 | 4 | 197 |

- **Layout:** `data/seasons/<id>/{recaps/, matches.json, standings.json, fixtures.json}` and
  `data/seasons.json`. The 137 existing files moved with `git mv`, byte for byte; `.gitattributes`
  now says `data/**/*.json -text`, or the nested archive would have lost its byte-for-byte guard.
- **`fetch.py`** names the two leagues and reads each one's season list from
  `tv.dartconnect.com/league/{id}` (`activeSeasons` + `archivedSeasons`) every run, merging it into
  the registry — never dropping a season. A season's schedule, standings and fixtures refresh while
  DartConnect calls it active, once more on the run it stops, and never again.
- **`events.load_season(id)`** loads any season; no id is the Tuesday league's current season, so
  every existing caller was untouched and the build stayed byte-identical. `load_all()`,
  `current_id(league)` and `registry()` are new.
- **`verify.py`** runs every section on every season, pins the week-1 baseline to season 25174, and
  adds §12, across seasons: registry and disk agree, every file is the league it claims, every match
  is in exactly one season, no archived recap is missing from its schedule (ROADMAP finding #7),
  every hit sits in a standings division, every game is a format the rules engine knows, one
  current season per league.

Gotchas, each found by the backfill or by probing DartConnect, each handled:
- **DartConnect's API ignores the league in its URL.** `/api/league/ParkSDL/matches/25432` returns
  Monday's season. A season id is only requested under the league whose page listed it, and
  standings (`leagueInfo`), schedule (division ids), recaps (`matchInfo.league_id`) and fixtures
  (divisions) are checked before they are written.
- **A Monday recap says `"Division: PS Monday"`**; its schedule row and standings say `"PS Monday"`.
  `score_match(division=…)` now takes the schedule's division, as `teams=` already took its names.
- **Dates are not weeks in older seasons.** Make-up nights gave Fall 2025 23 dates over 15 rounds,
  Spring 2026 16 over 10, and Monday's Fall 2026 already 10 over 9. PPW now divides by DartConnect
  rounds (`round_seq`). Fall 2026 Tuesday is 1:1, so no published PPW changed.
- **A forfeit is a recap with no games**: Lucky Bastards 11–0 Farrell's, 2025-09-30, has
  `segments: []` — PHP's empty map serialised as a list. `allstar.games()` handled only a dict and
  crashed; it now yields nothing for it, which is right (forfeit all stars are hand-credited, F.3).
  `verify.py` lists such matches as a NOTE so a commissioner can see them.
- **`leagueDivisions` keeps empty divisions** (Monday Stage 2 still lists `PS Monday`). Divisions
  come from standings `competitors`, as they always did.
- **A league's current season is its latest with an archived recap**, not DartConnect's `active`
  flag — a new season is "active" weeks before its first match night, and following the flag would
  empty the home page for those weeks.
- **DartConnect's recap server stalls now and then.** 7 of 384 requests hit the 30 s timeout; the
  resilient loop carried on, and a second run fetched all 7 in seconds.
- **The same person can have differently spelt records on the two nights** (`Johnny  Colonna` on
  Tuesday, `Johnny Colonna` on Monday; eight such people). That matters once player pages span
  seasons — see the next entry.

**Verified:** `verify.py` passes on all six seasons, the week-1 baseline unchanged. `build.py` and
`check.py` pass, and the build is byte-identical to the one before this PR — the five older
seasons cannot leak into today's pages.

### 2026-11-12 — All-Stars season history: the season picker, All Time, career player pages

The third PR, at the owner's request.

- **The season picker** sits above the division chips on every All-Stars board: **All Time**, then
  Tuesday's seasons, then Monday's, newest first. It is a `<details>` menu of plain links
  (`components.picker`), so it works with JavaScript off; `app.js` only closes it on an outside tap
  or Escape and hands focus back. Switching season keeps the division where the other season has
  one (DIV 3 → Fall 2025's DIV 3), and otherwise opens that season's ALL board or its only board.
- **Every season has its boards.** The current Tuesday season keeps the URLs it always had
  (`index.html`, `division-N.html`, `all.html`); the others are `all-stars-<season key>.html` (the
  ALL board, or the only board of a one-division season like Monday's) and
  `all-stars-<key>-<division>.html`. `build.board_href` makes every one of those links and writes.
  A finished season's status bar says `FALL 2025 · TUESDAY · FINAL`, its boards say "this season",
  and a caption says the points are recomputed by this site's rules (forfeit credits are not in
  DartConnect). Monday Stage 2's `Monday D1`/`D2` get chips DIV 1 / DIV 2.
- **All Time** (`all-stars-all-time.html`, `players.career_table`): every player's points from every
  season of both nights, from `allstar.aggregate()` over the hits (never by adding season rows). One
  list, no division chips — divisions change between seasons — crowning nobody, each row naming the
  player's division, as the ALL board does. 347 players since Fall 2025.
- **Player pages span seasons.** One page per player: an ALL TIME card when they have two or more
  seasons, then a section per season — the current Tuesday season first, then newest first — each
  with its points, its rank in its division, and every hit linked to its turn. A past season's board
  links to its section (`player/x.html#tuesday-fall-2025`); the current Tuesday season's links need no
  fragment and are unchanged. The 53 current players with no other season kept their page exactly.
- **One player, spelt two ways.** DartConnect keeps a record per league, and eight people's Monday
  and Tuesday records (or two seasons of one) differ only in spacing, punctuation or capitals —
  `Johnny  Colonna` / `Johnny Colonna`, `Angelo Oddo` / `Angelo Oddo |||`, `Jamell St Thomas` /
  `Jamell  St. Thomas`. The build's new duplicate-write guard caught the first (`morgan-sendek.html`
  written twice). **The owner decided they are one player each**: `players.identity()` keeps only
  letters and digits, case ignored. Each season still shows its own spelling, and a player page says
  "listed as …" where a season's differs. A name that differs in any letter stays separate — there
  are still pairs like `Cam Green` (Fall 2025) and `Cam "Jiminy" Green` (now).
- **The status bar counts rounds.** Monday's Fall 2026 played a round-7 make-up on Wednesday 11 Nov,
  after round 9, so the last *date* gave "WEEK 10 · WED 11 NOV". `latest_week` is now the latest
  round and `latest_date` the night most of it was played: "WEEK 9 · MON 9 NOV". Tuesday is 1:1, so
  nothing there changed.
- `build.write()` now refuses to write a path twice, so a slug collision can never silently
  replace a page.

Checks. `check.py` §13: every board has exactly one picker whose current option is the page itself
(byte-compared, which handles the `index.html` alias), the same option list everywhere, All Time
first, the home page on the current Tuesday season; every board that ranks across divisions crowns
nobody, runs 1..N, names a known division on every row and carries the warning; every `#fragment`
lands on an id; **all 1,949 board rows show the same total as the player page's own section**; all
347 player pages are on All Time exactly once. `<summary>` counts as a tap target; "within division
only" covers every season's division boards; the roster check is scoped to the current season's
scorers. `verify.py`: no two names in one season are one player; no two players share a page; All
Time totals equal their hits and their seasons' totals; the merged spellings are listed as NOTEs.

**Verified:** `verify.py`, `build.py` (419 pages) and `check.py` pass. Against PR 2's build: the
current Tuesday boards differ only by the inserted picker; `schedule.html`, standings, team pages,
awards and the feed are byte-identical; 53 player pages differ only in `data-back`. Five deliberate
breakages — a picker removed, a board total altered, a section id renamed, All Time gilded, a
player dropped from All Time — were each caught by `check.py`. In Chrome at phone width: DIV 3 →
Fall 2025 opens Fall 2025's DIV 3; a row opens the player's Fall 2025 section; the picker closes on
an outside tap and on Escape and returns focus; no console errors.

### 2026-11-12 — Both nights: league pickers, Monday's pages, Awards and the Feed for the league

The fourth PR, at the owner's request: "awards should be for the league at large and should say
whether the player did it in monday or tuesday because most teams are in both"; the Feed likewise;
Standings and the Schedule one league at a time, Tuesday first, with a dropdown.

- **League picker** on Standings and the Schedule — the same `components.picker` as the season
  picker — "Tuesday night" / "Monday night". Tuesday keeps every URL; Monday is
  `standings-monday.html` and `schedule-monday.html` (`build.standings_href` / `schedule_href`).
  Monday has one division, PS Monday, so no division chips. Its Schedule keeps the division menu
  (All / PS Monday) because `app.js`'s filters and live-night gilding hang on `#division`, and the
  menu names its own `data-store`, so opening Monday's page never clears Tuesday's saved choice.
- **Monday team pages**: `team/monday-<slug>.html`, back to Monday standings, roster and GP from
  Monday's season. No playoff ticks until Monday's season length is in `players.SEASON_NIGHTS`.
  Player links open the player's Monday section.
- **Awards for the league at large.** Both nights' current seasons: points leaders per division
  (Tuesday's five, then PS Monday), largest check-in and checkout across both nights — one row per
  person (`players.identity`), so nobody holds two rows under two spellings — and the clubs as the
  union. **Every entry names its night.** The checkout record moved: Angelo Oddo's 148 on a Monday
  now beats Tuesday's best (a 115 tie).
- **The Feed for both nights.** Achievement, All Star leader and standings-leader cards per night;
  the check-in and checkout records from **one walk over both nights' hits in date order**, so a
  record card can never disagree with Awards. Every card names its night. The walk is now by match
  night rather than by week index: Monday played a round-7 make-up on Wednesday 11 Nov after round 9,
  so standings add up matches by the night they were played (the old round-equals-week shortcut
  would have counted it a fortnight early) and each night is labelled with its round. With
  Tuesday's season alone, the new walk reproduces all 57 old cards exactly.
- **Workflow**: a Tuesday 07:17 UTC run, so Monday's results publish the next morning.

Checks. `check.py` §14: every Standings and Schedule page has one league picker whose current
option is the page, Tuesday first on every one; a night's pages only link that night's teams; every
Awards entry and Feed card names its night, with both nights present; the points leaders run
Tuesday's divisions in order, then Monday's. §11 and §12 cover both nights: every team page reached
from its night's standings, back links to its own league's division, each night's scorers on exactly
one of that night's team pages, both Schedules' fixtures in their own league's divisions. A team page
whose standings lost its picker used to crash §11 — it now fails it. `verify.py` §13: both nights
have a current season; one row per person in the league-wide tables; the clubs hold every hit of
both nights; every Feed card names its night; the Feed's latest check-in and checkout records name
the Awards holders.

**Verified:** `verify.py`, `build.py` (428 pages) and `check.py` pass. Against PR 3's build:
Tuesday's standings and schedule pages differ only by the inserted picker; every board, player page
and Tuesday team page is byte-identical; Awards and the Feed carry the both-nights content. Five
deliberate breakages — a picker removed, a Monday row pointed at a Tuesday team, an award or a Feed
card stripped of its night, a Monday team page backed onto Tuesday's standings — were each caught. In
Chrome: Standings → Monday night → Johnny Pumps → Ron Belfon opens his Monday section; Awards and
the Feed show both nights; no console errors. **With scripts blocked** (a sandboxed iframe), a board's
season picker still opened and its link still navigated to Fall 2025's Division 3.

Open, for the owner: Monday's season length per division (for playoff ticks). And a rollover note: a
league's "current" season is its latest with an archived recap, so between seasons the Schedule
keeps showing the finished season until the new one's first match is archived.

### 2026-11-12 — Player page: All Time averages, every season's averages, the top three hits

The owner asked for four changes to the player page.

- **All Time gets the singles averages.** A player with two or more seasons now opens with an ALL
  TIME section ("ALL TIME · 3 SEASONS", "The 3 seasons below, Monday and Tuesday nights together").
  It holds the six singles figures (3-DART AVG, MARKS PER RD, FIRST 9, CHECKOUT, LEG WINS, OPP 3DA),
  then the points card as before.
  - **The owner chose that All Time covers only the seasons the page shows** (the seasons with an
    all-star hit), so it is exactly the season cards below added together. Thirty players also threw
    singles in a season their page does not show; for the 17 of them with an All Time section, those
    legs are left out.
  - The averages add up each season's raw sums and divide once:
    - `players.form_sums()` is the accumulator, and every value in it is a plain total.
    - `form_figures()` does the division.
    - `combined_form()` adds the sums across seasons.
  - `form_stats()` is now `form_figures` over `form_sums`, and team pages are unchanged: all 863
    player-seasons reproduce exactly.
  - `opponents`, `legs` and `darts` are gone from its output. `opponents` does not add up across
    seasons, and nothing read the other two once the THIS SEASON card went.
- **The THIS SEASON card (MATCHES, LEGS, DARTS) is gone.** Its caption (averages are singles only;
  checkout % is our own definition) moved to the page's first darts card with figures, and appears
  once.
- **Every season has its own averages.** Before, only the first section did. A season with no
  singles legs (7 today, e.g. John Booth's Fall 2026 Tuesday) says so in one line instead of showing
  six blanks. Its LEG WINS counts only doubles legs, so showing it alone under a SINGLES title would
  mislead.
- **Top three hits, the rest folded.** Each season shows its three best hits. The rest sit in a
  `<details class="more-hits">` whose summary reads "N MORE HITS" ("1 MORE HIT" for a season of four
  hits). 583 of the 792 hit lists fold. The summary is styled like the show-all button and works with
  JavaScript off; `app.js` did not change.
- **Ties are pinned.**
  - Hits used to be sorted by points alone, so ties fell back to matches.json order. That file is
    refetched while a season is live, so the top three could change on a refetch.
  - `build.by_points()` now breaks ties newest night first, then in the order the turns were thrown.
    Every season already showed that order except Monday's merged Spring 2026, where stage 1's hits
    came before stage 2's.
  - Every page lists exactly the hits it did before.
- **Averages print fixed places**: 49.00, not 49.0 (508 figures), as team pages and DartConnect print
  them.

Checks.
- **A §13 fix.** In `check.py` §13, "board rows show the same total as the player's own page" read a
  link with no fragment as the page's first ALL STAR POINTS card. That card is now All Time's, so the
  check would have failed every multi-season page. `points_on_page` now starts at the first season
  section, or at the All Time section for an All Time row.
- **New `check.py` §15:**
  - every player page is All Time (two or more seasons), then each season, each with its averages,
    points and hits
  - the THIS SEASON card is gone
  - every darts card shows the six figures in order, or the no-singles line
  - the caption appears once, on the first card with figures
  - every All Time figure lies between the lowest and highest of the page's seasons (except LEG WINS,
    which counts every format)
  - every hit list shows its top three and folds the rest with the right count
  - hits run most points first

  Ten deliberate breakages were each caught.
- **New `verify.py` §12 check.** For every multi-season player with one spelling, All Time's averages
  equal one pass over all of those seasons' legs. It fails when `combined_form` averages the averages
  (tried). verify loads Monday's stages separately, which only splits the sums more finely.

**Verified:** `verify.py`, `build.py` (433 pages) and `check.py` pass. Against main's build, only
`app.css` and the 347 player pages changed. In Chrome at phone width: the All Time block; a fold
closed and open; Enter and Space on a focused summary. **With scripts blocked** (a sandboxed iframe),
a fold still opened and showed its 13 hits.

### 2026-11-13 — Desktop layout: the site opens out from 768px; phones unchanged

The owner asked for the site to be responsive on desktop, not just mobile. Until now it was a 430px
phone column at every width, and the bottom tab bar too. On a 1440px screen that left about 500px of
empty ground on each side.

- **The owner chose a centred column, CSS only.** The alternative was a two-pane layout (pickers on
  the left, list on the right), which needed new wrapper markup on every page type. The markup is
  unchanged: against main's build only `app.css` differs, and main's `app.css` is a byte-for-byte
  prefix of the new one. The new rules are one "wider screens" section appended to
  `tokens.stylesheet()`, with the breakpoints `WIDE` (768), `DESKTOP` (1024) and the column `MAIN`
  (880) as constants in `tokens.py`, because a media query cannot read `var()`.
- **From 768px:**
  - `.app` becomes a CSS grid with named lines (`full`, `main`, and `mid` to split the column).
  - The header and status strip run edge to edge. Their contents sit 16px inside the column, where
    the cards and the rows' text start, so the logo lines up with them.
  - The tab bar is still the last child of `.app`. The grid lifts it into the header's row, at the
    right: the same icons over the same labels, 80px tall, the current one gold with a 2px gold rule
    on the header's bottom edge.
  - Detail pages put the logo plate before the back link.
  - Stat grids go three across, and link rows get the surface fill on hover.
- **From 1024px:**
  - Nav labels sit beside their icons.
  - A player's darts and points cards sit side by side (`.card:has(+ .card)` and `.card + .card`).
    Every player page has its cards in pairs (1,030 pairs, never one alone or three together), and
    team pages have one card each, which keeps the full width.
  - The Schedule's nights run two fixtures across, and its division filter and team search share a
    row.
- **A title never runs under the nav.** `.hdr-txt` and `.back` get a max-width that reserves the
  nav's width (450px, then 650px). Measured in Chrome, the five desktop sections are 607px wide. The
  longest title, LEAGUE STANDINGS, is 166px, and the longest back link, PS MONDAY STANDINGS, is
  182px. Both clear the nav by 30px or more.
- **Keyboard order is unchanged.** On a desktop, Tab reaches the sections after the page's own
  links. `reading-flow: grid-rows` was tried, and it does make Tab go header → sections → page. But in
  Chrome 157 it skips a `<summary>` inside a grid item, so no keyboard could open the season or
  league picker, or MORE HITS. It was dropped, and `tokens.py` and DESIGN-SPEC say why.
- **Not sticky.** A sticky desktop header would not work as written: a grid item's containing block
  is its grid area, and row 1 is only as tall as the header. The header scrolls away on a desktop, as
  it does on a phone.

Checks.
- **`check.py` reads `@media` now.** It used to read the stylesheet as one flat layer, and §3 refused
  any `@media` outright. Now:
  - `css_layers()` splits the stylesheet by brace depth.
  - `css_rules()` walks every layer, so contrast, palette, fonts, tap targets and gold fills judge
    the desktop rules too.
  - `phone_rules()` reads the base layer alone; the 64px tab-bar check uses it.
  - `merged_rules()` merges a selector's declarations across layers. The checks that looked a
    selector up in a dict (the `.row` and `.hit` floors, `.name`, `.chip`, `.num`) use it. A plain
    dict kept only the last rule, so a desktop rule that set one property would have hidden the
    phone rule's others.
  - Contrast keeps every background a selector declares, in any layer.
- **New §16, wider screens:**
  - the only at-rule is `@media`, and none nests
  - every `@media` is a `min-width` of 768px or more, so no phone sees one
  - on a phone the tab bar is fixed to the bottom
  - on all 433 pages the Sections nav is the last thing in `.app`

  Twelve deliberate breakages were each caught: a max-width query, a min-width of 500px, an
  `@supports` block, a nested `@media`, a 40px control and a 20px row floor in the wide layer, a
  non-palette hex, low-contrast text, a re-coloured `.chip.rare`, `.name` no longer wrapping, `.num`
  no longer tabular, and the tab bar moved off the end of `.app`.

**Verified:** `verify.py`, `build.py` (433 pages) and `check.py` pass.
- Against main's build only `app.css` changed, and main's is a prefix of it.
- In headless Chrome at 500px (the narrowest it renders, and below the breakpoint), all 9 page types
  are byte-identical to main's screenshots. At 767px it is the phone layout.
- At 768, 820, 1024, 1280, 1440 and 1920px, across six pages: no sideways scroll, no title under the
  nav, and the nav in the header row.
- Screenshots at 820, 1024 and 1440px of the board, the ALL board, standings, a team page, a
  five-season player page, the schedule, the awards index, an award page and the feed.
- On a desktop:
  - The ALL board's search ("lettieri" finds 1 row) and show-all (10 rows to 244) work.
  - The season picker opens in the page flow by keyboard and closes on Escape.
  - The Schedule's live styling reads well two across.
- **With scripts blocked** (a sandboxed iframe): the desktop grid, the paired cards, the two-across
  fixtures, and a MORE HITS fold that opens.

### 2026-11-13 — PPW becomes PPL: all star points per leg played

The owner asked to swap "points per week" for "points per leg" everywhere. Asked whether that meant
the label or the number, they chose the number: a weekly figure such as 757.9 relabelled "per leg"
would have been false.

- **PPL = all star points ÷ legs played.** A leg counts for every player who threw at least one turn
  in it, in any format: singles, doubles and triples, '01 and cricket. The legs come from
  `players.legs_played(props)`, and `events.load_season` sums them into `legs_by_player`.
  `weeks_by_player` and the `(stage, round)` keying in `merge_stages` are gone, because nothing
  else read them. Week numbers still count DartConnect rounds.
- **Two gotchas, both in `legs_played`'s docstring:**
  - **Count every turn, not each leg's opener.** Openers alone would give 226 of Fall 2026's 244
    scorers the wrong count, for the reason GP once had (doubles partners alternate).
    `form_sums` still counts openers for LEG WINS (follow-up 7).
  - **DartConnect's `(set_index, set_game_number)` is not a unique leg id.** `68eedeb5…` (Fall 2025)
    has a 501 singles set with two "game 1"s, and `69b0b45c…` (Spring 2026) has two different
    cricket singles games both "set 6, game 1". A set of those ids lost 2 of Fall 2025's 7,332 legs.
    Legs are therefore counted by their place in the match, as a per-player tally.
- **All Time PPL** (`career_table`) divides by the legs of exactly the seasons the player has a row
  in. Those are the seasons their page lists under its ALL TIME card, matching the pooled averages.
  A season with no all star hit stays out.
- **Without legs, PPL is `None`, never points.** `division_table(hits)` with no legs is only for the
  Feed, which ranks by points alone. The old fallback showed raw points as PPW.
- **What it looks like:**
  - Medians: Fall 2026 Tuesday 34.0, Fall 2025 34.4, Spring 2026 Tuesday 35.5. Monday's are
    about 45: Fall 2026 45.1, and Spring 2026 45.4 with its stages merged.
  - Jeff Jean-Louis leads Division 1 with 6,063 points over 39 legs: PPL 155.5 (PPW was 757.9).
  - Fall 2026's highest is Anaelechi "Lay" Owunwanne, 160.1 over 28 legs.
- **The site says what PPL is**, once per page that shows it, the way a team page explains GP:
  "PPL is points per leg played — singles, doubles and triples alike." (`build.PPL_NOTE`)
  - It sits on every All-Stars board's caption and on both Awards indexes and both All Star Points
    Leader pages.
  - On a player page it goes on the first ALL STAR POINTS card: the ALL TIME card, otherwise the
    first season's.
- **Deliberately unchanged:**
  - The rulebook still says PPW for forfeit credit (§F.3), a commissioner's calculation, so the
    rulebook text, the design brief, the BRD, `docs/legacy/` and `data/allstar-standings.csv` are
    as they were.
  - The `design/` mockups too: their week-1 "PPW 835" is not 835 per leg. DESIGN-SPEC says the
    site shows PPL.
  - `standings.py` prints PPL, and its CSV's `WP, PPW` columns are now `LEGS, PPL`.

**New checks.**
- `verify.py` §11, for every season:
  - every scorer has a leg, so every PPL is defined
  - nobody has fewer legs than nights
  - nobody hit an all star in more legs than they are credited with, the guard against counting
    openers only
- `verify.py`, All Time: every row has legs.
- `check.py`:
  - no page shows PPW
  - all 2,914 rows, leader cards and points cards show a numeric PPL
  - all 372 pages that show PPL say what it is exactly once

Deliberate breakages were caught:
- Opener-only legs, in memory: the legs-vs-nights check failed in all six seasons, and the hit-legs
  check in five.
- A `None` PPL, a missing note and a returning PPW each failed their check.

**Verified:** `verify.py`, `build.py` (433 pages) and `check.py` pass.
- Against main's build, 372 pages changed: every All-Stars board, all 347 player pages, both Awards
  indexes and both All Star Points Leader pages. The only differences are PPW → PPL (label and
  figure) and the note. Nothing else moved.
- A four-season page (Ayodele Amao) reproduces: 3,299 points over its seasons' 14 + 17 + 17 + 44 =
  92 legs gives the ALL TIME card's 35.9.

### 2026-11-16 — Player pages: every leg, a season menu, a record per format

The owner asked for three changes to the player page:
1. averages over every leg, not singles only;
2. a dropdown at the top to pick the season, opening on the current one;
3. a win–loss record per game type.

Asked two questions, they chose:
- **team pages count every leg too**;
- **the dropdown lists every season the player threw a dart in**, hit or not.

**Averages over every leg.** Every turn names its thrower, so a doubles or triples side's turns are
credited to whoever threw them (`players.turns_thrown`).
- `form_sums` keeps per-format sums, each a plain total. `form_figures` divides them, `record`
  gives W–L, and `combine` adds seasons together for All Time.
- **Singles are unchanged except for MPR.** 3DA, first 9 and opponent 3DA are identical for all 863
  player-seasons. MPR moved by 0.01 in 229, because it now counts the marks that counted, exactly,
  rather than averaging DartConnect's rounded per-leg `mpr`. Checkout % changed for 5: the two legs
  where DartConnect's winner never reached zero.
- **The validation** is under "Other data gotchas":
  - team averages reproduce Standings;
  - every `kM` flag matches;
  - MPR agrees on 6,178 of 6,180 side-legs.

**The record** counts legs won–lost per format, in match order, leaving out formats with no legs.
Every leg is a point, so it adds up to LEG WINS (`check.py` holds that on every page).

**The season menu.**
- It is the existing `components.picker`, so it works with JavaScript off. `app.js` is unchanged.
- **One page per season** the player threw a dart in, once they have an all star hit anywhere:
  - `player/<name>.html` opens on the first season in display order: the current Tuesday season,
    else the current Monday season, else their newest. 283 of 347 players open on a current season.
  - The other seasons are `player/<name>/<season key>.html`.
  - `player/<name>/all-time.html` exists for the 253 players with two or more seasons.
  - `build.player_view` makes every link and every write, and raises on a season the player didn't
    play.
- **The pages:**
  - 1,083 player pages; the build goes from 433 pages to 1,169.
  - 38 player-seasons with no hit (34 players) say so, with 0 points and no rank.
  - Old `#season` fragment links land on the default page.
- **All Time covers every season played**, so its PPL divides by every leg (`career_table`):
  - 34 players' All Time PPL dropped, for example Paul Hargreaves from 65 to 56.
  - 8 All Time rows now name the player's latest division and team.
- **Team pages:**
  - '01 and CRK now count every leg.
  - The caption no longer says doubles can't be split.
  - 16 non-scorers with pages from another season are now links.

**Layout.** The darts card is now paired with the record card on desktop, not the points card. The
classes `.card.darts` and `.card.record` replace the structural `.card:has(+ .card)` pairing, which
would have misplaced a third card. `.picker:has(+ .card)` gives the gap above the first card, so the
pair keeps a shared top edge.

**New checks.**
- `verify.py` §11b, per season:
  - every player's legs by format equal `legs_by_player`;
  - each team's credited darts and points equal its own sides, leg by leg;
  - DartConnect's `kM` flags and per-side `mpr` match. This fails above 1% disagreement, and a single
    stray prints as a NOTE;
  - no team's legs exceed its standings;
  - teams add up to the Standings averages, within a gross tolerance.
- `verify.py` elsewhere:
  - §6's same-person check covers every thrower;
  - every game is singles, doubles or triples;
  - All Time rows divide by every leg;
  - the pooled All Time check is now exact and compares records too.
- `check.py`:
  - §9 treats `12–8` as a figure;
  - §11: every team-page link opens that night's current-season page;
  - §13: every board row opens the board's season and shows its total, and every player is on All
    Time once;
  - §15 rewritten: one menu per page, the same options across a player's pages, the page shapes,
    the record adding up to LEG WINS, All Time summing its seasons, and a season's points summing
    its hits.
- **Deliberate breakages, each caught:**
  - three data breakages: crediting partners the side's figures, legs from openers only, and a
    reversed throw order;
  - five site breakages: a season missing from one menu, an All Time record off by one, a W–L
    without `.num`, a team link to the wrong season, and a board row to the wrong season.

**Verified.** `verify.py`, `build.py` (1,169 pages) and `check.py` pass.
- **Against main's build:**
  - the current Tuesday boards, Tuesday awards, Standings, the Schedules and the Feed are
    byte-identical;
  - past-season boards and Monday's board and awards differ only in player links;
  - the All Time board changed as listed above;
  - so did team pages and `app.css`.
- **In Chrome:**
  - desktop at 1440px and phone at 390px (iframe), with the menu open, All Time and a page with no
    hit;
  - with scripts blocked (a sandboxed iframe), the menu opened and navigated;
  - no console errors.

### 2026-11-18 — Three unclosed matches blocked the publish

**What happened.** Wednesday's scheduled run fired at 16:30 UTC, nine hours late. It fetched 11 of
the 14 Tuesday matches. The other three were still at status `A` on DartConnect:
- Division 2: UB Darts Squad v Dart Day Afternoon;
- Division 5: Bullseye Babes Double Trouble v Bullseye Babes Triple Threat;
- Division 5: Commish 2 v Those Divas.

DartConnect's standings already counted those three; the Feed's do not. So `verify.py` §14 failed
for the six teams in them (its `[:3]` detail named only three), and nothing deployed. The 11 recaps
were committed before the gate, so nothing was lost, but the site stayed on Week 9.

**`A` is routine.** 12 matches on 6 of Fall 2026's first 10 Tuesdays: 09-22, 10-20 ×2, 10-27, 11-03 ×2,
11-10 ×3, 11-17 ×3. Each cleared within hours to a week. Every committed snapshot of `matches.json`
and `standings.json` that held one had it in DartConnect's `league_points` and `matches` already,
for every team in it.

Before §14 (added 2026-11-12, #20), the build published around an open match and archived it on a
later run. That was ROADMAP Step 2's rule: a non-`C` match never fails the gate. §14 broke the rule
the first time it met one.

**Fix.** §14 now takes each open match's points and matches back out of DartConnect's numbers before
comparing (`verify._open_matches`), so the comparison is still exact. It prints a NOTE naming the
open matches. Nothing else changed:
- the Feed still counts closed matches only, so its standings cards take an open match in once
  DartConnect closes it;
- `fetch.py` still archives `C` only;
- the build is byte-identical.

**Deliberate breakages.** These all fail §14:
- a closed match's points +1;
- the home/away swap §14 was written for;
- DartConnect not counting an open match;
- an open match's points disagreeing.

These pass: a fourth open match, and all three closed.

**Worth knowing.**
- An open match's all star hits reach the site on the first run after DartConnect closes it: the
  Thursday catch-up, the next Tuesday-morning run, or a manual run from the Actions tab.
- DartConnect's standings can briefly disagree with its schedule on their own. At 11-11 15:20 UTC,
  Smith's P.S. showed 75 against 77 from its matches, with nothing open; the next snapshot agreed.
  §14 would still fail on a blip like that, and a rerun once it clears would pass.

**Verified.** `verify.py`, `build.py` (1,169 pages, byte-identical to before) and `check.py` pass on
the archive through 11-17.

### 2026-12-02 — A match still being played blocked the publish

**What happened.** The site stayed on Week 11 from 11-26. Monday 11-30 and Tuesday 12-01 were
archived but not published:
- Tuesday's 2 AM run (Monday night's results) started at 04:34 UTC on 12-02, 21 hours late: 11:34 PM
  on Tuesday, during match night. DuckDown Darts v The Icelandic National Darts Team was still being
  played. DartConnect's standings counted it (12 matches each), but `matches.json` did not list it.
  So §14 failed on their points and matches, and §11b on their averages (0.9 and 1.0 off).
- Wednesday's 2 AM run had still not started 21 hours after its slot. A manual run at 03:58 UTC on
  12-03 archived DuckDown v Icelandic, closed by then, but failed §14 again: The Drunken Sailors v
  W2D, Division 4's postponed week-11 match, was being played as a make-up that Wednesday evening.
- Earlier, §11b blocked the 11-19 and 11-24 runs. Boats & Hoes' '01 average was 0.60, then 0.55,
  off DartConnect's (the limit is 0.5). DartConnect's figure counted the legs of its 11-10 match,
  which sat at `A` until December, so the archive could not hold them.

**Fix.** ROADMAP Step 2's rule, that a match not yet closed never fails the gate, now covers both:
- `verify._live_matches` finds a match on an active season's lineups feed with a `dc_match_id` that
  `matches.json` does not list. §14 leaves its two teams out of the exact comparison and prints a
  NOTE naming the match; the check's name says how many teams it compared.
- §11b sets aside from the team averages any team with an open or live match, with a NOTE naming
  them. Every other team is held to the same 0.5 / 0.05.
- A team in an open match keeps §14's exact comparison, with the open match's points taken out (#26).

**Deliberate breakages, all caught:**
- the live match's `dc_match_id` removed (the original two §14 failures return);
- a closed match's points +1 (§14);
- a closed match's points swapped between its sides (§14);
- DartConnect's '01 average +1.0 for a team with nothing open (§11b).

**Replayed.** The new verify passes on the archive as it stood at each of the three blocked runs
(11-19, 11-24, 12-02), and at 11-25.

**Worth knowing.**
- While a match is live, its two teams' points and averages go unchecked. The first run after it is
  listed checks them again.
- All six Division 5 teams have an open match at the moment, so §11b checks 23 of Tuesday's 31 teams.

**Verified.** `verify.py`, `build.py` (1,171 pages) and `check.py` pass on the archive through 12-01.

### 2026-12-24 — A match DartConnect hasn't closed now counts at once, marked NOT FINAL YET

**What happened.** Jenn Renoe threw an R9 (T15, T16, T17) on 12-22, in Division 5's Bullseye Babes
Triple Threat v Bullseye Babes Double Trouble, and Awards didn't have it. DartConnect still listed
that match at `A`, played but not closed, and `fetch.py` archived `C` matches only. Three more
Division 5 matches were in the same state, two of them from 12-15: 31 all star hits in all.

**How often.** Every committed snapshot of Fall 2026 Tuesday's `matches.json`, walked in order:
- 22 of 222 matches sat at `A` at some point, 19 of them in Division 5, for 0.6 to 21 days. Monday
  has had none.
- 167 hits in 18 of those matches reached the site late, on the first run after DartConnect closed
  each one.
- In 4 of the 18, the points changed between `A` and `C`, so an `A` recap can be incomplete. Nor
  can a game count prove a match complete: Division 5's matches end at 17 or 19 games.

**Change (the owner chose "count it once it's played").**
- `fetch.archive_season`: a `C` match is archived in `recaps/`, as before. An `A` match is fetched
  into `open/<dc_match_id>.json` on every run that refreshes its season's schedule, and written only
  when it differs (DartConnect served the same recap byte for byte twice). A copy goes once its match
  is archived, or once DartConnect stops listing it as `A` or `C`. A `C` match whose archiving fails
  keeps its copy until the next run. A season with an `A` match on disk is refreshed on every run,
  active or not (`unclosed_on_disk`), so a season DartConnect switches off before closing its last
  matches still closes them.
- `events.load_season` counts an open copy like a recap and stamps every hit and match from it
  `provisional`; `open_by_player` names each player's unclosed matches.
- The Feed counts `A` and `C` (`feed.PLAYED`), as DartConnect's standings do. A card is NOT FINAL
  YET when a pass over closed matches only would not produce it word for word.
- The pages: a NOT FINAL YET tag in the small print of every hit, award entry and Feed card from
  such a match — a muted outline, never gold — and one sentence at the end of the caption of every
  page whose figures count one. A board or team page shows totals, so its sentence says the tags are
  on each player's page. A past season with an unclosed match says NOT FINAL YET where it would say
  FINAL.
- `verify.py`: §11b and §14 hold the Division 5 teams to DartConnect's figures again, exactly, with
  nothing taken out or set aside, because they now count the same matches DartConnect does.
  `_open_matches` became `_other_status` (any status but `A` and `C`); `_not_loaded` sets aside a
  team whose played match has no recap or copy on disk yet. New §15: `open/` holds exactly the
  unclosed matches, nothing is both open and archived, and exactly the hits and matches from open
  copies are provisional.
- `check.py` §17 (new): of all the hit rows on the site, exactly those whose recap is an open copy
  carry the tag; so does every Feed card about such a turn; every page with a tag explains it; the
  tag is a muted outline.
- The workflow's run summary counts the open copies; `git add data` already commits them, along
  with their rewrites and deletions.

**Tested.**
- `fetch.archive_season` and `unclosed_on_disk` against a fake DartConnect, in a temporary archive
  (29 checks, all pass):
  - a new `A` match is copied, not archived;
  - a refreshing run refetches and follows changes, and an unchanged recap leaves the file alone;
  - a run that didn't refresh leaves copies alone;
  - `A` → `C` archives and drops the copy;
  - a failed archive keeps the copy until the next run;
  - a failed refetch keeps the last copy;
  - a vanished or unknown-status match's copy is dropped and reported;
  - the other league's recap is refused;
  - an unclosed match on disk keeps its season refreshing.
- Deliberate breakages, each caught by the check meant for it:
  - an open copy of an archived match (§15);
  - an open copy of an unlisted match (§15);
  - provisional flags dropped (§15);
  - an open match's points +1 (§14);
  - DartConnect's '01 average +1.0 for a team whose unclosed match is counted (§11b — set aside,
    and so missed, before this change);
  - the tag dropped from award entries, and from Feed cards (check §17);
  - an award page's note removed (check §17);
  - the tag turned gold (check §17);
  - a build older than the copies on disk (check §17).
  A closed match whose archiving failed passes, with a NOTE, as intended.
- With no unclosed match (the archive as of 12-16), the new code builds all 1,175 pages
  byte-identical to main's; only `app.css` gains the `.tag` rule.
- On the archive through 12-22 plus the four copies: `verify.py` and `check.py` pass, and
  `build.py` writes 1,178 pages. Jenn's R9 is in the R9 Club, on her page and first in the Feed,
  each tagged NOT FINAL YET.

**Worth knowing.**
- `recaps/` is still immutable and holds `C` matches only. `open/` is the one place under
  `data/seasons/` that a run rewrites or deletes.
- A match still being played (not yet in `matches.json`) is still set aside by `_live_matches`.
- A Division 5 player's averages and record now move with an unclosed match too, so a player page
  says NOT FINAL YET in its points card's caption whenever the season holds one of theirs, hit or
  not.
