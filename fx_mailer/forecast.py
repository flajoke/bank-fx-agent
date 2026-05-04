from __future__ import annotations

from collections import defaultdict

from .models import CurrencySnapshot, ForecastView, NewsItem


POSITIVE_RUB_TERMS = [
    "высокая ключевая ставка",
    "ключевую ставку",
    "снизить инфляцию",
    "укрепился рубль",
    "укрепление рубля",
    "рост цен на нефть",
    "higher oil prices",
    "oil prices rose",
    "tight supplies",
]

NEGATIVE_RUB_TERMS = [
    "ослабление рубля",
    "риск для рубля",
    "доллар дороже",
    "давление на рубль",
    "падение нефти",
    "fall in oil",
    "softer oil",
    "sanctions",
    "blockade",
]


class ForecastEngine:
    def build_forecasts(
        self,
        snapshots: dict[str, CurrencySnapshot],
        previous_day_rates: dict[str, float | None],
        week_ago_rates: dict[str, float | None],
        news_items: list[NewsItem],
    ) -> dict[str, ForecastView]:
        news_score = self._score_news(news_items)
        forecasts: dict[str, ForecastView] = {}
        for currency, snapshot in snapshots.items():
            code = snapshot.currency
            today = snapshot.official_rate_rub
            prev = previous_day_rates.get(code)
            week = week_ago_rates.get(code)
            score = news_score
            rationale: list[str] = []
            sources = sorted({n.link for n in news_items[:8]})

            if today is not None and prev is not None:
                if today < prev:
                    score -= 1
                    rationale.append(
                        f"Официальный курс ЦБ по {code} ниже, чем днём ранее ({today:.4f} против {prev:.4f} RUB), это локально в пользу более сильного рубля."
                    )
                elif today > prev:
                    score += 1
                    rationale.append(
                        f"Официальный курс ЦБ по {code} выше, чем днём ранее ({today:.4f} против {prev:.4f} RUB), это локально в пользу более слабого рубля."
                    )

            if today is not None and week is not None:
                if today < week:
                    score -= 1
                    rationale.append(
                        f"За неделю официальный курс {code} снизился ({today:.4f} против {week:.4f} RUB), значит за последние дни рубль в этой паре укреплялся."
                    )
                elif today > week:
                    score += 1
                    rationale.append(
                        f"За неделю официальный курс {code} вырос ({today:.4f} против {week:.4f} RUB), значит за последние дни рубль в этой паре слабел."
                    )

            tomorrow_direction = self._direction_from_score(score)
            week_direction = self._direction_from_score(score, weekly=True)
            confidence = self._confidence(score)

            if news_score < 0:
                rationale.append("Новостной фон в сумме чуть больше поддерживает рубль, чем иностранные валюты.")
            elif news_score > 0:
                rationale.append("Новостной фон в сумме скорее давит на рубль и поддерживает иностранные валюты.")
            else:
                rationale.append("Новостной фон смешанный, без сильного перекоса в одну сторону.")

            forecasts[code] = ForecastView(
                currency=code,
                tomorrow_direction=tomorrow_direction,
                week_direction=week_direction,
                confidence=confidence,
                rationale=rationale,
                sources=sources,
            )
        return forecasts

    def _score_news(self, items: list[NewsItem]) -> int:
        score = 0
        for item in items:
            text = f"{item.title} {item.summary}".lower()
            for term in POSITIVE_RUB_TERMS:
                if term.lower() in text:
                    score -= 1
            for term in NEGATIVE_RUB_TERMS:
                if term.lower() in text:
                    score += 1
        return score

    def _direction_from_score(self, score: int, weekly: bool = False) -> str:
        if score <= -2:
            return "скорее подешевеет к RUB"
        if score == -1:
            return "скорее останется около текущих значений или чуть снизится"
        if score == 0:
            return "скорее останется около текущих значений"
        if score == 1:
            return "скорее останется около текущих значений или чуть вырастет"
        return "скорее подорожает к RUB"

    def _confidence(self, score: int) -> str:
        s = abs(score)
        if s >= 3:
            return "средняя"
        if s == 2:
            return "умеренная"
        return "низкая"
