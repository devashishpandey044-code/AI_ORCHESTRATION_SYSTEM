"""Put the written intake answers together for the model, and keep the user's words apart.

The model needs each question as well as its answer: "after 9pm" means nothing without
"When do you think most clearly?". But a quote must come from what the user wrote, never
from the question wording, so the user's own words are kept as a separate text for the
quote check to search.

Only free-text answers are used. Times and numbers become constraints by rule
(app/intake/convert.py) and never need a model.
"""

from dataclasses import dataclass

from app.intake import questions
from app.intake.questions import QuestionKind

# Long enough for every written question answered at length, short enough to keep one
# model call cheap. Beyond it the user is asked to shorten rather than being truncated.
MAX_CHARS = 8000

# Joins the answers in the text the quote check searches. A quote can never contain it,
# so no quote can match the end of one answer run together with the start of the next.
SEPARATOR = "\x00"


@dataclass(frozen=True)
class Composed:
    for_model: str  # each question, then the user's answer to it
    own_words: str  # the answers alone: every quote must be found in here
    keys: tuple[str, ...]  # which questions were included, in asking order


def compose(answers: dict[str, str]) -> Composed:
    """The written answers, in asking order, ready for the model and for the quote check."""
    pairs = [
        (question, answers[question.key].strip())
        for question in questions.QUESTIONS
        if question.kind is QuestionKind.TEXT and answers.get(question.key, "").strip()
    ]
    return Composed(
        for_model="\n\n".join(f"Question: {q.prompt}\nAnswer: {value}" for q, value in pairs),
        own_words=SEPARATOR.join(value for _, value in pairs),
        keys=tuple(q.key for q, _ in pairs),
    )
