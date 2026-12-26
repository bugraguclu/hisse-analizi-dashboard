"""Source upsert keeps operator-tuned columns on re-seed (ON CONFLICT SET clause)."""

from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects import postgresql

from src.db.repository import SourceRepository


class _CapturingSession:
    def __init__(self) -> None:
        self.stmt: Any = None

    async def execute(self, stmt: Any) -> Any:
        self.stmt = stmt

        class _Result:
            def scalar_one(self) -> None:
                return None

        return _Result()


def _set_clause(sql: str) -> str:
    return sql.split("DO UPDATE SET", 1)[1].split("RETURNING", 1)[0]


async def test_keep_existing_columns_are_insert_only() -> None:
    session = _CapturingSession()
    await SourceRepository(session).upsert(  # type: ignore[arg-type]
        code="kap", name="KAP Bildirimleri", poll_interval_seconds=300, keep_existing=("poll_interval_seconds",)
    )
    sql = str(session.stmt.compile(dialect=postgresql.dialect()))
    assert "poll_interval_seconds" in sql.split("ON CONFLICT", 1)[0]  # still inserted
    assert "poll_interval_seconds" not in _set_clause(sql)
    assert "name" in _set_clause(sql)


async def test_default_upsert_updates_every_column() -> None:
    session = _CapturingSession()
    await SourceRepository(session).upsert(code="kap", name="KAP", poll_interval_seconds=300)  # type: ignore[arg-type]
    assert "poll_interval_seconds" in _set_clause(str(session.stmt.compile(dialect=postgresql.dialect())))


async def test_reseeding_without_the_universe_sources_keeps_the_stored_companies(pg_factory, monkeypatch) -> None:
    from scripts import seed
    from src.db.models import Company

    async def unreachable() -> bool:
        return False

    async def nothing(*_args: Any) -> None:
        return None

    monkeypatch.setattr(seed, "async_session_factory", pg_factory)
    monkeypatch.setattr(seed, "dispose_engine", nothing)
    monkeypatch.setattr(seed, "seed_universe", unreachable)
    monkeypatch.setattr(seed, "apply_official_names", nothing)
    monkeypatch.setattr(seed, "fetch_bist100_companies", lambda: seed.FALLBACK_COMPANIES)

    await seed.seed()  # empty database: the fallback list is what the core loops poll
    async with pg_factory() as session:
        assert len(await seed.CompanyRepository(session).get_all()) == len(seed.FALLBACK_COMPANIES)
        thyao = await seed.CompanyRepository(session).get_by_ticker("THYAO")
        kozal = await seed.CompanyRepository(session).get_by_ticker("KOZAL")
        thyao.isin, kozal.is_active = "TRATHYAO91M5", False
        await session.commit()

    await seed.seed()
    async with pg_factory() as session:
        thyao = (await session.execute(select(Company).where(Company.ticker == "THYAO"))).scalar_one()
        kozal = (await session.execute(select(Company).where(Company.ticker == "KOZAL"))).scalar_one()
        assert (thyao.isin, kozal.is_active) == ("TRATHYAO91M5", False)
