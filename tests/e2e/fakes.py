"""Deterministic Turkish market/KAP/TCMB/RSS/TradingView/screener fake payloads & HTTP router."""

from __future__ import annotations

import json
import re
from collections import deque
from collections.abc import Callable, Sequence
from datetime import date, datetime, timedelta, timezone
from typing import Any
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

import httpx
import pandas as pd

ISTANBUL_TZ = ZoneInfo("Europe/Istanbul")

DEFAULT_CORE_TICKERS: tuple[str, ...] = ("THYAO", "GARAN", "BIMAS", "AKBNK", "ASELS")


def _synthetic_universe_tickers() -> tuple[list[str], list[str]]:
    """Return (all_410_tickers, xu100_100_tickers) satisfying universe_service sanity bounds."""
    core_extra = ["EREGL", "KCHOL", "SAHOL", "SISE", "TUPRS", "YKBNK"]
    xu100: list[str] = list(dict.fromkeys([*DEFAULT_CORE_TICKERS, *core_extra]))
    idx = 1
    while len(xu100) < 100:
        xu100.append(f"COR{idx:02d}")
        idx += 1
    all_tickers = list(xu100)
    for j in range(1, 315):
        all_tickers.append(f"UNI{j:03d}")
    return all_tickers, xu100


def _recent_weekday(reference: date | None = None) -> date:
    day = reference or datetime.now(ISTANBUL_TZ).date()
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return day


# ---------------------------------------------------------------------------
# Payload Builders
# ---------------------------------------------------------------------------


def build_kap_directory_html(extra_tickers: Sequence[str] = DEFAULT_CORE_TICKERS) -> str:
    """Build KAP bist-sirketler HTML with HTML table (>=100) AND mkkMemberOid JSON (>=300)."""
    all_tickers, _ = _synthetic_universe_tickers()
    tickers = list(dict.fromkeys([*extra_tickers, *all_tickers]))
    rows = []
    json_objs = []
    for idx, ticker in enumerate(tickers, 1):
        oid = f"oid-{idx:04d}"
        title = f"{ticker} TÜRK ANONİM ŞİRKETİ"
        rows.append(
            f'<tr><td><a href="/tr/sirket-bilgileri/ozet/{oid}"><div>{ticker}</div></a></td>'
            f"<td>{title}</td></tr>"
        )
        json_objs.append(
            json.dumps(
                {
                    "mkkMemberOid": oid,
                    "stockCode": ticker,
                    "kapMemberTitle": title,
                    "cityName": "İSTANBUL",
                },
                ensure_ascii=False,
            )
        )
    return (
        f"<html><body><table><tbody>{''.join(rows)}</tbody></table>"
        f"<script>/* {''.join(json_objs)} */</script></body></html>"
    )


def build_kap_sectors_html() -> str:
    """Build KAP /tr/Sektorler payload with >= 300 sectorName entries."""
    all_tickers, _ = _synthetic_universe_tickers()
    objs = []
    for idx, ticker in enumerate(all_tickers, 1):
        sector = "Bankalar" if ticker in ("GARAN", "AKBNK", "YKBNK") else ("Ulaştırma" if ticker == "THYAO" else "Holdingler")
        objs.append(
            json.dumps(
                {
                    "sectorName": sector,
                    "stockCode": ticker,
                    "mkkMemberOid": f"oid-{idx:04d}",
                    "title": f"{ticker} TÜRK ANONİM ŞİRKETİ",
                },
                ensure_ascii=False,
            )
        )
    return f"<html><body><script>/* {''.join(objs)} */</script></body></html>"


def build_kap_markets_html() -> str:
    """Build KAP /tr/Pazarlar payload with >= 300 market entries."""
    all_tickers, _ = _synthetic_universe_tickers()
    payload = json.dumps(
        {
            "financialMarketOid": "mkt-yildiz",
            "marketName": "YILDIZ PAZAR",
            "marketDetailContentList": [{"stockCode": t} for t in all_tickers],
        },
        ensure_ascii=False,
    )
    return f"<html><body><script>/* {payload} */</script></body></html>"


