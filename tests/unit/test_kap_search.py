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
    assert terms.terms == ("pay", "geri", "alim")  # "alımı" loses its ending
    assert terms.tsquery == "pay:* & geri:* & alim:*"


def test_any_match_joins_with_or_and_short_terms_match_exactly():
    terms = kap_search.build_terms("ihale ya da SPK onayı", "any")
    assert terms is not None
    assert terms.terms == ("ihal", "spk", "onay")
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


@pytest.mark.parametrize(
    ("word", "expected"),
    [
        ("imzalandı", "imzalan"), ("imzalanması", "imzalan"), ("alınmıştır", "alin"), ("anlaşmaları", "anlas"),
        ("onayı", "onay"), ("yönetiminde", "yonetimi"), ("yatırımı", "yatirim"),
        ("geri", "geri"), ("dava", "dava"), ("bedelsiz", "bedelsiz"), ("2026", "2026"), ("ab12", "ab12"),
        ("satışı", "satis"), ("sanayi", "sanay"), ("tavanı", "tavan"), ("hisseleri", "hisse"), ("ihalesi", "ihale"),
        # a stem that starts "ilişkin"/"ilgili" would match almost every disclosure
        ("ilişkisi", "iliskisi"),
    ],
)  # fmt: skip
def test_stem_drops_common_endings_but_keeps_a_usable_prefix(word, expected):
    assert kap_search.stem(fold_turkish(word)) == expected


def test_inflected_query_words_reach_other_forms_and_common_verbs_are_dropped():
    assert kap_search.build_terms("sözleşme imzalandı").tsquery == "sozles:* & imzalan:*"
    assert kap_search.build_terms("Kim sipariş aldı?").terms == ("siparis",)
    assert kap_search.build_terms("hangi şirket açıkladı") is None
    assert kap_search.build_terms("şirketin aldığı ihale").terms == ("ihal",)
    assert kap_search.build_terms("hisseleri geri alım").terms == ("geri", "alim")  # "hisse" stays a stop word
    assert kap_search.build_terms("faaliyet alanı").terms == ("faaliyet", "alan")  # the noun "alan" is kept


def test_terms_ending_in_lik_match_both_the_hard_and_the_softened_form():
    assert kap_search.build_terms("bağlı ortaklık").tsquery == "bagl:* & ortakli:*"
    assert kap_search.build_terms("ortaklığı ortaklık").terms == ("ortakli",)
    assert kap_search.build_terms("yönetim değişikliği").terms == ("yonetim", "degisikli")
    assert kap_search.build_terms("çelik").terms == ("celik",)  # too short to lose a letter


def test_passages_return_separate_pieces_around_each_hit_in_order():
    body = "Giriş metni. " + "a " * 400 + "Pay başına fiyat 42,10 TL. " + "b " * 400 + "Toplam adet 808.147. " + "c " * 400
    pieces = kap_search.passages(body, ("fiyat", "adet"), width=120)
    assert len(pieces) == 2
    assert "fiyat 42,10 TL" in pieces[0] and "adet 808.147" in pieces[1]
    assert kap_search.passages(body, ("yok",)) == [] and kap_search.passages(None, ("fiyat",)) == []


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
        hits = (await kap_search.search_disclosures(session, kap_search.build_terms("GERI ALIM"), **WINDOW)).hits
    assert [hit.event.event_url for hit in hits] == [kap_url(1)]  # 2025 one is outside the window
    assert sorted(hits[0].event.tickers) == ["PGSUS", "THYAO"]
    assert hits[0].snippet is not None and "geri alım programı" in hits[0].snippet

    async with pg_factory() as session:
        hits = (await kap_search.search_disclosures(session, kap_search.build_terms("ihale"), **WINDOW)).hits
    assert [hit.event.event_url for hit in hits] == [kap_url(2)]  # "İHALESİ" in the KAP summary
    assert hits[0].snippet == "Savunma sanayii İHALESİ sonuçlandı"


async def test_search_filters_by_ticker_and_orders(pg_factory):
    await _seed(pg_factory)
    async with pg_factory() as session:
        search = kap_search.search_disclosures
        only_pgsus = (await search(session, kap_search.build_terms("geri"), tickers=["PGSUS"], **WINDOW)).hits
        asels = (await search(session, kap_search.build_terms("geri"), tickers=["ASELS"], **WINDOW)).hits
        newest = (await search(session, kap_search.build_terms("ihale alim", "any"), sort="newest", **WINDOW)).hits
    assert [hit.event.event_url for hit in only_pgsus] == [kap_url(1)]
    assert asels == []
    assert [hit.event.event_url for hit in newest] == [kap_url(2), kap_url(1)]


