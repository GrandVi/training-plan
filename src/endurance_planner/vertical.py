"""Vertical gain (F9): target ascent of long sessions, as data and pure functions.

For a goal of a VERTICAL_GOALS type with target.elevation_m (and preferences.vertical_gain
allowing it), every long session of the goal's sport in the goal's weeks gets `ascent_m`:
rate x duration, where the rate (m per hour) starts at ASCENT_START_SHARE of the race's
ascent per hour and grows by limits.max_long_session_increase per loading week up to the
race's rate. The ascent is also capped like the longest session: at most
max(reference x (1 + max_long_session_increase), reference + ASCENT_STEP_M, a starting
ascent), the reference being the highest weekly long-session ascent of the last 4 weeks.
The race's ascent per hour is elevation_m / target.duration_h (or the goal type's typical
race_hours). The load stays based on duration and IF (no grade adjustment).
"""

import datetime as dt
import re
from collections.abc import Sequence
from dataclasses import dataclass

from endurance_planner.models.enums import Phase, Severity, Slot
from endurance_planner.models.issues import Issue
from endurance_planner.models.plan import Session, Week
from endurance_planner.models.profile import Goal, Profile
from endurance_planner.rules import (
    ASCENT_START_SHARE,
    ASCENT_STEP_M,
    LONG_START_S,
    VERTICAL_GAP_SHARE,
    reference,
)
from endurance_planner.specificity import AUTO_VERTICAL_GOALS, GOAL_SPECS, VERTICAL_GOALS

LONG_SLOTS = (Slot.LONG, Slot.LONG_2)
NOTE_PREFIX = "Target ascent:"


def vertical_goal(goal: Goal, profile: Profile) -> bool:
    """The goal's long sessions carry a target ascent."""
    setting = profile.preferences.vertical_gain
    if setting == "off" or goal.type not in VERTICAL_GOALS or not goal.target.elevation_m:
        return False
    return setting == "on" or goal.type in AUTO_VERTICAL_GOALS


def race_hours(goal: Goal) -> float | None:
    return goal.target.duration_h or GOAL_SPECS[goal.type].race_hours


def race_rate(goal: Goal) -> float | None:
    """The race's ascent per hour (m/h)."""
    hours = race_hours(goal)
    if not goal.target.elevation_m or not hours:
        return None
    return goal.target.elevation_m / hours


