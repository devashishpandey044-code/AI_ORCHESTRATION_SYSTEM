import uuid
from datetime import UTC, datetime, timedelta

from app.db.intake_models import Obstacle
from app.db.practice_models import PracticeAssignment
from app.intake.types import ObstacleStatus
from app.methods.taxonomy import RoadblockType

TODAY = datetime.now(UTC).date()


def _take(client, auth, db, slug="phone_out_of_reach", kind=RoadblockType.DISTRACTION, ago=20):
    text = f"I check my phone {uuid.uuid4().hex[:6]}"
    oid = client.post("/obstacles", json={"text": text}, headers=auth).json()["obstacle"]["id"]
    problem = db.get(Obstacle, uuid.UUID(oid))
    problem.status, problem.roadblock_type = ObstacleStatus.ACTIVE, kind
    db.commit()
    body = client.post(
        "/assignments", json={"obstacle_id": oid, "practice_slug": slug}, headers=auth
    ).json()
    row = db.get(PracticeAssignment, uuid.UUID(body["id"]))
    row.started_on = TODAY - timedelta(days=ago)
    db.commit()
    return body["id"], oid, text


def _log(client, auth, aid, offset, status="done"):
    day = (TODAY - timedelta(days=offset)).isoformat()
    res = client.put(f"/assignments/{aid}/logs/{day}", json={"status": status}, headers=auth)
    assert res.status_code == 200, res.text


def _stats(client, auth, **params):
    res = client.get("/stats/practices", params=params, headers=auth)
    assert res.status_code == 200, res.text
    return res.json()


def test_empty_stats_for_a_new_user(client, auth):
    body = _stats(client, auth)
    assert body["practices"] == [] and body["problems"] == []
    assert len(body["weeks"]) == 12
    assert body["summary"]["done_total"] == 0
    assert body["summary"]["best_week"] is None


def test_logged_days_show_up_everywhere(client, auth, db):
    aid, oid, text = _take(client, auth, db)
    for offset in (1, 2, 3):
        _log(client, auth, aid, offset)
    _log(client, auth, aid, 4, "skipped")
    body = _stats(client, auth, today=TODAY.isoformat(), weeks=4)
    days = {d["day"]: d for d in body["days"]}
    assert days[(TODAY - timedelta(days=1)).isoformat()]["done"] == 1
    assert days[(TODAY - timedelta(days=4)).isoformat()]["skipped"] == 1
    (practice,) = body["practices"]
    assert practice["assignment_id"] == aid
    assert practice["title"] == "Phone out of reach"
    assert practice["streak"] == 3
    (problem,) = body["problems"]
    assert (problem["obstacle_id"], problem["text"]) == (oid, text)
    assert problem["assignment_ids"] == [aid]
    assert body["summary"]["done_total"] == 3
    assert body["summary"]["full_days_streak"] == 3


def test_weeks_are_bounded(client, auth):
    assert len(_stats(client, auth, weeks=1)["weeks"]) == 1
    assert client.get("/stats/practices", params={"weeks": 0}, headers=auth).status_code == 422
    assert client.get("/stats/practices", params={"weeks": 99}, headers=auth).status_code == 422


def test_another_users_practices_are_not_counted(client, auth, other_auth, db):
    aid, _, _ = _take(client, auth, db)
    _log(client, auth, aid, 1)
    body = _stats(client, other_auth)
    assert body["practices"] == [] and body["summary"]["done_total"] == 0


def test_stats_need_a_signed_in_user(client):
    assert client.get("/stats/practices").status_code == 401
