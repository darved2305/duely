import pytest

from followup.agent.ask import About, Period, understand


@pytest.mark.parametrize(
    ("question", "about", "period"),
    [
        # The questions people ask most, including the ones suggested on the page. None may need a model.
        ("What should I focus on today?", About.WAITING, Period.ANY),
        ("How much will we collect this month?", About.EXPECTED, Period.THIS_MONTH),
        ("Which payments are due next week?", About.PROMISES, Period.NEXT_WEEK),
        ("Which disputes are open?", About.DISPUTES, Period.ANY),
        ("Has anyone broken a promise?", About.MISSED, Period.ANY),
        ("What changed since yesterday?", About.RECENT, Period.ANY),
        ("Who owes the most?", About.LARGEST, Period.ANY),
        ("Where does Trident Hardware Mart stand?", About.CUSTOMER, Period.ANY),
        ("What about INV-104?", About.INVOICE, Period.ANY),
        ("Mark INV-101 as paid", About.OTHER, Period.ANY),
    ],
)
async def test_the_usual_questions_need_no_model(question: str, about: About, period: Period) -> None:
    understood = await understand(question, [])
    assert understood
    assert (understood.about, understood.period) == (about, period)


async def test_anything_else_is_left_to_a_model() -> None:
    assert await understand("Is anybody unhappy with the coils?", []) is None
