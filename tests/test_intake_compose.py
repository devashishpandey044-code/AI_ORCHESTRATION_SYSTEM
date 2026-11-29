from app.intake.compose import SEPARATOR, compose


def test_only_written_answers_are_included_in_asking_order():
    answers = {
        "biggest_obstacle": "I lose evenings to my phone",
        "sleep_time": "23:30",
        "weekly_fixed": "Classes 9 to 1",
        "focus_minutes_per_day": "120",
        "sleep_quality": "poor",
    }
    composed = compose(answers)
    assert composed.keys == ("weekly_fixed", "biggest_obstacle")
    assert "23:30" not in composed.for_model
    assert "120" not in composed.for_model
    assert "poor" not in composed.for_model


def test_the_model_sees_each_question_with_its_answer():
    composed = compose({"peak_hours": "after 9pm"})
    assert "When in the day do you think most clearly?" in composed.for_model
    assert "after 9pm" in composed.for_model


def test_the_users_own_words_hold_no_question_wording():
    composed = compose({"weekly_fixed": "Classes 9 to 1"})
    assert composed.own_words == "Classes 9 to 1"
    assert "normal week" not in composed.own_words


def test_answers_are_kept_apart_so_no_quote_can_span_two():
    composed = compose({"weekly_fixed": "Classes 9 to 1", "peak_hours": "after 9pm"})
    assert composed.own_words == f"Classes 9 to 1{SEPARATOR}after 9pm"
    assert "1 after" not in " ".join(composed.own_words.split())


def test_blank_and_missing_answers_are_left_out():
    composed = compose({"weekly_fixed": "   ", "goal_why": ""})
    assert composed.keys == ()
    assert composed.for_model == ""
    assert composed.own_words == ""


def test_answers_are_stripped():
    assert compose({"peak_hours": "  after 9pm  "}).own_words == "after 9pm"
