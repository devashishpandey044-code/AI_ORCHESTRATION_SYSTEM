FULL = {
    "sleep_time": "23:30",
    "wake_time": "07:00",
    "focus_minutes_per_day": "120",
    "focus_days_per_week": "5",
}


def _answer(client, auth, answers=FULL):
    for key, value in answers.items():
        response = client.put(f"/intake/answers/{key}", json={"value": value}, headers=auth)
        assert response.status_code == 200, response.text


def _proposal(client, auth):
    response = client.get("/intake/constraints", headers=auth)
    assert response.status_code == 200, response.text
    return response.json()


def _by_kind(proposal):
    return {item["kind"]: item for item in proposal["constraints"]}


def test_nothing_answered_proposes_nothing(client, auth):
    assert _proposal(client, auth) == {"constraints": [], "notes": []}


def test_answers_become_a_sleep_window_and_a_daily_limit(client, auth):
    _answer(client, auth)
    items = _by_kind(_proposal(client, auth))
    assert items["sleep"]["start_time"] == "23:30:00"
    assert items["sleep"]["end_time"] == "07:00:00"
    assert items["sleep"]["days_of_week"] == [0, 1, 2, 3, 4, 5, 6]
    assert items["capacity_limit"]["max_minutes_per_day"] == 120
    assert items["capacity_limit"]["days_of_week"] == [0, 1, 2, 3, 4]


def test_every_proposal_confirms_unchanged_through_the_constraints_endpoint(client, auth):
    _answer(client, auth)
    for item in _proposal(client, auth)["constraints"]:
        response = client.post("/constraints", json=item, headers=auth)
        assert response.status_code == 201, response.text
    saved = client.get("/constraints", headers=auth).json()
    assert {row["kind"] for row in saved} == {"sleep", "capacity_limit"}


def test_proposing_saves_nothing(client, auth):
    _answer(client, auth)
    _proposal(client, auth)
    assert client.get("/constraints", headers=auth).json() == []


def test_the_user_can_change_the_days_before_confirming(client, auth):
    _answer(client, auth)
    limit = _by_kind(_proposal(client, auth))["capacity_limit"]
    response = client.post("/constraints", json=limit | {"days_of_week": [1, 3, 5]}, headers=auth)
    assert response.status_code == 201
    assert response.json()["days_of_week"] == [1, 3, 5]


def test_an_existing_active_constraint_is_warned_about(client, auth):
    _answer(client, auth)
    sleep = _by_kind(_proposal(client, auth))["sleep"]
    client.post("/constraints", json=sleep, headers=auth)
    notes = _proposal(client, auth)["notes"]
    assert any("already have an active sleep" in note for note in notes)
    assert not any("daily focus limit" in note for note in notes)


def test_an_inactive_constraint_is_not_warned_about(client, auth):
    _answer(client, auth)
    sleep = _by_kind(_proposal(client, auth))["sleep"]
    saved = client.post("/constraints", json=sleep, headers=auth).json()
    client.patch(f"/constraints/{saved['id']}", json={"active": False}, headers=auth)
    notes = _proposal(client, auth)["notes"]
    assert not any("already have" in note for note in notes)


def test_the_judgement_calls_come_back_as_notes(client, auth):
    _answer(client, auth)
    notes = _proposal(client, auth)["notes"]
    assert any("starts from Monday" in note for note in notes)


def test_proposals_are_private_to_their_user(client, auth, other_auth):
    _answer(client, auth)
    assert _proposal(client, other_auth) == {"constraints": [], "notes": []}


def test_proposing_needs_a_token(client):
    assert client.get("/intake/constraints").status_code == 401