async def test_dotted_amounts_match(pg_factory):
    async with pg_factory() as session:
        source = await kap_source(session)
        company = await add_company(session, "KCHOL")
        await add_event(session, source, company, url=kap_url(7), published_at=PUB, body_text="Toplam tutar 1.250.000,50 TL")
        await session.commit()
        hits = (await kap_search.search_disclosures(session, kap_search.build_terms("1.250.000"), **WINDOW)).hits
    assert [hit.event.event_url for hit in hits] == [kap_url(7)]
    assert "1.250.000,50 TL" in hits[0].snippet


async def test_search_tsv_follows_every_text_write(pg_factory):
    await _seed(pg_factory)
    async with pg_factory() as session:
        await session.execute(update(NormalizedEvent).where(NormalizedEvent.event_url == kap_url(2)).values(body_text="Temettü dağıtımı"))
        await session.commit()
        hits = (await kap_search.search_disclosures(session, kap_search.build_terms("temettu"), **WINDOW)).hits
        assert [hit.event.event_url for hit in hits] == [kap_url(2)]
        stored = (await session.execute(select(NormalizedEvent.search_tsv).where(NormalizedEvent.event_url == kap_url(2)))).scalar_one()
    assert "'temettu':" in stored and "'ihalesi':" in stored


async def test_inflected_query_finds_other_forms_in_the_text(pg_factory):
    async with pg_factory() as session:
        source = await kap_source(session)
        asels = await add_company(session, "ASELS")
        await add_event(session, source, asels, url=kap_url(8), published_at=PUB,
                        body_text="Yurt dışı müşteri ile sözleşmenin imzalanması sonucu 50 milyon USD tutarında iş alınmıştır.")
        await session.commit()
        hits = (await kap_search.search_disclosures(session, kap_search.build_terms("sözleşme imzalandı"), **WINDOW)).hits
    assert [hit.event.event_url for hit in hits] == [kap_url(8)]


async def test_softened_consonants_match_in_the_text(pg_factory):
    async with pg_factory() as session:
        source = await kap_source(session)
        asels = await add_company(session, "ASELS")
        await add_event(session, source, asels, url=kap_url(9), published_at=PUB,
                        body_text="Bağlı ortaklığımızın yönetiminde değişiklik yapılmıştır.")
        await session.commit()
        for query in ("bağlı ortaklık", "yönetim değişikliği"):
            hits = (await kap_search.search_disclosures(session, kap_search.build_terms(query), **WINDOW)).hits
            assert [hit.event.event_url for hit in hits] == [kap_url(9)], query
            assert hits[0].snippet is not None


async def _seed_many(factory):
    """GARAN files five buyback notices, four other companies one each, and one SPK list
    names twelve companies."""
    async with factory() as session:
        source = await kap_source(session)
        companies = {t: await add_company(session, t) for t in ["GARAN", "THYAO", "PGSUS", "ASELS", "EKGYO", *[f"X{i:03d}" for i in range(8)]]}
        for day in range(5):
            await add_event(session, source, companies["GARAN"], url=kap_url(100 + day), published_at=PUB.replace(day=10 + day),
                            title="Pay Geri Alımı Bildirimi", body_text="Pay geri alım programı kapsamında işlem yapılmıştır.")
        for n, ticker in enumerate(["THYAO", "PGSUS", "ASELS", "EKGYO"]):
            await add_event(session, source, companies[ticker], url=kap_url(200 + n), published_at=PUB,
                            title="Pay Geri Alımı", body_text="Şirketimiz pay geri alım işlemi gerçekleştirmiştir.")
        for ticker in ["GARAN", "THYAO", "PGSUS", "ASELS", *[f"X{i:03d}" for i in range(8)]]:
            await add_event(session, source, companies[ticker], url=kap_url(300), published_at=PUB,
                            title="SPK Bülteni", body_text="İşlem yasağı ve geri alım duyurusu kapsamındaki şirketler listesi.")
        await session.commit()


async def test_results_are_grouped_by_company_and_market_wide_notices_kept_apart(pg_factory):
    await _seed_many(pg_factory)
    async with pg_factory() as session:
        found = await kap_search.search_disclosures(session, kap_search.build_terms("geri alım"), limit=4, **WINDOW)
    tickers = [hit.event.ticker for hit in found.hits]
    assert len(tickers) == 4 and tickers.count("GARAN") <= 2
    assert [hit.event.event_url for hit in found.market_wide] == [kap_url(300)]
    assert found.total == 9 and found.companies == 5 and found.market_wide_total == 1
    shown = set(tickers)
    assert sum(found.more_by_ticker.values()) + sum(found.other_companies.values()) == 9 - 4
    assert set(found.other_companies) == {"GARAN", "THYAO", "PGSUS", "ASELS", "EKGYO"} - shown

    async with pg_factory() as session:  # one company asked: its own filings fill the list
        garan = await kap_search.search_disclosures(
            session, kap_search.build_terms("geri alım"), tickers=["GARAN"], per_company=20, **WINDOW
        )
    assert len(garan.hits) == 5 and [hit.event.event_url for hit in garan.market_wide] == [kap_url(300)]