def build_kap_financial_summary_html(
    ticker: str,
    *,
    unit: str = "1000000TL",
    bank: bool = False,
    revenue_m: float = 125_000.0,
    net_income_m: float = 18_500.0,
    equity_m: float = 95_000.0,
    assets_m: float = 240_000.0,
) -> str:
    """Build server-rendered KAP financial summary HTML parseable by fundamentals_statements."""
    periods = ["2026/06", "2025/12", "2024/12", "2023/12"]

    def _fmt(val: float) -> str:
        # Turkish format: thousands dot, no decimals for integer millions
        return f"{int(round(val)):,}".replace(",", ".")

    if bank:
        bs_items = [
            ("Nakit ve Nakit Benzerleri", [assets_m * 0.15, assets_m * 0.14, assets_m * 0.12, assets_m * 0.10]),
            ("Krediler", [assets_m * 0.60, assets_m * 0.58, assets_m * 0.55, assets_m * 0.50]),
            ("Toplam Varlıklar", [assets_m, assets_m * 0.92, assets_m * 0.82, assets_m * 0.70]),
            ("Mevduatlar", [assets_m * 0.65, assets_m * 0.62, assets_m * 0.58, assets_m * 0.52]),
            ("Toplam Yükümlülükler", [assets_m - equity_m, assets_m * 0.92 - equity_m * 0.9, assets_m * 0.82 - equity_m * 0.8, assets_m * 0.70 - equity_m * 0.7]),
            ("Özkaynaklar", [equity_m, equity_m * 0.9, equity_m * 0.8, equity_m * 0.7]),
            ("Ana Ortaklığa Ait Özkaynaklar", [equity_m * 0.98, equity_m * 0.88, equity_m * 0.78, equity_m * 0.68]),
            ("Ödenmiş Sermaye", [4_200.0, 4_200.0, 4_200.0, 4_200.0]),
        ]
        is_items = [
            ("Faiz Gelirleri", [revenue_m * 0.55, revenue_m, revenue_m * 0.85, revenue_m * 0.70]),
            ("Net Faiz Geliri", [revenue_m * 0.25, revenue_m * 0.45, revenue_m * 0.40, revenue_m * 0.35]),
            ("Dönem Karı (Zararı)", [net_income_m * 0.55, net_income_m, net_income_m * 0.80, net_income_m * 0.65]),
            ("Ana Ortaklık Payları", [net_income_m * 0.54, net_income_m * 0.98, net_income_m * 0.78, net_income_m * 0.63]),
        ]
    else:
        bs_items = [
            ("Dönen Varlıklar", [assets_m * 0.40, assets_m * 0.38, assets_m * 0.35, assets_m * 0.32]),
            ("Nakit ve Nakit Benzerleri", [assets_m * 0.12, assets_m * 0.11, assets_m * 0.10, assets_m * 0.09]),
            ("Finansal Yatırımlar", [assets_m * 0.05, assets_m * 0.04, assets_m * 0.03, assets_m * 0.02]),
            ("Duran Varlıklar", [assets_m * 0.60, assets_m * 0.54, assets_m * 0.47, assets_m * 0.38]),
            ("Toplam Varlıklar", [assets_m, assets_m * 0.92, assets_m * 0.82, assets_m * 0.70]),
            ("Kısa Vadeli Yükümlülükler", [assets_m * 0.25, assets_m * 0.23, assets_m * 0.21, assets_m * 0.19]),
            ("Kısa Vadeli Borçlanmalar", [assets_m * 0.10, assets_m * 0.09, assets_m * 0.08, assets_m * 0.07]),
            ("Uzun Vadeli Yükümlülükler", [assets_m - equity_m - assets_m * 0.25, (assets_m * 0.92) - equity_m * 0.9 - assets_m * 0.23, (assets_m * 0.82) - equity_m * 0.8 - assets_m * 0.21, (assets_m * 0.70) - equity_m * 0.7 - assets_m * 0.19]),
            ("Uzun Vadeli Borçlanmalar", [assets_m * 0.20, assets_m * 0.18, assets_m * 0.16, assets_m * 0.14]),
            ("Toplam Yükümlülükler", [assets_m - equity_m, assets_m * 0.92 - equity_m * 0.9, assets_m * 0.82 - equity_m * 0.8, assets_m * 0.70 - equity_m * 0.7]),
            ("Özkaynaklar", [equity_m, equity_m * 0.9, equity_m * 0.8, equity_m * 0.7]),
            ("Ana Ortaklığa Ait Özkaynaklar", [equity_m * 0.98, equity_m * 0.88, equity_m * 0.78, equity_m * 0.68]),
            ("Ödenmiş Sermaye", [1_380.0, 1_380.0, 1_380.0, 1_380.0]),
        ]
        is_items = [
            ("Hasılat", [revenue_m * 0.52, revenue_m, revenue_m * 0.84, revenue_m * 0.70]),
            ("Brüt Kar (Zarar)", [revenue_m * 0.16, revenue_m * 0.30, revenue_m * 0.25, revenue_m * 0.20]),
            ("Esas Faaliyet Karı (Zararı)", [revenue_m * 0.11, revenue_m * 0.21, revenue_m * 0.18, revenue_m * 0.14]),
            ("Dönem Karı (Zararı)", [net_income_m * 0.52, net_income_m, net_income_m * 0.82, net_income_m * 0.68]),
            ("Ana Ortaklık Payları", [net_income_m * 0.51, net_income_m * 0.98, net_income_m * 0.80, net_income_m * 0.66]),
        ]

    def _rows(items: list[tuple[str, list[float]]]) -> str:
        return "".join(
            "<tr><td>" + label + "</td>" + "".join(f"<td>{_fmt(v)}</td>" for v in vals) + "</tr>"
            for label, vals in items
        )

    p_cells = "".join(f"<th>{p}</th>" for p in periods)
    u_cells = "".join(f"<td>{unit}</td>" for _ in periods)
    n_cells = "".join("<td>Konsolide</td>" for _ in periods)
    return (
        f"<html><body><h1>{ticker}</h1><table>"
        f"<tr><th>Finansal Durum Tablosu</th>{p_cells}</tr>"
        f"<tr><td>Sunum Para Birimi</td>{u_cells}</tr>"
        f"<tr><td>Finansal Tablo Niteliği</td>{n_cells}</tr>"
        f"{_rows(bs_items)}"
        f"<tr><th>Kar veya Zarar ve Diğer Kapsamlı Gelir Tablosu</th>{p_cells}</tr>"
        f"{_rows(is_items)}"
        f"</table></body></html>"
    )


