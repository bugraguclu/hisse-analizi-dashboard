import re
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_serializer, field_validator

from src.core.enums import EventType, NotificationStatus, OutboxStatus, PriceInterval, Severity
from src.core.version import get_version

# Sources that the polling worker knows how to run.
PollSourceCode = Literal["kap", "price", "financials"]
StatementType = Literal["balance_sheet", "income_stmt", "cash_flow"]

_EMAIL_RE = re.compile(
    r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@"
    r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$"
)
_TICKER_RE = re.compile(r"^[A-Z0-9]{1,10}$")
_SOURCE_CODE_RE = re.compile(r"^[a-z0-9_]{1,50}$")


def mask_email(email: str) -> str:
    """``test@example.com`` -> ``t***@example.com`` (public endpoints must not leak PII)."""
    local, sep, domain = email.partition("@")
    if not sep:
        return "***"
    return f"{local[:1]}***@{domain}"


class CompanyOut(BaseModel):
    id: UUID
    ticker: str
    legal_name: str
    display_name: str
    isin: str | None = None
    exchange: str | None = None
    is_active: bool
    # --- reference data (data platform, additive) ---
    tracking_tier: str | None = None  # "core" (BIST 100, polled per company) | "universe"
    listing_status: str | None = None  # "listed" | "suspended" | "delisted"
    security_type: str | None = None  # "stock" | "closed_end_fund"
    sector: str | None = None  # KAP sector
    industry: str | None = None  # TradingView industry (tr)
    market_segment: str | None = None  # KAP "pazar" (YILDIZ PAZAR, ANA PAZAR, ...)
    website: str | None = None
    kap_member_oid: str | None = None
    free_float_pct: float | None = None  # % (KAP/MKK for core companies, TradingView otherwise)
    foreign_ratio_pct: float | None = None  # % (İş Yatırım)
    last_seen_at: datetime | None = None
    reference_updated_at: datetime | None = None
    model_config = {"from_attributes": True}


class SourceOut(BaseModel):
    id: UUID
    code: str
    name: str
    base_url: str | None = None
    kind: str
    poll_interval_seconds: int
    enabled: bool
    model_config = {"from_attributes": True}


class EventOut(BaseModel):
    """One KAP disclosure. ``/events`` returns one row per disclosure even when it concerns
    several tracked companies (all of them in ``tickers``; ``ticker`` is the first)."""

    id: UUID
    event_type: EventType
    title: str | None = Field(default=None, description="KAP form adı, ör. 'Özel Durum Açıklaması (Genel)'")
    excerpt: str | None = None
    published_at: datetime | None = None
    event_url: str | None = None
    source_code: str
    severity: Severity
    is_notifiable: bool
    ticker: str | None = None
    category: str | None = None  # EventCategory value, e.g. "temettü"
    created_at: datetime
    category_code: str | None = Field(default=None, description="EventCategory adı, ör. DIVIDEND")
    summary: str | None = Field(default=None, description="KAP özeti (form adından farklıysa)")
    tickers: list[str] = Field(default_factory=list, description="Bildirimin ilgili olduğu tüm takipteki hisseler")
    company_name: str | None = None
    publisher: str | None = Field(default=None, description="Bildirimi yayımlayan kurum (KAP)")
    is_correction: bool = False
    attachment_count: int | None = None
    severity_source: Literal["ai", "form", "rules"] = Field(
        default="rules",
        description="Önemi kim belirledi: ai (yapay zekâ bildirimin tamamını, PDF ekleri dahil, okudu), "
        "form (içeriği önemsiz sabit KAP formu) veya rules (başlık ve özette anahtar kelime kuralları)",
    )
    ai_summary: str | None = Field(
        default=None, description="Yapay zekânın bildirimde ne olduğunu anlatan tek cümlesi (sayılar metinle denetlenir)"
    )
    model_config = {"from_attributes": True}


class EventDetailOut(EventOut):
    body_text: str | None = None
    metadata_json: dict | None = None
    raw_event_id: UUID