def _floor10(value: float) -> int:
    return int(value // 10 * 10)


def start_ascent(goal: Goal, profile: Profile) -> float:
    """Ascent always allowed: a starting long session at the starting rate."""
    rate = race_rate(goal) or 0.0
    return ASCENT_START_SHARE * rate * LONG_START_S[profile.goal_sport(goal)] / 3600


def ascent_cap(history: Sequence[float], goal: Goal, profile: Profile) -> float:
    """Most ascent of one long session next week, given the previous weekly ascents."""
    floor = start_ascent(goal, profile)
    ref = reference(history, floor)
    ramp = profile.preferences.limits.max_long_session_increase
    return max(ref * (1 + ramp), ref + ASCENT_STEP_M, floor)


def week_cap(history: Sequence[float], goal: Goal, profile: Profile, loading: bool) -> float:
    """ascent_cap, and no more than the week before in recovery, taper and transition weeks."""
    cap = ascent_cap(history, goal, profile)
    if not loading and history and history[-1] > 0:
        cap = min(cap, history[-1])
    return cap


def is_long(session: Session, goal: Goal, profile: Profile) -> bool:
    return session.slot in LONG_SLOTS and session.sport is profile.goal_sport(goal)


def week_ascent(week: Week) -> float:
    """Highest target ascent of the week's sessions (planned ones for days done)."""
    sessions = [*week.sessions, *week.planned_sessions]
    return float(max((s.ascent_m or 0 for s in sessions), default=0))


def with_ascent(session: Session, ascent: int, rate: float, race: float) -> Session:
    """The session with its target ascent, also written in its notes (shown in the plan and
    in the intervals.icu description, whose text syntax has no elevation)."""
    hours = session.duration_s / 3600
    text = (
        f"{NOTE_PREFIX} {ascent} m (about {ascent / hours:.0f} m per hour; race "
        f"{race:.0f} m/h): pick a hilly route."
    )
    kept = [
        part for part in session.notes.split(" | ") if part and not part.startswith(NOTE_PREFIX)
    ]
    return session.model_copy(update={"ascent_m": ascent, "notes": " | ".join([*kept, text])})


def rescale(session: Session, before_s: int) -> Session:
    """An amended session's ascent, scaled with its new duration."""
    if session.ascent_m is None or before_s <= 0 or session.duration_s == before_s:
        return session
    ascent = _floor10(session.ascent_m * session.duration_s / before_s)
    match = re.search(r"race (\d+) m/h", session.notes)
    race = float(match.group(1)) if match else 0.0
    rate = ascent / (session.duration_s / 3600) if session.duration_s else 0.0
    return with_ascent(session, ascent, rate, race)


@dataclass
class _GoalState:
    rate: float | None = None  # current ascent rate of the goal's long sessions (m/h)


def week_rate(week: Week) -> float:
    """Highest ascent per hour of the week's sessions with a target ascent."""
    return max(
        (
            s.ascent_m / (s.duration_s / 3600)
            for s in [*week.sessions, *week.planned_sessions]
            if s.ascent_m and s.duration_s
        ),
        default=0.0,
    )


def _goal_of(week: Week, goals: dict[str, Goal]) -> Goal | None:
    return goals.get(week.goal)


def plan_ascent(
    weeks: list[Week], profile: Profile, first: int = 0, last: int | None = None
) -> list[Week]:
    """`weeks` with target ascents on the long sessions of weeks first..last (default: to the
    end; the other weeks are kept as they are, earlier ones give the history). Pinned and
    done sessions keep theirs. Deterministic."""
    goals = {goal.name: goal for goal in profile.goals if vertical_goal(goal, profile)}
    if not goals:
        return weeks
    ramp = profile.preferences.limits.max_long_session_increase
    states: dict[str, _GoalState] = {}
    history: list[float] = []
    previous_rate = 0.0
    result = list(weeks)
    for index, week in enumerate(weeks):
        goal = _goal_of(week, goals)
        if goal is not None:
            race = race_rate(goal)
            state = states.setdefault(goal.name, _GoalState())
            loading = not week.recovery and week.phase not in (Phase.TAPER, Phase.TRANSITION)
            if state.rate is None:
                state.rate = ASCENT_START_SHARE * (race or 0)
            elif loading:
                state.rate = min(race or 0, state.rate * (1 + ramp))
            rate = state.rate
            if not loading and previous_rate > 0:  # recovery, taper: no denser climbing
                rate = min(rate, previous_rate)
            if first <= index <= (len(weeks) - 1 if last is None else last) and race:
                cap = week_cap(history, goal, profile, loading)
                sessions = []
                for session in week.sessions:
                    if (
                        is_long(session, goal, profile)
                        and not session.actual
                        and not session.pinned
                    ):
                        ascent = _floor10(min(rate * session.duration_s / 3600, cap))
                        session = with_ascent(session, ascent, rate, race)
                    sessions.append(session)
                result[index] = week.model_copy(update={"sessions": sessions})
        history.append(week_ascent(result[index]))
        previous_rate = week_rate(result[index])
    return result


def vertical_issues(weeks: Sequence[Week], profile: Profile, goals: Sequence[Goal]) -> list[Issue]:
    """Ramp errors (`ascent_ramp`) and the `vertical_gain_gap` warning (see the docstring)."""
    issues: list[Issue] = []
    by_name = {goal.name: goal for goal in goals if vertical_goal(goal, profile)}
    history: list[float] = []
    peaks: dict[str, float] = {}
    for week in weeks:
        goal = by_name.get(week.goal)
        if goal is not None:
            loading = not week.recovery and week.phase not in (Phase.TAPER, Phase.TRANSITION)
            cap = week_cap(history, goal, profile, loading)
            for session in week.sessions:
                if session.actual or session.ascent_m is None:
                    continue
                if session.ascent_m > cap + 1 and not session.pinned:
                    issues.append(
                        Issue(
                            severity=Severity.ERROR,
                            code="ascent_ramp",
                            message=f"{session.date} {session.name}: target ascent "
                            f"{session.ascent_m} m is above the cap {cap:.0f} m (+"
                            f"{profile.preferences.limits.max_long_session_increase:.0%} over "
                            "the last 4 weeks' highest; no increase in a recovery or taper "
                            "week)",
                            week=week.index,
                        )
                    )
                if (
                    is_long(session, goal, profile)
                    and session.duration_s
                    and week.start < goal.date
                ):
                    rate = session.ascent_m / (session.duration_s / 3600)
                    peaks[goal.name] = max(peaks.get(goal.name, 0.0), rate)
        history.append(week_ascent(week))
    first = weeks[0].start if weeks else None
    last = weeks[-1].start + dt.timedelta(days=6) if weeks else None
    for name, goal in by_name.items():
        race = race_rate(goal)
        if race is None or first is None or last is None or not first <= goal.date <= last:
            continue
        peak = peaks.get(name, 0.0)
        if peak < VERTICAL_GAP_SHARE * race:
            issues.append(
                Issue(
                    severity=Severity.WARNING,
                    code="vertical_gain_gap",
                    message=f"'{name}': the long sessions climb at most {peak:.0f} m per hour, "
                    f"under {VERTICAL_GAP_SHARE:.0%} of the race's {race:.0f} m/h "
                    f"({goal.target.elevation_m:g} m); plan hillier long sessions or check "
                    "target.duration_h",
                )
            )
    return issues