def build_isyatirim_malitablo_json(
    periods: Sequence[tuple[int, int]],
    *,
    bank: bool = False,
) -> dict[str, Any]:
    """Build İş Yatırım MaliTablo JSON for up to 4 requested (year, month) periods."""

    def _row(code: str, tr: str, eng: str, base_val: float) -> dict[str, Any]:
        row: dict[str, Any] = {"itemCode": code, "itemDescTr": tr, "itemDescEng": eng}
        for idx, (_yr, mo) in enumerate(periods, 1):
            factor = mo / 12.0 if code.startswith(("3", "4")) else 1.0
            row[f"value{idx}"] = str(int(round(base_val * factor)))
        return row

    if bank:
        rows = [
            _row("1A", "Nakit ve Nakit Benzerleri", "Cash", 36_000_000_000.0),
            _row("1B", "Krediler", "Loans", 144_000_000_000.0),
            _row("1", "Toplam Varlıklar", "Total Assets", 240_000_000_000.0),
            _row("2A", "Mevduatlar", "Deposits", 156_000_000_000.0),
            _row("2", "Toplam Yükümlülükler", "Total Liabilities", 145_000_000_000.0),
            _row("2O", "Özkaynaklar", "Total Equity", 95_000_000_000.0),
            _row("2OA", "Ana Ortaklığa Ait Özkaynaklar", "Parent Equity", 93_100_000_000.0),
            _row("2S", "Ödenmiş Sermaye", "Paid-in Capital", 4_200_000_000.0),
            _row("3A", "Faiz Gelirleri", "Interest Income", 125_000_000_000.0),
            _row("3B", "Net Faiz Geliri", "Net Interest Income", 56_000_000_000.0),
            _row("3Z", "Dönem Karı (Zararı)", "Net Income", 18_500_000_000.0),
        ]
    else:
        rows = [
            _row("1A", "Dönen Varlıklar", "Current Assets", 96_000_000_000.0),
            _row("1AA", "Nakit ve Nakit Benzerleri", "Cash", 28_800_000_000.0),
            _row("1AB", "Finansal Yatırımlar", "Short Term Investments", 12_000_000_000.0),
            _row("1B", "Duran Varlıklar", "Non-Current Assets", 144_000_000_000.0),
            _row("1", "Toplam Varlıklar", "Total Assets", 240_000_000_000.0),
            _row("2A", "Kısa Vadeli Yükümlülükler", "Current Liabilities", 60_000_000_000.0),
            _row("2AA", "Kısa Vadeli Borçlanmalar", "Short-Term Debt", 24_000_000_000.0),
            _row("2B", "Uzun Vadeli Yükümlülükler", "Non-Current Liabilities", 85_000_000_000.0),
            _row("2BA", "Uzun Vadeli Borçlanmalar", "Long-Term Debt", 48_000_000_000.0),
            _row("2O", "Özkaynaklar", "Total Equity", 95_000_000_000.0),
            _row("2OA", "Ana Ortaklığa Ait Özkaynaklar", "Parent Equity", 93_100_000_000.0),
            _row("2S", "Ödenmiş Sermaye", "Paid-in Capital", 1_380_000_000.0),
            _row("3A", "Hasılat", "Revenue", 125_000_000_000.0),
            _row("3B", "Brüt Kar (Zarar)", "Gross Profit", 37_500_000_000.0),
            _row("3D", "Esas Faaliyet Karı (Zararı)", "Operating Profit", 26_250_000_000.0),
            _row("3Z", "Dönem Karı (Zararı)", "Net Income", 18_500_000_000.0),
            _row("4A", "İşletme Faaliyetlerinden Nakit Akışları", "Operating Cash Flow", 28_000_000_000.0),
            _row("4B", "Yatırım Faaliyetlerinden Kaynaklanan Nakit Akışları", "Investing Cash Flow", -9_000_000_000.0),
            _row("4BA", "Maddi ve Maddi Olmayan Duran Varlık Alımları", "Capex", -7_500_000_000.0),
            _row("4C", "Finansman Faaliyetlerinden Nakit Akışları", "Financing Cash Flow", -4_000_000_000.0),
            _row("4D", "Amortisman ve İtfa Giderleri", "D&A", 6_500_000_000.0),
        ]
    return {"ok": True, "value": rows}


def build_isyatirim_hisse_tekil_json(
    symbol: str,
    *,
    days: int = 15,
    base_close: float = 310.0,
    end_day: date | None = None,
) -> dict[str, Any]:
    ref = _recent_weekday(end_day)
    rows: list[dict[str, Any]] = []
    cur = ref
    while len(rows) < days:
        if cur.weekday() < 5:
            close = round(base_close - len(rows) * 0.5, 2)
            rows.append(
                {
                    "HGDG_TARIH": cur.strftime("%d-%m-%Y"),
                    "HG_KAPANIS": close,
                    "HG_MIN": round(close - 3.0, 2),
                    "HG_MAX": round(close + 3.0, 2),
                    "HG_AOF": round(close + 0.25, 2),
                    "HG_HACIM": 1_550_000_000.0,
                    "HGDG_KAPANIS": close,
                    "HGDG_AOF": round(close + 0.25, 2),
                    "SERMAYE": 1_380_000_000.0,
                    "PD": round(close * 1_380_000_000.0, 2),
                    "HAO_PD": round(close * 690_000_000.0, 2),
                    "DOLAR_BAZLI_FIYAT": round(close / 34.5, 4),
                    "END_DEGER": 9850.0,
                }
            )
        cur -= timedelta(days=1)
    return {"ok": True, "value": list(reversed(rows))}


def build_isyatirim_one_endeks_json(
    symbol: str,
    *,
    last: float = 310.0,
    overnight_reset: bool = False,
    update_date: str | None = None,
) -> list[dict[str, Any]]:
    if update_date is None:
        day = _recent_weekday()
        update_date = f"{day.isoformat()}T18:09:59.000+03"
    if overnight_reset:
        return [
            {
                "symbol": symbol,
                "last": last,
                "open": 0.0,
                "high": 0.0,
                "low": 0.0,
                "dayClose": last,
                "quantity": 0,
                "volume": 0.0,
                "bid": 0.0,
                "ask": 0.0,
                "updateDate": update_date,
                "capital": 1_380_000_000.0,
                "equity": 93_100_000_000.0,
            }
        ]
    return [
        {
            "symbol": symbol,
            "last": last,
            "open": round(last - 2.0, 2),
            "high": round(last + 3.0, 2),
            "low": round(last - 3.5, 2),
            "dayClose": round(last - 4.0, 2),
            "quantity": 5_000_000,
            "volume": 1_550_000_000.0,
            "bid": round(last - 0.25, 2),
            "ask": last,
            "updateDate": update_date,
            "capital": 1_380_000_000.0,
            "equity": 93_100_000_000.0,
        }
    ]