class EventFacetsOut(BaseModel):
    """Disclosure counts for the /events filter bar. ``categories`` ignores the category
    filter, ``severities`` the severity filter and ``tickers`` (only the codes asked for
    with ``ticker_facet``) the ticker filter (faceted search); ``total`` applies all."""

    total: int
    categories: dict[str, int]
    severities: dict[str, int]
    tickers: dict[str, int] = Field(default_factory=dict)


class EventContentHeading(BaseModel):
    type: Literal["heading"] = "heading"
    text: str


class EventContentField(BaseModel):
    type: Literal["field"] = "field"
    label: str
    value: str


class EventContentText(BaseModel):
    type: Literal["text"] = "text"
    text: str


class EventContentTable(BaseModel):
    type: Literal["table"] = "table"
    rows: list[list[str]]


EventContentBlock = Annotated[
    EventContentHeading | EventContentField | EventContentText | EventContentTable,
    Field(discriminator="type"),
]


class EventContentAttachment(BaseModel):
    """One attachment; PDF attachments carry their extracted text (``status == "text"``)."""

    name: str
    type: Literal["pdf", "other"] | None = None
    # text | no_text (scanned) | too_large | unreadable | failed (retry later) | skipped | unsupported.
    # None: content cached before attachment texts existed.
    status: str | None = None
    text: str | None = None
    pages: int | None = None
    truncated: bool = False


class EventContentOut(BaseModel):
    """Full text of a disclosure as display blocks (fetched from KAP on first view, then cached)."""

    event_id: UUID
    source_url: str | None = None
    blocks: list[EventContentBlock] = Field(default_factory=list)
    attachments: list[EventContentAttachment] = Field(default_factory=list)
    truncated: bool = False
    fetched_at: datetime


class PriceOut(BaseModel):
    id: UUID
    ticker: str
    source: str
    open: Decimal | None = None
    high: Decimal | None = None
    low: Decimal | None = None
    close: Decimal | None = None
    adjusted_close: Decimal | None = None
    volume: float | None = None
    trading_date: date
    interval: PriceInterval
    fetched_at: datetime
    # --- market store (data platform, additive) ---
    turnover: Decimal | None = None  # TL (İş Yatırım official daily turnover)
    vwap: Decimal | None = None  # session VWAP on the stored (split-adjusted) price basis
    adjusted: bool | None = None  # split/bonus-issue adjusted series (TradingView)
    is_final: bool | None = None  # false only for the running session's bar
    model_config = {"from_attributes": True}


class OutboxOut(BaseModel):
    id: UUID
    normalized_event_id: UUID
    event_name: str
    status: OutboxStatus
    attempts: int
    created_at: datetime
    model_config = {"from_attributes": True}


class NotificationOut(BaseModel):
    id: UUID
    email: str
    provider: str
    status: NotificationStatus
    subject: str | None = None
    sent_at: datetime | None = None
    created_at: datetime
    model_config = {"from_attributes": True}

    @field_serializer("email")
    def _mask_email(self, email: str) -> str:
        return mask_email(email)


class NotificationRuleCreate(BaseModel):
    company_ticker: str = "THYAO"
    email: str = Field(max_length=254)
    min_severity: Severity = Severity.INFO
    source_filters: list[str] = Field(default_factory=list, max_length=20)

    @field_validator("company_ticker")
    @classmethod
    def _validate_ticker(cls, value: str) -> str:
        ticker = value.strip().upper()
        if not _TICKER_RE.match(ticker):
            raise ValueError("Geçersiz hisse kodu (1-10 harf/rakam olmalı)")
        return ticker

    @field_validator("email")
    @classmethod
    def _validate_email(cls, value: str) -> str:
        email = value.strip()
        if not _EMAIL_RE.match(email):
            raise ValueError("Geçersiz e-posta adresi")
        return email

    @field_validator("source_filters")
    @classmethod
    def _validate_source_filters(cls, value: list[str]) -> list[str]:
        cleaned = [item.strip().lower() for item in value if item.strip()]
        for item in cleaned:
            if not _SOURCE_CODE_RE.match(item):
                raise ValueError(f"Geçersiz kaynak kodu: {item!r}")
        return sorted(set(cleaned))


class NotificationRuleOut(BaseModel):
    id: UUID
    email: str
    status: str = "created"
    company_ticker: str
    min_severity: Severity
    source_filters: list[str]


