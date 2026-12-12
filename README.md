# endurance-planner

Generates structured, rule-based training plans that combine cycling (road, gravel, MTB)
and running, and pushes them to the [intervals.icu](https://intervals.icu) calendar as
structured workouts.

- One hand-edited `profile.yaml` (thresholds, habits, availability, goals) drives everything.
- Deterministic: the same profile and date always give the same plan. No randomness.
- Every rule is explicit, lives in a data table or a constant, and is checked by `validate_plan()`.
- A Python core library with a thin CLI on top (no logic in the CLI), ready for a future UI.
- Optional strength sessions (sets x reps at a target reps in reserve), placed around the
  endurance work and adapted to the equipment available each day.

Supported goals: `run_5k`, `run_10k`, `run_half_marathon`, `run_marathon`, `trail_run`,
`mtb_xc`, `mtb_marathon`, `gran_fondo`, `ultra_endurance` (bike or run). Long sessions of
trail, gran fondo, MTB marathon and ultra goals can carry a target ascent (vertical gain).

## Quick start

    pip install -e ".[dev]"            # everything, for development
    # or only what you need: core library only, or with the CLI and intervals.icu
    pip install -e .                   # core: pydantic + PyYAML
    pip install -e ".[cli,http]"       # + command line (typer) + intervals.icu (httpx)

    cp examples/profile.example.yaml profile.yaml     # or: endurance-planner profile init
    endurance-planner profile validate                # checks the file, prints your zone tables

    endurance-planner plan generate -o plan.json -m plan.md
    endurance-planner plan show plan.json --week 3    # Markdown; -f csv / -f fitness-csv
    endurance-planner plan validate plan.json

    endurance-planner plan swap plan.json --date 2026-12-03   # bike <-> run, same intent
    endurance-planner plan retarget plan.json                 # after a new FTP / pace test

    endurance-planner plan amend plan.json --date 2026-12-03 --minutes 40 --dry-run
    endurance-planner plan amend plan.json --date 2026-12-05 --sport bike --activity mtb
    endurance-planner plan unavailable plan.json --from 2026-12-20 --to 2026-12-27 --minutes run=0,bike=60
    endurance-planner plan replan plan.json                   # after editing profile.yaml
    endurance-planner plan amendments plan.json [--undo a2]

    export INTERVALS_API_KEY=...                       # or put it in a .env file (never in git)
    endurance-planner push plan.json --dry-run         # prints the payloads, no network
    endurance-planner push plan.json                   # idempotent: run it again to update
    endurance-planner clear plan.json                  # removes only what this tool created

All commands read `profile.yaml` in the current directory unless `-p` is given.
`examples/plan.example.md` shows the output for the example profile.

| Command | What it does |
|---|---|
| `profile init` | Interactive wizard, asks only for the required fields |
| `profile validate` | Validates the file, prints warnings and resolved zones (W, min/km, bpm) |
| `profile sync-intervals` | Compares thresholds with intervals.icu, offers to update the file |
| `profile schema` | Prints the JSON Schema of `profile.yaml` (`-o` to write it) |
| `plan generate` | Builds, validates and writes the plan (JSON, optional Markdown) |
| `plan show` | Markdown summary, weekly CSV, or daily CTL/ATL/TSB CSV |
| `plan validate` | Re-checks every rule, exit code 1 on errors |
| `plan swap` | Converts one session to the other sport (shortcut for `plan amend --sport <other> --scope session`) |
| `plan amend` | Changes one session of a running plan: shorter, other sport or bike, easier, skipped, moved; the rest adapts |
| `plan unavailable` | Makes a date range unavailable or limited, from today on; the rest adapts |
| `plan replan` | Rebuilds the plan from today after a profile edit; past and pinned sessions stay |
| `plan amendments` | Lists the amendment log; `--undo ID` removes one and replans |
| `plan retarget` | Recomputes watts / paces / bpm, structure and dates untouched |
| `plan schema` | Prints the JSON Schema of `plan.json` |
| `serve` | Runs the HTTP API and the web app on a data directory (`--data-dir`, `--host`, `--port`) |
| `push` | Upserts workouts to intervals.icu, only those that changed (`--all`, `--dry-run`, `--from/--to`, `--absolute-targets`) |
| `clear` | Deletes this tool's events from intervals.icu (`--dry-run`, `--all-plans`) |

## Profile

    thresholds:
      bike: {ftp_w: 260, lthr_bpm: 168}
      run: {threshold_pace: "4:15", lthr_bpm: 172}
    current_fitness:
      weekly_hours: {bike: 6, run: 2}
      longest_recent_session_min: {bike: 180, run: 75}
    availability:
      days_per_week: 5
      weekly_hours_budget: 8
      weekdays: {mon: rest, tue: {bike: 60, run: 60}, sat: {bike: 240, run: 120}, ...}
      long_session_day: sat
      exceptions:                                     # optional, see "Calendar exceptions"
        - {from: 2027-01-04, to: 2027-01-10, mode: off, note: "ski week"}
    goals:
      - {name: "10k local race", date: 2027-03-14, type: run_10k, priority: A, target: {time: "41:00"}}

The complete, commented file is `examples/profile.example.yaml`. Unknown keys are rejected.
Thresholds can be estimated (`ftp_20min_w`, `recent_race`); estimates, stale tests (more than
8 weeks old) and inconsistent values are reported as warnings.

### Calendar exceptions

Dates known in advance are written once in `availability.exceptions` and used every time
the plan is generated or replanned:

    exceptions:
      - {from: 2027-01-04, to: 2027-01-10, mode: off, note: "ski week"}
      - {from: 2027-02-16, mode: limited, minutes: {bike: 45, run: 0}, note: "business trip"}
      - {from: 2027-03-02, mode: limited, minutes: {run: 0}, bike_activity: mtb}
      - {from: 2027-03-13, mode: limited, minutes: {bike: 300}, note: "free Saturday"}

- `to` is optional (one day); both ends are inclusive; ranges must not overlap; ranges
  before the plan start are ignored.
- `off`: no training. `limited`: `minutes` replaces the day's minutes for the sports listed,
  lower or higher than usual; sports not listed keep their usual minutes; 0 means "not that
  sport", so the session goes to the other sport with the usual run/bike conversion.
  "MTB instead of the run" is `run: 0` with `bike_activity: mtb`.
- `bike_activity: road | mtb | trainer` forces the kind of every bike session in the range.
- Phases and goal dates never move; only the sessions change. A raised day does not bypass
  the ramp caps (the free Saturday above gives a long ride of +10% at most), and a reduced
  week is never compensated later.
- After 7 or more consecutive days without training the first week back is capped at 85% of
  the reference load (highest of the last 4 weeks); after 14 or more days, 70% then 85%.
- An A goal inside an `off` range is an error; an exception in the 10 days before an A race
  is a warning. `plan show` marks the weeks with an exception (`*`).

### Strength sessions

Off by default (`sessions_per_week: 0`, plans are then exactly as without this feature):

    availability:
      strength:
        sessions_per_week: 2          # a cap, 0 to 3; 0 = off
        minutes: 40                   # 20 to 60, per session
        allow_extra_days: false       # true: may use a rest day (or go over days_per_week)
        equipment: [bodyweight, dumbbells, barbell]   # the default
      exceptions:
        - {from: 2027-02-16, to: 2027-02-19, mode: limited, minutes: {run: 45},
           equipment: [bodyweight], note: "hotel"}

Equipment values: `bodyweight` (always available), `dumbbells`, `barbell`, `kettlebell`,
`bands`, `pullup_bar`, `machines`.

- **Sessions per week by phase** (`strength.SESSIONS_PER_PHASE`, capped by the profile):
  base 2, build 2, peak 1, taper 1, transition 1. With two sessions a week they alternate
  A (squat, hinge, push) and B (single-leg, hinge, pull); a single session covers the full
  body. Calf and core exercises are accessories.
- **Prescription**: sets x reps at a target reps in reserve (RIR), never a % of a 1RM. Each
  phase has a ladder that goes one rung up per loading week, like the interval ladders:

  | Phase | Template | Ladder (sets x reps, RIR) |
  |---|---|---|
  | Base | `strength_base` | 2x15 RIR 4, 3x15 RIR 4, 3x12 RIR 3, 3x10 RIR 3 |
  | Build | `strength_build` | 3x8 RIR 3, 4x6 RIR 2, 4x5 RIR 2, 5x4 RIR 1 |
  | Peak | `strength_peak` | 1x5 RIR 2, 2x4 RIR 2 (maintenance) |
  | Taper, transition | `strength_light` | 1x8 RIR 4 |

  Recovery weeks repeat the last rung with about 40% fewer sets and one more rep in reserve.
  Build and peak use the heavier variant of an exercise when its equipment is there (goblet
  squat -> back squat, step-up -> rear-foot-elevated split squat, push-up -> feet-elevated
  push-up...).
- **Exercises** (`strength.LIBRARY`): for each movement pattern the first exercise whose
  equipment is available that day, so a plan degrades cleanly to bodyweight. No jumps or
  plyometrics; the higher-impact ones (walking lunge) are left out when
  `athlete.injury_notes` is set.
- **Days**: after an easy endurance session, or on another training day of the weekly pattern
  while the week stays within `days_per_week` (rest days only with `allow_extra_days`); never
  on or the day before a hard or long session, never on or the day before a race, none in
  the last 3 days before an A race, and two strength sessions at least 48 h apart. Days after
  an easy session come first, then the widest spacing.
- **Time and load**: strength minutes count in `weekly_hours_budget` (the endurance volume
  leaves room for them), not in the TSS ramp caps. Sessions that do not fit are shortened
  (accessories first), then dropped, with a warning (`strength_shortened`,
  `strength_dropped`). A flat estimate of 35 TSS per hour (`load.STRENGTH_TSS_PER_HOUR`)
  feeds the CTL/ATL/TSB projection and is pushed as the event load.
- **Checks**: `validate_plan` checks placement (`strength_placement`), phase and prescription
  (`strength_phase`), equipment and excluded exercises (`strength_equipment`), race proximity
  (`strength_race_proximity`), the weekly count (`strength_count`) and the budget
  (`weekly_budget`).

Generic strength guidance only: it is not injury advice. Stop any exercise that hurts.

**Editor support.** The first line of a profile names its JSON Schema:

    # yaml-language-server: $schema=../schemas/profile.schema.json

Editors using the YAML language server (VS Code YAML extension, Neovim, JetBrains) then
validate the file and complete its keys while you type. `profile init` writes this line with
the schema's URL on GitHub; to work offline or to match an older installed version, run
`endurance-planner profile schema -o profile.schema.json` and point the line at that file.

### Vertical gain

For `trail_run` and `gran_fondo` goals with `target.elevation_m` (and, with
`preferences.vertical_gain: on`, for `mtb_marathon` and `ultra_endurance` too), every long
session of the goal's sport gets a target ascent (`Session.ascent_m`), also written in its
notes and so in the intervals.icu description (the workout text has no elevation field):

    goals:
      - {name: "Trail des Crêtes", date: 2027-04-25, type: trail_run,
         target: {duration_h: 4, elevation_m: 2000}}     # 500 m per hour of race

The race's ascent per hour is `elevation_m / duration_h` (or the goal type's typical duration).
The rate of the long sessions starts at half of it and grows like the long session; the week's
highest ascent grows under the same caps as the longest session. `vertical_gain_gap` warns
when the peak long session stays under 70% of the race's rate. Shortening a long session with
`plan amend` scales its ascent.