def build_kap_disclosure_list(
    ticker: str = "THYAO",
    *,
    index: int = 1234567,
    subject: str = "Özel Durum Açıklaması (Genel)",
    summary: str = "Yeni filo genişleme sözleşmesi imzalandı",
    publish_dt: datetime | None = None,
) -> list[dict[str, Any]]:
    dt = publish_dt or (datetime.now(ISTANBUL_TZ) - timedelta(hours=1))
    return [
        {
            "disclosureIndex": index,
            "subject": subject,
            "summary": summary,
            "stockCodes": ticker,
            "relatedStocks": "",
            "publishDate": dt.strftime("%d.%m.%Y %H:%M:%S"),
            "kapTitle": f"{ticker} A.O.",
            "disclosureClass": "ODA",
            "disclosureType": "ODA",
            "attachmentCount": 1,
        }
    ]


def build_kap_detail_json(
    index: str = "1234567",
    *,
    ticker: str = "THYAO",
    summary: str = "Yeni filo genişleme sözleşmesi imzalandı",
) -> list[dict[str, Any]]:
    return [
        {
            "disclosure": {
                "disclosureBasic": {
                    "title": "Özel Durum Açıklaması (Genel)",
                    "summary": summary,
                    "companyTitle": f"{ticker} A.O.",
                }
            },
            "disclosureBody": [
                (
                    "<table>"
                    f"<tr><td>Özet Bilgi</td><td>{summary}</td></tr>"
                    "<tr><td>Açıklamalar</td><td>Şirketimiz yönetim kurulu kararı uyarınca 10 adet uçak alımına karar verilmiştir.</td></tr>"
                    "</table>"
                )
            ],
            "attachments": [{"fileName": f"ek_{index}.pdf"}],
        }
    ]


def build_tcmb_rate_html(rate_type: str) -> str:
    """Oldest-first TCMB rate table HTML; late_liquidity has 0.00 borrowing."""
    if rate_type == "policy":
        rows = [("23.01.2025", "45,00", "45,00"), ("20.03.2025", "42,50", "42,50"), ("20.11.2026", "40,00", "40,00")]
    elif rate_type == "overnight":
        rows = [("23.01.2025", "43,50", "46,50"), ("20.03.2025", "41,00", "44,00"), ("20.11.2026", "38,50", "41,50")]
    else:
        rows = [("23.01.2025", "0,00", "49,50"), ("20.03.2025", "0,00", "47,00"), ("20.11.2026", "0,00", "44,50")]
    trs = "".join(f"<tr><td>{d}</td><td>{b}</td><td>{lend}</td></tr>" for d, b, lend in rows)
    return f"<html><body><table><tr><th>Tarih</th><th>Borç Alma</th><th>Borç Verme</th></tr>{trs}</table></body></html>"


def build_tcmb_cpi_html() -> str:
    rows = [
        ("10-2026", "41,20", "2,15"),
        ("09-2026", "42,50", "2,30"),
        ("08-2026", "44,10", "2,40"),
        ("06-2026", "46,00", "1,95"),
        ("03-2026", "48,50", "2,80"),
        ("12-2025", "50,20", "1,65"),
    ]
    trs = "".join(f"<tr><td>{ym}</td><td>{yoy}</td><td>{mom}</td></tr>" for ym, yoy, mom in rows)
    return f"<html><body><table><tr><th>Ay-Yıl</th><th>Yıllık</th><th>Aylık</th></tr>{trs}</table></body></html>"


def build_tcmb_ppi_html() -> str:
    rows = [
        ("10-2026", "", "32,10", "", "1,75"),
        ("09-2026", "", "33,40", "", "1,85"),
        ("12-2013", "6,97", "", "1,11", ""),
    ]
    trs = "".join(
        f"<tr><td>{ym}</td><td>{c_y}</td><td>{y_y}</td><td>{c_m}</td><td>{y_m}</td></tr>"
        for ym, c_y, y_y, c_m, y_m in rows
    )
    return (
        "<html><body><table>"
        "<tr><td rowspan='2'>Tarih</td><td colspan='2'>Yıllık</td><td colspan='2'>Aylık</td></tr>"
        "<tr><td></td><td>ÜFE</td><td>Yİ-ÜFE</td><td>ÜFE</td><td>Yİ-ÜFE</td></tr>"
        f"{trs}</table></body></html>"
    )


def build_tcmb_fx_xml(
    bulletin_date: date | None = None,
    *,
    usd: float = 34.50,
    eur: float = 37.20,
    jpy_per_100: float = 22.50,
) -> str:
    day = bulletin_date or _recent_weekday()
    gbp = round(usd * 1.27, 4)
    chf = round(usd * 1.13, 4)
    cad = round(usd * 0.72, 4)
    return (
        f'<?xml version="1.0" encoding="UTF-8"?>'
        f'<Tarih_Date Tarih="{day:%d.%m.%Y}" Date="{day:%m/%d/%Y}">'
        f'<Currency Kod="USD" CurrencyCode="USD"><Unit>1</Unit><Isim>ABD DOLARI</Isim><CurrencyName>US DOLLAR</CurrencyName>'
        f"<ForexBuying>{usd - 0.05:.4f}</ForexBuying><ForexSelling>{usd:.4f}</ForexSelling>"
        f"<BanknoteBuying>{usd - 0.10:.4f}</BanknoteBuying><BanknoteSelling>{usd + 0.05:.4f}</BanknoteSelling></Currency>"
        f'<Currency Kod="EUR" CurrencyCode="EUR"><Unit>1</Unit><Isim>EURO</Isim><CurrencyName>EURO</CurrencyName>'
        f"<ForexBuying>{eur - 0.05:.4f}</ForexBuying><ForexSelling>{eur:.4f}</ForexSelling>"
        f"<BanknoteBuying>{eur - 0.10:.4f}</BanknoteBuying><BanknoteSelling>{eur + 0.05:.4f}</BanknoteSelling></Currency>"
        f'<Currency Kod="GBP" CurrencyCode="GBP"><Unit>1</Unit><Isim>İNGİLİZ STERLİNİ</Isim><CurrencyName>POUND STERLING</CurrencyName>'
        f"<ForexBuying>{gbp - 0.05:.4f}</ForexBuying><ForexSelling>{gbp:.4f}</ForexSelling>"
        f"<BanknoteBuying>{gbp - 0.10:.4f}</BanknoteBuying><BanknoteSelling>{gbp + 0.05:.4f}</BanknoteSelling></Currency>"
        f'<Currency Kod="CHF" CurrencyCode="CHF"><Unit>1</Unit><Isim>İSVİÇRE FRANGI</Isim><CurrencyName>SWISS FRANK</CurrencyName>'
        f"<ForexBuying>{chf - 0.05:.4f}</ForexBuying><ForexSelling>{chf:.4f}</ForexSelling>"
        f"<BanknoteBuying>{chf - 0.10:.4f}</BanknoteBuying><BanknoteSelling>{chf + 0.05:.4f}</BanknoteSelling></Currency>"
        f'<Currency Kod="JPY" CurrencyCode="JPY"><Unit>100</Unit><Isim>JAPON YENİ</Isim><CurrencyName>JAPENESE YEN</CurrencyName>'
        f"<ForexBuying>{jpy_per_100 - 0.10:.4f}</ForexBuying><ForexSelling>{jpy_per_100:.4f}</ForexSelling>"
        f"<BanknoteBuying>{jpy_per_100 - 0.20:.4f}</BanknoteBuying><BanknoteSelling>{jpy_per_100 + 0.10:.4f}</BanknoteSelling></Currency>"
        f'<Currency Kod="CAD" CurrencyCode="CAD"><Unit>1</Unit><Isim>KANADA DOLARI</Isim><CurrencyName>CANADIAN DOLLAR</CurrencyName>'
        f"<ForexBuying>{cad - 0.05:.4f}</ForexBuying><ForexSelling>{cad:.4f}</ForexSelling>"
        f"<BanknoteBuying>{cad - 0.10:.4f}</BanknoteBuying><BanknoteSelling>{cad + 0.05:.4f}</BanknoteSelling></Currency>"
        "</Tarih_Date>"
    )