class PollingStateOut(BaseModel):
    id: UUID
    source_id: UUID
    last_success_at: datetime | None = None
    last_attempt_at: datetime | None = None
    last_seen_external_id: str | None = None
    consecutive_failures: int
    last_error: str | None = None
    model_config = {"from_attributes": True}

    @field_serializer("last_error")
    def _truncate_error(self, value: str | None) -> str | None:
        return value[:300] if value else value


class PollRunRequest(BaseModel):
    source_code: PollSourceCode | None = None


class BackfillRequest(BaseModel):
    days: int = Field(default=30, ge=1, le=3650)
    source_code: PollSourceCode | None = None


class PollAcceptedOut(BaseModel):
    status: str = "accepted"
    source_code: str


class BackfillAcceptedOut(BaseModel):
    status: str = "accepted"
    days: int
    source_code: str


class TaskAcceptedOut(BaseModel):
    status: str = "accepted"


class ReclassifyRequest(BaseModel):
    dry_run: bool = True


class ReclassifyOut(BaseModel):
    dry_run: bool
    scanned: int
    changed: int
    severity_changes: dict[str, int] = Field(default_factory=dict, description='e.g. {"HIGH->WATCH": 12}')
    category_changes: dict[str, int] = Field(default_factory=dict)


class RecomputeRatiosRequest(BaseModel):
    ticker: str | None = Field(default=None, description="Tek şirket; boşsa tüm aktif şirketler")

    @field_validator("ticker")
    @classmethod
    def _validate_ticker(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        ticker = value.strip().upper()
        if not _TICKER_RE.match(ticker):
            raise ValueError("Geçersiz hisse kodu (1-10 harf/rakam olmalı)")
        return ticker


class RecomputeRatiosOut(BaseModel):
    companies: int
    ratios_written: int


class StatsOut(BaseModel):
    total_raw_events: int
    total_normalized_events: int
    total_price_records: int
    total_notifications: int
    total_financial_records: int
    pending_outbox: int


class HealthOut(BaseModel):
    status: Literal["ok", "degraded"] = "ok"
    version: str = Field(default_factory=get_version)
    environment: str = "development"
    database: Literal["ok", "unavailable"] = "ok"


class FinancialStatementOut(BaseModel):
    """One stored statement; ``data_json`` is the ``{label: value}`` view of ``items_json``."""

    id: UUID
    period: str
    statement_type: str
    period_type: str | None = None
    currency: str
    data_json: dict
    fetched_at: datetime
    # add-only (data platform)
    source: str | None = None
    months: int | None = None
    template: str | None = None
    restated: bool | None = None
    restatement_factor: float | None = None  # KAP ÷ İş Yatırım for IAS 29 re-expressed columns
    fiscal_year_end_month: int | None = None
    consolidation: str | None = None
    presentation_unit: str | None = None
    published_at: date | None = None
    source_url: str | None = None
    model_config = {"from_attributes": True}

    @field_validator("currency", mode="before")
    @classmethod
    def _default_currency(cls, value: str | None) -> str:
        return value or "TRY"


class FinancialRatioOut(BaseModel):
    id: UUID
    period: str
    # add-only (data platform): "ttm" (flows = last four quarters) or "annual"
    basis: str | None = None
    operating_margin: float | None = None
    ev_ebitda: float | None = None
    revenue_growth_yoy: float | None = None
    net_income_growth_yoy: float | None = None
    market_cap: float | None = None
    roe: float | None = None
    roa: float | None = None
    net_margin: float | None = None
    gross_margin: float | None = None
    ebitda_margin: float | None = None
    pe_ratio: float | None = None
    pb_ratio: float | None = None
    ps_ratio: float | None = None
    debt_to_equity: float | None = None
    current_ratio: float | None = None
    net_debt_ebitda: float | None = None
    calculated_at: datetime
    # add-only (data platform): valuation inputs of the newest row per basis
    price: float | None = None
    shares_outstanding: float | None = None
    shares_source: str | None = None
    ttm_quarters: list[str] | None = None
    # ratios whose flows are not the row's last twelve months, e.g. {"ev_ebitda": "annual:2025/12"}
    ratio_bases: dict[str, str] | None = None
    model_config = {"from_attributes": True}