## Changing a plan in progress

Two kinds of change, one engine:

- **Known in advance**: written in `profile.yaml` (calendar exceptions, new availability,
  thresholds...). `plan replan plan.json` rebuilds the plan from today.
- **Decided along the way**: `plan amend` (one session) and `plan unavailable` (a date range)
  record the change in `plan.json`, pin the amended session and adapt the rest of the plan.

`profile.yaml` is never rewritten by these commands, and nothing is pushed by itself: run
`push` afterwards (it only writes the events that changed). Every command prints the changes,
one line per day with a reason code; `--dry-run` prints them and writes nothing.

    endurance-planner plan amend plan.json --date 2026-12-03 --minutes 40          # shorter
    endurance-planner plan amend plan.json --date 2026-12-05 --sport bike --activity mtb --minutes 90
                                                                                    # MTB instead of the run
    endurance-planner plan amend plan.json --date 2026-12-08 --sport run --minutes 50   # run instead of the ride
    endurance-planner plan amend plan.json --date 2026-12-10 --skip --reason "work trip"
    endurance-planner plan amend plan.json --date 2026-12-12 --move-to 2026-12-13
    endurance-planner plan amend plan.json --date 2026-12-14 --intent endurance     # make it easier
    endurance-planner plan unavailable plan.json --from 2026-12-20 --to 2026-12-27 --minutes run=0,bike=60
    endurance-planner plan replan plan.json
    endurance-planner plan amendments plan.json --undo a2

Strength sessions (`--strength`; `--equipment` implies it):

    endurance-planner plan amend plan.json --date 2026-12-09 --strength --minutes 25   # accessories go first
    endurance-planner plan amend plan.json --date 2026-12-09 --strength --skip
    endurance-planner plan amend plan.json --date 2026-12-09 --strength --move-to 2026-12-10
    endurance-planner plan amend plan.json --date 2026-12-09 --equipment bodyweight,bands  # hotel gym

Common options: `--scope session|week|rest` (default `rest`), `--dry-run`, `--reason TEXT`,
`--force`. Flags combine, except `--skip`.

How the plan follows (numbers in `rules.py`):

| Rule | What happens |
|---|---|
| Frozen past | Sessions dated before today never change. The current week is rebuilt around the sessions already done. |
| Scope | `session`: only that session, then the plan is re-validated. `week`: also the other sessions of its week. `rest` (default): also every later week, because ramp references and ladder progress change. |
| Shorter | A key session goes down its ladder until it fits (shortened warm-up and cool-down included), then the reps of its first rung are scaled down to 75% at most; shorter than that it becomes plain endurance, with a warning. Other sessions are resized. |
| Longer | Explicit minutes may exceed the day's usual minutes ("you are stating you can"). A key session gets easy volume before its cool-down. |
| Other sport / bike type | The swap conversion: same intent, same impact-weighted load. A technical session cannot keep its intent and becomes endurance, with a warning. Without `--minutes`, the result is fitted to the day's minutes for the new sport. |
| No catch-up | What a skipped or shortened session loses is never made up: the other sessions of its week get at most the volume and load they had before, the next week keeps the spacing of the original sessions, and later weeks only see a lower history. |
| Rung hold | A key session skipped, made easier, or kept under 80% of its planned length does not advance its ladder; the next one repeats the rung. |
| Unpinned sessions yield | If the amended session takes their day, breaks the 48 h hard-session spacing or the weekly hard-session limit, the other key session moves to a free day, else becomes an easy session; if the week is over its load cap, the other key sessions go down their ladders and the easy volume shrinks. |
| Safety caps | Ramp caps, run volume, long session, budget, hard-session rules and intensity distribution always apply. An amendment that breaks one is refused; with `--force` the plan is saved and the broken rules are listed. |
| Dates | Amendments of past days are refused. A later amendment of the same session supersedes the earlier one (both stay in the log) and keeps the flags it does not change. Applying the same amendment twice changes nothing. |
| Undo | `--undo` removes the amendment and replans from today: the result is the plan a replan without it gives; an amendment it superseded is active again. |
| Skeleton | Phases come from the goals. If a goal date edit changes the weeks already started, `plan replan` stops with `skeleton_changed`: generate a new plan instead. |
| Strength | Same pinning, scopes, refusals and undo. A shorter session drops its accessory exercises first, then sets; other equipment chooses the exercises again; a skipped session is not made up and, like one kept under 80% of its minutes, holds its ladder rung. Fixed strength days keep key sessions off them and off the day after. |

Reason codes: `amended` (the session you changed, pinned), `skipped`, `moved` (the day it left),
`yielded_to_amendment` (same week), `rung_held` (next session of a held ladder), `rebalanced`
(later weeks), `calendar_exception` (inside an exception or unavailable range), `undone`,
`replanned` (rebuilt from the edited profile).

Amendments live in `plan.json` (`amendments`, and `pinned` / `amendment_id` on sessions); a
replan never touches a pinned session. A fresh `plan generate` starts clean. The plan id does
not change, so unchanged sessions keep their intervals.icu event and `push` only updates the
differences.

## What was actually done: `sync` and `plan review`

`sync` reads the completed activities and the wellness records from intervals.icu into
`history.json`; `plan review` compares the plan with them, week by week.

    endurance-planner sync                          # default window: see below
    endurance-planner sync --since 2026-11-16 --dry-run
    endurance-planner plan review plan.json         # weeks started so far, Markdown
    endurance-planner plan review plan.json --week 3 -f csv
    endurance-planner plan review plan.json --since 2026-12-01

- **Sync** is idempotent: activities are matched by their intervals.icu id; reading the same
  window twice changes nothing, an edited activity is updated, and nothing already stored is
  dropped. Without `--since` it reads from 7 days before the last sync (28 days back the
  first time) to today. The summary lists the activities by category and the unknown types.
- **Activity types**: Ride, VirtualRide, GravelRide, MountainBikeRide and EBikeRide are bike;
  Run, TrailRun and VirtualRun are run; WeightTraining is strength; every other type (Swim,
  Yoga...) is kept as `other`, counted in the sync summary and shown in the review.
- **Each activity** keeps its id, date, type, moving time, load (`icu_training_load`, else
  duration x IF² from `icu_intensity`, else a default IF per category; strength uses 35 TSS
  per hour), intensity factor and time in zones when given.