_TR_MONTH_NAMES = (
    "", "Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran",
    "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık",
)


def _fmt_tr_date(d: date) -> str:
    return f"{d.day} {_TR_MONTH_NAMES[d.month]} {d.year}"


def build_tcmb_calendar_html() -> str:
    today = _recent_weekday()
    past_day = today - timedelta(days=20)
    next_day = today + timedelta(days=20)
    summary_day = next_day + timedelta(days=7)
    report_day = next_day + timedelta(days=14)
    return (
        "<html><body><table>"
        "<tr><th>PPK Toplantı Kararı</th><th>PPK Toplantı Özeti</th><th>Enflasyon Raporu</th></tr>"
        f"<tr><td>{_fmt_tr_date(past_day)}</td><td>{_fmt_tr_date(past_day + timedelta(days=5))}</td><td></td></tr>"
        f"<tr><td>{_fmt_tr_date(next_day)}</td><td>{_fmt_tr_date(summary_day)}</td><td>{_fmt_tr_date(report_day)}</td></tr>"
        "</table></body></html>"
    )


def build_tv_turkey_scan_json(
    symbols: Sequence[str],
    columns: Sequence[str],
    *,
    sentinel_symbols: set[str] | None = None,
    quote_epoch: int | None = None,
) -> dict[str, Any]:
    sentinel_symbols = sentinel_symbols or set()
    if quote_epoch is None:
        day = _recent_weekday()
        quote_epoch = int(datetime(day.year, day.month, day.day, 17, 45, tzinfo=ISTANBUL_TZ).timestamp())
    col_defaults: dict[str, Any] = {
        "close": 310.0,
        "open": 308.0,
        "high": 313.0,
        "low": 305.0,
        "volume": 5_000_000.0,
        "change": 1.64,
        "change_abs": 5.0,
        "close[1]": 305.0,
        "market_cap_basic": 427_800_000_000.0,
        "total_shares_outstanding": 1_380_000_000.0,
        "price_earnings_ttm": 8.4,
        "price_book_ratio": 1.35,
        "price_book_fq": 1.35,
        "total_revenue_ttm": 125_000_000_000.0,
        "net_income_ttm": 18_500_000_000.0,
        "fiscal_period_current": "2026-06-30",
        "Value.Traded": 1_550_000_000.0,
        "description": "Türk Hava Yolları",
        "type": "stock",
        "subtype": "common",
        "currency": "TRY",
        "update_time": quote_epoch,
        "update_mode": "delayed_streaming_900",
        "time": quote_epoch,
        "isin": "TRATHYAO91M5",
        "sector": "Transportation",
        "sector.tr": "Ulaştırma",
        "industry": "Airlines",
        "industry.tr": "Havayolları",
        "float_shares_percent_current": 50.2,
        "indexes": [{"proname": "BIST:XU100"}, {"proname": "BIST:XU030"}],
        "average_volume_30d_calc": 4_500_000.0,
        "earnings_per_share_basic_ttm": 13.4,
        "enterprise_value_ebitda_ttm": 5.2,
        "dividends_yield_current": 2.1,
        "dividends_yield": 2.1,
        "return_on_equity": 19.5,
        "net_margin": 14.8,
        "RSI": 54.2,
        "SMA50": 298.0,
        "SMA200": 275.0,
        "SMA50[1]": 297.0,
        "SMA200[1]": 274.5,
        "Recommend.All": 0.4,
        "relative_volume_10d_calc": 1.15,
        "price_52_week_high": 335.0,
        "price_52_week_low": 240.0,
        "Perf.W": 2.5,
        "Perf.1M": 6.2,
        "Perf.3M": 11.4,
        "Perf.YTD": 18.0,
        "Perf.Y": 24.0,
    }
    if symbols:
        target_syms = list(symbols)
    else:
        all_tickers, _ = _synthetic_universe_tickers()
        target_syms = all_tickers
    _, xu100_list = _synthetic_universe_tickers()
    xu100_set = set(xu100_list)
    data = []
    for sym in target_syms:
        bare = sym.split(":", 1)[-1].upper()
        if bare == "BADSYM":
            continue
        row_vals = []
        for col in columns:
            if bare in sentinel_symbols and col in ("price_earnings_ttm", "market_cap_basic", "RSI"):
                row_vals.append(1e100)
            elif col == "description":
                row_vals.append(f"{bare} A.Ş.")
            elif col == "isin":
                row_vals.append(f"TRA{bare[:5]:<5}".replace(" ", "X") + "91M5")
            elif col == "indexes":
                indexes = [{"proname": "BIST:XU100"}] if bare in xu100_set else []
                if bare in ("GARAN", "AKBNK"):
                    indexes.append({"proname": "BIST:XBANK"})
                row_vals.append(indexes)
            else:
                row_vals.append(col_defaults.get(col, 10.0))
        data.append({"s": f"BIST:{bare}", "d": row_vals})
    return {"totalCount": len(data), "data": data}


