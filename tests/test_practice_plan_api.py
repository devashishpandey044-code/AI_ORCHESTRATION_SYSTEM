import uuid
from datetime import UTC, datetime, timedelta

from app.db.intake_models import Obstacle
from app.intake.types import ObstacleStatus
from app.methods.taxonomy import RoadblockType

R = RoadblockType
TODAY = datetime.now(UTC).date()
TASKS = [{"key": "t1", "title": "Revise DSA", "minutes": 60, "effort": "focus"}]


def _problem(client, auth, db, kind):
    res = client.post(
        "/obstacles", json={"text": f"about {kind.value} {uuid.uuid4().hex[:6]}"}, headers=auth
    )
    oid = res.json()["obstacle"]["id"]
    row = db.get(Obstacle, uuid.UUID(oid))
    row.status, row.roadblock_type = ObstacleStatus.ACTIVE, kind
    db.commit()
    return oid


def _take(client, auth, db, kind, slug):
    res = client.post(
        "/assignments",
        json={"obstacle_id": _problem(client, auth, db, kind), "practice_slug": slug},
        headers=auth,
    )
    assert res.status_code == 201, res.text
    return res.json()


def _plan(client, auth, day=TODAY, low_energy=False, tasks=TASKS):
    res = client.post(
        f"/plans/{day.isoformat()}", json={"tasks": tasks, "low_energy": low_energy}, headers=auth
    )
    assert res.status_code in (200, 201), res.text
    return res.json()


def _practice_blocks(plan):
    return [b for b in plan["blocks"] if b["kind"] == "intervention"]


def test_an_active_practice_is_added_to_the_plan(client, auth, db):
    _take(client, auth, db, R.DISTRACTION, "phone_out_of_reach")
    plan = _plan(client, auth)
    titles = [b["title"] for b in _practice_blocks(plan)]
    assert titles == ["Practice: Phone out of reach"]
    # The user's own task is still there, unchanged.
    assert any(b["title"] == "Revise DSA" for b in plan["blocks"])


def test_the_stored_plan_with_practices_reads_back_and_revalidates(client, auth, db):
    _take(client, auth, db, R.DISTRACTION, "phone_out_of_reach")
    built = _plan(client, auth)
    res = client.get(f"/plans/{TODAY.isoformat()}", headers=auth)
    assert res.status_code == 200, res.text
    assert _practice_blocks(res.json()) == _practice_blocks(built)


def test_without_practices_the_plan_is_exactly_as_before(client, auth, db):
    before = _plan(client, auth)
    assert _practice_blocks(before) == []


def test_a_paused_practice_is_left_out(client, auth, db):
    row = _take(client, auth, db, R.DISTRACTION, "phone_out_of_reach")
    client.patch(f"/assignments/{row['id']}", json={"status": "paused"}, headers=auth)
    assert _practice_blocks(_plan(client, auth)) == []


def test_a_weekly_practice_is_only_in_the_plan_on_its_day(client, auth, db):
    _take(client, auth, db, R.UNREALISTIC_PLANNING, "weekly_capacity_check")
    assert len(_practice_blocks(_plan(client, auth, TODAY))) == 1
    assert _practice_blocks(_plan(client, auth, TODAY + timedelta(days=1))) == []
    assert len(_practice_blocks(_plan(client, auth, TODAY + timedelta(days=7)))) == 1


def test_a_focus_practice_is_left_out_on_a_low_energy_day(client, auth, db):
    _take(client, auth, db, R.INEFFECTIVE_LEARNING, "recall_before_rereading")
    assert len(_practice_blocks(_plan(client, auth))) == 1
    assert _practice_blocks(_plan(client, auth, low_energy=True)) == []


def test_the_due_list_names_each_practice_and_its_block(client, auth, db):
    _take(client, auth, db, R.DISTRACTION, "phone_out_of_reach")
    _take(client, auth, db, R.UNREALISTIC_PLANNING, "weekly_capacity_check")
    today = client.get("/assignments/due", params={"day": TODAY.isoformat()}, headers=auth)
    assert sorted(res_titles(today)) == [
        "Practice: Phone out of reach",
        "Practice: Weekly capacity check",
    ]
    tomorrow = TODAY + timedelta(days=1)
    later = client.get("/assignments/due", params={"day": tomorrow.isoformat()}, headers=auth)
    assert res_titles(later) == ["Practice: Phone out of reach"]


def res_titles(res):
    assert res.status_code == 200, res.text
    return [item["block_title"] for item in res.json()]


def test_another_users_practices_never_enter_my_plan(client, auth, other_auth, db):
    _take(client, auth, db, R.DISTRACTION, "phone_out_of_reach")
    assert _practice_blocks(_plan(client, other_auth)) == []
    assert client.get("/assignments/due", headers=other_auth).json() == []
