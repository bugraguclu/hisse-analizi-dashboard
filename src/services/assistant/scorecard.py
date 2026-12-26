"""The stock scorecard ("Şirket analiz karnesi") — same rules as the web card.

A port of ``dashboard/src/components/stock/scorecard.ts`` so the assistant can explain
a company's score with its inputs. Keep the two in sync
(``tests/unit/test_assistant.py`` compares the scales with the TypeScript source).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal

Direction = Literal["higher", "lower"]
#: What the scale is applied to: the figure itself, or the growth left after inflation.
Basis = Literal["value", "real"]


@dataclass(frozen=True)
class Metric:
    id: str
    source: str  # ratio key, or "pe" / "pb"
    label: str
    direction: Direction
    thresholds: tuple[float, float, float, float]  # cut-offs for 5, 4, 3, 2 points
    basis: Basis = "value"


@dataclass(frozen=True)
class Category:
    id: str
    label: str
    metrics: tuple[Metric, ...]


CATEGORIES: tuple[Category, ...] = (
    Category("profitability", "Kârlılık", (
        Metric("roe", "roe", "ROE (%)", "higher", (30, 20, 10, 0)),
        Metric("netMargin", "net_margin", "Net kâr marjı (%)", "higher", (15, 8, 3, 0)),
    )),
    Category("growth", "Büyüme", (
        Metric("revGrowth", "revenue_growth_yoy", "Hasılat büyümesi (%)", "higher", (20, 10, 0, -10), "real"),
        Metric("niGrowth", "net_income_growth_yoy", "Net kâr büyümesi (%)", "higher", (20, 10, 0, -10), "real"),
    )),
    Category("health", "Finansal sağlık", (
        Metric("current", "current_ratio", "Cari oran", "higher", (2, 1.5, 1, 0.8)),
        Metric("de", "debt_to_equity", "Yükümlülük/Özkaynak", "lower", (0.5, 1, 2, 3)),
        Metric("nde", "net_debt_ebitda", "Net borç/FAVÖK", "lower", (0, 1, 2.5, 4)),
    )),
    Category("valuation", "Değerleme", (
        Metric("pe", "pe", "F/K", "lower", (8, 12, 18, 25)),
        Metric("pb", "pb", "PD/DD", "lower", (1, 2, 3, 5)),
    )),
)

#: Areas that must be scored before there is one overall figure.
MIN_CATEGORIES = 3
#: Figures that are not computed for banks, insurers and other financial companies.
NOT_FOR_FINANCIALS = frozenset({"netMargin", "revGrowth", "current", "de", "nde"})

_NOTES = {
    "loss": "son 12 ayda zarar etti, F/K hesaplanmaz",
    "negativeEquity": "özkaynak negatif: borçlar varlıklardan fazla",
    "negativeEbitda": "net borcu var ama FAVÖK negatif",
    "netCash": "nakit ve benzerleri finansal borçtan az değil",
    "noInflation": "enflasyon verisi alınamadı, puanlanmadı",
}


def score_metric(value: float, metric: Metric) -> int:
    s5, s4, s3, s2 = metric.thresholds
    if metric.direction == "higher":
        return 5 if value >= s5 else 4 if value >= s4 else 3 if value >= s3 else 2 if value >= s2 else 1
    return 5 if value <= s5 else 4 if value <= s4 else 3 if value <= s3 else 2 if value <= s2 else 1


def real_growth(nominal: float, inflation: float) -> float:
    """Growth left after inflation: +40.86 % in a year of 29.73 % inflation → +8.58 %."""
    return ((1 + nominal / 100) / (1 + inflation / 100) - 1) * 100


def inflation_for_period(payload: Mapping[str, Any] | None, period: str | None) -> float | None:
    """Annual CPI change of the month a ratio period ends in ("2026/09" → the "09-2026" row)."""
    year, _, month = (period or "").partition("/")
    wanted = f"{(month or '12').zfill(2)}-{year}"
    for row in (payload or {}).get("tufe_history") or []:
        if row.get("YearMonth") == wanted:
            return _number(row.get("YearlyInflation"))
    return None


def _average(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 2) if values else None


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def compute_scorecard(
    ratios: Mapping[str, Any],
    *,
    pe: float | None = None,
    pb: float | None = None,
    inflation: float | None = None,
    net_debt: float | None = None,
    financial: bool = False,
) -> dict[str, Any]:
    """Score like the web card. ``pe``/``pb`` are the quote's multiples (preferred, as on the
    page); ``ratios`` are ``/live-ratios`` values; ``inflation`` the annual CPI change at the
    end of their period; ``financial`` marks banks and insurers."""
    margin, roe = _number(ratios.get("net_margin")), _number(ratios.get("roe"))
    profit = margin if margin is not None else roe
    is_loss = profit is not None and profit < 0
    if pe is None and not is_loss:
        pe = _number(ratios.get("pe_ratio"))
    if pb is None:
        pb = _number(ratios.get("pb_ratio"))
    negative_equity = pb is not None and pb <= 0

    def evaluate(metric: Metric) -> tuple[float | None, int | None, str | None, float | None]:
        """``(value, points, note, real growth)``."""
        if metric.id == "pe":
            if (pe is not None and pe <= 0) or (pe is None and is_loss):
                return None, 1, "loss", None
            return pe, None if pe is None else score_metric(pe, metric), None, None
        if metric.id == "pb":
            if negative_equity:
                return pb, 1, "negativeEquity", None
            return pb, None if pb is None else score_metric(pb, metric), None, None
        value = _number(ratios.get(metric.source))
        if metric.basis == "real":
            if value is None:
                return None, None, None, None
            if inflation is None:
                return value, None, "noInflation", None
            real = real_growth(value, inflation)
            return value, score_metric(real, metric), None, real
        if metric.id == "de" and value is None and negative_equity:
            return None, 1, "negativeEquity", None
        if metric.id == "nde":
            ebitda_margin = _number(ratios.get("ebitda_margin"))
            if value is None and ebitda_margin is not None and ebitda_margin < 0 and net_debt is not None:
                return (None, 1, "negativeEbitda", None) if net_debt > 0 else (None, 5, "netCash", None)
            if value is not None and value <= 0:
                return value, 5, "netCash", None
        return value, None if value is None else score_metric(value, metric), None, None

    categories: list[dict[str, Any]] = []
    category_scores: list[float] = []
    for category in CATEGORIES:
        metrics: list[dict[str, Any]] = []
        points: list[float] = []
        for metric in category.metrics:
            if financial and metric.id in NOT_FOR_FINANCIALS:
                continue
            value, score, note, real = evaluate(metric)
            if score is not None:
                points.append(score)
            scale = f"{'yüksek' if metric.direction == 'higher' else 'düşük'} iyi; 5/4/3/2 puan eşikleri {list(metric.thresholds)}"
            row: dict[str, Any] = {
                "metric": metric.label,
                "value": "zarar" if note == "loss" else value,
                "points": score,
                "rule": f"enflasyondan arındırılmış büyüme (%): {scale}" if metric.basis == "real" else scale,
            }
            if real is not None:
                row["real_growth_pct"] = round(real, 2)
            if note is not None:
                row["note"] = _NOTES[note]
            metrics.append(row)
        avg = _average(points)
        if avg is not None:
            category_scores.append(avg)
        entry: dict[str, Any] = {"category": category.label, "score": avg, "metrics": metrics}
        if not metrics:
            entry["note"] = "banka ve finans şirketlerinde hesaplanmaz"
        categories.append(entry)

    result: dict[str, Any] = {
        "overall": _average(category_scores) if len(category_scores) >= MIN_CATEGORIES else None,
        "out_of": 5,
        "scored_categories": len(category_scores),
        "annual_inflation_pct": inflation,
        "categories": categories,
    }
    if result["overall"] is None:
        result["overall_note"] = f"genel puan için en az {MIN_CATEGORIES} alanın puanlanması gerekir"
    return result