- **Review** per week: planned vs actual hours and TSS (total, bike, run, strength, other),
  each key session's completion (same sport, same day; done at 80% of its planned time),
  missed keys, hard sessions planned vs done (IF 0.85 or more), and the real share of easy
  time (zones 1-2) when the activities carry time in zones. Planned includes strength
  sessions; actual includes every activity.

Sample (`plan review` on the recorded test fixtures, today 2026-11-26):

    | Wk | Start | Phase | Hours plan/done | TSS plan/done | Bike h | Run h | Strength min | Keys done | Missed | Hard plan/done | Low % | Other |
    |---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
    | 1 | 2026-11-16 | base | 6.3 / 7.0 | 306 / 348 | 4.5 / 4.2 | 1.8 / 1.9 | 0 / 25 | 1/1 | 0 | 1 / 1 | 86 | Swim x1 |
    | 2 | 2026-11-23 | base | 6.7 / 2.2 | 339 / 106 | 4.5 / 0.8 | 2.2 / 0.4 | 0 / 0 | 0/1 | 0 | 1 / 1 | - | Yoga x1 |

## Adapting the plan to what was done: `plan adapt`

    endurance-planner sync
    endurance-planner plan adapt plan.json --history history.json --dry-run
    endurance-planner plan adapt plan.json --history history.json -o plan.adapted.json

Days before today become what was done; the current week is rebuilt for its remaining days
and every later week from that history. Pinned sessions (amendments) are kept, unchanged
future sessions keep their intervals.icu event, and nothing is pushed: run `push` afterwards.
Adapting twice with the same history and day gives the same plan.

