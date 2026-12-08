# tradingview-screener 3.2.2 (vendored)

`borsapy` requires `tradingview-screener>=3.0.0`. In December 2026 the package and
its upstream GitHub repository (`shner-elmo/TradingView-Screener`) were removed, so
`pip install` can no longer resolve it and every fresh build of this project failed.

This directory is an unmodified copy of the 3.2.2 wheel as PyPI shipped it, MIT
licensed (see `LICENSE`). The files were taken from an image built while the
package was still on PyPI, and each one matches the SHA-256 recorded in the wheel's
`RECORD` (kept here as `RECORD.upstream`). Only `pyproject.toml` and this README were
added.

Install it together with the project, so pip uses it to satisfy borsapy:

    pip install ./vendor/tradingview-screener -e ".[dev,email]"

Drop this directory when borsapy no longer needs the package or it is back on PyPI.
