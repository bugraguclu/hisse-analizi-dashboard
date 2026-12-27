"""Application settings, read from the environment / ``.env`` via pydantic-settings.

Production and staging deployments are validated at import time
(:func:`Settings.validate_production_config`): the process refuses to start with
missing secrets, default database credentials or a wildcard CORS policy.
"""

import ipaddress
import sys

from limits import parse_many
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

# Canonical environment names; common shorthands are normalised onto them so a
# typo such as APP_ENV=prod can never silently fall back to development behaviour.
ALLOWED_ENVIRONMENTS = ("development", "test", "staging", "production")
_ENV_ALIASES = {
    "dev": "development",
    "local": "development",
    "testing": "test",
    "stage": "staging",
    "prod": "production",
}
_PRODUCTION_ENVIRONMENTS = ("production", "staging")

# Passwords that must never be used outside local development (the first one is the
# docker-compose default).
_WEAK_DB_PASSWORDS = frozenset({"hisse", "postgres", "password", "changeme", "admin", "secret"})
MIN_ADMIN_API_KEY_LENGTH = 24


def split_csv(value: str) -> list[str]:
    """Split a comma-separated setting into trimmed, non-empty items."""
    return [item.strip() for item in value.split(",") if item.strip()]


class Settings(BaseSettings):
    app_env: str = "development"
    database_url: str = "postgresql+asyncpg://hisse:hisse@localhost:5432/hisse_analizi"
    # Used by Alembic migrations (sync driver, psycopg2).
    database_url_sync: str = "postgresql://hisse:hisse@localhost:5432/hisse_analizi"
    db_echo: bool = False  # log every SQL statement (very noisy; debugging only)
    # Connection pool, per process. API + worker together must stay below PostgreSQL's
    # max_connections (default 100). docker-compose gives the API shorter timeouts, so an
    # overload answers 503 quickly instead of piling up.
    db_pool_size: int = 10
    db_max_overflow: int = 15
    db_pool_timeout_seconds: float = 30.0
    db_pool_recycle_seconds: int = 300
    db_command_timeout_seconds: float = 30.0
    db_statement_timeout_ms: int = 25000

    tz: str = "Europe/Istanbul"
    default_poll_interval_seconds: int = 30
    user_agent: str = "HisseAnalizi/1.0"
    log_level: str = "INFO"

    # Admin authentication — required in production/staging. With an empty key the
    # admin endpoints are open ONLY when APP_ENV is development or test.
    admin_api_key: str = ""

    # CORS — comma-separated origins; defaults to localhost for dev
    cors_origins: str = "http://localhost:3000,http://localhost:8000"

    # Reverse proxies whose X-Forwarded-For header is trusted when identifying the
    # client for rate limiting (comma-separated IPs and/or CIDR networks). The
    # Next.js dashboard proxies every browser request, so its address must be here.
    trusted_proxies: str = "127.0.0.1,::1,172.16.0.0/12,10.0.0.0/8,192.168.0.0/16"

    # Rate limiting (slowapi syntax, e.g. "60/minute")
    rate_limit_default: str = "300/minute"  # per client; one page view fans out ~20 API calls
    rate_limit_admin: str = "20/minute"
    # Answers from the shared response cache cost almost nothing, so they get a generous limit
    # of their own (mobile carriers and offices put many visitors behind one address).
    rate_limit_cached: str = "1500/minute"

    # Browser error reports (src/api/routers_client_errors.py)
    rate_limit_client_errors: str = "10/minute;60/day"
    client_error_max_new_per_day: int = 200  # further distinct errors that day are dropped
    client_error_retention_days: int = 30  # errors not seen for this long are purged

    # Shared response cache of the public read endpoints (src/api/response_cache.py)
    response_cache_enabled: bool = True
    response_cache_max_mb: float = 64.0

    # Redis shared by all API replicas and the worker (src/core/shared_store.py): rate limits,
    # assistant slots, the kap.org.tr gate, cached responses. Empty = each process on its own,
    # correct only with ONE API replica (docs/olcekleme.md).
    redis_url: str = ""
    app_replicas: int = 1  # only to warn at startup when replicas run without REDIS_URL

    # SMTP
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from: str = "noreply@example.com"
    smtp_use_tls: bool = True  # port 465 -> implicit TLS, any other port -> STARTTLS
    smtp_timeout_seconds: float = 30.0
    enable_real_email: bool = False

    # HTTP
    http_connect_timeout: float = 15.0
    http_read_timeout: float = 30.0

    # Backoff (polling sources and outbox retries)
    backoff_base_seconds: int = 60
    backoff_max_seconds: int = 900
    backoff_factor: int = 2
    max_consecutive_failures: int = 5  # a source above this is logged as degraded

    # Outbox / notifications
    outbox_batch_size: int = 10
    outbox_max_attempts: int = 5  # after this many failed attempts an entry is dead (status=failed)
    outbox_retention_days: int = 30  # processed outbox rows older than this are purged
    notification_max_event_age_hours: int = 48  # older events are not e-mailed (backfills, outages)

    # Web Push alerts (src/services/alert_service.py, src/services/push_service.py).
    # Without both VAPID keys nothing is sent: the API reports enabled=false and fired
    # alerts are only listed on the site. Generate a pair with: python scripts/generate_vapid_keys.py
    vapid_public_key: str = ""  # base64url, uncompressed P-256 point (65 bytes)
    vapid_private_key: str = ""  # base64url raw 32-byte key (or PEM)
    vapid_subject: str = "mailto:admin@example.com"  # contact for push services (mailto: or https:)
    push_ttl_price_seconds: int = 28800  # a phone that was off gets it later the same day (the text says when)
    push_ttl_kap_seconds: int = 86400
    push_timeout_seconds: float = 10.0
    push_batch_size: int = 20
    push_concurrency: int = 5  # batches sent in parallel (each lane uses one pooled connection briefly)
    push_max_attempts: int = 5  # failed sends before a delivery is dead-lettered
    push_retention_days: int = 30  # finished deliveries older than this are purged
    alerts_max_rules_per_device: int = 50
    alerts_max_subscriptions_per_device: int = 10
    notes_max_per_device: int = 500
    alerts_quote_max_age_seconds: int = 900  # price rules ignore quotes older than this
    rate_limit_device_write: str = "60/minute"  # per client, on /me mutations
    rate_limit_push_test: str = "5/minute"

    # Haber toplama (Faz 2)
    news_poll_enabled: bool = True
    news_poll_interval_seconds: int = 900  # 15 dakika
    news_fetch_concurrency: int = 4
    # BIST 100 dışındaki şirketlerden her turda taranacak sayı (0 = kapalı). 20 → ~500 şirket ~6 saatte bir.
    news_universe_batch_size: int = 20
    # Google News 429 önlemi: istekler arasında en az bu kadar saniye; 429 sürerse tur durur ve
    # news_rate_limit_cooldown_seconds'tan başlayıp her seferinde ikiye katlanan mola verilir (en çok 4 sa).
    news_request_spacing_seconds: float = 2.0
    news_rate_limit_cooldown_seconds: int = 1800

    # Worker concurrency
    worker_max_concurrency: int = 5
    # One worker per database: a second one waits for the first one's PostgreSQL advisory
    # lock (src/workers/run_workers.py). false = start the loops without the lock.
    worker_single_replica: bool = True
    worker_shutdown_timeout_seconds: float = 8.0  # fits Docker's default 10 s stop timeout
    worker_heartbeat_path: str = "/tmp/hisse-worker-heartbeat"  # empty disables file heartbeat
    worker_heartbeat_interval_seconds: float = 30.0

    # Market store (data-infra WS2): quotes + daily bars (src/workers/market_worker.py) and
    # store-first reads (src/services/market_service.py). Times are Europe/Istanbul, weekdays.
    market_store_enabled: bool = True  # false = live-only reads (pre data-platform behaviour)
    market_store_timeout_seconds: float = 3.0  # a store read slower than this falls back to live
    market_quote_interval_seconds: int = 60  # quotes + running daily bar refresh inside the window
    market_session_open: str = "09:55"  # quote polling window (opening auction ... closing auction)
    market_session_close: str = "18:20"  # one more run follows once the session is final (18:30)
    # Holidays, half days, closures and halts (src/services/market_calendar_service.py).
    market_calendar_enabled: bool = True  # false = bundled official tables only, no updates
    market_calendar_poll_seconds: int = 20  # look at the KAP list (shared 45 s cache with the poller)
    market_calendar_refresh_hours: float = 1.0  # re-read of the official tables on borsaistanbul.com
    market_calendar_fail_hours: float = 26.0  # tables unread for longer than this: the audit fails
    market_calendar_reload_seconds: float = 10.0  # API processes follow the stored calendar
    # A changed day enters the record only after this model, reading the official text on its
    # own, arrives at the same days (LLM_* key and endpoint). Empty = no second reader.
    market_calendar_verify_model: str = "nvidia/nemotron-3.5-super-vl-120b-a12b"
    market_calendar_verify_fallback_model: str = "nvidia/nemotron-3.5-lightning-30b-a3b"
    market_calendar_verify_timeout_seconds: float = 45.0  # one model, retries included
    market_quote_max_age_seconds: int = 180  # in session: older stored quotes are refreshed live
    market_bar_max_age_seconds: int = 300  # in session: older running bars are refreshed from the quote
    market_isy_fallback_max_symbols: int = 60  # İş Yatırım OneEndeks requests per quote cycle
    market_daily_bars_after: str = "18:40"  # final daily bars job (after the closing-price session)
    market_reconcile_after: str = "20:00"  # İş Yatırım reconciliation (turnover, VWAP, close checks)
    market_reconcile_days: int = 10  # calendar days re-checked per reconciliation
    market_reconcile_concurrency: int = 2
    market_backfill_enabled: bool = True
    market_backfill_core_years: int = 5  # history kept for tracking_tier=core
    market_backfill_universe_years: int = 2  # history kept for the rest of the universe
    market_backfill_batch_size: int = 40  # symbols per backfill pass (TradingView ~3 s/symbol)
    market_backfill_max_seconds: float = 300.0  # time budget of one backfill pass
    market_backfill_delay_seconds: float = 1.0  # pause between symbols (TradingView websocket)
    market_backfill_idle_seconds: int = 3600  # re-check interval once every symbol is covered

    # Macro store (data-infra WS4): TCMB rates/corridor, TÜİK CPI/PPI, FX bulletins.
    # Freshness windows for the store-first service (src/services/macro_service.py);
    # "age" is time since we last *checked* the provider, not the observation's own date
    # (a policy rate decision can be legitimately months old and still be the latest one).
    macro_max_age_rates_hours: float = 6.0
    macro_max_age_inflation_hours: float = 12.0
    macro_max_age_fx_peak_hours: float = 1.0  # 15:00-16:30 Istanbul (around the ~15:30 bulletin)
    macro_max_age_fx_offpeak_hours: float = 6.0
    macro_fx_backfill_days: int = 730  # ~2 years of calendar days (weekends skipped up front)
    macro_store_timeout_seconds: float = 5.0  # FX store read/write budget before serving live-only
    macro_fx_archive_concurrency: int = 6
    # EVDS3 (evds3.tcmb.gov.tr) is optional: pulling series *values* needs a free key
    # (https://evds3.tcmb.gov.tr -> BENIM SAYFAM); catalogue browsing does not. Empty
    # (default) disables src/adapters/evds_adapter.py — only tcmb.*/tuik.* are stored.
    macro_evds_api_key: str = ""

    # Fundamentals store (data-infra WS3): KAP financial summary + İş Yatırım MaliTablo →
    # financial_statements / financial_facts / financial_ratios (src/services/fundamentals_service.py).
    # API reads are store-first: a company's statements are "fresh" for this long after the
    # last successful refresh (live fetch + store when older; stale copy when the provider fails).
    fundamentals_max_age_statements_hours: float = 72.0
    fundamentals_max_age_ratios_hours: float = 36.0
    # Worker cadence (src/workers/fundamentals_worker.py): per-company statement refresh.
    fundamentals_refresh_core_hours: float = 72.0  # tracking_tier = core (BIST 100)
    fundamentals_refresh_universe_hours: float = 336.0  # everything else (14 days)
    fundamentals_retry_failed_hours: float = 6.0  # after a failed refresh attempt
    fundamentals_batch_size: int = 12  # companies per worker iteration
    fundamentals_loop_interval_seconds: int = 600
    fundamentals_ratios_hour: int = 19  # daily ratio job after this Istanbul hour (final closes)
    # kap.org.tr WAF blocks an IP for ~6 min after ~100 requests / 2 min: one request at a
    # time, at least this many seconds apart, and a cool-down after a block (per process;
    # with REDIS_URL for all processes together).
    fundamentals_kap_min_interval_seconds: float = 3.0
    fundamentals_kap_block_seconds: float = 420.0
    fundamentals_isy_concurrency: int = 3  # İş Yatırım MaliTablo companies fetched in parallel
    fundamentals_live_timeout_seconds: float = 20.0  # API request waits at most this (< 30s Next.js proxy) before stale fallback
    fundamentals_quote_max_age_hours: float = 96.0  # quotes-table price accepted for ratios
    fundamentals_worker_enabled: bool = True

    # Reference data (data-infra WS1): company universe + index memberships
    # (src/services/universe_service.py) and per-company reference datasets — dividends,
    # capital increases, holders, analyst targets, KAP calendar (src/services/reference_service.py,
    # src/workers/reference_worker.py). Times are Europe/Istanbul.
    reference_worker_enabled: bool = True
    reference_universe_sync_time: str = "07:30"  # daily universe.sync (HH:MM Istanbul)
    reference_universe_stale_hours: float = 20.0  # on worker start: sync if the last good run is older
    reference_extra_core_tickers: str = ""  # comma-separated tickers kept core besides XU100 members
    reference_company_refresh_days: float = 7.0  # reference.company: each core company at most this often
    reference_retry_failed_hours: float = 6.0  # a company whose refresh failed waits this long
    reference_tick_seconds: int = 900  # worker wake-up interval (spreads the refreshes over the day)
    reference_batch_size: int = 2  # companies refreshed per tick
    reference_concurrency: int = 2  # companies refreshed in parallel (İş Yatırım ~10 s/company)
    reference_company_delay_seconds: float = 5.0  # pause after each company (polite to providers)
    reference_once_max_companies: int = 10  # run_reference_once() without tickers: due companies
    reference_max_age_hours: float = 24.0  # API: stored dividends/recommendations/targets/calendar
    reference_holders_max_age_hours: float = 168.0  # API: stored ownership structure
    reference_isin_sample_size: int = 10  # universe.sync: ISINs cross-checked with ISIN Türkiye (MKK)

    # Platform quality (data-infra WS6): last-good-copy store (data_snapshots), cross-source/
    # freshness checks (data_quality_checks, src/services/quality_service.py) and /data/status.
    # Times are Europe/Istanbul.
    quality_worker_enabled: bool = True
    quality_daily_run_time: str = "19:30"  # after daily bars/ratios/fx have landed
    quality_stale_run_hours: float = 24.0  # on worker start: run now if the last good run is older
    quality_retention_days: int = 90  # data_quality_checks rows older than this are purged
    quality_ingestion_retention_days: int = 30  # ingestion_runs rows older than this are purged
    archive_daily_enabled: bool = True  # daily_archive: compressed daily copies of overwritten data
    quality_snapshot_purge_grace_days: int = 14  # data_snapshots kept this long past expires_at
    # 0 = haberler hiç silinmez (kompakt depo, ileride analiz için tutulur); > 0 ise bu günden eski haberler silinir.
    quality_news_retention_days: int = 0
    quality_idempotency_grace_days: int = 0  # idempotency_receipts kept this long past expires_at
    # Unreferenced normalized_events/raw_events retention. 0 (default) keeps the KAP disclosure
    # archive forever: KAP catch-up cannot re-fetch old disclosures once deleted.
    quality_events_retention_days: int = 0
    quality_audit_retention_days: int = 180  # audit_log rows older than this are purged
    quality_housekeeping_batch_size: int = 1000
    quality_housekeeping_max_batches: int = 20
    quality_refresh_timeout_seconds: float = 120.0  # POST /admin/data/refresh time budget
    # Freshness thresholds (see docs/data-platform.md §7 for the full catalogue).
    quality_quotes_session_warn_minutes: float = 20.0  # in trading hours
    quality_quotes_session_fail_minutes: float = 60.0
    quality_quotes_offsession_warn_hours: float = 48.0  # outside trading hours (incl. weekends)
    quality_quotes_offsession_fail_hours: float = 120.0
    quality_fundamentals_coverage_warn_pct: float = 80.0  # core companies with a recent statement
    quality_fundamentals_coverage_fail_pct: float = 50.0
    quality_macro_cadence_default_days: int = 45  # fallback for series without an explicit policy
    quality_ingestion_default_interval_hours: float = 24.0  # ingestion.health: "no run in 2x this"
    quality_integrity_fail_threshold: int = 5  # violating rows beyond this -> fail instead of warn
    quality_stale_active_company_days: int = 3  # is_active company with no quote in N days -> warn
    quality_price_crosscheck_symbols: int = 5  # cross_source.price_tv_vs_isyatirim: random core symbols
    quality_price_crosscheck_bars: int = 10  # ... over this many recent daily bars
    quality_price_crosscheck_warn_pct: float = 2.0  # relative deviation vs HGDG_KAPANIS
    quality_price_crosscheck_fail_pct: float = 5.0
    quality_price_crosscheck_timeout_seconds: float = 20.0

    # KAP content prefetch (src/workers/content_worker.py): stores each disclosure's full
    # text (PDF attachments included) in the background so it is searchable before anyone
    # opens it. It shares the worker process — and kap.org.tr's WAF budget (~100 requests
    # per 2 min per IP) — with the KAP poller, so it runs slowly: about one KAP request per
    # interval (a disclosure with PDFs costs 1 + PDFs), and it pauses for a long while after
    # any KAP failure. A failure also puts the poller in its 90 s cool-down: accepted.
    kap_content_worker_enabled: bool = True
    kap_content_lookback_days: int = 90  # only disclosures published this recently
    kap_content_request_interval_seconds: float = 6.0  # ≈10 KAP requests/minute at most
    kap_content_block_seconds: float = 900.0  # pause after KAP failed / is cooling down
    kap_content_idle_seconds: float = 120.0  # pause when nothing is left to fetch
    kap_content_batch_size: int = 20  # at most this many disclosures per cycle
    kap_content_max_attempts: int = 5  # failed fetches before a disclosure is left alone
    kap_content_retry_hours: float = 1.0  # a failed disclosure waits at least this long

    # AI importance of KAP disclosures (src/services/kap_triage.py, src/workers/triage_worker.py).
    # Once a disclosure's full text (PDF attachments included) is cached, the model reads
    # it and sets its severity; fixed forms (circuit breakers, market making, bond
    # coupons, ...) never reach the model. Uses the LLM_* key and endpoint; without a key
    # (or with KAP_TRIAGE_ENABLED=false) the keyword rules keep deciding.
    kap_triage_enabled: bool = True
    kap_triage_model: str = "nvidia/nemotron-3.5-super-vl-120b-a12b"
    # Tried once when kap_triage_model stays rate limited (429); empty = off. Lightning
    # scored 124/140 on the labelled test set (Ultra 132/140, the rules 95/140).
    kap_triage_fallback_model: str = "nvidia/nemotron-3.5-lightning-30b-a3b"
    kap_triage_timeout_seconds: float = 60.0
    kap_triage_lookback_hours: float = 72.0  # disclosures published this recently are triaged
    kap_triage_batch_size: int = 20
    kap_triage_interval_seconds: float = 3.0  # between model calls (the assistant shares the quota)
    kap_triage_idle_seconds: float = 15.0  # pause when nothing is queued
    kap_triage_busy_seconds: float = 120.0  # pause after the provider failed / rate limited
    kap_triage_max_attempts: int = 3  # unusable answers before a disclosure keeps its rule severity
    # A new content-dependent disclosure's alerts wait at most this long for its AI verdict
    # (released as soon as it is triaged), so a push carries the right importance.
    kap_triage_hold_seconds: float = 300.0
    # A verdict that arrives after the alerts went out and raises the importance still
    # pushes to the rules it now matches (once per rule), if the disclosure is this recent.
    kap_triage_late_alert_minutes: float = 60.0
    # Scanned PDF attachments (no text layer): each full-page JPEG scan is read by a vision
    # model in the content worker (src/services/pdf_ocr.py). Empty model = off.
    kap_ocr_model: str = "nvidia/nemotron-3.5-super-vl-120b-a12b"
    kap_ocr_max_pages: int = 3  # per attachment
    kap_ocr_timeout_seconds: float = 90.0

    # AI explanation assistant (src/services/assistant): an OpenAI-compatible chat
    # completions endpoint (default NVIDIA's) answering only from the app's own data.
    # Without a key the assistant is disabled: /assistant/status says so and
    # /assistant/ask returns 503 (code: assistant_not_configured).
    llm_api_key: str = ""
    nvidia_api_key: str = ""  # accepted as a fallback for LLM_API_KEY
    llm_base_url: str = "https://integrate.api.nvidia.com/v1"
    llm_model: str = "nvidia/nemotron-3.5-super-vl-120b-a12b"
    # Tried once when llm_model is still rate limited (429) after its retries; empty = off.
    llm_fallback_model: str = ""
    llm_timeout_seconds: float = 45.0  # one completion request (streamed: time to the next chunk)
    llm_max_output_tokens: int = 1200
    assistant_rate_limit: str = "6/minute;60/day"  # per client IP, on top of RATE_LIMIT_DEFAULT
    assistant_total_timeout_seconds: float = 90.0  # one question, all rounds included
    assistant_tool_timeout_seconds: float = 15.0  # one data lookup
    assistant_max_tool_rounds: int = 4
    assistant_max_concurrent: int = 4  # answers streaming at once, all clients (protects the provider quota)

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    @field_validator("app_env", mode="before")
    @classmethod
    def _normalize_app_env(cls, value: object) -> str:
        env = str(value or "").strip().lower()
        env = _ENV_ALIASES.get(env, env)
        if env not in ALLOWED_ENVIRONMENTS:
            raise ValueError(f"APP_ENV must be one of {', '.join(ALLOWED_ENVIRONMENTS)} (got {value!r})")
        return env

    @field_validator("trusted_proxies")
    @classmethod
    def _validate_trusted_proxies(cls, value: str) -> str:
        for item in split_csv(value):
            try:
                ipaddress.ip_network(item, strict=False)
            except ValueError as exc:
                raise ValueError(f"TRUSTED_PROXIES entry {item!r} is not an IP address or CIDR network") from exc
        return value

    @field_validator("redis_url")
    @classmethod
    def _validate_redis_url(cls, value: str) -> str:
        value = value.strip()
        if value and not value.startswith(("redis://", "rediss://", "unix://")):
            raise ValueError("REDIS_URL must start with redis://, rediss:// or unix://")
        return value

    @field_validator("rate_limit_default", "rate_limit_cached", "rate_limit_admin", "assistant_rate_limit", "rate_limit_device_write", "rate_limit_push_test", "rate_limit_client_errors")
    @classmethod
    def _validate_rate_limit(cls, value: str) -> str:
        try:
            parse_many(value)
        except ValueError as exc:
            raise ValueError(f"invalid rate limit {value!r} (expected e.g. '60/minute')") from exc
        return value

    @property
    def cors_allowed_origins(self) -> list[str]:
        return split_csv(self.cors_origins)

    @property
    def llm_effective_api_key(self) -> str:
        """LLM_API_KEY, else NVIDIA_API_KEY (empty = assistant disabled)."""
        return (self.llm_api_key or self.nvidia_api_key).strip()

    @property
    def kap_triage_active(self) -> bool:
        """KAP disclosures are read by the model (enabled and an LLM key is set)."""
        return self.kap_triage_enabled and bool(self.llm_effective_api_key) and bool(self.kap_triage_model)

    @property
    def push_enabled(self) -> bool:
        """Web Push needs both halves of the VAPID key pair."""
        return bool(self.vapid_public_key.strip() and self.vapid_private_key.strip())

    @property
    def is_production(self) -> bool:
        return self.app_env in _PRODUCTION_ENVIRONMENTS

    @property
    def admin_auth_disabled(self) -> bool:
        """True only for local development/test without a configured admin key."""
        return not self.admin_api_key and self.app_env in ("development", "test")

    def production_config_errors(self) -> list[str]:
        """Return the list of fatal configuration problems for production/staging."""
        if not self.is_production:
            return []

        errors: list[str] = []

        if not self.admin_api_key:
            errors.append("ADMIN_API_KEY is required in production/staging")
        elif len(self.admin_api_key) < MIN_ADMIN_API_KEY_LENGTH:
            errors.append(
                f"ADMIN_API_KEY must be at least {MIN_ADMIN_API_KEY_LENGTH} characters "
                "(generate one with: python -c \"import secrets; print(secrets.token_urlsafe(32))\")"
            )

        for name, url in (("DATABASE_URL", self.database_url), ("DATABASE_URL_SYNC", self.database_url_sync)):
            try:
                password = make_url(url).password
            except ArgumentError:
                errors.append(f"{name} is not a valid database URL")
                continue
            if password is not None and password.lower() in _WEAK_DB_PASSWORDS:
                errors.append(f"{name} uses default/weak database credentials")

        if "*" in self.cors_allowed_origins:
            errors.append("CORS_ORIGINS must list explicit origins; '*' is not allowed in production/staging")

        return errors

    def validate_production_config(self) -> None:
        """Fail fast if the production/staging configuration is unsafe."""
        errors = self.production_config_errors()
        if errors:
            for err in errors:
                print(f"FATAL CONFIG ERROR: {err}", file=sys.stderr)
            raise SystemExit(1)


settings = Settings()
settings.validate_production_config()
