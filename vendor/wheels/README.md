# Vendored wheels

Packages that can no longer be downloaded from PyPI but are still needed.
Every `pip install` of this project passes `--find-links vendor/wheels`
(Dockerfile, CI, README).

## tradingview_screener-3.2.2-py3-none-any.whl

- **Why:** `borsapy` (`borsapy/__init__` → `scanner`) imports `tradingview_screener`
  as soon as it loads, and requires `tradingview-screener>=3.0.0`. In December 2026 the
  package was removed from PyPI, and its GitHub repository
  (shner-elmo/TradingView-Screener) no longer exists. A clean install fails without it.
- **Source:** the original 3.2.2 wheel (hatchling, `py3-none-any`), repacked from an
  unpacked copy. All 10 files match the hashes in its own `RECORD`, and `query.py`
  is identical to the copy in the production image.
- **SHA-256:** `2f9560a19115ccf24535b89c7c0458bbfb2ee6ea7a0e1169fe9f0d13efc59f87`
- **License:** MIT. The license text is inside the wheel
  (`tradingview_screener-3.2.2.dist-info/licenses/LICENSE`).
- **Remove it** once borsapy drops this dependency or the package is published again.