def build_tv_global_scan_json(tickers: Sequence[str], columns: Sequence[str]) -> dict[str, Any]:
    prices = {
        "FX_IDC:USDTRY": 34.55,
        "FX_IDC:EURTRY": 37.25,
        "FX_IDC:GBPTRY": 43.80,
        "OANDA:XAUUSD": 2650.0,
        "TVC:SILVER": 31.2,
        "FX:UKOIL": 74.5,
        "TVC:TR01Y": 42.1,
        "TVC:TR02Y": 40.5,
        "TVC:TR05Y": 35.0,
        "TVC:TR10Y": 30.2,
        "TVC:DXY": 104.2,
        "TVC:US10Y": 4.25,
        "ECONOMICS:TRINTR": 40.0,
        "ECONOMICS:TRIRYY": 41.2,
        "ECONOMICS:TRUR": 8.6,
        "ECONOMICS:TRGDPYY": 3.2,
        "ECONOMICS:TRBOT": -4.5,
        "ECONOMICS:USINTR": 4.5,
    }
    epoch = int(datetime.now(timezone.utc).timestamp())
    data = []
    for sym in tickers:
        close = prices.get(sym, 100.0)
        vals = []
        for col in columns:
            if col == "close":
                vals.append(close)
            elif col == "close[1]":
                vals.append(round(close * 0.995, 4))
            elif col == "change":
                vals.append(0.5)
            elif col == "change_abs":
                vals.append(round(close * 0.005, 4))
            elif col == "high":
                vals.append(round(close * 1.01, 4))
            elif col == "low":
                vals.append(round(close * 0.99, 4))
            elif col in ("time", "update_time"):
                vals.append(epoch)
            else:
                vals.append(1.0)
        data.append({"s": sym, "d": vals})
    return {"totalCount": len(data), "data": data}


def build_bist_index_csv(tickers: Sequence[str] | None = None) -> str:
    day = _recent_weekday()
    all_tickers, xu100 = _synthetic_universe_tickers()
    if tickers is not None:
        all_tickers = list(tickers)
        xu100 = list(tickers)
    xu100_set = set(xu100)
    lines = ["BILESEN KODU;BILESEN ADI;ENDEKS KODU;ENDEKS TURKCE ADI;ENDEKS INGILIZCE ADI;TARIH"]
    for t in all_tickers:
        lines.append(f"{t}.E;{t} A.Ş.;XUTUM;BIST TUM;BIST ALL;{day:%d.%m.%Y}")
        if t in xu100_set:
            lines.append(f"{t}.E;{t} A.Ş.;XU100;BIST 100;BIST 100;{day:%d.%m.%Y}")
        if t in ("THYAO", "GARAN", "BIMAS"):
            lines.append(f"{t}.E;{t} A.Ş.;XU030;BIST 30;BIST 30;{day:%d.%m.%Y}")
        if t in ("GARAN", "AKBNK"):
            lines.append(f"{t}.E;{t} A.Ş.;XBANK;BIST BANKA;BIST BANKS;{day:%d.%m.%Y}")
    return "\n".join(lines) + "\n"


def build_google_news_rss(ticker: str, company_name: str = "Türk Hava Yolları") -> str:
    now = datetime.now(timezone.utc)
    pub1 = (now - timedelta(hours=2)).strftime("%a, %d %b %Y %H:%M:%S GMT")
    pub2 = (now - timedelta(hours=5)).strftime("%a, %d %b %Y %H:%M:%S GMT")
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<rss version='2.0'><channel><title>Google News</title>"
        f"<item><title>{ticker} hisse rekor yolcu sayısına ulaştı - Ekonomi Gazetesi</title>"
        f"<link>https://news.example.com/{ticker.lower()}/yolcu?utm_source=gn&amp;fbclid=abc</link>"
        f"<pubDate>{pub1}</pubDate><source>Ekonomi Gazetesi</source>"
        f"<description>{company_name} finansal sonuçları açıklandı.</description></item>"
        f"<item><title>{ticker} borsa işlem hacmi arttı - Finans Haber</title>"
        f"<link>https://news.example.com/{ticker.lower()}/hacim</link>"
        f"<pubDate>{pub2}</pubDate><source>Finans Haber</source>"
        f"<description>{company_name} hisse senedi BIST 100 endeksinde öne çıktı.</description></item>"
        "<item><title>Aksa Enerji yeni santral yatırımı açıkladı - Enerji</title>"
        "<link>https://news.example.com/aksa-enerji/santral</link>"
        f"<pubDate>{pub1}</pubDate><source>Enerji</source>"
        "<description>Aksa Enerji kapasite artışı duyurdu.</description></item>"
        "</channel></rss>"
    )


