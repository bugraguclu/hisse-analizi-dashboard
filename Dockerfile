# --- Builder: build wheels/deps that need a compiler; kept out of the runtime image ---
FROM python:3.12.7-slim AS builder

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential libpq-dev \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md ./
# tradingview-screener (a borsapy dependency) is no longer on PyPI; install the
# vendored copy in the same pip run so it satisfies borsapy's requirement.
COPY vendor/tradingview-screener ./vendor/tradingview-screener
RUN pip install --no-cache-dir --prefix=/install ./vendor/tradingview-screener ".[email]"

# --- Runtime: slim image, no compilers, non-root ---
FROM python:3.12.7-slim AS runtime

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --no-create-home app

COPY --from=builder /install /usr/local
COPY --chown=app:app . .

USER app

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3).status == 200 else 1)"]

# No uvicorn access log: the app logs one structured line per request itself.
CMD ["uvicorn", "src.api.app:app", "--host", "0.0.0.0", "--port", "8000", "--timeout-graceful-shutdown", "30", "--no-access-log"]
