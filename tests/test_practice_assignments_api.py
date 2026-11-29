import uuid

from app.db.intake_models import Obstacle
from app.db.practice_models import PracticeAssignment
from app.intake.types import ObstacleStatus
from app.methods.taxonomy import RoadblockType

R = RoadblockType


def _problem(client, auth, db, kind=R.DISTRACTION, status=ObstacleStatus.ACTIVE, text=None):
    """A problem as if it had been sorted. Sorting itself is tested in test_classify_api."""
    text = text or f"A problem about {kind.value} number {uuid.uuid4().hex[:6]}"
    res = client.post("/obstacles", json={"text": text}, headers=auth)
    assert res.status_code == 201, res.text
    oid = res.json()["obstacle"]["id"]
    row = db.get(Obstacle, uuid.UUID(oid))
    row.status = status
    row.roadblock_type = None if status is ObstacleStatus.OUT_OF_SCOPE else kind
    db.commit()
    return oid


def _assign(client, auth, oid, slug):
    return client.post(
        "/assignments", json={"obstacle_id": oid, "practice_slug": slug}, headers=auth
    )


def _set(client, auth, aid, status):
    return client.patch(f"/assignments/{aid}", json={"status": status}, headers=auth)


def test_options_list_the_practices_for_the_problem_type_with_reasons(client, auth, db):
    oid = _problem(client, auth, db)
    res = client.get(f"/obstacles/{oid}/practices", headers=auth)
    assert res.status_code == 200
    options = {o["practice"]["slug"]: o for o in res.json()}
    assert options
    assert all("distraction" in o["practice"]["targets"] for o in options.values())
    assert options["phone_out_of_reach"]["allowed"] is True
    step_up = options["phone_free_block"]
    assert step_up["allowed"] is False
    assert step_up["reason"] == "starter_first"
    assert step_up["message"]


def test_assigning_a_starter_puts_it_in_the_list_with_its_practice(client, auth, db):
    oid = _problem(client, auth, db)
    res = _assign(client, auth, oid, "phone_out_of_reach")
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["status"] == "active"
    assert body["ended_on"] is None
    assert body["practice"]["title"] == "Phone out of reach"
    listed = client.get("/assignments", headers=auth).json()
    assert [a["id"] for a in listed] == [body["id"]]


def test_one_practice_per_problem(client, auth, db):
    oid = _problem(client, auth, db)
    assert _assign(client, auth, oid, "phone_out_of_reach").status_code == 201
    res = _assign(client, auth, oid, "silence_notifications")
    assert res.status_code == 409
    assert "already has a practice" in res.json()["detail"]


def test_at_most_two_active_and_pausing_frees_a_place(client, auth, db):
    a = _problem(client, auth, db, R.DISTRACTION)
    b = _problem(client, auth, db, R.AVOIDANCE)
    c = _problem(client, auth, db, R.POOR_ENVIRONMENT)
    first = _assign(client, auth, a, "phone_out_of_reach").json()
    assert _assign(client, auth, b, "two_minute_start").status_code == 201
    refused = _assign(client, auth, c, "desk_reset")
    assert refused.status_code == 409
    assert "2 active practices" in refused.json()["detail"]

    assert _set(client, auth, first["id"], "paused").json()["status"] == "paused"
    assert _assign(client, auth, c, "desk_reset").status_code == 201
    # Resuming the paused one would make three active, so it is refused too.
    assert _set(client, auth, first["id"], "active").status_code == 409


def test_problems_that_are_not_sorted_and_open_get_no_practice(client, auth, db):
    for status in (
        ObstacleStatus.OUT_OF_SCOPE,
        ObstacleStatus.STATED,
        ObstacleStatus.RESOLVED,
        ObstacleStatus.DISMISSED,
    ):
        oid = _problem(client, auth, db, status=status)
        assert _assign(client, auth, oid, "phone_out_of_reach").status_code == 409, status


def test_an_out_of_scope_problem_has_no_options(client, auth, db):
    oid = _problem(client, auth, db, status=ObstacleStatus.OUT_OF_SCOPE)
    assert client.get(f"/obstacles/{oid}/practices", headers=auth).json() == []


def test_a_practice_for_another_problem_type_is_refused(client, auth, db):
    oid = _problem(client, auth, db, R.DISTRACTION)
    res = _assign(client, auth, oid, "desk_reset")
    assert res.status_code == 409
    assert "not meant for this kind" in res.json()["detail"]