def build_tv_calendar_json() -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    return {
        "result": [
            {
                "id": "ev-tr-1",
                "title": "TCMB One-Week Repo Rate",
                "country": "TR",
                "indicator": "Interest Rate",
                "category": "rate",
                "period": "Nov",
                "referenceDate": now.date().isoformat(),
                "source": "TCMB",
                "source_url": "https://www.tcmb.gov.tr",
                "actual": 40.0,
                "previous": 42.5,
                "forecast": 40.0,
                "unit": "%",
                "scale": None,
                "currency": "TRY",
                "importance": 1,
                "date": now.isoformat(),
            },
            {
                "id": "ev-us-1",
                "title": "US CPI YoY",
                "country": "US",
                "indicator": "CPI",
                "category": "inflation",
                "period": "Oct",
                "referenceDate": now.date().isoformat(),
                "source": "BLS",
                "source_url": "https://www.bls.gov",
                "actual": 2.6,
                "previous": 2.5,
                "forecast": 2.6,
                "unit": "%",
                "scale": None,
                "currency": "USD",
                "importance": 1,
                "date": (now + timedelta(hours=3)).isoformat(),
            },
        ]
    }


def build_doviz_calendar_json(country: str = "TR") -> dict[str, Any]:
    day = _recent_weekday()
    months = (
        "",
        "Ocak",
        "Şubat",
        "Mart",
        "Nisan",
        "Mayıs",
        "Haziran",
        "Temmuz",
        "Ağustos",
        "Eylül",
        "Ekim",
        "Kasım",
        "Aralık",
    )
    day_header = f"{day.day} {months[day.month]} {day.year}"
    return {
        "calendarHTML": (
            '<div id="calendar-content-1">'
            f'<div class="text-bold text-center">{day_header}</div>'
            "<table><tr>"
            "<td>14:00</td>"
            f"<td>{country}</td>"
            '<td><span class="importance high"></span></td>'
            "<td>TCMB Faiz Kararı</td>"
            "<td>%40,00</td>"
            "<td>%40,00</td>"
            "<td>%42,50</td>"
            "</tr></table></div>"
        )
    }


def build_ohlcv_df(days: int = 260, base_close: float = 310.0, interval: str = "1d") -> pd.DataFrame:
    """Build a realistic tz-aware Europe/Istanbul OHLCV DataFrame matching tradingview_chart."""
    end_dt = datetime.now(ISTANBUL_TZ).replace(hour=18, minute=0, second=0, microsecond=0)
    dates: list[datetime] = []
    cur = end_dt
    step = timedelta(minutes=15) if interval in ("15m", "30m") else timedelta(days=1)
    while len(dates) < days:
        if cur.weekday() < 5:
            dates.append(cur)
        cur -= step
    dates.reverse()
    rows = []
    for i, _dt in enumerate(dates):
        close = round(base_close * (0.88 + 0.12 * (i / max(1, days - 1))), 2)
        if interval == "1d" and i == days - 2:
            close = round(base_close - 5.0, 2)  # the scanner's close[1]: one provider, one previous close
        rows.append(
            {
                "Open": round(close - 1.5, 2),
                "High": round(close + 2.5, 2),
                "Low": round(close - 2.5, 2),
                "Close": close,
                "Volume": float(3_500_000 + i * 5_000),
            }
        )
    return pd.DataFrame(rows, index=pd.DatetimeIndex(dates, name="Date"))


# ---------------------------------------------------------------------------
# Programmable HTTP Mock Transport Router
# ---------------------------------------------------------------------------


