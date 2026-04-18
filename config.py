import os
import re
from dotenv import load_dotenv

load_dotenv()


def _required(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"Missing required env var: {name}")
    return value


def _digits(s: str) -> str:
    return re.sub(r"\D", "", s or "")


BOT_TOKEN = _required("BOT_TOKEN")

DB_HOST = os.environ.get("DB_HOST", "localhost")
DB_PORT = int(os.environ.get("DB_PORT", "5432"))
DB_NAME = _required("DB_NAME")
DB_USER = _required("DB_USER")
DB_PASSWORD = os.environ.get("DB_PASSWORD") or None

S3_ENDPOINT = _required("S3_ENDPOINT")
S3_ACCESS_KEY = _required("S3_ACCESS_KEY")
S3_SECRET_KEY = _required("S3_SECRET_KEY")
S3_REGION = os.environ.get("S3_REGION", "us-east-1")
S3_BUCKET = _required("S3_BUCKET")
S3_PUBLIC_URL = os.environ.get("S3_PUBLIC_URL") or None

ALLOWED_PHONES = {
    _digits(p)
    for p in os.environ.get("ALLOWED_PHONES", "").split(",")
    if _digits(p)
}

if not ALLOWED_PHONES:
    raise RuntimeError("ALLOWED_PHONES must contain at least one phone number")


def is_phone_allowed(phone: str) -> bool:
    return _digits(phone) in ALLOWED_PHONES
