from __future__ import annotations

from collections import defaultdict
from html import escape

from .models import BankRate, CurrencySnapshot, ForecastView

CURRENCIES = ["USD", "EUR", "AED"]


def build_html_report(
    city_name: str,
    top_banks: list[str],
    snapshots: dict[str, CurrencySnapshot],
    forecasts: dict[str, ForecastView],
    source_links: list[str],
    generated_at: str,
) -> str:
    rates_by_bank_currency: dict[str, dict[str, list[BankRate]]] = defaultdict(lambda: defaultdict(list))

    for snapshot in snapshots.values():
        for item in snapshot.bank_rates:
            rates_by_bank_currency[item.bank_name][snapshot.currency].append(item)

    banks_with_offices = [bank for bank in top_banks if any(rates_by_bank_currency.get(bank, {}).get(code) for code in CURRENCIES)]

    parts: list[str] = []
    parts.append("<html><body style='font-family:Arial,sans-serif;font-size:14px;line-height:1.45;color:#111'>")
    parts.append(f"<h2>Курсы валют по банкам — {escape(city_name)}</h2>")
    parts.append(f"<p><b>Отчет сформирован:</b> {escape(generated_at)}</p>")

    parts.append("<h3>Официальный курс ЦБ РФ</h3><ul>")
    for code in CURRENCIES:
        snapshot = snapshots[code]
        parts.append(
            f"<li><b>{escape(code)}</b>: <b>{_fmt(snapshot.official_rate_rub)}</b> RUB, действует с даты ЦБ: {escape(snapshot.official_date)}</li>"
        )
    parts.append("</ul>")

    if banks_with_offices:
        parts.append("<h3>Банки и пункты обмена</h3>")
        for bank in banks_with_offices:
            parts.append(f"<h4 style='margin-bottom:6px'>{escape(bank)}</h4>")
            for code in CURRENCIES:
                offices = rates_by_bank_currency.get(bank, {}).get(code, [])
                if not offices:
                    continue
                parts.append(f"<p style='margin:6px 0 4px 0'><b>{escape(code)}</b></p>")
                parts.append("<table border='1' cellspacing='0' cellpadding='6' style='border-collapse:collapse;margin-bottom:10px;min-width:820px'>")
                parts.append(
                    "<tr><th>Адрес / точка</th><th>Покупка</th><th>Продажа</th><th>Новые купюры</th><th>Обновлено</th><th>Источник</th></tr>"
                )
                for rate in _sorted_offices(offices):
                    address = _fmt_address(rate)
                    new_notes = _fmt_new_notes(rate.has_new_notes)
                    updated = rate.updated_at_text or "—"
                    source_url = rate.source_url or "#"
                    parts.append("<tr>")
                    parts.append(f"<td>{escape(address)}</td>")
                    parts.append(f"<td>{escape(_fmt(rate.buy_rub))}</td>")
                    parts.append(f"<td>{escape(_fmt(rate.sell_rub))}</td>")
                    parts.append(f"<td>{escape(new_notes)}</td>")
                    parts.append(f"<td>{escape(updated)}</td>")
                    parts.append(f"<td><a href='{escape(source_url)}'>ссылка</a></td>")
                    parts.append("</tr>")
                parts.append("</table>")
    else:
        parts.append("<p><b>По банкам из топ-10 не найдено опубликованных пунктов обмена в этом городе.</b></p>")

    if not snapshots["AED"].bank_rates:
        parts.append("<p><b>AED:</b> банковские котировки по отделениям не опубликованы в текущем источнике. Показывается только официальный курс ЦБ и прогноз.</p>")

    parts.append("<h3>Оценка направления курса</h3>")
    for code in CURRENCIES:
        forecast = forecasts[code]
        parts.append(f"<h4>{escape(code)}</h4>")
        parts.append(
            f"<p><b>На завтра:</b> {escape(forecast.tomorrow_direction)}<br>"
            f"<b>На неделю:</b> {escape(forecast.week_direction)}<br>"
            f"<b>Уверенность:</b> {escape(forecast.confidence)}</p>"
        )
        parts.append("<ul>")
        for item in forecast.rationale:
            parts.append(f"<li>{escape(item)}</li>")
        parts.append("</ul>")
        if forecast.sources:
            parts.append("<p><b>Источники для оценки:</b></p><ul>")
            for src in forecast.sources[:6]:
                parts.append(f"<li><a href='{escape(src)}'>{escape(src)}</a></li>")
            parts.append("</ul>")

    parts.append("<h3>Базовые источники</h3><ul>")
    for link in source_links:
        parts.append(f"<li><a href='{escape(link)}'>{escape(link)}</a></li>")
    parts.append("</ul></body></html>")
    return "\n".join(parts)


def build_subject(city_name: str) -> str:
    return f"Курсы валют по банкам РФ — {city_name} — USD / EUR / AED"


def _fmt(value: float | None) -> str:
    if value is None:
        return "—"
    return f"{value:.4f}".rstrip("0").rstrip(".")


def _fmt_new_notes(value: bool | None) -> str:
    if value is True:
        return "есть"
    if value is False:
        return "нет"
    return "не указано"


def _fmt_address(rate: BankRate) -> str:
    if rate.office_name and rate.address:
        return f"{rate.office_name} — {rate.address}"
    if rate.address:
        return rate.address
    if rate.office_name:
        return rate.office_name
    return "см. страницу отделений банка"


def _sorted_offices(offices: list[BankRate]) -> list[BankRate]:
    return sorted(offices, key=lambda x: (x.address or "", x.buy_rub or 0, x.sell_rub or 0))
