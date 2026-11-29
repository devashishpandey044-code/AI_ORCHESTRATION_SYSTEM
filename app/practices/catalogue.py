"""The practice catalogue: small daily actions, each backed by a method in the library.

Curated by a person, never written by a model. A model may later pick from this list for
a given problem, but it can only pick, so every practice a user ever sees is one of these.

Starters are small enough to do on a bad day. A step-up is offered only once the starter
it names has become routine, so the practice for a problem grows instead of starting big.
"""

from functools import lru_cache

from app.methods.loader import get_library
from app.methods.taxonomy import RoadblockType as R
from app.practices.model import (
    Cadence,
    CatalogueError,
    Level,
    Practice,
    Slot,
    validate,
)

PRACTICES: tuple[Practice, ...] = (
    # Distraction
    Practice(
        slug="phone_out_of_reach",
        method="phone_friction",
        title="Phone out of reach",
        action="Before your first focus block, put your phone in another room or in a closed "
        "bag across the room.",
        done_when="The phone stayed out of reach for the whole first focus block.",
        minutes=2,
        targets=(R.DISTRACTION,),
        slot=Slot.BEFORE_FOCUS,
    ),
    Practice(
        slug="silence_notifications",
        method="phone_friction",
        title="Silence notifications",
        action="Turn on do-not-disturb on your phone and laptop before you start focused work, "
        "and turn it off only when the block ends.",
        done_when="No notification sound or banner reached you during a focus block.",
        minutes=2,
        targets=(R.DISTRACTION,),
        slot=Slot.BEFORE_FOCUS,
    ),
    Practice(
        slug="park_the_urge",
        method="implementation_intentions",
        title="Park the urge",
        action="When you feel the urge to check something mid-block, write it on a sticky note "
        "and look at the list only after the block ends.",
        done_when="You wrote down at least one urge instead of acting on it.",
        minutes=2,
        targets=(R.DISTRACTION,),
        slot=Slot.ANYTIME,
    ),
    Practice(
        slug="phone_free_block",
        method="protected_focus_block",
        title="One phone-free 25 minutes",
        action="Do one 25-minute block on your main task with the phone out of the room and "
        "no other tabs open.",
        done_when="You finished 25 minutes without picking up the phone.",
        minutes=25,
        targets=(R.DISTRACTION,),
        slot=Slot.MORNING,
        level=Level.STEP_UP,
        after="phone_out_of_reach",
        counts_as_focus=True,
    ),
    # Avoidance
    Practice(
        slug="two_minute_start",
        method="implementation_intentions",
        title="Two-minute start",
        action="Open the task you keep putting off and work on it for two minutes. "
        "Stopping after two minutes is allowed.",
        done_when="You worked on the avoided task for at least two minutes.",
        minutes=2,
        targets=(R.AVOIDANCE,),
        slot=Slot.MORNING,
    ),
    Practice(
        slug="if_then_plan",
        method="implementation_intentions",
        title="Write one if-then plan",
        action="Write one sentence for tomorrow: 'At <time> in <place>, I will <first action>.'",
        done_when="Tomorrow's if-then sentence is written down where you will see it.",
        minutes=3,
        targets=(R.AVOIDANCE, R.UNCLEAR_NEXT_STEP),
        slot=Slot.EVENING,
    ),
    Practice(
        slug="avoided_task_first",
        method="protected_focus_block",
        title="Avoided task first",
        action="Give the task you most want to avoid the first 25 minutes of your first focus "
        "block, before anything easier.",
        done_when="The avoided task got the first 25 minutes of focused time today.",
        minutes=25,
        targets=(R.AVOIDANCE,),
        slot=Slot.MORNING,
        level=Level.STEP_UP,
        after="two_minute_start",
        counts_as_focus=True,
    ),
    # Unclear next step
    Practice(
        slug="first_three_steps",
        method="task_decomposition",
        title="First three steps",
        action="Before you stop for the day, write the first three steps of tomorrow's main "
        "task, each small enough to start in under five minutes.",
        done_when="Three concrete first steps are written for tomorrow's main task.",
        minutes=10,
        targets=(R.UNCLEAR_NEXT_STEP, R.AVOIDANCE),
        slot=Slot.EVENING,
    ),
    Practice(
        slug="next_action_note",
        method="task_decomposition",
        title="Leave a next-action note",
        action="Whenever you stop working on something, write the very next physical action "
        "at the top of your notes.",
        done_when="Your last piece of work today ends with a written next action.",
        minutes=2,
        targets=(R.UNCLEAR_NEXT_STEP,),
        slot=Slot.AFTER_FOCUS,
    ),
    # Overload
    Practice(
        slug="pick_three",
        method="minimum_viable_day",
        title="Pick today's three",
        action="Each morning choose at most three tasks that would make the day count. "
        "Everything else on the list is optional today.",
        done_when="Today's three tasks were written down before you started work.",
        minutes=5,
        targets=(R.OVERLOAD, R.UNREALISTIC_PLANNING),
        slot=Slot.MORNING,
    ),
    Practice(
        slug="drop_one",
        method="capacity_planning_buffer",
        title="Drop or delay one task",
        action="Once a week, move one task to later or remove it entirely, and tell anyone "
        "who was counting on it.",
        done_when="One task left this week's list on purpose.",
        minutes=10,
        targets=(R.OVERLOAD,),
        slot=Slot.EVENING,
        cadence=Cadence.WEEKLY,
        level=Level.STEP_UP,
        after="pick_three",
    ),
    # Unrealistic planning
    Practice(
        slug="estimate_then_check",
        method="capacity_planning_buffer",
        title="Estimate, then check",
        action="Before a task, write how many minutes you expect it to take. Afterwards, "
        "write how long it really took.",
        done_when="At least one task today has both an estimate and the real time.",
        minutes=2,
        targets=(R.UNREALISTIC_PLANNING,),
        slot=Slot.BEFORE_FOCUS,
    ),
    Practice(
        slug="weekly_capacity_check",
        method="capacity_planning_buffer",
        title="Weekly capacity check",
        action="Once a week, compare what you planned with what you did, then plan next week "
        "with a fifth of your free time left empty.",
        done_when="Next week's plan was made with the comparison in front of you.",
        minutes=15,
        targets=(R.UNREALISTIC_PLANNING, R.OVERLOAD),
        slot=Slot.EVENING,
        cadence=Cadence.WEEKLY,
    ),
    Practice(
        slug="plan_to_eighty",
        method="capacity_planning_buffer",
        title="Plan to 80 percent",
        action="When you plan the day, leave a fifth of your free time unplanned for things "
        "that run over.",
        done_when="Today's plan left at least a fifth of your free time empty.",
        minutes=3,
        targets=(R.UNREALISTIC_PLANNING,),
        slot=Slot.MORNING,
        level=Level.STEP_UP,
        after="estimate_then_check",
    ),
    # Low energy
    Practice(
        slug="same_wake_time",
        method="consistent_wake_time",
        title="Same wake time",
        action="Get up within 30 minutes of your usual wake time, weekends included.",
        done_when="You were up within 30 minutes of your usual wake time.",
        minutes=5,
        targets=(R.LOW_ENERGY,),
        slot=Slot.MORNING,
    ),
    Practice(
        slug="real_break",
        method="deliberate_recovery_breaks",
        title="A real break",
        action="After a focus block, spend five to ten minutes away from screens: walk, "
        "stretch or get some water.",
        done_when="At least one break today happened away from every screen.",
        minutes=10,
        targets=(R.LOW_ENERGY, R.BURNOUT_RISK),
        slot=Slot.AFTER_FOCUS,
    ),
    Practice(
        slug="morning_daylight",
        method="consistent_wake_time",
        title="Daylight after waking",
        action="Within an hour of waking, spend ten minutes outside or next to a bright window.",
        done_when="You had ten minutes of daylight within an hour of waking.",
        minutes=10,
        targets=(R.LOW_ENERGY,),
        slot=Slot.MORNING,
        level=Level.STEP_UP,
        after="same_wake_time",
    ),
    # Burnout risk
    Practice(
        slug="name_the_minimum",
        method="minimum_viable_day",
        title="Name your minimum day",
        action="Write the smallest version of today that would still count, so a low day "
        "has a finish line you can reach.",
        done_when="Today's minimum is written down before you start.",
        minutes=5,
        targets=(R.BURNOUT_RISK, R.OVERLOAD),
        slot=Slot.MORNING,
    ),
    Practice(
        slug="hard_stop",
        method="deliberate_recovery_breaks",
        title="Set a hard stop",
        action="Pick a time after which you do no more study or work today, and keep to it.",
        done_when="You stopped working at the time you set.",
        minutes=2,
        targets=(R.BURNOUT_RISK,),
        slot=Slot.EVENING,
    ),
    # Poor environment
    Practice(
        slug="desk_reset",
        method="study_space_setup",
        title="Two-minute desk reset",
        action="Before you sit down to work, clear everything off the desk except what this "
        "task needs.",
        done_when="Only things for the current task were on the desk when you started.",
        minutes=2,
        targets=(R.POOR_ENVIRONMENT,),
        slot=Slot.BEFORE_FOCUS,
    ),
    Practice(
        slug="pack_the_night_before",
        method="study_space_setup",
        title="Set up the night before",
        action="In the evening, lay out everything tomorrow's first task needs: notes, "
        "charger, water and the right tab or book open.",
        done_when="Tomorrow's first task could start without fetching anything.",
        minutes=5,
        targets=(R.POOR_ENVIRONMENT,),
        slot=Slot.EVENING,
        level=Level.STEP_UP,
        after="desk_reset",
    ),
    # Ineffective learning
    Practice(
        slug="recall_before_rereading",
        method="practice_testing",
        title="Recall before rereading",
        action="Before rereading your notes, close them and write down everything you "
        "remember for ten minutes, then check what you missed.",
        done_when="You wrote from memory before opening your notes on one topic.",
        minutes=10,
        targets=(R.INEFFECTIVE_LEARNING,),
        slot=Slot.ANYTIME,
        counts_as_focus=True,
    ),
    Practice(
        slug="review_an_older_topic",
        method="spaced_review",
        title="Review an older topic",
        action="Spend 15 minutes on a topic you studied three to seven days ago, starting "
        "from memory rather than from your notes.",
        done_when="You spent 15 minutes on a topic from three to seven days ago.",
        minutes=15,
        targets=(R.INEFFECTIVE_LEARNING,),
        slot=Slot.ANYTIME,
        counts_as_focus=True,
    ),
    Practice(
        slug="three_questions",
        method="practice_testing",
        title="Three practice questions",
        action="Solve three questions on yesterday's topic without looking at any solution "
        "until you have tried each one.",
        done_when="You attempted three questions before checking any solution.",
        minutes=20,
        targets=(R.INEFFECTIVE_LEARNING,),
        slot=Slot.ANYTIME,
        level=Level.STEP_UP,
        after="recall_before_rereading",
        counts_as_focus=True,
    ),
)


@lru_cache
def get_catalogue() -> tuple[Practice, ...]:
    """The checked catalogue. Raises CatalogueError naming every rule it breaks."""
    problems = validate(PRACTICES, get_library())
    if problems:
        raise CatalogueError("; ".join(problems))
    return PRACTICES


def get_practice(slug: str) -> Practice | None:
    return next((p for p in get_catalogue() if p.slug == slug), None)


def practices_for(kind: R, level: Level | None = None) -> list[Practice]:
    """Practices aimed at one kind of problem, in catalogue order."""
    return [p for p in get_catalogue() if kind in p.targets and (level is None or p.level is level)]
