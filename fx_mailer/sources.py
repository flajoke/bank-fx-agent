from __future__ import annotations

import logging
import re
import xml.etree.ElementTree as ET
from datetime import datetime
from typing import Iterable
from urllib.parse import quote, urljoin

import feedparser
import httpx
from bs4 import BeautifulSoup
from tenacity import retry, stop_after_attempt, wait_fixed

from .models import BankRate, CurrencySnapshot, NewsItem
from .utils import compact_spaces, now_moscow, parse_ru_number, previous_calendar_day_str, strip_html

logger = logging.getLogger(__name__)

CITY_RATES_URL = "https://novosibirsk.1000bankov.ru/kurs/"
CBR_DAILY_XML_URL = "https://www.cbr.ru/scripts/XML_daily.asp"
GOOGLE_NEWS_RSS = "https://news.google.com/rss/search?q={query}&hl=ru&gl=RU&ceid=RU:ru"

BANKI_RATINGS_URL = CITY_RATES_URL

CURRENCY_LABELS = {"usd": "USD", "eur": "EUR", "aed": "AED"}
CBR_CODES = {"USD": "R01235", "EUR": "R01239", "AED": "R01230"}

PAIR_RE = re.compile(r"^\s*(\d{1,3}(?:[.,]\d{1,4})?)\s+(\d{1,3}(?:[.,]\d{1,4})?)\s*$")
SINGLE_PRICE_RE = re.compile(r"^\s*\d{1,3}[.,]\d{1,4}\s*$")
UPDATED_RE = re.compile(r"^(Сегодня|Вчера|\d{2}\.\d{2}\.\d{4})(?:\s+\d{2}:\d{2})?$", re.I)
ADDRESS_RE = re.compile(r"^(г\.\s*Новосибирск,|630\d{3},\s*г\.\s*Новосибирск,)", re.I)

TOP10_PRIORITY = [
    "Сбербанк",
    "ВТБ",
    "Газпромбанк",
    "Альфа-Банк",
    "Т-Банк",
    "Россельхозбанк",
    "Московский кредитный банк (МКБ)",
    "Банк ДОМ.РФ",
    "Совкомбанк",
    "Райффайзен Банк",
]

BANK_NAME_ALIASES = {
    "Сбербанк России": "Сбербанк",
    "СберБанк": "Сбербанк",
    "Сбербанк": "Сбербанк",
    "Банк ВТБ": "ВТБ",
    "ВТБ": "ВТБ",
    "Газпромбанк": "Газпромбанк",
    "Альфа-Банк": "Альфа-Банк",
    "Т-Банк": "Т-Банк",
    "Тинькофф Банк": "Т-Банк",
    "Россельхозбанк": "Россельхозбанк",
    "Московский кредитный банк": "Московский кредитный банк (МКБ)",
    "МКБ": "Московский кредитный банк (МКБ)",
    "Банк ДОМ.РФ": "Банк ДОМ.РФ",
    "Совкомбанк": "Совкомбанк",
    "Райффайзен Банк": "Райффайзен Банк",
    "Райффайзенбанк": "Райффайзен Банк",
}

SKIP_LINES = {
    "Банк",
    "покупает",
    "продает",
    "покупает продает",
    "Время обновления",
    "Забронировать валюту",
    "Бесплатный резерв валюты",
    "Резервирование валюты",
    "Отделения",
    "Кредиты",
    "Доллары США",
    "Евро",
}

STOP_MARKERS = [
    "Курс евро на сегодня",
    "Курс доллара на сегодня",
    "Обмен валюты онлайн",
    "Калькулятор валют",
    "Курс евро в банках России",
    "Лучшие курсы валют",
    "Прогнозы курсов валют",
    "Выгодные акции банков",
    "Новости курсов валют",
    "Курсы валют ЦБ РФ",
    "Совет",
]


