# FX Agent

FX Agent is a small Python service that collects currency exchange information for a configured Russian city (Novosibirsk as example), builds an HTML report, and sends it by email on a daily schedule.

The current report includes:

- bank exchange rates for USD and EUR;
- official Central Bank of Russia rates for USD, EUR, and AED;
- bank office/address information when it is available from the source;
- a simple directional forecast based on recent official-rate movement and news signals;
- source links used in the report.

## How it works

The application loads settings from environment variables, collects rates from public sources, builds an HTML report, and sends it through SMTP.

Main data sources:

- `1000bankov.ru` - city-level bank exchange rates and bank pages;
- `cbr.ru` - official Central Bank of Russia XML daily rates;
- Google News RSS - news context for the forecast block.

The scheduler is configured through environment variables. When started normally, the process stays running and sends the report once per day at the configured time.

## Project structure

```text
.
├── main.py                 # Entry point and scheduler
├── fx_mailer/
│   ├── config.py           # Environment-based settings
│   ├── forecast.py         # Forecast logic
│   ├── mailer.py           # SMTP email sender
│   ├── models.py           # Data models
│   ├── report.py           # HTML report builder
│   ├── sources.py          # Data collection and parsing
│   └── utils.py            # Utility functions
├── .env.example            # Example environment configuration
└── README.md
```

## Requirements

- Python 3.11+ is recommended.
- SMTP credentials for the mailbox that will send reports.

Install dependencies from your project requirements file, for example:

```Windows  
cp .env.example .env  
python -m venv .venv  
.\.venv\Scripts\Activate.ps1  
python -m pip install --upgrade pip  
pip install -r requirements.txt  
```

.env.example:

```env
# SMTP
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USER=your_email@gmail.com
SMTP_PASSWORD=your_app_password
FROM_EMAIL=your_email@gmail.com
FROM_NAME=FX Agent

# Comma-separated recipients
RECIPIENTS=recipient@example.com,another@example.com

# Scheduler
SEND_HOUR_MSK=12
SEND_MINUTE_MSK=0
TIMEZONE=Europe/Moscow

# City and source settings
CITY_NAME=Новосибирск
CITY_SLUG=novosibirsk
TOP_BANKS_COUNT=10
REQUEST_TIMEOUT=25

# Runtime
LOG_LEVEL=INFO
RUN_ON_START=false
```

### Important security note

Use an app password or dedicated SMTP credential. Never commit real passwords, tokens, or `.env` files to the repository.

## Usage

Run once and send the report immediately:

```bash
python main.py run-once
```

Run in scheduled mode:

```bash
python main.py
```

In scheduled mode, the process remains active and sends the report once per day according to:

- `SEND_HOUR_MSK`
- `SEND_MINUTE_MSK`
- `TIMEZONE`

For example, with this configuration:

```env
SEND_HOUR_MSK=12
SEND_MINUTE_MSK=0
TIMEZONE=Europe/Moscow
```

FX Agent sends the report every day at 12:00 Moscow time, as long as the Python process is still running.

If `RUN_ON_START=true`, the application also sends one report immediately after startup, then continues running on the daily schedule.

## Running continuously

The scheduler only works while the process is alive. For regular production use, run the application through a process manager or operating system scheduler.

## Development notes

- Keep parsing logic isolated in `fx_mailer/sources.py`.
- Keep email formatting in `fx_mailer/report.py`.
- Keep credentials and runtime configuration in `.env` only.
- Do not commit generated reports, logs, virtual environments, or local database files.

## Troubleshooting

### The email is not sent

Check SMTP credentials, app-password settings, recipient addresses, and whether the provider allows SMTP access.

### Bank rates are empty

The source website may have changed its HTML structure or may have returned a different page to the HTTP client. Check logs first, then inspect `fx_mailer/sources.py`.

### The scheduled report did not arrive

Make sure the process was running at the configured send time and that the machine was not asleep, offline, or restarted.