| Rule (numbers in `rules.py`) | What happens |
|---|---|
| Completed activities | Each day and sport becomes one synthetic session (`source: "actual"`, one steady step whose IF comes from the activity's TSS and duration). It takes the slot of the session planned that day; the planned sessions it replaces stay in `Week.planned_sessions`. Done days are facts: they are not checked as a plan, only used as history. |
| Key sessions | Done at 80% of the planned time or more (same day, same sport), the rung is completed and the ladder advances; shorter or missed, the rung is held. A missed key session may go to a later free day of its week if the 48 h spacing and the long-session rule allow it (`missed_key_moved`), else it is dropped; never stacked, never moved to another week. |
| No catch-up | What a week did not do is not added to its remaining days. |
| Overreach guard | Ramp references (load, run volume, longest session, volume) use min(actual, planned x 1.10): one oversized week cannot raise every later cap. |
| Under-training | After a week done below 70% of its planned load, the next week's load is capped at the reference before that week (a recovery week is compared with it too). |
| Return from break | 7 days or more without any activity are days off (`Plan.days_off`), so the return-from-break caps of calendar exceptions apply. |
| Strength | A planned strength session counts as done when a WeightTraining activity is on its day; otherwise it is removed and its ladder holds. |
| Readiness (opt-in) | With `preferences.adaptation.use_wellness`, two consecutive low-readiness days (HRV below 90% of its mean over the previous 28 days, with 7 values at least, or TSB = CTL - ATL below -25) ease the next key session one rung (or to endurance at the first rung), as an amendment with the reason "low readiness". Never harder. A training-load heuristic, not health advice. |
| Calendar events (opt-in) | With `preferences.adaptation.read_calendar_events`, SICK, INJURED and HOLIDAY events of the intervals.icu calendar are days off; other categories are ignored. |

Reason codes: `actual` (past day replaced by what was done), `missed_key`, `missed_key_moved`,
`adapted` (rest of the current week), `readiness`, `calendar_event`, `rebalanced` (later weeks).
Notes explain what adapt saw: `adapt_gap`, `adapt_overreach`, `adapt_under_training`,
`adapt_missed_key`, `adapt_readiness`, `adapt_calendar_event`, `adapt_history_stale`.

## Using it from several devices

The planner runs on one machine (a Raspberry Pi at home) and is used from a laptop and an
Android phone through a web app, over Tailscale. Nothing is exposed to the internet.

    phone / laptop browser (web app, installable)
        |  HTTPS, inside your tailnet only
        v
    tailscale serve on the Pi  -->  http://127.0.0.1:8000  endurance-planner serve
                                        |  api.py (FastAPI adapter, token, errors)
                                        |  services.py (use cases, revisions)
                                        |  planning library (pure core)
                                        v
                                    /var/lib/endurance-planner/
                                        profile.yaml   (edited by hand)
                                        plans/<id>.json, current

Layers: the **core** (planning library and `services.py`) does no file, network,
environment or clock access; the **adapters** do: the **CLI** works on the files named on
its command line, the **API** on a data directory through `storage.FileStorage`, and the
**web app** (static files served by the API) only talks to the API. The CLI and the API run
the same use cases, so a plan changed in one is valid for the other.

Rules to know:
- One **token** (`PLANNER_TOKEN`) protects the API; the app asks for it once per device.
- Every change carries the plan's **revision**: a change made from a device whose view is
  out of date is refused (409, "The plan changed elsewhere"); reload and redo it.
- Every change is **previewed first** (dry run) and applied only when you confirm.
- **profile.yaml** stays hand-edited on the Pi; after editing it, open Settings in the app
  and run "Preview a replan".
- The **intervals.icu key** lives only in the Pi's environment file; devices never see it.

### Raspberry Pi + Tailscale, step by step

Raspberry Pi OS 64-bit (Bookworm, Python 3.11), as a user with `sudo`.

1. Packages and a dedicated user:

       sudo apt update && sudo apt install -y git python3-venv
       sudo useradd --system --home-dir /var/lib/endurance-planner --shell /usr/sbin/nologin planner
       sudo install -d -o planner -g planner -m 700 /var/lib/endurance-planner

2. Install the planner in its own virtual environment:

       sudo git clone https://github.com/GrandVi/training-plan /opt/endurance-planner/src
       sudo python3 -m venv /opt/endurance-planner/venv
       sudo /opt/endurance-planner/venv/bin/pip install "/opt/endurance-planner/src[api,http,cli]"

3. Your profile (from your laptop, or start from the example):

       sudo install -o planner -g planner -m 600 profile.yaml /var/lib/endurance-planner/profile.yaml

4. Secrets: copy the example environment file, then fill in `PLANNER_TOKEN` (generate it
   with `python3 -c "import secrets; print(secrets.token_urlsafe(32))"`) and, to push to
   intervals.icu, `INTERVALS_API_KEY`:

       sudo install -m 600 -o root -g root /opt/endurance-planner/src/deploy/endurance-planner.env.example /etc/endurance-planner.env
       sudo nano /etc/endurance-planner.env

5. Start the service (it listens on `127.0.0.1:8000` only, restarts on failure, and runs
   with a read-only system except its data directory):

       sudo cp /opt/endurance-planner/src/deploy/endurance-planner.service /etc/systemd/system/
       sudo systemctl daemon-reload
       sudo systemctl enable --now endurance-planner
       systemctl status endurance-planner
       curl http://127.0.0.1:8000/health          # {"status":"ok",...}

6. Tailscale on the Pi: install it (instructions on tailscale.com for Debian / Raspberry Pi
   OS), then `sudo tailscale up`. In the Tailscale admin console, enable **MagicDNS** and
   **HTTPS certificates** (DNS page). Then publish the planner to your tailnet only:

       sudo tailscale serve --bg 8000              # https://<pi-name>.<tailnet>.ts.net -> 127.0.0.1:8000
       tailscale serve status
       # to stop: sudo tailscale serve reset

   `--bg` keeps it running in the background and across reboots. Check the exact syntax with
   `tailscale serve --help` on your version: the serve command changed in Tailscale 1.52.

7. Phone: install the Tailscale app, log in to the same tailnet, open
   `https://<pi-name>.<tailnet>.ts.net`, enter the token, then "Add to Home screen" (or
   "Install app") from the browser menu. Laptop: same URL in a browser on the tailnet.

Never use **Tailscale Funnel** (it publishes to the whole internet) and never forward a
router port to the Pi: the planner is meant to be reachable from your tailnet only. To limit
it further, restrict the Pi's port 443 to your own devices in the tailnet access controls.

Day to day:
- Update: `cd /opt/endurance-planner/src && sudo git pull && sudo /opt/endurance-planner/venv/bin/pip install ".[api,http,cli]" && sudo systemctl restart endurance-planner`.
- Logs: `journalctl -u endurance-planner` (no token or intervals.icu key is ever logged).
- New token: edit `/etc/endurance-planner.env`, `sudo systemctl restart endurance-planner`,
  then "Forget the token" and enter the new one on each device.
- Backup: copy `/var/lib/endurance-planner` (profile and plans).

Docker (optional, arm64 and amd64): `docker buildx build --platform linux/arm64,linux/amd64
-t endurance-planner .`, then run it with the port published on `127.0.0.1` only, as shown at
the top of the `Dockerfile`, and put `tailscale serve --bg 8000` in front of it the same way.

Locally, for a try on a laptop:

    pip install -e ".[api,http,cli]"
    mkdir -p ~/planner-data && cp examples/profile.example.yaml ~/planner-data/profile.yaml
    export PLANNER_TOKEN=$(python -c "import secrets; print(secrets.token_urlsafe(32))")
    endurance-planner serve --data-dir ~/planner-data
    # open http://127.0.0.1:8000/ and paste $PLANNER_TOKEN once

## HTTP API

`endurance-planner serve --data-dir PATH` (extra `api`) serves a JSON API and the web app on
`127.0.0.1:8000`. The data directory holds `profile.yaml` (copied there and edited by hand)
and the plans (`plans/`, written by the server).

    export PLANNER_TOKEN=$(python -c "import secrets; print(secrets.token_urlsafe(32))")
    endurance-planner serve --data-dir ~/planner-data        # PATH defaults to PLANNER_DATA_DIR
    curl -H "Authorization: Bearer $PLANNER_TOKEN" http://127.0.0.1:8000/plan

| Method and path | What it does |
|---|---|
| `GET /health` | `{"status": "ok", "version": ...}`; the only route without a token |
| `GET /profile/summary` | Resolved thresholds, zone tables, warnings, goals (read-only) |
| `GET /plan` | Current plan: id, revision, current week, weeks summary, goals, warnings |
| `GET /plan/weeks/{index}` | One week (1-based): load, phase, sessions with steps and absolute targets, strength sessions with their exercises |
| `POST /plan/generate` | New plan from the profile (`expected_revision`, `dry_run`, `start`) |
| `POST /plan/amend` | Change a session (`date`, `minutes`, `sport`, `activity`, `intent`, `skip`, `move_to`, `scope`, `reason`) |
| `POST /plan/strength/amend` | Change a strength session (`date`, `minutes`, `skip`, `move_to`, `equipment`, `scope`, `reason`) |
| `POST /plan/unavailable` | Unavailable or limited range (`from`, `to`, `minutes` per sport, `activity`, `scope`) |
| `POST /plan/replan` | Rebuild from today after a profile edit |
| `GET /plan/amendments` | The amendment log |
| `POST /plan/amendments/{id}/undo` | Remove an amendment and replan |
| `POST /plan/adapt` | Rebuild the plan from the stored history (`expected_revision`, `dry_run`, `force`) |
| `POST /history/sync` | Read completed activities and wellness into the history (`since`, `dry_run`) |
| `GET /plan/review` | Planned vs actual per week (`week` or `since` query parameters) |
| `POST /plan/push` | Push to intervals.icu (`dry_run` true by default, `from`, `to`, `absolute_targets`) |
| `GET /openapi.json` | OpenAPI description (token required; there is no Swagger UI, it would load from a CDN) |

Rules:
- **Token**: every route but `/health` (and the static web app, which holds no data) needs
  `Authorization: Bearer <PLANNER_TOKEN>`, compared in constant time; missing or wrong: 401.
  The server refuses to start without a token (at least 16 characters), except with
  `--insecure-local`, which only works with `--host 127.0.0.1`.
- **Revisions**: every mutation sends `expected_revision`, the revision it was based on (0
  when there is no plan). If the plan changed since, the answer is 409 with
  `current_revision`: reload and redo the change.
- **Dry runs**: `dry_run: true` returns the changes (with reason codes) and the issues and
  stores nothing. A change that breaks a rule is refused with 422 `rules_broken` and its
  issues, unless `force: true`.
- **Errors** always look like `{"error": {"code": ..., "message": ...}}` with the library's
  message: 404 `no_plan`, `unknown_week`, `unknown_date`; 409 `revision_conflict`; 422
  `amend_refused`, `swap_refused`, `planning_error`, `skeleton_changed`, `plan_invalid`,
  `rules_broken`, `invalid_request`; 502 `intervals_error`; 503 `busy`, `profile_invalid`,
  `intervals_not_configured`; 500 `internal_error` (details only in the server log). No stack
  trace and no server path is sent to clients.
- **Secrets**: `INTERVALS_API_KEY` and `INTERVALS_ATHLETE_ID` are read from the server
  environment only (not from a `.env` file), are never sent back and never logged.
- Responses carry `Cache-Control: no-store` (data routes) and security headers
  (`Content-Security-Policy` with `'self'` only, `X-Content-Type-Options`, `X-Frame-Options`,
  `Referrer-Policy`).

Sample dry run (example profile, abbreviated):

    POST /plan/amend
    {"expected_revision": 0, "date": "2026-12-08", "minutes": 40,
     "reason": "short on time", "dry_run": true}

    200 OK
    {"plan_id": "victor-20261116", "revision": 0, "dry_run": true, "applied": true,
     "refused": false, "changed": true, "message": "amendment a1: 40 min (scope rest)",
     "amendment": {"id": "a1", "kind": "session", "date": "2026-12-08", "minutes": 40,
                   "scope": "rest", "reason": "short on time", "original": {...}, ...},
     "changes": [
       {"date": "2026-12-08", "code": "amended",
        "before": {"name": "Cruise intervals 3x10 min", "sport": "run", "duration_s": 3360,
                   "tss": 71.7, "slot": "key_1", "pinned": false, ...},
        "after": {"name": "Cruise intervals 3x8 min, shorter reps", "duration_s": 2400,
                  "tss": 52.0, "pinned": true, "amendment_id": "a1", ...},
        "line": "2026-12-08 amended  Run 56m Cruise intervals 3x10 min [key_1] -> ..."},
       {"date": "2026-12-20", "code": "rebalanced", ...},
       ... 21 more],
     "issues": [{"severity": "warning", "code": "amend_shortened", "week": 4,
                 "message": "2026-12-08 Cruise intervals 3x10 min: first rung with shorter reps"}]}

## Web app

`serve` also serves a phone-first web app at `/` (installable as an app on Android: menu,
"Add to Home screen" or "Install app"). Plain HTML, CSS and ES modules in
`src/endurance_planner/web/`: no framework, no build step, no external resource.

- **Week**: phase, dates, volume, TSS, load, share of easy time, calendar exceptions and
  races; one card per session (day, sport, name, duration, TSS, intent; key, changed,
  indoor and MTB badges); previous / this / next week.
- **Session**: steps with relative targets and absolute values (W, min/km, bpm), the
  rationale, "Change this session".
- **Strength**: the week lists its strength sessions under the endurance ones; a strength
  session shows its exercises (sets x reps, reps in reserve), equipment and rationale, and
  "Change this session" offers a new duration, a move, other equipment or a skip, preview
  first.
- **Change this session**: new duration, sport, bike type (road, MTB, trainer), easier
  intent, move to a day of the week, skip, reason, scope (session, week, rest). The preview
  (dry run: changes with their reason, warnings, broken rules) always comes first; then
  Confirm (or "Apply anyway" after ticking a box, when a rule is broken). Follow-on changes
  of later weeks are folded under one line.
- **Review**: planned vs done, latest week first (hours, TSS, ride / run / strength / other,
  key sessions with their status, hard sessions, share of easy time), "Sync from
  intervals.icu" and "Adapt the plan to what was done" (preview first). Done sessions carry a
  "done" badge in the week view.
- **Time off**: a date range with no training or limited minutes per sport, preview first.
- **Push**: preview of the workouts to send (nothing is sent), then "Send to intervals.icu".
- **Changes**: the amendment log, with Undo (preview first) on active amendments.
- **Settings**: thresholds and profile warnings, replan or new plan (preview first),
  "Forget the token".

The token is asked once and kept in the browser's `localStorage` (in memory only when
storage is blocked). Every change sends the plan's revision; if another device changed the
plan meanwhile, the app says "The plan changed elsewhere" and offers to reload. A service
worker keeps the app and the last plan viewed on the device: without a connection the
weeks and sessions already opened stay readable (with an "Offline" banner) and changes are
refused with a message. Service workers need HTTPS (or `localhost`), which `tailscale serve`
provides.

## How a plan is built

1. **Thresholds** (`thresholds.py`): resolve FTP, threshold pace, LTHR; estimate what is missing.
2. **Periodization** (`periodization.py`): from each main goal backwards: Base, Build, Peak,
   Taper, with recovery weeks every 4th week (`3:1`) or 3rd week (`2:1`). The best priority
   present (A) drives the macrocycles; two A goals are chained with a transition week;
   other goals get a mini-taper inside the plan. A first goal that is too close is refused
   with the earliest feasible date.
3. **Scheduler** (`scheduler.py`), week by week:
   - place sport-agnostic slots on days: `long`, `key_1`, `key_2`, `easy` (and `long_2` for ultras);
   - give each slot a sport: the goal sport first, the other sport as aerobic support;
   - pick key sessions from the interval library (`templates.py`) according to the goal and
     phase (`specificity.py`), one rung up the ladder each loading week;
   - size sessions to the week's volume, then lower the week (less volume, lower rungs, fewer
     keys) until it is under the load-ramp cap and the intensity limit.