class FakeUpstreamRouter:
    """Deterministic `httpx.MockTransport` handler with per-route failures, sequences & call log."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self._overrides: dict[str, deque[Callable[[httpx.Request], httpx.Response] | BaseException | int]] = {}
        self._sticky: dict[str, Callable[[httpx.Request], httpx.Response] | BaseException | int] = {}
        self.sentinel_symbols: set[str] = set()
        self.overnight_reset_symbols: set[str] = set()
        self.quote_epoch: int | None = None
        self.kap_summary_unit: str = "1000000TL"
        self.tcmb_fx_today_date: date = _recent_weekday()
        self.usd_rate: float = 34.50
        self.jpy_per_100: float = 22.50

    def count_matching(self, substring: str) -> int:
        return sum(1 for c in self.calls if substring in c["url"])

    def clear_calls(self) -> None:
        self.calls.clear()

    def set_sticky_error(self, substring: str, status_or_exc: int | BaseException) -> None:
        self._sticky[substring] = status_or_exc

    def clear_sticky(self, substring: str | None = None) -> None:
        if substring is None:
            self._sticky.clear()
        else:
            self._sticky.pop(substring, None)

    def push_sequence(
        self, substring: str, items: Sequence[int | BaseException | Callable[[httpx.Request], httpx.Response]]
    ) -> None:
        self._overrides[substring] = deque(items)

    def handle(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.calls.append({"method": request.method, "url": url})

        for substr, queue in self._overrides.items():
            if substr in url and queue:
                action = queue.popleft()
                return self._resolve_action(request, action)

        for substr, action in self._sticky.items():
            if substr in url:
                return self._resolve_action(request, action)

        return self._default_response(request)

    def _resolve_action(
        self,
        request: httpx.Request,
        action: int | BaseException | Callable[[httpx.Request], httpx.Response],
    ) -> httpx.Response:
        if isinstance(action, BaseException):
            raise action
        if isinstance(action, int):
            return httpx.Response(action, json={"error": f"HTTP {action}"}, request=request)
        return action(request)

    def _default_response(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        parsed = urlparse(url)
        qs = parse_qs(parsed.query)

        # TradingView turkey scanner
        if "scanner.tradingview.com/turkey/scan" in url:
            body = json.loads(request.content.decode("utf-8") or "{}")
            raw_tickers = body.get("symbols", {}).get("tickers") or []
            columns = body.get("columns") or []
            return httpx.Response(
                200,
                json=build_tv_turkey_scan_json(
                    raw_tickers,
                    columns,
                    sentinel_symbols=self.sentinel_symbols,
                    quote_epoch=self.quote_epoch,
                ),
                request=request,
            )

        # TradingView global scanner
        if "scanner.tradingview.com/global/scan" in url:
            body = json.loads(request.content.decode("utf-8") or "{}")
            raw_tickers = body.get("symbols", {}).get("tickers") or []
            columns = body.get("columns") or []
            return httpx.Response(200, json=build_tv_global_scan_json(raw_tickers, columns), request=request)

        # BIST index CSV
        if "borsaistanbul.com/datum/hisse_endeks_ds.csv" in url:
            return httpx.Response(200, text=build_bist_index_csv(), request=request)

        # KAP disclosure list
        if "kap.org.tr/tr/api/disclosure/members/byCriteria" in url:
            return httpx.Response(200, json=build_kap_disclosure_list(), request=request)

        # KAP disclosure detail
        if "kap.org.tr/tr/api/notification/attachment-detail/" in url:
            idx = url.rsplit("/", 1)[-1]
            return httpx.Response(200, json=build_kap_detail_json(idx), request=request)

        # KAP company directory, sectors, markets
        if "kap.org.tr/tr/bist-sirketler" in url:
            return httpx.Response(200, text=build_kap_directory_html(), request=request)
        if "kap.org.tr/tr/Sektorler" in url:
            return httpx.Response(200, text=build_kap_sectors_html(), request=request)
        if "kap.org.tr/tr/Pazarlar" in url:
            return httpx.Response(200, text=build_kap_markets_html(), request=request)

        # KAP financial summary
        if "kap.org.tr/tr/sirket-finansal-bilgileri/" in url:
            bank = "oid-0002" in url or "oid-0004" in url
            ticker = "GARAN" if "oid-0002" in url else ("AKBNK" if "oid-0004" in url else "THYAO")
            return httpx.Response(
                200,
                text=build_kap_financial_summary_html(ticker, unit=self.kap_summary_unit, bank=bank),
                request=request,
            )

        # KAP general company page & expected disclosure inquiry (reference_service)
        if "kap.org.tr/tr/sirket-bilgileri/" in url:
            return httpx.Response(200, text="<html><body><p>KAP Şirket</p></body></html>", request=request)
        if "kap.org.tr/tr/api/expected-disclosure-inquiry" in url:
            return httpx.Response(200, json=[], request=request)

        # İş Yatırım MaliTablo
        if "isyatirim.com.tr" in url and "MaliTablo" in url:
            group = (qs.get("financialGroup") or ["XI_29"])[0]
            periods: list[tuple[int, int]] = []
            for i in range(1, 5):
                y = qs.get(f"year{i}")
                p = qs.get(f"period{i}")
                if y and p:
                    periods.append((int(y[0]), int(p[0])))
            return httpx.Response(
                200,
                json=build_isyatirim_malitablo_json(periods, bank=(group == "UFRS")),
                request=request,
            )

        # İş Yatırım HisseTekil
        if "isyatirim.com.tr" in url and "HisseTekil" in url:
            sym = (qs.get("hisse") or ["THYAO"])[0].upper()
            return httpx.Response(200, json=build_isyatirim_hisse_tekil_json(sym), request=request)

        # İş Yatırım OneEndeks
        if "isyatirim.com.tr" in url and "OneEndeks" in url:
            sym = (qs.get("endeks") or ["THYAO"])[0].upper()
            if sym == "BADSYM":
                return httpx.Response(200, json=[], request=request)
            return httpx.Response(
                200,
                json=build_isyatirim_one_endeks_json(
                    sym,
                    overnight_reset=(sym in self.overnight_reset_symbols),
                ),
                request=request,
            )

        # TCMB rates
        if "tcmb.gov.tr" in url and "1+Hafta+Repo" in url:
            return httpx.Response(200, text=build_tcmb_rate_html("policy"), request=request)
        if "tcmb.gov.tr" in url and "faiz-oranlari" in url:
            return httpx.Response(200, text=build_tcmb_rate_html("overnight"), request=request)
        if "tcmb.gov.tr" in url and "Gec+Likidite" in url:
            return httpx.Response(200, text=build_tcmb_rate_html("late_liquidity"), request=request)

        # TCMB inflation
        if "tcmb.gov.tr" in url and "Uretici+Fiyatlari" in url:
            return httpx.Response(200, text=build_tcmb_ppi_html(), request=request)
        if "tcmb.gov.tr" in url and "enflasyon+verileri" in url:
            return httpx.Response(200, text=build_tcmb_cpi_html(), request=request)

        # TCMB calendar
        if "tcmb.gov.tr" in url and "takvim" in url.lower():
            return httpx.Response(200, text=build_tcmb_calendar_html(), request=request)

        # TCMB FX today & archive XML
        if "tcmb.gov.tr/kurlar/today.xml" in url:
            return httpx.Response(
                200,
                text=build_tcmb_fx_xml(self.tcmb_fx_today_date, usd=self.usd_rate, jpy_per_100=self.jpy_per_100),
                request=request,
            )
        if match := re.search(r"tcmb\.gov\.tr/kurlar/\d{6}/(\d{2})(\d{2})(\d{4})\.xml", url):
            d_day, d_month, d_year = int(match.group(1)), int(match.group(2)), int(match.group(3))
            b_date = date(d_year, d_month, d_day)
            return httpx.Response(
                200,
                text=build_tcmb_fx_xml(b_date, usd=self.usd_rate - 0.1, jpy_per_100=self.jpy_per_100),
                request=request,
            )

        # Google News RSS
        if "news.google.com/rss/search" in url:
            q_raw = (qs.get("q") or ["THYAO"])[0]
            ticker = "THYAO"
            for cand in DEFAULT_CORE_TICKERS:
                if cand in q_raw.upper():
                    ticker = cand
                    break
            return httpx.Response(200, text=build_google_news_rss(ticker), request=request)

        # TradingView economic calendar
        if "economic-calendar.tradingview.com/events" in url:
            return httpx.Response(200, json=build_tv_calendar_json(), request=request)

        # doviz.com economic calendar fallback
        if "doviz" in url or "calendarHTML" in url:
            country = (qs.get("country") or ["TR"])[0]
            return httpx.Response(200, json=build_doviz_calendar_json(country), request=request)

        return httpx.Response(404, json={"detail": f"Unmocked fake route: {url}"}, request=request)