async def test_company_counts_cover_every_match_however_many_one_company_files(pg_factory):
    async with pg_factory() as session:
        source = await kap_source(session)
        busy = [await add_company(session, t) for t in ("AAAAA", "BBBBB", "CCCCC")]
        quiet = [await add_company(session, f"Q{i:03d}") for i in range(30)]
        for company in busy:  # many identical, newer filings
            for n in range(60):
                await add_event(session, source, company, url=kap_url(f"{company.ticker}{n}"), published_at=PUB,
                                title="Geri Alım", body_text="Pay geri alım işlemi.")
        for n, company in enumerate(quiet):
            await add_event(session, source, company, url=kap_url(f"q{n}"), published_at=PUB.replace(day=1),
                            title="Geri Alım", body_text="Pay geri alım işlemi.")
        await session.commit()
        found = await kap_search.search_disclosures(session, kap_search.build_terms("geri alım"), limit=10, **WINDOW)
    assert found.total == 210 and found.companies == 33
    assert sum(1 for hit in found.hits if hit.event.ticker == "AAAAA") <= 2
    assert len(found.other_companies) == 33 - len({hit.event.ticker for hit in found.hits})


async def test_companies_matching_only_inside_long_texts_are_counted_not_listed(pg_factory):
    async with pg_factory() as session:
        source = await kap_source(session)
        for n, ticker in enumerate(("AAAAA", "BBBBB", "CCCCC")):
            company = await add_company(session, ticker)
            title = "İhale Sonucu" if ticker == "AAAAA" else "Faaliyet Raporu"
            await add_event(session, source, company, url=kap_url(f"r{n}"), published_at=PUB, title=title,
                            body_text="Dönem içinde bir ihale süreci yürütülmüştür.")
        await session.commit()
        found = await kap_search.search_disclosures(session, kap_search.build_terms("ihale"), limit=1, **WINDOW)
    assert [hit.event.ticker for hit in found.hits] == ["AAAAA"]  # the headline match ranks first
    assert found.other_companies == {} and found.other_text_only == 2 and found.companies == 3

    ctx = tools.ToolContext(registry=CitationRegistry(), session_factory=pg_factory, today=date(2026, 12, 7))
    result = await tools.run_tool("search_kap", json.dumps({"query": "ihale", "limit": 1}), ctx)
    assert result["other_text_only_companies"] == 2 and "other_matching_companies" not in result


async def test_search_kap_tool_drops_rows_into_the_counts_instead_of_losing_companies(pg_factory):
    async with pg_factory() as session:
        source = await kap_source(session)
        for i in range(30):
            company = await add_company(session, f"L{i:03d}")
            await add_event(session, source, company, url=kap_url(f"l{i}"), published_at=PUB, title="Uzun başlık " * 20,
                            excerpt="Pay geri alım özeti " + "özet " * 100, body_text=("Pay geri alım işlemi ayrıntıları " * 30))
        await session.commit()
    ctx = tools.ToolContext(registry=CitationRegistry(), session_factory=pg_factory, today=date(2026, 12, 7))
    result = await tools.run_tool("search_kap", json.dumps({"query": "geri alım", "limit": 20}), ctx)
    assert "omitted_rows" not in result and len(tools.serialize_result(result)) <= tools.MAX_RESULT_CHARS
    others = result["other_matching_companies"]
    assert result["count"] + len(others["matches"]) == 30 and isinstance(others["source"], int)


async def test_search_kap_tool_lists_market_wide_notices_without_their_companies(pg_factory):
    await _seed_many(pg_factory)
    ctx = tools.ToolContext(registry=CitationRegistry(), session_factory=pg_factory, today=date(2026, 12, 7))
    result = await tools.run_tool("search_kap", json.dumps({"query": "geri alım", "limit": 3}), ctx)
    assert result["matched_disclosures"] == 9 and result["matched_companies"] == 5
    assert all(row["tickers"] and "scope" not in row for row in result["disclosures"])
    [notice] = result["market_wide_notices"]
    assert notice["tickers"] == [] and "12 şirketi" in notice["scope"]
    assert len(result["disclosures"]) + sum(result.get("other_matching_companies", {}).get("matches", {}).values()) + sum(
        result.get("more_matches_per_company", {}).values()
    ) == 9

    asked = await tools.run_tool("search_kap", json.dumps({"query": "geri alım", "tickers": ["THYAO"]}), ctx)
    assert asked["market_wide_notices"][0]["tickers"] == ["THYAO"]