def test_the_same_practice_is_not_taken_twice(client, auth, db):
    a = _problem(client, auth, db)
    b = _problem(client, auth, db)
    assert _assign(client, auth, a, "phone_out_of_reach").status_code == 201
    assert _assign(client, auth, b, "phone_out_of_reach").status_code == 409


def test_a_step_up_opens_once_its_starter_is_completed(client, auth, db):
    oid = _problem(client, auth, db)
    starter = _assign(client, auth, oid, "phone_out_of_reach").json()
    assert _assign(client, auth, oid, "phone_free_block").status_code == 409
    done = _set(client, auth, starter["id"], "completed").json()
    assert done["status"] == "completed"
    assert done["ended_on"] is not None
    assert _assign(client, auth, oid, "phone_free_block").status_code == 201


def test_finished_practices_cannot_change_again(client, auth, db):
    oid = _problem(client, auth, db)
    row = _assign(client, auth, oid, "phone_out_of_reach").json()
    assert _set(client, auth, row["id"], "dropped").status_code == 200
    for status in ("active", "paused", "completed"):
        assert _set(client, auth, row["id"], status).status_code == 409


def test_an_unknown_status_or_practice_is_refused(client, auth, db):
    oid = _problem(client, auth, db)
    assert _assign(client, auth, oid, "no_such_practice").status_code == 404
    row = _assign(client, auth, oid, "phone_out_of_reach").json()
    assert _set(client, auth, row["id"], "finished").status_code == 422


def test_resolving_a_problem_completes_its_practice_and_dismissing_drops_it(client, auth, db):
    a = _problem(client, auth, db, R.DISTRACTION)
    b = _problem(client, auth, db, R.AVOIDANCE)
    _assign(client, auth, a, "phone_out_of_reach")
    _assign(client, auth, b, "two_minute_start")
    client.patch(f"/obstacles/{a}", json={"status": "resolved"}, headers=auth)
    client.patch(f"/obstacles/{b}", json={"status": "dismissed"}, headers=auth)
    by_problem = {r["obstacle_id"]: r for r in client.get("/assignments", headers=auth).json()}
    assert by_problem[a]["status"] == "completed"
    assert by_problem[b]["status"] == "dropped"
    assert by_problem[a]["ended_on"] is not None


def test_deleting_a_problem_removes_its_practices(client, auth, db):
    oid = _problem(client, auth, db)
    _assign(client, auth, oid, "phone_out_of_reach")
    assert client.delete(f"/obstacles/{oid}", headers=auth).status_code == 204
    assert client.get("/assignments", headers=auth).json() == []
    db.expire_all()
    assert db.query(PracticeAssignment).count() == 0


def test_another_users_problems_and_practices_look_missing(client, auth, other_auth, db):
    oid = _problem(client, auth, db)
    row = _assign(client, auth, oid, "phone_out_of_reach").json()
    assert client.get(f"/obstacles/{oid}/practices", headers=other_auth).status_code == 404
    assert _assign(client, other_auth, oid, "phone_out_of_reach").status_code == 404
    assert _set(client, other_auth, row["id"], "dropped").status_code == 404
    assert client.get("/assignments", headers=other_auth).json() == []


def test_the_list_can_be_filtered_by_status(client, auth, db):
    a = _problem(client, auth, db, R.DISTRACTION)
    b = _problem(client, auth, db, R.AVOIDANCE)
    _assign(client, auth, a, "phone_out_of_reach")
    row = _assign(client, auth, b, "two_minute_start").json()
    _set(client, auth, row["id"], "paused")
    paused = client.get("/assignments", params={"status": "paused"}, headers=auth).json()
    assert [r["id"] for r in paused] == [row["id"]]


def test_practices_are_in_the_data_export_and_go_with_the_account(client, auth, db):
    oid = _problem(client, auth, db)
    row = _assign(client, auth, oid, "phone_out_of_reach").json()
    export = client.get("/auth/me/export", headers=auth).json()
    assert [r["id"] for r in export["practice_assignments"]] == [row["id"]]
    assert client.delete("/auth/me", headers=auth).status_code == 204
    db.expire_all()
    assert db.query(PracticeAssignment).count() == 0