4. **Targets** (`targets.py`): every step keeps its relative target (% of threshold) and gets
   absolute values (W, min/km, bpm).
5. **Validation** (`validation.py`): the finished plan is checked against every rule;
   generation fails loudly if one is broken.

## Rules and scientific rationale

| Principle | Rule implemented | Where to tune |
|---|---|---|
| Intensity distribution (polarized / pyramidal, Seiler) | Time above LT1 is capped at the target high share +5% when planning, error above +10% (week) or +5% (mesocycle). Measured by time in zone over both sports. | `preferences.intensity_ratio`, `rules.py` |
| Periodization | Base 45%, Build 35%, Peak 20% of the pre-taper weeks (ultra: 50/35/15) | `specificity.py` |
| Recovery weeks | Every 4th or 3rd week, volume x 0.65, load at most 80% of the previous week | `mesocycle_pattern`, `limits.recovery_week_factor` |
| Progressive overload | Impact-weighted load at most +8% over the highest of the last 4 weeks; planned ramp 4 / 6 / 7% by experience | `limits.max_weekly_ramp`, `scheduler.PLANNED_RAMP` |
| Run volume | At most +10% (or +10 min) a week over the last 4 weeks' peak | `limits.max_run_volume_increase` |
| Long session | Longest session per sport at most +10% (or +5 min) a week, up to a goal-specific ceiling | `limits.max_long_session_increase`, `specificity.py` |
| Starting load | Week 1 is at most the current load (from `current_fitness`), long session at most the longest recent one | `rules.BASELINE_IF` |
| Hard sessions | At most 2 a week (3 only in peak when `max_hard_sessions_per_week: 3`), at least 48 h apart across both sports, never the day after the long session if avoidable | `preferences`, `rules.py` |
| Return from a break | After 7+ days without training (calendar exceptions), the first week back is at most 85% of the reference load; after 14+ days, 70% then 85% | `rules.RETURN_FROM_BREAK` |
| Calendar exceptions | No session on an unavailable date or above that date's minutes; forced bike activity respected | `availability.exceptions` |
| Ladder progression | A key session is at most one rung above the last completed one of its template; a key session skipped, made easier or kept under 80% of its length does not count | `rules.KEY_COMPLETED_SHARE` |
| Amendments | Pinned sessions match the amendment log; no catch-up; unpinned sessions yield; safety caps always apply (see "Changing a plan in progress") | `rules.py` |
| Run impact | Run TSS x 1.25 (x 1.40 with injury notes) for ramp limits only; no hard or long run on consecutive days; run frequency cap | `limits`, `swap_rules.max_runs_per_week` |
| Taper (Mujika & Padilla; Bosquet et al.) | Volume x 0.60 for one week (5k, 10k, XC) or x 0.75 then x 0.55 (half, MTB marathon, ultra); intensity kept with short openers | `specificity.py` |
| Specificity | 10k: threshold, race-pace and VO2max runs, bike as support. MTB: threshold, VO2max, punches, race starts, skills rides. Ultra: one key a week, back-to-back long days, fueling notes, no VO2max block. Marathon: longer base (50%), threshold and marathon-pace work, long runs with a steady finish. Trail: hills and threshold rather than a flat race pace. Gran fondo: sweet spot and threshold for sustained climbs, VO2max for steep ones, long rides with tempo blocks | `specificity.py` |
| Vertical gain | Long sessions of a goal with `elevation_m` climb at a rate (m/h) starting at 50% of the race's ascent per hour and growing +10% per loading week up to it; the week's highest ascent grows like the longest session (+10% or +100 m over the last 4 weeks' peak); recovery and taper weeks climb no more, and no faster, than the week before. Warning `vertical_gain_gap` below 70% of the race's rate at the peak. Load stays duration x IF (no grade adjustment) | `rules.ASCENT_*`, `preferences.vertical_gain` |
| Individual anchors | Coggan power zones, Daniels-style pace zones, Friel LTHR zones, or custom zones | `thresholds.zone_models` |

Each interval template carries its phases, progression ladder, prerequisites and a one-line
physiological rationale; each session carries a `rationale` ("why this session, why now").

### Goal types (data in `specificity.py`)

| Goal | Shortest plan | Taper (weekly volume vs pre-taper; last = race week) | Long-session ceiling | Recommended peak hours | Race IF | Why |
|---|---|---|---|---|---|---|
| `run_5k` | 6 weeks | 0.60 | run 80 min | 4 | 1.05 | Short race: VO2max and 800s, a one-week taper keeps the sharpness |
| `run_10k` | 8 weeks | 0.60 | run 100 min | 5 | 1.00 | Threshold and race pace around 103% of threshold speed |
| `run_half_marathon` | 10 weeks | 0.75, 0.55 | run 130 min | 6 | 0.95 | Tempo and race pace (98%); long runs with a steady finish |
| `run_marathon` | 14 weeks | 0.80, 0.65, 0.50 | run 180 min | 7 | 0.85 | Three-week taper (Mujika & Padilla); long runs capped at 3 h, beyond which recovery cost outweighs the gain; marathon pace about 92% of threshold speed |
| `trail_run` | 12 weeks | 0.75, 0.55 | run 240 min | 8 | 0.75 | Hills and threshold, no flat race pace; long runs up to 4 h on hilly ground (target ascent; typical race 4 h when `duration_h` is not set) |
| `mtb_xc` | 8 weeks | 0.60 | bike 180 min | 7 | 0.95 | Short, very intense race: VO2max, punches, race starts |
| `mtb_marathon` | 10 weeks | 0.75, 0.55 | bike 300 min | 9 | 0.80 | Threshold and sweet spot, long rides with tempo blocks (typical race 4.5 h) |
| `gran_fondo` | 10 weeks | 0.75, 0.55 | bike 330 min | 8 | 0.75 | Sustained climbs: sweet spot and threshold; long rides up to 5.5 h (typical race 5 h) |
| `ultra_endurance` | 12 weeks | 0.75, 0.55 | bike 360 / run 180 min | 10 | 0.65 | Durability first: back-to-back long days, one key a week (typical race 10 h) |

Race IF is the typical intensity factor of the race (TrainingPeaks-style ranges); it is
returned by the API with each goal as data and does not change the plan. The long-session
ceiling is further limited to 80% of `target.duration_h` when it is set.

### Load model

- Session load: `TSS = hours x IF^2 x 100` summed over steps. IF is the fraction of FTP
  (bike) or of threshold speed (run, rTSS-like). HR and RPE targets are mapped to an IF with
  the tables in `zones.py`.
- Weekly load for the ramp limits: bike TSS + run TSS x run impact multiplier. Displayed TSS
  is never weighted.
- `plan show -f fitness-csv` projects CTL / ATL / TSB (42 / 7 day exponential averages).

### Swap rules (`swap.py`)

A swap keeps the physiological intent and the impact-weighted load of every step:

- intensity is mapped through heart-rate equivalence (same % of LTHR): 95-100% FTP becomes
  96-100% of threshold speed, 60-72% FTP becomes 76-82%;
- duration is scaled so that `run TSS x multiplier = bike TSS`: 3 x 12 min at FTP becomes
  about 3 x 10 min at run threshold, a 60 min easy ride becomes a 34 min easy run;
- bike to run: blocks made only of efforts (over-unders) become one continuous cruise block;
- warm-up and cool-down take the destination sport's standard intensity and length;
- a technical session cannot keep its intent: it becomes plain endurance, with a warning;
- the result is fitted to the day's minutes for the new sport (shortened with a warning),
  then the plan is re-validated: `plan swap` refuses a swap that breaks a rule unless `--force`.

`plan swap` is an amendment with scope `session`: the swapped session is pinned and logged,
so a later replan keeps it. The library function `swap.swap_session` keeps its behaviour
(no pin, no log) and shares the conversion code (`swap.convert_for_day`) with `amend.py`.

The scheduler uses the same conversion when a key run must be done on the bike because the
run-volume cap leaves no room for it.

## intervals.icu integration

- Auth: API key, HTTP Basic with username `API_KEY`. The key is read from `INTERVALS_API_KEY`
  (environment or `.env`), the athlete from `INTERVALS_ATHLETE_ID` (default `0` = the key's athlete).
- Workouts are calendar events (`category: WORKOUT`, `type` Ride / Run / MountainBikeRide /
  WeightTraining) whose `description` uses the intervals.icu workout text syntax. Example:

      Intervals at FTP extend time at lactate threshold and raise sustainable power.

      - Warm-up 15m 50-70%

      3x
      - 12m 95-100%
      - Recovery 5m 45-55%

      - Cool-down 10m 45-55%

- Targets are **relative by default** (`95-100%`, `98-100% Pace`, `90-95% LTHR`), so workouts
  stay right when thresholds change in intervals.icu. Before pushing, the profile is compared
  with the intervals.icu settings and differences are printed. `--absolute-targets` pushes
  watts (`247-260w`) and paces (`4:15-4:20/km Pace`) instead.
- **Strength sessions** are `WeightTraining` events; the workout text has no sets and reps, so
  the exercises are plain numbered lines in the description, with the planned duration as
  `moving_time` and the flat load estimate as `icu_training_load` (both UNVERIFIED field
  names, see Assumptions). Their slot in the `external_id` is `strength`.
- **Idempotent**: each event has `external_id = endurance-planner:<plan id>:<date>:<slot>` and
  is upserted (`POST /athlete/{id}/events/bulk?upsert=true`). Events of the same plan that
  are no longer in it are removed in the pushed window (`--no-prune` to keep them).
- **Only what changed**: `push` first lists the window and leaves alone the events whose
  fields are already the ones it would send; after an amendment or a replan only the changed
  sessions are written. `--all` upserts every event.
- `clear` lists the calendar window, keeps only events whose `external_id` has this tool's
  prefix, and deletes those (`PUT /athlete/{id}/events/bulk-delete`).
- Timeouts, 429 and 5xx are retried with exponential backoff; 401 / 403 / 404 / 422 give an
  explicit message; `--verbose` logs every request and response.

The API usage was checked against the intervals.icu forum guides ("Uploading planned workouts
to Intervals.icu", "Workout Builder Syntax Quick Guide", "API access to Intervals.icu").
Three things the text syntax cannot express, and what is pushed instead:

- RPE targets (hill repeats): the equivalent % of threshold, with the RPE in the description;
- nested repeats (over-unders, 30/15 sets): flattened to one level;
- absolute heart rate: HR targets stay in % LTHR even with `--absolute-targets`.

After the first push, open one workout of each kind in intervals.icu and check that the
chart matches; the tests use mocked HTTP only, no real call was made to the service.
Zwift / FIT files are not generated here: intervals.icu can export them from the pushed workouts.

## Limits

- `sync` and `plan review` read what you actually did and `plan adapt` rebuilds the plan from
  it; `plan replan` alone still takes the sessions dated before today as done.
- `plan adapt` reads a history that starts at the plan start: days without any activity count
  as not trained (sync from the plan start first).
- Key sessions are matched by date and sport only: a key run done the next day, or on the
  bike, counts as missed.
- After an amendment, later weeks are rebuilt from the real (lower) history: their caps can
  only go down, but their mix can change within them (for example shorter long runs leave
  run volume for a key session that did not fit before).
- One endurance session per day (a strength session may share the day); no swimming.
- Strength sessions are generic: no exercise choice by the athlete (other than through the
  equipment), no loads in kg (reps in reserve instead), no plyometrics. In build weeks with
  two key sessions and a long one, often only one strength day is valid (warning
  `strength_dropped`).
- One athlete, one token, no user accounts. The profile is edited on the server
  (`profile.yaml`), not in the web app. Every change from the app needs a connection; offline,
  only the weeks already opened on the device can be read.
- Races are not sessions: the race day is kept free and its load is not counted.
- Load is planned from targets, not measured: real TSS will differ, mostly on variable terrain.
- By time in zone, plans land around 85-95% low intensity: the 20% is used as a ceiling,
  not as a quota.
- Key sessions must fit the minutes of their day. With 60 min on trainer days the ladders
  stop early; the plan says so (`key_sessions_capped_by_day`).
- Running power is ignored. Elevation is a target of long sessions (vertical gain), not a load:
  climbing does not change the planned TSS, and actual ascent is not read back from
  intervals.icu. With the default `vertical_gain: auto`, MTB marathon and ultra goals keep
  `elevation_m` informative (set `vertical_gain: on` to plan their ascent).
- Nutrition is limited to short practice notes on long sessions.

## Assumptions

Defaults picked where the spec left a choice. All are data or constants that can be tuned.

Model:
- **Run intensity is a fraction of threshold speed**: 105% is 5% faster than threshold pace.
  This is also how intervals.icu defines `% Pace` (its threshold pace is stored as a speed).
- **Planned TSS** has no normalized-power smoothing and no grade adjustment.
- **Zone models**: zones are contiguous with inclusive upper bounds. `daniels_5` is a contiguous
  E/M/T/I/R approximation relative to T pace. `lthr_5` is Friel's zones with 5a-5c merged.
- **Low / high split**: a step is low when its target midpoint is at or below the top of the
  low zones (75% FTP, 84% of threshold speed, 89% LTHR, RPE 4). Recoveries count as low,
  tempo and sweet spot as high.
- **HR and RPE mappings** are piecewise-linear tables anchored on zone boundaries. No HR guide
  above 106% of threshold. Target mode `hr` falls back to RPE for such efforts.
- **Estimates**: FTP = 0.95 x 20-min power; threshold pace = Riegel pace of a 60-min race;
  max HR = 208 - 0.7 x age. Threshold inconsistencies are warnings, not errors.

Planning:
- The plan starts on the first Monday on or after today (`--start` to change).
- `preferences.primary_sport` decides the sport of easy sessions in a run plan and is the
  default sport of an ultra; the goal's sport decides key and long sessions.
- In a bike plan, running keeps the current weekly run volume (at most 30% of the week) as
  easy runs, on the days with the least bike time, and one easy slot stays a ride.
- In a run plan, key and long sessions are runs while the run-volume cap allows; a key run
  that does not fit is done on the bike (converted), and the long run keeps at least 75% of
  its length when key runs compete for volume.
- Ramp caps compare a week with the highest of the previous 4 weeks, so the week after a
  recovery week is compared with the last loading weeks. Small absolute steps are always
  allowed (15 TSS, 10 min of running, 5 min of long session) and a beginner starts from at
  least 2 h a week and 40 min of running.
- Week 1 volume is `min(budget, current hours)`, 10% less with under 4 weeks of consistency.
- Volume holds in peak; the long session and the key ladders keep progressing.
- Goal pace comes from `target.time`, clamped to +/-5% of threshold speed around the usual
  pace for the distance (5k 107%, 10k 103%, half 98%).
- MTB plans: one easy outdoor ride a week is flagged `technical`; long, technical and punch
  sessions use `MountainBikeRide` unless on an indoor trainer day.
- After a main race: one transition week at half volume, then training resumes at 85%.
- Distance-based reps keep `distance_m`; their duration is re-estimated on retargeting.
- A weekday missing from `availability.weekdays` is a rest day.

Calendar exceptions:
- Every availability lookup (scheduler, validation, swap, feasibility warning) goes through
  `Availability.minutes(date, sport)`; trainer and MTB choices go through
  `Availability.bike_activity(date)`. Without exceptions both return the weekly pattern, so
  existing plans are unchanged (checked by `tests/test_regression.py`).
- A "day without training" is a day on which no sport has minutes. Without exceptions this
  never lasts 7 days, so the return-from-break rule only follows exceptions. Days before the
  plan start do not count. The first week back is the week of the first possible training
  day after the break.
- A recovery week that is also the first week back is compared with the weeks before the
  break (the break was the recovery), not with the empty week before it.
- In a week with an exception, the long session goes to the day with the most time for the
  goal sport (the usual day on a tie, then the closest one), so a lost or limited long day
  moves the long session and a free day attracts it.
- `bike_activity: trainer` makes every bike session indoor, long ones included (the weekly
  `indoor_trainer_days` keep long sessions outdoors); `road` and `trainer` days get no MTB
  skills session. A key run moved to the bike because running is not possible says so in
  its rationale.
- `limited` ranges on an A race date are accepted (only `off` is refused): the race day has
  no session anyway.
- The `long_day_below_goal_needs` warning uses the most minutes the long-session day offers
  during the goal's weeks.
- A sport counts as available if the weekly pattern or an exception gives it minutes.
- `mode: off` may be written unquoted: PyYAML (YAML 1.1) reads it as `false`, which is read
  back as `off`.

Strength sessions (F10):
- `sessions_per_week` is a cap on the phase table; since the table never asks for more than 2,
  3 means the same as 2 for now.
- A "rest day" is a day without training time in the weekly pattern (or in an exception). A
  training day without an endurance session that week may take a strength session, as long
  as the days with endurance or strength stay within `days_per_week`; `allow_extra_days`
  lifts both limits. An amended strength session may be on a rest day (the athlete chose it).
- Strength minutes are not checked against the day's minutes (they are an explicit, separate
  setting); they count in the weekly budget. The endurance volume of a week is capped at the
  budget minus the phase's strength minutes; time kept for a session that cannot be placed
  stays unused.
- Hard or long = a hard intent, or the long slots (`long`, `long_2`); every race counts, and
  an A race also blocks the 3 days before it.
- Ladders advance once per loading week (base, build, peak, not recovery), only if every
  strength session of that week kept its rung; recovery, taper and transition weeks repeat
  the last rung done.
- Exercise time estimate: 5 min warm-up, 2 min per set in base and light sessions, 3 min in
  build and peak (rest included), 1 min per accessory set, x1.5 for single-side sets. The
  session minutes are the estimate rounded up to 5 min (20 min at least).
- Equipment `any of`: an exercise listing several items uses the first one available (the
  Romanian deadlift uses the barbell when there is one, else dumbbells).
- `STRENGTH_TSS_PER_HOUR = 35`: a moderate estimate for resistance training; it is used for
  the CTL/ATL/TSB projection and the event load only.
- UNVERIFIED intervals.icu fields: `moving_time` (planned duration, seconds) and
  `icu_training_load` (planned load) on a `WeightTraining` event; no real call was made.

Activity history and review (F7):
- Activity fields used: `id`, `type`, `start_date_local` (its first 10 characters are the
  date), `moving_time` (else `elapsed_time`), `icu_training_load`, `icu_intensity` (IF in %;
  a value of 3 or less is read as a fraction), `name`.
- UNVERIFIED intervals.icu field names (no `doctor` run): time in zones `icu_zone_times`
  (power, a list of `{"id", "secs"}`), `pace_zone_times` and `icu_hr_zone_times` (lists of
  seconds); wellness date `id` (or `date`), `hrv` (or `hrvRMSSD`), `restingHR`, `sleepSecs`,
  `sleepScore`, `ctl`, `atl`. Missing, null, negative or non-numeric values are ignored; a
  record is skipped (and counted) only without an id or a date. Other wellness fields are
  ignored.
- Default IF when an activity has neither load nor intensity: bike 0.70, run 0.80, other
  0.60 (`rules.ACTIVITY_DEFAULT_IF`); such loads are flagged `tss_estimated`.
- Time in zones: power for rides, pace for runs, else heart rate; the first two zones count
  as easy (`rules.REVIEW_LOW_ZONES`), whatever zone model intervals.icu uses.
- `history.json` lives next to the plan for the CLI (`--history`) and in the data directory
  for the API. It has no revision: a sync is an idempotent merge done under the storage lock.
- The review covers the weeks that have started (`--week` and `--since` select others); a
  key session dated today or later without an activity is "upcoming", not missed.

Plan adapt (F8):
- Activities dated today are not used yet (the day is not over); the history should cover the
  plan from its start (`adapt_history_stale` when the last sync is older than yesterday).
- Several activities of the same day and sport make one synthetic session; activities of
  other types (swim, yoga) are reviewed but are not sessions and do not enter the ramp caps.
- A synthetic session is "hard" when it matches a planned key session or its IF is 0.85 or
  more; its IF is kept between 0.30 and 1.50.
- In a week with done days, the weekly totals (budget, training days, run frequency, hard
  sessions, intensity share, ramp caps of that week) are not checked: part of it is a fact.
  Its remaining days are planned within the remaining budget, and the 48 h spacing with done
  hard sessions is still checked.
- The current week keeps its original sessions when every day done matches the plan (same
  slot and key session, 80% to 110% of the planned time); otherwise it is rebuilt.
- A completed key session completes the rung it was planned at, even after missed rungs.
- The readiness downgrade is an amendment (it shows in `plan amendments` and can be undone);
  one is enough while it is in the future, so adapting again does not ease another session.
- UNVERIFIED: the calendar categories `SICK`, `INJURED`, `HOLIDAY` (read with
  `start_date_local` and `end_date_local`); wellness names listed under F7.

Goal types and vertical gain (F9):
- `preferences.vertical_gain` defaults to `auto`: target ascents for the new `trail_run` and
  `gran_fondo` goals only, so that plans of `mtb_marathon` and `ultra_endurance` goals made
  before (whose `elevation_m` was informative) stay identical; `on` adds them, `off` never.
- Without `target.duration_h`, the race's ascent per hour uses the goal type's typical race
  duration (trail 4 h, MTB marathon 4.5 h, gran fondo 5 h, ultra 10 h).
- Ascent targets are rounded down to 10 m; the ascent always allowed is a starting long
  session (40 min of running, 90 min of riding) at half the race's rate, or 100 m more than
  the last 4 weeks' highest.
- Done days (plan adapt) have no target ascent; the history uses the ascent planned for them.
- Pinned (amended) long sessions keep their ascent, scaled with their new duration.
- The new goal types are drawn by their own property test; `random_profile` keeps drawing the
  six earlier types by default, so the regression fixtures keep their profiles.

Tooling:
- `mypy` checks against the running interpreter (no pinned `python_version`); `ruff` targets 3.11.
- CI (GitHub Actions) runs `pytest`, `ruff check`, `ruff format --check` and `mypy` on
  Python 3.11 and 3.12.
- **Pure core, thin adapters.** The core (planning library and services) never reads files,
  the environment or the clock (`today` is always a parameter) and imports no CLI, HTTP or
  web framework. Adapters do: `cli`, `api`, `config` and `export/json_io` (profile and plan
  files), `files`, `storage`, `settings` (environment and `.env`), `http_transport` (httpx),
  `launcher`. `tests/test_layering.py` enforces it (static checks, plus importing every core
  module with typer, httpx, fastapi and uvicorn blocked).
- **Extras**: the core needs pydantic and PyYAML only; `cli` adds typer, `http` adds httpx,
  `api` adds fastapi and uvicorn, `all` and `dev` add everything. The `endurance-planner`
  script says which extra to install when one is missing.
- **HTTP behind a protocol**: `IntervalsClient` sends requests through a `transport.Transport`
  (request -> status, headers, text/json); `http_transport.HttpxTransport` is the real one,
  `transport.FakeTransport` the in-memory one for tests. Retries, backoff, error messages and
  logs are those of the client. For compatibility, an httpx transport given to
  `IntervalsClient` (or none) is wrapped in the httpx adapter, imported lazily; and
  `load_env_file` is still importable from `export.intervals_icu` (it lives in `settings`).
  These two lazy imports are the only adapter imports the layering test allows in the core.

Services and storage:
- `services.py` holds the use cases (generate, validate, show a week, amend, declare
  unavailable, replan, list and undo amendments, swap, retarget, push). They call the
  library and return pydantic models (`MutationResult`, `WeekView`, `PushReport`...). The CLI
  and the HTTP API both call them. `profile init`, `profile sync-intervals` and `clear` stay
  direct library calls: they are interactive or only talk to intervals.icu.
- A mutation is `applied` unless it breaks a rule without `force` (`refused`); a dry run
  reports what would be stored and stores nothing.
- `Plan.revision` is the version of the stored plan. It goes up by 1 each time a mutation
  changes the stored plan (a no-op, a dry run or a refused change keeps it). Regenerating a
  plan over an existing one continues its revision, so other devices see the change. A
  mutation based on another revision raises `RevisionConflict`. The CLI checks against the
  file it has just read. The field is optional: plans without it read as revision 0, and 0 is
  not written, so `schema_version` stays 2 and a freshly generated plan file is unchanged.
- The API binds to `127.0.0.1` by default; to reach it from other devices, put it behind
  `tailscale serve` (see "Using it from several devices") rather than binding a public
  address. `/health` is open so that probes need no secret. Dry runs of `/plan/push` are the
  default, so a forgotten flag never writes to intervals.icu.
- The web app's static files are served without a token (they hold no data; the token is
  typed into the app). Everything else under `/plan` and `/profile` needs it.
- Web app: dates are calendar days handled in UTC (no time zone shift); "today" is the
  phone's local date; the week shown first is the current week (week 1 before the start,
  the last week after the end). Later-week changes (`rebalanced`, `replanned`,
  `regenerated`) are folded in previews, as are the workouts of a push preview.