async def test_read_kap_disclosure_returns_the_full_text_or_focused_passages(pg_factory):
    long_body = "Giriş. " + "x " * 3000 + "Ortalama fiyat 42,10 TL, toplam 808.147 adet pay alınmıştır. " + "y " * 3000
    async with pg_factory() as session:
        source = await kap_source(session)
        ekgyo = await add_company(session, "EKGYO")
        await add_event(session, source, ekgyo, url=kap_url(50), published_at=PUB, title="Geri Alım",
                        body_text="Kısa metin: 1.000 adet pay [1] geri alındı.")
        await add_event(session, source, ekgyo, url=kap_url(51), published_at=PUB, title="Geri Alım", body_text=long_body)
        await add_event(session, source, ekgyo, url=kap_url(52), published_at=PUB, title="Geri Alım", excerpt="Sadece özet")
        await session.commit()
    ctx = tools.ToolContext(registry=CitationRegistry(), session_factory=pg_factory, today=date(2026, 12, 7))
    found = await tools.run_tool("search_kap", json.dumps({"query": "geri alım", "tickers": ["EKGYO"]}), ctx)
    source_of = {item.url: item.id for item in ctx.registry.items}

    short = await tools.run_tool("read_kap_disclosure", json.dumps({"source": source_of[kap_url(50)]}), ctx)
    assert short["completeness"] == "tam metin" and short["source"] == source_of[kap_url(50)]
    assert "1.000 adet pay (1) geri alındı" in short["text_data"]  # brackets cannot fake citations

    long_source = source_of[kap_url(51)]
    focused = await tools.run_tool("read_kap_disclosure", json.dumps({"source": long_source, "focus": "fiyat adet"}), ctx)
    assert "fiyat 42,10 TL" in focused["passages_data"][0] and "text_data" not in focused
    head = await tools.run_tool("read_kap_disclosure", json.dumps({"source": long_source}), ctx)
    assert len(head["text_data"]) <= tools.READ_MAX_CHARS + 2 and "part=2" in head["completeness"]
    parts = [
        (await tools.run_tool("read_kap_disclosure", json.dumps({"source": long_source, "part": n}), ctx))
        for n in (1, 2, 3, 4)
    ]
    assert any("fiyat 42,10 TL" in part["text_data"] for part in parts) and "son parçası" in parts[-1]["completeness"]
    missing = await tools.run_tool("read_kap_disclosure", json.dumps({"source": long_source, "focus": "kripto"}), ctx)
    assert "geçmiyor" in missing["completeness"] and "text_data" in missing
    for result in (short, focused, head, *parts, missing):
        assert len(tools.serialize_result(result)) <= tools.MAX_RESULT_CHARS and "omitted_rows" not in result

    summary_only = await tools.run_tool("read_kap_disclosure", json.dumps({"source": source_of[kap_url(52)]}), ctx)
    assert summary_only["text_data"] == "Sadece özet" and "henüz" in summary_only["completeness"]

    page = ctx.registry.add("Sayfa", "/events", "page")
    assert "KAP bildirimi değil" in (await tools.run_tool("read_kap_disclosure", json.dumps({"source": page}), ctx))["error"]
    assert "KAP bildirimi değil" in (await tools.run_tool("read_kap_disclosure", json.dumps({"source": 999}), ctx))["error"]
    assert found["count"] == 3


async def test_read_kap_disclosure_does_not_spell_out_a_market_wide_company_list(pg_factory):
    await _seed_many(pg_factory)
    async with pg_factory() as session:
        await session.execute(
            update(NormalizedEvent)
            .where(NormalizedEvent.event_url == kap_url(300))
            .values(body_text="İlgili Şirketler: GARAN, THYAO, PGSUS, ASELS, X000, X001\n\nİşlem yasağı geri alım duyurusu.")
        )
        await session.commit()
    ctx = tools.ToolContext(registry=CitationRegistry(), session_factory=pg_factory, today=date(2026, 12, 7))
    await tools.run_tool("search_kap", json.dumps({"query": "geri alım"}), ctx)
    source_of = {item.url: item.id for item in ctx.registry.items}
    read = await tools.run_tool("read_kap_disclosure", json.dumps({"source": source_of[kap_url(300)]}), ctx)
    assert "12 şirketi" in read["scope"] and "THYAO" not in read["text_data"]
    assert read["text_data"].startswith("İlgili Şirketler: 12 şirket") and "İşlem yasağı" in read["text_data"]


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


@pytest.mark.parametrize("name", ["search_kap", "read_kap_disclosure"])
def test_tool_is_registered_with_a_spec_and_label(name):
    assert name in tools.TOOLS and name in tools.TOOL_LABELS
    assert any(spec["function"]["name"] == name for spec in tools.TOOL_SPECS)
