"""A failed search must not write what the visitor typed into the server log."""

import logging

from structlog.testing import capture_logs

from src.adapters import search_adapter


async def test_failed_search_logs_no_query(monkeypatch, caplog):
    def fail(*_args, **_kwargs):
        logging.getLogger("borsapy._providers.tradingview_search").error("GET https://x.test/?text=ahmet+yilmaz: 503")
        raise RuntimeError("503 for https://x.test/?text=ahmet+yilmaz")

    monkeypatch.setattr(search_adapter, "run_sync", fail)
    with capture_logs() as logs:
        result = await search_adapter.search_symbol("ahmet yilmaz")
    assert result["results"] == [] and result["error"]
    assert any(entry["event"] == "search_error" for entry in logs)
    assert "yilmaz" not in str(logs) + caplog.text
