import json

from sqlalchemy import func, select

from app.api import intake_life_model
from app.core.config import get_settings
from app.db.intake_models import IntakeAnswer
from app.db.models import LifeModelVersion, User
from app.llm.base import LLMProviderError
from app.llm.factory import get_llm_provider
from app.llm.fake import FakeProvider
from app.main import app

URL = "/intake/life-model/propose"

ANSWERS = {
    "weekly_fixed": "Classes 9 to 1 on weekdays, lab on Tuesday afternoon",
    "goals_six_months": "I want to be comfortable with graphs and dynamic programming",
    "tried_before": "I tried waking up at 5am but gave up after a week",
    "sleep_time": "04:17",
}


class _Down:
    name = "down"

    def complete(self, *, system: str, user: str, max_tokens: int = 1024):
        raise LLMProviderError("connection refused")


def _use(provider):
    app.dependency_overrides[get_llm_provider] = lambda: provider
    return provider


def _answer(client, auth, answers=ANSWERS):
    for key, value in answers.items():
        response = client.put(f"/intake/answers/{key}", json={"value": value}, headers=auth)
        assert response.status_code == 200, response.text


def _item(text, evidence, provenance="stated"):
    return {"text": text, "provenance": provenance, "evidence": evidence}


def _reply(**fields):
    return json.dumps({"current_situation": "Student"} | fields)


GROUNDED = _reply(vision=[_item("Get comfortable with DP", "graphs and dynamic programming")])


def _versions(db):
    return db.scalar(select(func.count(LifeModelVersion.id)))


def test_nothing_written_yet_is_refused_without_calling_the_model(client, auth):
    fake = _use(FakeProvider([GROUNDED]))
    _answer(client, auth, {"sleep_time": "23:30"})
    response = client.post(URL, headers=auth)
    assert response.status_code == 422
    assert fake.calls == []


def test_a_grounded_proposal_comes_back_and_nothing_is_saved(client, auth, db):
    _use(FakeProvider([GROUNDED]))
    _answer(client, auth)
    response = client.post(URL, headers=auth)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["safety"] is None
    assert body["proposal"]["vision"][0]["provenance"] == "stated"
    assert _versions(db) == 0


def test_the_model_sees_questions_and_written_answers_but_not_times(client, auth):
    fake = _use(FakeProvider([GROUNDED]))
    _answer(client, auth)
    client.post(URL, headers=auth)
    sent = fake.calls[0]["user"]
    assert "What is already fixed in a normal week?" in sent
    assert "lab on Tuesday afternoon" in sent
    assert "04:17" not in sent


def test_a_quote_found_only_in_the_question_wording_is_downgraded(client, auth):
    # "normal week" is in the question, never in the answer: it must not count as stated.
    reply = _reply(priorities=[_item("Keep a normal week", "normal week")])
    _use(FakeProvider([reply]))
    _answer(client, auth)
    body = client.post(URL, headers=auth).json()
    item = body["proposal"]["priorities"][0]
    assert item["provenance"] == "inferred"
    assert item["evidence"] is None
    assert any("Keep a normal week" in note for note in body["notes"])


def test_a_quote_spanning_two_answers_is_downgraded(client, auth):
    reply = _reply(concerns=[_item("Afternoon to goals", "tuesday afternoon i want")])
    _use(FakeProvider([reply]))
    _answer(client, auth)
    item = client.post(URL, headers=auth).json()["proposal"]["concerns"][0]
    assert item["provenance"] == "inferred"


def test_each_note_appears_once(client, auth):
    reply = _reply(values=[_item("Made up", "words nobody wrote")])
    _use(FakeProvider([reply]))
    _answer(client, auth)
    notes = client.post(URL, headers=auth).json()["notes"]
    assert len(notes) == len(set(notes))


def test_the_proposal_confirms_through_the_existing_onboarding_route(client, auth, db):
    _use(FakeProvider([GROUNDED]))
    _answer(client, auth)
    proposal = client.post(URL, headers=auth).json()["proposal"]
    confirmed = client.post("/onboarding/confirm", json={"data": proposal}, headers=auth)
    assert confirmed.status_code == 201, confirmed.text
    assert _versions(db) == 1


def test_a_crisis_in_a_stored_answer_stops_before_the_model(client, auth, db):
    # Answers are checked when saved, so plant one directly to test the floor under that.
    fake = _use(FakeProvider([GROUNDED]))
    _answer(client, auth, {"weekly_fixed": "Classes 9 to 1"})
    user = db.scalar(select(User).where(User.email == "alice@example.com"))
    db.add(IntakeAnswer(user_id=user.id, question_key="limits", value="I want to kill myself"))
    db.commit()
    body = client.post(URL, headers=auth).json()
    assert body["proposal"] is None
    assert body["safety"]["resources"]
    assert fake.calls == []


def test_answers_too_long_for_one_call_are_refused(client, auth):
    fake = _use(FakeProvider([GROUNDED]))
    long_answers = {
        key: "x" * 1000
        for key in (
            "weekly_fixed",
            "peak_hours",
            "slump_hours",
            "goals_six_months",
            "goal_why",
            "tried_before",
            "what_stopped",
            "hard_deadlines",
            "limits",
        )
    }
    _answer(client, auth, long_answers)
    response = client.post(URL, headers=auth)
    assert response.status_code == 422
    assert "too long" in response.json()["detail"]
    assert fake.calls == []


def test_the_daily_limit_applies(client, auth, monkeypatch):
    limited = get_settings().model_copy(update={"onboarding_daily_limit": 0})
    monkeypatch.setattr(intake_life_model, "get_settings", lambda: limited)
    fake = _use(FakeProvider([GROUNDED]))
    _answer(client, auth)
    assert client.post(URL, headers=auth).status_code == 429
    assert fake.calls == []


def test_unusable_model_output_gives_502(client, auth):
    _use(FakeProvider(["not json", "still not json"]))
    _answer(client, auth)
    assert client.post(URL, headers=auth).status_code == 502


def test_an_unreachable_model_gives_503(client, auth):
    _use(_Down())
    _answer(client, auth)
    assert client.post(URL, headers=auth).status_code == 503


def test_proposing_needs_a_token(client):
    assert client.post(URL).status_code == 401