class SourceClient:
    def __init__(self, timeout: int = 25) -> None:
        self.http = httpx.Client(
            timeout=timeout,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
                ),
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8",
            },
            follow_redirects=True,
        )

    def close(self) -> None:
        self.http.close()

    def now_report_label(self) -> str:
        return now_moscow().strftime("%d.%m.%Y %H:%M") + " МСК"

    @retry(stop=stop_after_attempt(3), wait=wait_fixed(2))
    def get_text(self, url: str) -> str:
        response = self.http.get(url)
        response.raise_for_status()
        return response.text

    def get_bytes(self, url: str) -> bytes:
        response = self.http.get(url)
        response.raise_for_status()
        return response.content

    def get_top_banks(self, limit: int = 10) -> list[str]:
        rows = self._parse_city_rows(self.get_text(CITY_RATES_URL))
        available = {row["bank_name"] for row in rows}
        top = [name for name in TOP10_PRIORITY if name in available]
        if len(top) < limit:
            for row in rows:
                name = row["bank_name"]
                if name not in top:
                    top.append(name)
                if len(top) >= limit:
                    break
        return top[:limit]

    def get_official_rates(self) -> dict[str, tuple[float, str]]:
        xml_bytes = self.get_bytes(CBR_DAILY_XML_URL)
        root = ET.fromstring(xml_bytes)
        result: dict[str, tuple[float, str]] = {}
        date_attr = root.attrib.get("Date", "")
        for valute in root.findall("Valute"):
            valute_id = valute.attrib.get("ID")
            if valute_id not in CBR_CODES.values():
                continue
            char_code = (valute.findtext("CharCode") or "").upper()
            value = parse_ru_number(valute.findtext("Value"))
            nominal = parse_ru_number(valute.findtext("Nominal")) or 1.0
            if value is None:
                continue
            result[char_code] = (round(value / nominal, 4), date_attr)
        return result

    def get_previous_official_rate(self, code: str, days_back: int) -> float | None:
        xml_bytes = self.get_bytes(f"{CBR_DAILY_XML_URL}?date_req={previous_calendar_day_str(days_back)}")
        root = ET.fromstring(xml_bytes)
        target_id = CBR_CODES[code]
        for valute in root.findall("Valute"):
            if valute.attrib.get("ID") != target_id:
                continue
            value = parse_ru_number(valute.findtext("Value"))
            nominal = parse_ru_number(valute.findtext("Nominal")) or 1.0
            if value is None:
                return None
            return round(value / nominal, 4)
        return None

    def get_city_rates(self, currency: str, city_name: str, city_slug: str, top_banks: list[str]) -> CurrencySnapshot:
        currency = currency.lower()
        html = self.get_text(CITY_RATES_URL)
        rows = self._parse_city_rows(html)

        page_text = compact_spaces(BeautifulSoup(html, "lxml").get_text("\n", strip=True))
        official_rate = None
        if currency == "usd":
            m = re.search(r"Официальный курс доллара США на сегодня\s*([0-9.,]+)", page_text, re.I)
            if m:
                official_rate = parse_ru_number(m.group(1))
        elif currency == "eur":
            m = re.search(r"курс евро\s*[–-]\s*([0-9.,]+)", page_text, re.I)
            if m:
                official_rate = parse_ru_number(m.group(1))
        official_date = now_moscow().strftime("%d.%m.%Y")

        if currency == "aed":
            return CurrencySnapshot(
                currency="AED",
                official_rate_rub=official_rate,
                official_date=official_date,
                bank_rates=[],
            )

        profile_urls = self._extract_profile_urls(html)

        selected_rows = [row for row in rows if row["bank_name"] in top_banks]
        bank_rates: list[BankRate] = []
        for row in selected_rows:
            if currency == "usd":
                buy = row["usd_buy"]
                sell = row["usd_sell"]
            else:
                buy = row["eur_buy"]
                sell = row["eur_sell"]

            profile_url = profile_urls.get(row["bank_name"])
            addresses = self._get_bank_addresses(profile_url) if profile_url else []
            if not addresses:
                addresses = [None]

            for address in addresses:
                bank_rates.append(
                    BankRate(
                        bank_name=row["bank_name"],
                        bank_url=profile_url,
                        city=city_name,
                        currency=CURRENCY_LABELS[currency],
                        buy_rub=buy,
                        sell_rub=sell,
                        address=address,
                        updated_at_text=row["updated"],
                        source_url=profile_url or CITY_RATES_URL,
                        has_new_notes=row["has_new_notes"],
                        office_name=None,
                    )
                )

        deduped: list[BankRate] = []
        seen = set()
        for item in bank_rates:
            key = (item.bank_name, item.currency, item.address or "", item.buy_rub, item.sell_rub)
            if key in seen:
                continue
            seen.add(key)
            deduped.append(item)

        return CurrencySnapshot(
            currency=CURRENCY_LABELS[currency],
            official_rate_rub=official_rate,
            official_date=official_date,
            bank_rates=deduped,
        )

    def _extract_profile_urls(self, html: str) -> dict[str, str]:
        soup = BeautifulSoup(html, "lxml")
        urls: dict[str, str] = {}
        for a in soup.find_all("a", href=True):
            text = compact_spaces(a.get_text(" ", strip=True))
            href = a["href"]
            if "/bank/" not in href:
                continue
            name = normalize_bank_name(text)
            if not is_bank_name_candidate(name):
                continue
            urls.setdefault(name, urljoin(CITY_RATES_URL, href))
        return urls

    def _get_bank_addresses(self, profile_url: str | None) -> list[str]:
        if not profile_url:
            return []
        office_url = build_offices_url(profile_url)
        try:
            html = self.get_text(office_url)
        except Exception as exc:
            logger.warning("Could not load office page %s: %s", office_url, exc)
            return []
        text = BeautifulSoup(html, "lxml").get_text("\n", strip=True)
        lines = [compact_spaces(x) for x in text.splitlines() if compact_spaces(x)]
        out: list[str] = []
        seen = set()
        for line in lines:
            if ADDRESS_RE.match(line) and line not in seen:
                seen.add(line)
                out.append(line)
        return out[:30]

    def _parse_city_rows(self, html: str) -> list[dict]:
        text = BeautifulSoup(html, "lxml").get_text("\n", strip=True)
        lines = [compact_spaces(x) for x in text.splitlines() if compact_spaces(x)]

        start_idx = None
        for i, line in enumerate(lines):
            if compact_spaces(line).lower() == "время обновления":
                start_idx = i + 1
                break
        if start_idx is None:
            logger.warning("Could not find rates table header on %s", CITY_RATES_URL)
            return []

        rows: list[dict] = []
        i = start_idx

        while i < len(lines):
            line = lines[i]
            if any(marker.lower() in line.lower() for marker in STOP_MARKERS):
                break

            if not is_bank_name_candidate(line):
                i += 1
                continue

            bank_name = normalize_bank_name(line)
            rate_pairs: list[tuple[float, float]] = []
            single_prices: list[float] = []
            updated = None
            has_new_notes = None

            j = i + 1
            scanned = 0
            while j < len(lines) and scanned < 40:
                cur = lines[j]
                cur_low = cur.lower()

                if any(marker.lower() in cur_low for marker in STOP_MARKERS):
                    break

                # Once we already have USD and EUR, the next bank name belongs to the next row.
                if is_bank_name_candidate(cur) and scanned > 0 and len(rate_pairs) >= 2:
                    break

                pair = parse_pair_line(cur)
                if pair:
                    rate_pairs.append(pair)
                else:
                    one_price = parse_single_price(cur)
                    if one_price is not None:
                        single_prices.append(one_price)
                        if len(single_prices) >= 2:
                            rate_pairs.append((single_prices[0], single_prices[1]))
                            single_prices = single_prices[2:]
                    elif UPDATED_RE.match(cur):
                        updated = cur
                    else:
                        if "нового образца" in cur_low or "синие" in cur_low:
                            has_new_notes = True
                        elif "старого образца" in cur_low or "без новых" in cur_low:
                            has_new_notes = False

                j += 1
                scanned += 1

            if len(rate_pairs) >= 2:
                rows.append(
                    {
                        "bank_name": bank_name,
                        "usd_buy": rate_pairs[0][0],
                        "usd_sell": rate_pairs[0][1],
                        "eur_buy": rate_pairs[1][0],
                        "eur_sell": rate_pairs[1][1],
                        "updated": updated,
                        "has_new_notes": has_new_notes,
                    }
                )
                i = j
            else:
                i += 1

        deduped: list[dict] = []
        seen = set()
        for row in rows:
            if row["bank_name"] in seen:
                continue
            seen.add(row["bank_name"])
            deduped.append(row)

        if not deduped:
            logger.warning("Rates table was found, but no bank rows were parsed from %s", CITY_RATES_URL)
        return deduped

    def get_news(self, queries: Iterable[str], limit_per_query: int = 5) -> list[NewsItem]:
        items: list[NewsItem] = []
        seen = set()
        for query in queries:
            url = GOOGLE_NEWS_RSS.format(query=quote(query))
            feed = feedparser.parse(url)
            for entry in feed.entries[:limit_per_query]:
                link = getattr(entry, "link", "")
                title = strip_html(getattr(entry, "title", ""))
                source = getattr(getattr(entry, "source", None), "title", "Google News")
                published = getattr(entry, "published", None)
                summary = strip_html(getattr(entry, "summary", ""))
                if not link or link in seen:
                    continue
                seen.add(link)
                items.append(NewsItem(title=title, link=link, published=published, source=source, summary=summary))
        return items


