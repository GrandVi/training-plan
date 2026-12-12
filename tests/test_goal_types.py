"""New goal types and vertical gain (F9)."""

import datetime as dt
import random
from pathlib import Path
from typing import Any

import pytest
import yaml
from fastapi.testclient import TestClient

from builders import EXAMPLE, TODAY, goal, make_profile
from endurance_planner import api, services
from endurance_planner.amend import SessionEdit, amend_session
from endurance_planner.export.intervals_icu import workout_text
from endurance_planner.models.enums import GoalType, Phase, Severity, Sport
from endurance_planner.models.plan import Plan, Session, Week
from endurance_planner.models.profile import Profile
from endurance_planner.planner import generate_plan
from endurance_planner.rules import VERTICAL_GAP_SHARE
from endurance_planner.specificity import GOAL_SPECS
from endurance_planner.validation import validate_plan
from endurance_planner.vertical import race_rate, vertical_goal
from test_property import ALL_GOAL_TYPES, random_profile

NEW_TYPES = [GoalType.RUN_MARATHON, GoalType.TRAIL_RUN, GoalType.GRAN_FONDO]
RACE = dt.date(2027, 4, 25)
TOKEN = "goals-token-0123456789abcdef"


def errors(plan: Plan, profile: Profile) -> list[str]:
    return [str(i) for i in validate_plan(plan, profile) if i.severity is Severity.ERROR]


def longs(plan: Plan, sport: Sport) -> list[Session]:
    return [
        s
        for w in plan.weeks
        for s in w.sessions
        if s.slot.value.startswith("long") and s.sport is sport
    ]


def with_vertical(profile: Profile, setting: str) -> Profile:
    data = profile.model_dump(mode="json", by_alias=True)
    data["preferences"]["vertical_gain"] = setting
    return Profile.model_validate(data)


def runner_edits() -> dict[str, Any]:
    return {
        "preferences.primary_sport": "run",
        "availability.swap_rules.max_runs_per_week": 4,
        "current_fitness.weekly_hours": {"bike": 2, "run": 4},
        "current_fitness.longest_recent_session_min": {"bike": 120, "run": 100},
        "availability.weekdays.sat": {"bike": 240, "run": 210},
    }


def trail_profile(**target: Any) -> Profile:
    target = target or {"duration_h": 4, "elevation_m": 2000}
    return make_profile(
        goals=[goal("Trail", RACE, "trail_run", target=target)], edits=runner_edits()
    )


# ---------------------------------------------------------------------- property
def random_vertical(profile: Profile, seed: int) -> Profile:
    """Random elevation on the goals and a random vertical_gain setting (own stream)."""
    rng = random.Random(90_000 + seed)
    data = profile.model_dump(mode="json", by_alias=True)
    for item in data["goals"]:
        if rng.random() < 0.7:
            item["target"]["elevation_m"] = rng.choice([300, 1200, 2500, 5000])
            if rng.random() < 0.5:
                item["target"]["duration_h"] = rng.choice([1.5, 3, 5, 9])
    data["preferences"]["vertical_gain"] = rng.choice(["auto", "on", "off"])
    return Profile.model_validate(data)


@pytest.mark.parametrize("seed", range(150))
def test_random_profiles_with_every_goal_type(seed: int) -> None:
    profile = random_vertical(random_profile(seed, ALL_GOAL_TYPES), seed)
    plan = generate_plan(profile, TODAY)
    assert errors(plan, profile) == []
    for week in plan.weeks:
        for session in week.sessions:
            assert session.ascent_m is None or session.slot.value.startswith("long")


def test_property_draws_the_new_goal_types() -> None:
    drawn = {random_profile(seed, ALL_GOAL_TYPES).goals[0].type for seed in range(150)}
    assert set(NEW_TYPES) <= drawn
    legacy = {random_profile(seed).goals[0].type for seed in range(150)}
    assert not legacy & set(NEW_TYPES)  # the seeds of the regression fixtures are unchanged


# ---------------------------------------------------------------------- scenarios
def test_marathon_scenario() -> None:
    edits = {**runner_edits(), "availability.weekly_hours_budget": 9}
    profile = make_profile(
        goals=[goal("Marathon", RACE, "run_marathon", target={"time": "3:15:00"})], edits=edits
    )
    plan = generate_plan(profile, TODAY)
    assert errors(plan, profile) == []
    taper = [w for w in plan.weeks if w.phase is Phase.TAPER]
    assert len(taper) == len(GOAL_SPECS[GoalType.RUN_MARATHON].taper_factors) == 3
    runs = longs(plan, Sport.RUN)
    assert max(s.duration_s for s in runs) <= 180 * 60
    names = {s.template_id for w in plan.weeks for s in w.sessions if s.template_id}
    assert "run_race_pace" in names
    assert all(s.ascent_m is None for w in plan.weeks for s in w.sessions)


def test_trail_scenario_has_ascent_targets() -> None:
    profile = trail_profile()
    plan = generate_plan(profile, TODAY)
    assert errors(plan, profile) == []
    assert race_rate(plan.goals[0]) == 500
    runs = [s for s in longs(plan, Sport.RUN) if s.date < RACE]
    assert all(s.ascent_m for s in runs)
    rates = [s.ascent_m / (s.duration_s / 3600) for s in runs if s.ascent_m]
    assert rates[0] < 300 and max(rates) >= VERTICAL_GAP_SHARE * 500
    assert "vertical_gain_gap" not in {i.code for i in plan.warnings}
    first = runs[0]
    assert "Target ascent:" in first.notes and "race 500 m/h" in first.notes
    assert f"Target ascent: {first.ascent_m} m" in workout_text(first)
    weekly = [max((s.ascent_m or 0) for s in w.sessions) for w in plan.weeks]
    for week, before, now in zip(plan.weeks[1:], weekly, weekly[1:], strict=False):
        if week.recovery or week.phase is Phase.TAPER:
            assert now <= before or before == 0  # no increase outside loading weeks


