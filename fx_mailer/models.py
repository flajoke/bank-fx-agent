from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class BankRate:
    bank_name: str
    bank_url: Optional[str]
    city: str
    currency: str
    buy_rub: Optional[float]
    sell_rub: Optional[float]
    address: Optional[str]
    updated_at_text: Optional[str]
    source_url: str
    has_new_notes: Optional[bool] = None
    office_name: Optional[str] = None


@dataclass
class CurrencySnapshot:
    currency: str
    official_rate_rub: Optional[float]
    official_date: str
    bank_rates: list[BankRate] = field(default_factory=list)


@dataclass
class NewsItem:
    title: str
    link: str
    published: Optional[str]
    source: str
    summary: str


@dataclass
class ForecastView:
    currency: str
    tomorrow_direction: str
    week_direction: str
    confidence: str
    rationale: list[str]
    sources: list[str]
