from __future__ import annotations

import html
import logging
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo


logger = logging.getLogger(__name__)

PRICE_RE = re.compile(r"^\d{1,3}(?:[\s\u00a0]?\d{3})*(?:[.,]\d+)?\s*₽?$")
UPDATED_RE = re.compile(r"^(?:Обновлено|Обновление:)\s*", re.I)
ADDRESS_HINTS = (
    "ул.", "пр-кт", "просп", "д.", "м.", "пл.", "наб.", "ш.", "бул.", "пер.", "мкр", "проезд", "аллея"
)
NOISE_SUBSTRINGS = (
    "вопрос-ответ", "диалог", "репутацион", "кредитн", "ипотек", "каско", "рко", "вклад", "страхован"
)


def parse_ru_number(value: str | None) -> float | None:
    if not value:
        return None
    cleaned = value.replace("₽", "").replace(" ", "").replace("\xa0", "").replace(",", ".")
    cleaned = re.sub(r"[^0-9.\-]", "", cleaned)
    if not cleaned:
        return None
    try:
        return float(cleaned)
    except ValueError:
        logger.debug("Could not parse number: %s", value)
        return None


def looks_like_price_line(value: str | None) -> bool:
    if not value:
        return False
    return bool(PRICE_RE.fullmatch(value.strip()))


def looks_like_updated_line(value: str | None) -> bool:
    return bool(value and UPDATED_RE.match(value.strip()))


def looks_like_address_line(value: str | None) -> bool:
    if not value:
        return False
    v = compact_spaces(value)
    if any(h in v for h in ADDRESS_HINTS):
        return True
    return v.startswith("г. ") or v.startswith("Новосибирская обл.")


def looks_like_noise_line(value: str | None) -> bool:
    if not value:
        return True
    v = compact_spaces(value).lower()
    if v in {
        "подробнее", "о банке", "покупка", "продажа", "все курсы", "я покупаю", "я продаю",
        "сумма", "найти адрес или метро", "можно зарезервировать", "со скидкой", "получить скидку",
        "пункты обмена на карте", "показать на карте", "все фильтры", "найти рядом", "есть резерв",
        "открыты сейчас", "без комиссии", "популярные", "конвертер валют", "по курсу цб рф",
    }:
        return True
    if any(x in v for x in NOISE_SUBSTRINGS):
        return True
    if v.endswith("обменных пунктов") or "обменных пунктов по вашим параметрам не найдено" in v:
        return True
    return False


def now_moscow() -> datetime:
    return datetime.now(ZoneInfo("Europe/Moscow"))


def today_str() -> str:
    return now_moscow().strftime("%d.%m.%Y")


def previous_calendar_day_str(days_back: int) -> str:
    return (now_moscow() - timedelta(days=days_back)).strftime("%d/%m/%Y")


def strip_html(value: str) -> str:
    text = re.sub(r"<[^>]+>", " ", value or "")
    return html.unescape(re.sub(r"\s+", " ", text)).strip()


def compact_spaces(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()
