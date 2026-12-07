"""Full-text search over KAP disclosure texts: query building, snippets, the PostgreSQL
search (generated ``search_tsv`` + ``fold_tr``) and the assistant's ``search_kap`` tool."""

from __future__ import annotations

import json
from datetime import date, datetime, timezone

import pytest
from sqlalchemy import select, text, update

from src.db.models import NormalizedEvent
from src.services import kap_search
from src.services.assistant import tools
from src.services.assistant.citations import CitationRegistry
from src.services.event_service import fold_turkish
from tests.unit.kap_event_fixtures import add_company, add_event, kap_source, kap_url

# ---------------------------------------------------------------------------
# Query terms
# ---------------------------------------------------------------------------


def test_terms_are_folded_and_matched_as_prefixes():
    terms = kap_search.build_terms("Pay GERİ Alımı")
    assert terms is not None
    assert terms.terms == ("pay", "geri", "alimi")
    assert terms.tsquery == "pay:* & geri:* & alimi:*"


def test_any_match_joins_with_or_and_short_terms_match_exactly():
    terms = kap_search.build_terms("ihale ya da SPK onayı", "any")
    assert terms is not None
    assert terms.terms == ("ihale", "spk", "onayi")
    assert kap_search.build_terms("AŞ iş", "any").tsquery == "as | is"  # 2 letters: exact


def test_stop_words_operators_and_duplicates_are_dropped():
    terms = kap_search.build_terms("ve & | ! ( geri ) 'alım' geri :* ile")
    assert terms is not None
    assert terms.tsquery == "geri:* & alim:*"
    assert kap_search.build_terms("ve ile bu") is None
    assert kap_search.build_terms("&&& !!") is None
    assert kap_search.build_terms("") is None


def test_numbers_are_kept_and_terms_are_capped():
    assert kap_search.build_terms("2026 yılı").terms == ("2026", "yili")
    # Dotted amounts stay one token, as PostgreSQL indexes them.
    assert kap_search.build_terms("1.250.000,50 TL").tsquery == "1.250.000:* & 50 & tl"
    assert kap_search.build_terms("su").tsquery == "su"  # "şu" is not a stop word: "su" is water
    assert len(kap_search.build_terms(" ".join(f"kelime{i}" for i in range(20))).terms) == kap_search.MAX_TERMS


# ---------------------------------------------------------------------------
# Snippets
# ---------------------------------------------------------------------------


def test_snippet_finds_the_folded_term_and_returns_the_original_spelling():
    body = "Yönetim kurulumuz bugün toplandı. Şirketimiz PAY GERİ ALIM programı kapsamında 808.147 adet pay aldı."
    piece = kap_search.snippet(body, ("geri", "alim"), width=60)
    assert piece is not None
    assert "PAY GERİ ALIM" in piece
    assert piece.startswith("…")


def test_snippet_handles_dotted_capital_i_and_combining_dots():
    body = "İ" * 3 + " i̇hale ilanı: İHALE sonucu"
    assert kap_search.snippet(body, ("ihale",), width=200) == body.replace("  ", " ")
    piece = kap_search.snippet("x" * 500 + " İHALE sonucu " + "y" * 500, ("ihale",), width=80)
    assert piece is not None and "İHALE sonucu" in piece and piece.startswith("…") and piece.endswith("…")


def test_snippet_matches_short_terms_as_whole_words_like_sql():
    assert kap_search.snippet("suyun arıtılması", ("su",)) is None
    assert kap_search.snippet("içme su tesisi", ("su",)) == "içme su tesisi"


def test_snippet_matches_word_starts_only():
    assert kap_search.snippet("tahsilat yapıldı", ("sil",)) is None
    assert kap_search.snippet(None, ("geri",)) is None
    assert kap_search.snippet("metin", ()) is None


# ---------------------------------------------------------------------------
# PostgreSQL
# ---------------------------------------------------------------------------

PUB = datetime(2026, 11, 20, 9, 0, tzinfo=timezone.utc)
WINDOW = {"since": datetime(2026, 1, 1, tzinfo=timezone.utc), "until": datetime(2026, 12, 31, tzinfo=timezone.utc)}


async def _seed(factory):
    async with factory() as session:
        source = await kap_source(session)
        thyao, pgsus, asels = [await add_company(session, t) for t in ("THYAO", "PGSUS", "ASELS")]
        # One disclosure concerning two companies (two rows, same URL).
        await add_event(session, source, thyao, url=kap_url(1), published_at=PUB, title="Pay Alım Satım Bildirimi",
                        body_text="Şirketimiz geri alım programı kapsamında 100.000 adet pay geri almıştır.")
        await add_event(session, source, pgsus, url=kap_url(1), published_at=PUB, title="Pay Alım Satım Bildirimi",
                        body_text="Şirketimiz geri alım programı kapsamında 100.000 adet pay geri almıştır.")
        await add_event(session, source, asels, url=kap_url(2), published_at=datetime(2026, 11, 25, tzinfo=timezone.utc),
                        title="Yeni İş İlişkisi", excerpt="Savunma sanayii İHALESİ sonuçlandı")
        await add_event(session, source, asels, url=kap_url(3), published_at=datetime(2025, 3, 1, tzinfo=timezone.utc),
                        title="Özel Durum Açıklaması", body_text="geri alım (eski)")
        await session.commit()