- The service worker is network-first for every GET of the same origin (the app shell is
  pre-cached at install) and never touches POST requests; offline copies are marked with
  `X-Served-From: cache`. The cache name carries a version (now `v2`) to bump when the shell
  changes.
- Colours meet WCAG AA (4.5:1 for text, 3:1 for the focus ring) in light and dark themes;
  `tests/test_web.py` computes the ratios from the stylesheet.
- Deployment defaults: user `planner`, code in `/opt/endurance-planner` (git checkout +
  virtual environment), data in `/var/lib/endurance-planner`, secrets in
  `/etc/endurance-planner.env` (root, mode 600, read by systemd before it drops privileges),
  port 8000 on `127.0.0.1`, HTTPS and device access by `tailscale serve`. The Docker image
  runs as a non-root user with the data in a volume; inside the container the server binds
  `0.0.0.0` (still token-protected) and the port is published on `127.0.0.1` only.
- The server reads its settings from the process environment only (no `.env` file), so
  the environment file of the service is the single place for secrets.
- Error messages sent to clients never contain server paths (the profile is named
  `profile.yaml`, the data directory "the data directory").
- `storage.FileStorage(data_dir)`: `profile.yaml` (hand-edited, never written by the
  services), `plans/<id>.json`, `current` (id of the current plan), `.lock`. Writes go to a
  temporary file that is renamed over the target; leftovers of a crash (`.<name>.tmp`) are
  ignored. The lock is an exclusive `flock` on `.lock` (released if the process dies), waited
  for up to 10 s, then `StorageBusy`. The CLI keeps working on the files named on its command
  line; only the API uses a data directory.
