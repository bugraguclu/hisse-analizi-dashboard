"""The second reader of the calendar: what it is told, what counts as an answer."""

from __future__ import annotations

import json
from datetime import date, datetime

import httpx
import pytest

from src.core import market_calendar as mc
from src.core.config import settings
from src.services import calendar_verifier as verifier
from src.services import market_calendar_service as service
from src.services.assistant import llm

DAY = date(2027, 3, 12)
TEXT = "12 mart 2027 cuma günü borsamız pay piyasasında seans yapılmayacaktır."
PUBLISHED = datetime(2027, 3, 10, 18, 30, tzinfo=mc.ISTANBUL_TZ)


@pytest.fixture
def provider(monkeypatch):
    """NVIDIA's endpoint; ``answers`` maps a model to its text or to an HTTP status."""
    answers: dict[str, str | int] = {}
    requests: list[dict] = []

    def handle(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        requests.append(body)
        answer = answers[body["model"]]
        if isinstance(answer, int):
            return httpx.Response(answer, text="Not found for account")
        chunk = json.dumps({"choices": [{"delta": {"content": answer}, "finish_reason": "stop"}]})
        return httpx.Response(200, text=f"data: {chunk}\n\ndata: [DONE]\n\n")

    def configured(model: str, *, timeout_seconds: float) -> llm.OpenAICompatibleChat:
        return llm.OpenAICompatibleChat(
            api_key="k", base_url="https://nim.test/v1", model=model, timeout_seconds=timeout_seconds,
            max_tokens=100, transport=httpx.MockTransport(handle), retry_delay=0, busy_delays=(0, 0))

    monkeypatch.setattr(verifier, "configured_model", configured)
    monkeypatch.setattr(settings, "market_calendar_verify_model", "big")
    monkeypatch.setattr(settings, "market_calendar_verify_fallback_model", "small")
    return answers, requests


def answer(*days: tuple[str, str]) -> str:
    return json.dumps({"days": [{"date": d, "status": s} for d, s in days]})


async def test_the_model_reads_the_text_without_seeing_our_result(provider):
    answers, requests = provider
    answers["big"] = answer(("2027-03-12", "closed"))
    reading = await verifier.read_days(TEXT, published_at=PUBLISHED)
    assert (reading.days, reading.model, reading.stand_in) == ({DAY: "closed"}, "big", False)
    sent = requests[0]["messages"][1]["content"]
    assert TEXT in sent and "2027-03-10 Çarşamba, saat 18:30" in sent and "2027-03-12" not in json.dumps(requests[0])
    assert requests[0]["response_format"]["type"] == "json_schema" and requests[0]["temperature"] == 0


async def test_the_fallback_answers_only_when_the_first_model_does_not(provider):
    answers, requests = provider
    answers.update(big=404, small=answer(("2027-03-12", "closed")))
    reading = await verifier.read_days(TEXT, published_at=PUBLISHED)
    assert reading.model == "small" and reading.stand_in
    answers["small"] = 404
    with pytest.raises(verifier.VerifierUnavailable):
        await verifier.read_days(TEXT, published_at=PUBLISHED)


@pytest.mark.parametrize("raw", [
    "", "Kapalı.", "[]", '{"days": [{"date": "12.03.2027", "status": "closed"}]}',
    answer(("2027-03-12", "tatil")), answer(("2027-03-12", "open"), ("2027-03-12", "closed")),
])
def test_an_unusable_answer_is_no_answer(raw):
    with pytest.raises(verifier.VerifierUnavailable):
        verifier.parse_answer(raw)


def test_a_day_in_two_holidays_counts_once_and_a_cut_text_is_never_sent():
    assert verifier.parse_answer(answer(("2023-04-23", "half"), ("2023-04-23", "closed"))) == {date(2023, 4, 23): "closed"}
    with pytest.raises(verifier.VerifierUnavailable):
        verifier.build_messages("x" * (verifier.MAX_TEXT_CHARS + 1), year=2027, published_at=None)


async def test_no_key_means_no_confirmation(monkeypatch):
    monkeypatch.setattr(settings, "llm_api_key", "")
    monkeypatch.setattr(settings, "nvidia_api_key", "")
    with pytest.raises(verifier.VerifierUnavailable, match="LLM_API_KEY"):
        await verifier.read_days(TEXT, published_at=PUBLISHED)


def test_closing_at_noon_is_no_contradiction_but_a_missed_day_is():
    state = service.CalendarState()
    closed = {date(2027, 3, 23): mc.CalendarDay("closed", "exchange_decision", "notice")}
    noon = datetime(2027, 3, 22, 12, 30, tzinfo=mc.ISTANBUL_TZ)
    proposal = service.Proposal("notice:1", closed, "", "", noon, noon)
    assert service._differences(state, proposal, {date(2027, 3, 22): "closed", date(2027, 3, 23): "closed"}) == []
    assert service._differences(state, proposal, {date(2027, 3, 23): "closed", date(2027, 3, 24): "closed"}) == [
        "24.03.2027: okunan açık, Nemotron kapalı"]


async def test_calendar_endpoint_lists_every_day_of_the_year():
    from httpx import ASGITransport, AsyncClient

    from src.api.app import app

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        body = (await client.get("/market/calendar", params={"year": 2027})).json()
        assert (await client.get("/market/calendar", params={"year": 2050})).status_code == 404
    assert len(body["days"]) == 365 and sum(body["counts"].values()) == 365
    # 261 weekdays, 11 of them closed, 2 half (8 March, 28 October).
    assert body["counts"] == {"full": 248, "half": 2, "closed": 11, "weekend": 104} and body["trading_days"] == 250
    assert body["days"][0]["name"] == "Yeni Yıl Tatili" and not body["days"][0]["trading"]