def parse_pair_line(value: str) -> tuple[float, float] | None:
    text = compact_spaces(value)
    # Avoid treating counters like "1 2" as currency prices.
    if "." not in text and "," not in text:
        return None
    m = PAIR_RE.match(text)
    if not m:
        return None
    buy = parse_ru_number(m.group(1))
    sell = parse_ru_number(m.group(2))
    if buy is None or sell is None:
        return None
    if not is_plausible_currency_price(buy) or not is_plausible_currency_price(sell):
        return None
    return buy, sell


def parse_single_price(value: str) -> float | None:
    text = compact_spaces(value)
    if not SINGLE_PRICE_RE.match(text):
        return None
    price = parse_ru_number(text)
    if price is None or not is_plausible_currency_price(price):
        return None
    return price


def is_plausible_currency_price(value: float) -> bool:
    return 10.0 <= value <= 300.0


def build_offices_url(profile_url: str) -> str:
    url = urljoin(CITY_RATES_URL, profile_url).split("#", 1)[0]
    if "offices=" in url:
        return url
    url = re.sub(r"/valuta/?$", "/", url)
    return url.rstrip("/") + "/?offices="


def normalize_bank_name(name: str) -> str:
    name = compact_spaces(name)
    return BANK_NAME_ALIASES.get(name, name)


def is_bank_name_candidate(value: str) -> bool:
    v = compact_spaces(value)
    if not v:
        return False
    if v in SKIP_LINES:
        return False
    if v.lower().startswith("image:"):
        return False
    if PAIR_RE.match(v) or SINGLE_PRICE_RE.match(v) or UPDATED_RE.match(v):
        return False
    if "Отделения" in v or "Кредиты" in v:
        return False
    if any(ch.isdigit() for ch in v):
        return False
    low = v.lower()
    if any(
        x in low
        for x in [
            "забронировать",
            "резерв",
            "курс зависит",
            "комиссия",
            "купюру",
            "покупает",
            "продает",
            "обмен только",
            "показать",
            "прогноз",
            "валютный",
            "калькулятор",
        ]
    ):
        return False
    return True