- Plan files carry `schema_version` (now 2). Version 1 files are upgraded in memory when they
  are read (new fields take their defaults) and written back as version 2; newer versions are
  refused with a message asking to update the tool.
- The JSON Schemas are committed in `schemas/` (a test keeps them in sync with the models).
  Fields added after a schema version are left out of plan files while they hold their
  default (`Field(exclude_if=...)`, pydantic 2.12 or later), so older files and freshly
  generated plans without the new options are byte-identical (`tests/test_regression_v2.py`).
  The profile schema is the input form (paces as `"m:ss"`, `rest` days); the plan schema is the
  form the tool writes. Generated profiles point at the schema's URL on the `main` branch.
- The property-style tests use a seeded `random.Random` (150 profiles) rather than Hypothesis,
  to keep dependencies minimal. The same profiles also get random calendar exceptions and
  random sequences of 1 to 5 amendments. `jsonschema` is a dev dependency, to check that the
  example profile matches the published schema.

Changing a plan in progress:
- `today` splits the plan: sessions before it are done (frozen). The current week is first
  rebuilt as at generation time and kept if it agrees with what was done; otherwise it is
  rebuilt around the done sessions. So replanning an unchanged plan changes nothing, on any
  day of the week.
- The scheduler state after the kept weeks (volume level, rotations, ladders) is derived from
  them without rebuilding them. Ladder levels come from `Session.rung`, stored on key
  sessions; for version 1 plans they are read back from the session names.