def test_gran_fondo_scenario() -> None:
    profile = make_profile(
        goals=[goal("Fondo", RACE, "gran_fondo", target={"elevation_m": 3000})],
        edits={"availability.weekly_hours_budget": 9},
    )
    plan = generate_plan(profile, TODAY)
    assert errors(plan, profile) == []
    rides = [s for s in longs(plan, Sport.BIKE) if s.date < RACE]
    assert max(s.duration_s for s in rides) <= 330 * 60
    assert all(s.ascent_m for s in rides)
    assert race_rate(plan.goals[0]) == 600  # 3000 m over the typical 5 h


def test_load_ignores_ascent() -> None:
    plain = with_vertical(trail_profile(), "off")
    climbing = trail_profile()
    a, b = generate_plan(plain, TODAY), generate_plan(climbing, TODAY)
    assert [w.tss for w in a.weeks] == [w.tss for w in b.weeks]
    assert all(s.ascent_m is None for w in a.weeks for s in w.sessions)


def test_existing_goal_types_need_vertical_gain_on() -> None:
    example = make_profile()  # MTB marathon with elevation_m: 2500
    marathon = next(g for g in example.goals if g.type is GoalType.MTB_MARATHON)
    assert not vertical_goal(marathon, example)  # "auto": plans made before F9 unchanged
    on = with_vertical(example, "on")
    assert vertical_goal(marathon, on)
    plan = generate_plan(on, TODAY)
    assert any(s.ascent_m for s in longs(plan, Sport.BIKE))
    assert errors(plan, on) == []


# ---------------------------------------------------------------------- warning and rules
def test_vertical_gain_gap_warning() -> None:
    steep = trail_profile(duration_h=4, elevation_m=6000)  # 1500 m/h: out of reach
    plan = generate_plan(steep, TODAY)
    assert "vertical_gain_gap" in {i.code for i in plan.warnings}


def scaled_ascent(plan: Plan, factor: float, only: int | None = None) -> Plan:
    weeks: list[Week] = []
    for week in plan.weeks:
        sessions = [
            s.model_copy(update={"ascent_m": int(s.ascent_m * factor)})
            if s.ascent_m and (only is None or week.index == only)
            else s
            for s in week.sessions
        ]
        weeks.append(week.model_copy(update={"sessions": sessions}))
    return plan.model_copy(update={"weeks": weeks})


def test_tampering_vertical_gain_gap() -> None:
    profile = trail_profile()
    plan = generate_plan(profile, TODAY)
    issues = validate_plan(scaled_ascent(plan, 0.5), profile)
    assert "vertical_gain_gap" in {i.code for i in issues if i.severity is Severity.WARNING}
    assert "vertical_gain_gap" not in {i.code for i in validate_plan(plan, profile)}


def test_tampering_ascent_ramp() -> None:
    profile = trail_profile()
    plan = generate_plan(profile, TODAY)
    codes = {i.code for i in validate_plan(scaled_ascent(plan, 2.0, only=5), profile)}
    assert "ascent_ramp" in codes


def test_shorter_long_session_scales_its_ascent() -> None:
    profile = trail_profile()
    plan = generate_plan(profile, TODAY)
    long = next(s for s in longs(plan, Sport.RUN) if s.ascent_m and s.duration_s >= 80 * 60)
    result = amend_session(plan, profile, TODAY, long.date, SessionEdit(minutes=40))
    after = next(s for w in result.plan.weeks for s in w.sessions if s.date == long.date)
    assert after.ascent_m is not None and after.ascent_m < (long.ascent_m or 0)
    assert f"Target ascent: {after.ascent_m} m" in after.notes
    assert errors(result.plan, profile) == []


# ---------------------------------------------------------------------- services, API, web
def test_api_shows_ascent_and_goal_data(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    profile = yaml.safe_load(EXAMPLE.read_text(encoding="utf-8"))
    profile["goals"] = [
        {
            "name": "Trail",
            "date": "2027-04-25",
            "type": "trail_run",
            "target": {"duration_h": 4, "elevation_m": 2000},
        }
    ]
    profile["preferences"]["primary_sport"] = "run"
    profile["availability"]["swap_rules"]["max_runs_per_week"] = 4
    (data / "profile.yaml").write_text(yaml.safe_dump(profile), encoding="utf-8")
    app = api.create_app(data, token=TOKEN, today=lambda: TODAY, env={}, web_dir=None)
    auth = {"Authorization": f"Bearer {TOKEN}"}
    with TestClient(app) as http:
        assert http.post("/plan/generate", json={"expected_revision": 0}, headers=auth).is_success
        overview = http.get("/plan", headers=auth).json()
        trail = overview["goals"][0]
        assert (trail["type"], trail["race_if"], trail["ascent_per_hour"]) == (
            "trail_run",
            0.75,
            500,
        )
        week = http.get("/plan/weeks/3", headers=auth).json()
        assert any(s["ascent_m"] for s in week["sessions"])
    view = services.plan_overview(generate_plan(make_profile(), TODAY), make_profile(), TODAY)
    assert view.goals[-1].race_if == 0.80


def test_web_shows_ascent() -> None:
    script = (Path(api.__file__).parent / "web" / "app.js").read_text(encoding="utf-8")
    assert "session.ascent_m" in script and "target ascent" in script
