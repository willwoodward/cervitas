"""Runtime settings, read from environment variables (optionally a .env file)."""

from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("CERVITAS_DATA_DIR", BASE_DIR / "data"))
RAW_DIR = DATA_DIR / "raw"
DB_PATH = Path(os.getenv("CERVITAS_DB", DATA_DIR / "cervitas.db"))
OUTBOX_DIR = Path(os.getenv("CERVITAS_OUTBOX_DIR", DATA_DIR / "outbox"))


def _load_dotenv() -> None:
    env = BASE_DIR / ".env"
    if not env.exists():
        return
    for line in env.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_dotenv()

PUBLIC_URL = os.getenv("CERVITAS_PUBLIC_URL", "http://localhost:8000").rstrip("/")
FRONTEND_URL = (os.getenv("CERVITAS_FRONTEND_URL") or PUBLIC_URL).rstrip("/")
ADMIN_TOKEN = os.getenv("CERVITAS_ADMIN_TOKEN", "")
CORS_ORIGINS = [o.strip() for o in os.getenv("CERVITAS_CORS_ORIGINS", "*").split(",") if o.strip()]

# HTTP politeness
USER_AGENT = os.getenv(
    "CERVITAS_USER_AGENT",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120 Safari/537.36 CervitasNI/0.1",
)
HTTP_TIMEOUT = float(os.getenv("CERVITAS_HTTP_TIMEOUT", "40"))

# LLM enrichment (optional). OpenAI when OPENAI_API_KEY is set, otherwise Claude (ANTHROPIC_API_KEY or
# an `ant auth login` profile). With neither, items keep the source's own summary.
LLM_ENABLED = os.getenv("CERVITAS_LLM", "auto")  # auto | on | off
LLM_PROVIDER = os.getenv("CERVITAS_LLM_PROVIDER") or ("openai" if os.getenv("OPENAI_API_KEY") else "anthropic")
# Most items summarised per run (daily cap). Raise it for a one-off backfill.
ENRICH_LIMIT = int(os.getenv("CERVITAS_ENRICH_LIMIT") or 300)
LLM_MODEL = os.getenv("CERVITAS_LLM_MODEL") or ("gpt-6-luna" if LLM_PROVIDER == "openai" else "claude-opus-5-6")

# Email
# file (writes .eml + .html to data/outbox) | smtp | resend. "auto" picks resend/smtp when configured.
EMAIL_BACKEND = os.getenv("CERVITAS_EMAIL_BACKEND", "auto")
# `or`, not a getenv default: GitHub passes an unset variable as an empty string.
EMAIL_FROM = os.getenv("CERVITAS_EMAIL_FROM") or "Cervitas NI <hello@cervitasni.net>"
SMTP_HOST = os.getenv("SMTP_HOST", "")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
SMTP_SSL = os.getenv("SMTP_SSL", "") == "1" or SMTP_PORT == 465
RESEND_API_KEY = os.getenv("RESEND_API_KEY", "")
# Public URL of the email images (header + type icons), served by the site from /email
EMAIL_ASSET_URL = os.getenv("CERVITAS_EMAIL_ASSET_URL", f"{FRONTEND_URL}/email").rstrip("/")
POSTAL_ADDRESS = os.getenv("CERVITAS_POSTAL_ADDRESS", "")
# Sample emails from the website: per-address and per-IP limits
SAMPLE_PER_EMAIL_PER_DAY = int(os.getenv("CERVITAS_SAMPLE_PER_EMAIL_PER_DAY", "2"))
SAMPLE_PER_IP_PER_HOUR = int(os.getenv("CERVITAS_SAMPLE_PER_IP_PER_HOUR", "5"))

# Payments (optional)
STRIPE_SECRET_KEY = os.getenv("STRIPE_SECRET_KEY", "")
STRIPE_WEBHOOK_SECRET = os.getenv("STRIPE_WEBHOOK_SECRET", "")
STRIPE_PRICE_ORG = os.getenv("STRIPE_PRICE_ORG", "")
STRIPE_PRICE_SUPPORTER = os.getenv("STRIPE_PRICE_SUPPORTER", "")

for d in (DATA_DIR, RAW_DIR, OUTBOX_DIR):
    d.mkdir(parents=True, exist_ok=True)