- Scope `rest` rebuilds every week from the current one, not only from the amended week:
  earlier weeks come out identical unless `profile.yaml` was edited since the last replan
  (the change list then says `replanned` for them).
- No catch-up is enforced by building the amended week once without its amendments (the
  reference) and capping the other sessions at the reference minus the original sessions.
- "Shorter than 80%" is measured against the planned length in the session's final sport
  (a run done on the bike is longer for the same load and is not "longer").
- A session made easier, or reduced to endurance, keeps its `template_id` (it tells which key
  session of the week it replaces) but has no rung, so its ladder does not advance.
- `--intent` accepts `endurance` and `recovery` only; a different key session is not an
  amendment, it is a replan.
- `--move-to` stays within the same plan week; to move a session to another week, skip it and
  amend a session of the other week.
- A later amendment of the same session applies to the session as originally planned, with
  the earlier amendment's flags unless it gives them again (`--minutes 60` after
  `--sport bike --activity mtb` gives a 60-min MTB ride).
- Errors that block an amendment or a replan are the new ones only (same rule and week
  compared with the plan before), so a rule broken earlier with `--force` does not block
  every later change. An amended session is explicit: the day's minutes do not apply to it,
  the safety caps do.
- `plan unavailable` without `--minutes` is a day off; with `--minutes` the minutes replace the
  usual ones on every day of the range, rest days included (the same rule as
  `availability.exceptions`). Plan ranges win over overlapping profile exceptions.
- `push` compares the calendar events with the fields it sends; if intervals.icu rewrites a
  field (for example the description), that event is simply sent again.

## How to extend

- **New workout**: add a `Template` in `templates.py` (ladder, phases, rationale), then list
  its id in a rotation of `specificity.py`. `tests/test_templates.py` checks ladders and references.
- **New goal type**: add it to `GoalType`, to `GOAL_SPORT` if its sport is fixed, and a
  `GoalSpec` in `specificity.py`. The property test then covers it automatically.
- **New rule**: put the numbers in `rules.py`, a check in `validation.py` (returning an
  `Issue`), and make the scheduler respect it; add a tampering case in `tests/test_validation.py`.
- **Calendar rule**: read availability only through `Availability.minutes(date, sport)` and
  `Availability.bike_activity(date)`, so exceptions apply everywhere; break caps are in
  `rules.RETURN_FROM_BREAK`.
- **Tuning**: athlete-level caps are in `preferences.limits`; scheduling constants are at the
  top of `scheduler.py`; zone tables and HR / RPE mappings are in `zones.py`.
- **Plan file format**: add new plan fields as optional with a default that describes older
  files, bump `PLAN_SCHEMA_VERSION` in `models/plan.py`, extend `migrate_plan_data`, add a
  stored old file under `tests/fixtures/` and regenerate `schemas/` (`plan schema -o ...`).
- **Strength**: a new exercise is an `ExerciseSpec` in `strength.LIBRARY` (pattern, equipment
  as any-of, `harder` for its progression chain, `high_impact` when it must be left out with
  injury notes); its place in the list sets its priority. Ladders are in `strength.TEMPLATES`,
  the phase table in `SESSIONS_PER_PHASE`, patterns of each session in `VARIANTS`, day rules in
  `strength.day_problems` (checked by `validation._check_strength`).
- **New kind of amendment**: add the field to `amend.SessionEdit` and `models.plan.Amendment`,
  apply it in `amend.amended_session`, describe it in `SessionEdit.describe`, add a CLI flag
  and cover it in `tests/test_amend.py` and in the random sequences of `tests/test_property.py`.
- **Scheduler with fixed sessions**: `Scheduler.build_week(sk, history, pinned=WeekPins(...))`
  builds a week around fixed sessions; `Scheduler.seed` sets the progression state from weeks
  already built or done. `replan.replan_plan` combines both.
- **New API route or screen**: add the use case to `services.py` (pure, returns a pydantic
  model), the route to `api.py` (parsing and error mapping only) with a test in
  `tests/test_api.py`, then the screen to `web/app.js`; new web files go in the service
  worker's `SHELL` list (`tests/test_web.py` checks they are served).
- **Front-end**: use the HTTP API (see "HTTP API"), or in Python `services.py`; or call
  `planner.generate_plan`, `amend.amend_session`, `amend.add_unavailable`,
  `amend.undo_amendment`, `replan.replan`, `swap.swap_session`, `planner.retarget_plan`,
  `validation.validate_plan` and the `export` functions directly; the plan is a pydantic model
  (`Plan > Week > Session > Step | Repeat`) with a stable JSON form.
- **Adaptation rules**: numbers in `rules.py` (`OVERREACH_FACTOR`, `UNDER_TRAINING_SHARE`,
  `READINESS_*`, `CALENDAR_OFF_CATEGORIES`); the guarded references (`ref_load`, `ref_run_s`,
  `ref_longest_s`, `ref_duration_s`) are shared by the scheduler and `validation.py`;
  `adapt.adapt_plan` builds the history and calls `replan.replan_plan`.

## Development

    pip install -e ".[dev]"
    pytest && ruff check . && ruff format --check . && mypy

Tests never touch the network. `tests/test_regression.py` compares plans with fixtures made
before schema v2 (the example plan and a digest of each property-test plan), and
`tests/test_regression_v2.py` compares plan files byte for byte with fixtures made before the
strength feature, so a change of behaviour shows up as a failing test. Layout:

    src/endurance_planner/
      models/          profile, plan, history, enums, issues (pydantic)
      config.py        profile loading          thresholds.py   threshold resolution
      zones.py         zone models and tables   targets.py      relative -> absolute targets
      load.py          TSS, low/high split, CTL/ATL/TSB
      rules.py         numeric caps shared by scheduler and validator
      periodization.py templates.py specificity.py scheduler.py planner.py
      swap.py          validation.py            adapt.py        plan adapt
      strength.py      exercise library, strength ladders, placement of strength sessions
      history.py       activities and wellness from intervals.icu (parse, merge)
      vertical.py      target ascent of long sessions (vertical gain)
      review.py        planned vs actual per week (Markdown, CSV)
      replan.py        rebuild a running plan   amend.py        amendments (pure functions)
      export/          json_io (plan files), markdown (+ CSV), intervals_icu
      schemas.py       JSON Schemas (committed copies in schemas/)
      serialization.py profile YAML / plan JSON text forms (pure)
      transport.py     HTTP protocol + fake     http_transport.py  httpx adapter
      settings.py      environment and .env     files.py        atomic file writes
      services.py      use cases (pure)         storage.py      data directory adapter
      api.py           FastAPI app (`serve`)
      web/             web app (index.html, app.css, app.js, api.js, dom.js, sw.js,
                       manifest.json, icons/)
      cli.py           Typer commands           launcher.py     script entry point

## Disclaimer

This tool generates generic training plans from published rules of thumb. It is not medical
advice and does not replace a coach or a physician. Check with a doctor before starting a
training program, and stop when something hurts.
