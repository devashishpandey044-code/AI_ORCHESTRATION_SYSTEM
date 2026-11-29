from app.methods.loader import get_method
from app.practices.catalogue import PRACTICES


def test_the_catalogue_is_public_and_complete(client):
    res = client.get("/practices")
    assert res.status_code == 200
    assert [p["slug"] for p in res.json()] == [p.slug for p in PRACTICES]


def test_filtering_by_problem_type_and_level(client):
    body = client.get("/practices", params={"roadblock": "distraction", "level": 1}).json()
    assert body
    assert all("distraction" in p["targets"] and p["level"] == 1 for p in body)


def test_an_unknown_problem_type_is_refused(client):
    assert client.get("/practices", params={"roadblock": "laziness"}).status_code == 422


def test_each_practice_carries_its_method_evidence_and_warnings(client):
    for item in client.get("/practices").json():
        method = get_method(item["method"])
        assert item["method_title"] == method.title
        assert item["evidence_level"] == method.evidence_level.value
        assert item["contraindications"] == method.contraindications
        assert item["escalation_note"] == method.escalation_note


def test_a_practice_for_low_energy_shows_when_to_get_help(client):
    item = client.get("/practices/same_wake_time").json()
    assert item["escalation_note"]


def test_one_practice_and_a_missing_one(client):
    assert client.get("/practices/hard_stop").json()["title"] == "Set a hard stop"
    assert client.get("/practices/no_such_practice").status_code == 404