async def test_sql_fold_matches_python_fold(pg_factory):
    sample = "İSTANBUL Iğdır ŞİRKETİ çğıöşü ÇĞIÖŞÜ âîû i̇hale"
    async with pg_factory() as session:
        folded = (await session.execute(text("SELECT fold_tr(:t)"), {"t": sample})).scalar_one()
    assert folded == fold_turkish(sample)


async def test_search_matches_suffixes_case_and_diacritics_one_hit_per_disclosure(pg_factory):
    await _seed(pg_factory)
    async with pg_factory() as session:
        hits = await kap_search.search_disclosures(session, kap_search.build_terms("GERI ALIM"), **WINDOW)
    assert [hit.event.event_url for hit in hits] == [kap_url(1)]  # 2025 one is outside the window
    assert sorted(hits[0].event.tickers) == ["PGSUS", "THYAO"]
    assert hits[0].snippet is not None and "geri alım programı" in hits[0].snippet

    async with pg_factory() as session:
        hits = await kap_search.search_disclosures(session, kap_search.build_terms("ihale"), **WINDOW)
    assert [hit.event.event_url for hit in hits] == [kap_url(2)]  # "İHALESİ" in the KAP summary
    assert hits[0].snippet == "Savunma sanayii İHALESİ sonuçlandı"


async def test_search_filters_by_ticker_and_orders(pg_factory):
    await _seed(pg_factory)
    async with pg_factory() as session:
        only_pgsus = await kap_search.search_disclosures(session, kap_search.build_terms("geri"), tickers=["PGSUS"], **WINDOW)
        asels = await kap_search.search_disclosures(session, kap_search.build_terms("geri"), tickers=["ASELS"], **WINDOW)
        newest = await kap_search.search_disclosures(
            session, kap_search.build_terms("ihale alim", "any"), sort="newest", **WINDOW
        )
    assert [hit.event.event_url for hit in only_pgsus] == [kap_url(1)]
    assert asels == []
    assert [hit.event.event_url for hit in newest] == [kap_url(2), kap_url(1)]


async def test_dotted_amounts_match(pg_factory):
    async with pg_factory() as session:
        source = await kap_source(session)
        company = await add_company(session, "KCHOL")
        await add_event(session, source, company, url=kap_url(7), published_at=PUB, body_text="Toplam tutar 1.250.000,50 TL")
        await session.commit()
        hits = await kap_search.search_disclosures(session, kap_search.build_terms("1.250.000"), **WINDOW)
    assert [hit.event.event_url for hit in hits] == [kap_url(7)]
    assert "1.250.000,50 TL" in hits[0].snippet


async def test_search_tsv_follows_every_text_write(pg_factory):
    await _seed(pg_factory)
    async with pg_factory() as session:
        await session.execute(update(NormalizedEvent).where(NormalizedEvent.event_url == kap_url(2)).values(body_text="Temettü dağıtımı"))
        await session.commit()
        hits = await kap_search.search_disclosures(session, kap_search.build_terms("temettu"), **WINDOW)
        assert [hit.event.event_url for hit in hits] == [kap_url(2)]
        stored = (await session.execute(select(NormalizedEvent.search_tsv).where(NormalizedEvent.event_url == kap_url(2)))).scalar_one()
    assert "'temettu':" in stored and "'ihalesi':" in stored


async def test_search_kap_tool_cites_each_disclosure_and_marks_text_untrusted(pg_factory):
    await _seed(pg_factory)
    ctx = tools.ToolContext(registry=CitationRegistry(), session_factory=pg_factory, today=date(2026, 12, 7))
    result = await tools.run_tool("search_kap", json.dumps({"query": "geri alım", "since": "2026-06-01"}), ctx)
    assert result["count"] == 1 and result["query_terms"] == ["geri", "alim"]
    row = result["disclosures"][0]
    assert sorted(row["tickers"]) == ["PGSUS", "THYAO"]
    assert isinstance(row["source"], int) and "geri alım programı" in row["excerpt_data"]
    assert any(source.url == kap_url(1) for source in ctx.registry.items)

    empty = await tools.run_tool("search_kap", json.dumps({"query": "ve ile"}), ctx)
    assert "anlamlı kelime yok" in empty["error"]


async def test_search_kap_tool_reports_an_unreachable_database():
    class Down:
        async def __aenter__(self):
            raise OSError("down")

        async def __aexit__(self, *exc):
            return False

    ctx = tools.ToolContext(registry=CitationRegistry(), session_factory=lambda: Down(), today=date(2026, 12, 7))
    result = await tools.run_tool("search_kap", json.dumps({"query": "ihale"}), ctx)
    assert result == {"error": "KAP bildirim veritabanına şu an ulaşılamıyor."}


@pytest.mark.parametrize("name", ["search_kap"])
def test_tool_is_registered_with_a_spec_and_label(name):
    assert name in tools.TOOLS and name in tools.TOOL_LABELS
    assert any(spec["function"]["name"] == name for spec in tools.TOOL_SPECS)
