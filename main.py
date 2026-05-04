from __future__ import annotations

import logging
import sys

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

from fx_mailer.config import Settings
from fx_mailer.forecast import ForecastEngine
from fx_mailer.mailer import send_html_email
from fx_mailer.report import build_html_report, build_subject
from fx_mailer.sources import CITY_RATES_URL, CBR_DAILY_XML_URL, SourceClient


def setup_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )


def collect_news_queries() -> list[str]:
    return [
        "site:cbr.ru Банк России ключевая ставка рубль",
        "site:reuters.com ruble oil Russia central bank",
        "site:1000bankov.ru рубль доллар евро май 2026",
    ]


def run_job(settings: Settings) -> None:
    logger = logging.getLogger("fx_agent")
    logger.info("Job started")
    source = SourceClient(timeout=settings.request_timeout)
    try:
        top_banks = source.get_top_banks(limit=settings.top_banks_count)
        logger.info("Top banks parsed: %s", top_banks)

        snapshots = {
            "USD": source.get_city_rates("usd", settings.city_name, settings.city_slug, top_banks),
            "EUR": source.get_city_rates("eur", settings.city_name, settings.city_slug, top_banks),
            "AED": source.get_city_rates("aed", settings.city_name, settings.city_slug, top_banks),
        }
        logger.info(
            "Bank offers parsed: USD=%d EUR=%d AED=%d",
            len(snapshots["USD"].bank_rates),
            len(snapshots["EUR"].bank_rates),
            len(snapshots["AED"].bank_rates),
        )

        official = source.get_official_rates()
        for code, snapshot in snapshots.items():
            if code in official:
                snapshot.official_rate_rub = official[code][0]
                snapshot.official_date = official[code][1]

        previous_day_rates = {code: source.get_previous_official_rate(code, 1) for code in snapshots}
        week_ago_rates = {code: source.get_previous_official_rate(code, 7) for code in snapshots}

        news_items = source.get_news(collect_news_queries(), limit_per_query=4)
        forecasts = ForecastEngine().build_forecasts(
            snapshots=snapshots,
            previous_day_rates=previous_day_rates,
            week_ago_rates=week_ago_rates,
            news_items=news_items,
        )

        source_links = [
            CITY_RATES_URL,
            CBR_DAILY_XML_URL,
        ]
        html = build_html_report(
            city_name=settings.city_name,
            top_banks=top_banks,
            snapshots=snapshots,
            forecasts=forecasts,
            source_links=source_links,
            generated_at=source.now_report_label(),
        )
        subject = build_subject(settings.city_name)
        send_html_email(
            smtp_host=settings.smtp_host,
            smtp_port=settings.smtp_port,
            smtp_user=settings.smtp_user,
            smtp_password=settings.smtp_password,
            from_email=settings.from_email,
            from_name=settings.from_name,
            recipients=settings.recipients,
            subject=subject,
            html_body=html,
        )
        logger.info("Email sent successfully to %s", settings.recipients)
    finally:
        source.close()


def main(argv: list[str]) -> int:
    settings = Settings.load()
    settings.validate()
    setup_logging(settings.log_level)
    logger = logging.getLogger("fx_agent")

    if len(argv) > 1 and argv[1] == "run-once":
        run_job(settings)
        return 0

    scheduler = BlockingScheduler(timezone=settings.timezone)
    scheduler.add_job(
        run_job,
        CronTrigger(hour=settings.send_hour_msk, minute=settings.send_minute_msk, timezone=settings.timezone),
        args=[settings],
        id="daily_fx_email",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )

    logger.info(
        "Scheduler started. Daily send time: %02d:%02d (%s)",
        settings.send_hour_msk,
        settings.send_minute_msk,
        settings.timezone,
    )

    if settings.run_on_start:
        logger.info("RUN_ON_START=true, executing immediate send")
        run_job(settings)

    scheduler.start()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
