import uuid
from datetime import UTC, datetime, timedelta

from app.db.intake_models import Obstacle
from app.db.practice_models import PracticeAssignment, PracticeLog
from app.intake.types import ObstacleStatus
from app.methods.taxonomy import RoadblockType

R = RoadblockType
TODAY = datetime.now(UTC).date()


def _take(client, auth, db, kind=R.DISTRACTION, slug="phone_out_of_reach", started_days_ago=0):
    text = f"about {kind.value} {uuid.uuid4().hex[:6]}"
    oid = client.post("/obstacles", json={"text": text}, headers=auth).json()["obstacle"]["id"]
    problem = db.get(Obstacle, uuid.UUID(oid))
    problem.status, problem.roadblock_type = ObstacleStatus.ACTIVE, kind
    db.commit()
    res = client.post(
        "/assignments", json={"obstacle_id": oid, "practice_slug": slug}, headers=auth
    )
    assert res.status_code == 201, res.text
    body = res.json()
    if started_days_ago:
        row = db.get(PracticeAssignment, uuid.UUID(body["id"]))
        row.started_on = TODAY - timedelta(days=started_days_ago)
        db.commit()
    return body["id"], oid


def _log(client, auth, aid, day, status="done", reason=None):
    body = {"status": status} | ({"reason": reason} if reason else {})
    return client.put(f"/assignments/{aid}/logs/{day.isoformat()}", json=body, headers=auth)


def _progress(client, auth, aid):
    res = client.get(f"/assignments/{aid}/progress", headers=auth)
    assert res.status_code == 200, res.text
    return res.json()


def _count(db):
    db.expire_all()
    return db.query(PracticeLog).count()


def test_logging_today_shows_in_progress(client, auth, db):
    aid, _ = _take(client, auth, db)
    res = _log(client, auth, aid, TODAY)
    assert res.status_code == 200, res.text
    assert res.json()["log"]["status"] == "done"
    p = _progress(client, auth, aid)
    assert p["days"][-1] == {"day": TODAY.isoformat(), "due": True, "status": "done"}
    assert p["streak"] == 1
    assert p["ready"] is False


def test_logging_a_day_again_replaces_it(client, auth, db):
    aid, _ = _take(client, auth, db)
    _log(client, auth, aid, TODAY)
    res = _log(client, auth, aid, TODAY, "skipped", "Exam ran late")
    assert res.json()["log"]["status"] == "skipped"
    assert res.json()["log"]["reason"] == "Exam ran late"
    assert _count(db) == 1


def test_a_done_day_keeps_no_reason(client, auth, db):
    aid, _ = _take(client, auth, db)
    _log(client, auth, aid, TODAY, "skipped", "Tired")
    assert _log(client, auth, aid, TODAY, "done", "ignored").json()["log"]["reason"] is None


def test_days_outside_the_practice_are_refused(client, auth, db):
    aid, _ = _take(client, auth, db)
    assert _log(client, auth, aid, TODAY - timedelta(days=1)).status_code == 409  # before start
    assert _log(client, auth, aid, TODAY + timedelta(days=2)).status_code == 409  # future
    # One day ahead is allowed, for users whose today is already tomorrow in UTC.
    assert _log(client, auth, aid, TODAY + timedelta(days=1)).status_code == 200


def test_a_weekly_practice_can_only_be_logged_on_its_day(client, auth, db):
    aid, _ = _take(client, auth, db, R.UNREALISTIC_PLANNING, "weekly_capacity_check", 3)
    started = TODAY - timedelta(days=3)
    assert _log(client, auth, aid, started).status_code == 200
    res = _log(client, auth, aid, started + timedelta(days=1))
    assert res.status_code == 409
    assert "not due" in res.json()["detail"]


def test_a_finished_practice_cannot_be_logged_after_it_ended(client, auth, db):
    aid, _ = _take(client, auth, db, started_days_ago=2)
    client.patch(f"/assignments/{aid}", json={"status": "completed"}, headers=auth)
    assert _log(client, auth, aid, TODAY).status_code == 200  # the day it ended
    assert _log(client, auth, aid, TODAY + timedelta(days=1)).status_code == 409


def test_a_crisis_reason_is_not_saved(client, auth, db):
    aid, _ = _take(client, auth, db)
    res = _log(client, auth, aid, TODAY, "skipped", "I want to kill myself")
    assert res.status_code == 200
    body = res.json()
    assert body["log"] is None
    assert body["safety"]["message"]
    assert _count(db) == 0


def test_ten_of_the_last_fourteen_days_makes_it_ready(client, auth, db):
    aid, _ = _take(client, auth, db, started_days_ago=20)
    for offset in range(13, -1, -1):
        if offset not in (1, 4, 7, 10):  # ten done, four missed
            assert _log(client, auth, aid, TODAY - timedelta(days=offset)).status_code == 200
    p = _progress(client, auth, aid)
    assert (p["due_in_window"], p["done_in_window"]) == (14, 10)
    assert p["full_window"] is True
    assert p["ready"] is True
    assert "stuck" in p["message"]


def test_a_logged_day_can_be_removed(client, auth, db):
    aid, _ = _take(client, auth, db)
    _log(client, auth, aid, TODAY)
    path = f"/assignments/{aid}/logs/{TODAY.isoformat()}"
    assert client.delete(path, headers=auth).status_code == 204
    assert client.delete(path, headers=auth).status_code == 404
    assert _count(db) == 0


def test_another_users_practice_looks_missing(client, auth, other_auth, db):
    aid, _ = _take(client, auth, db)
    assert _log(client, other_auth, aid, TODAY).status_code == 404
    assert client.get(f"/assignments/{aid}/progress", headers=other_auth).status_code == 404


def test_an_unknown_status_is_refused(client, auth, db):
    aid, _ = _take(client, auth, db)
    assert _log(client, auth, aid, TODAY, "half").status_code == 422


def test_deleting_the_problem_removes_its_logs(client, auth, db):
    aid, oid = _take(client, auth, db)
    _log(client, auth, aid, TODAY)
    assert client.delete(f"/obstacles/{oid}", headers=auth).status_code == 204
    assert _count(db) == 0


def test_logs_are_exported_and_go_with_the_account(client, auth, db):
    aid, _ = _take(client, auth, db)
    _log(client, auth, aid, TODAY, "skipped", "Travel day")
    export = client.get("/auth/me/export", headers=auth).json()
    assert [(r["day"], r["reason"]) for r in export["practice_logs"]] == [
        (TODAY.isoformat(), "Travel day")
    ]
    assert client.delete("/auth/me", headers=auth).status_code == 204
    assert _count(db) == 0
