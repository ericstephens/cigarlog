"""Settings refuse dev-default / unsafe credentials outside APP_ENV=dev."""
import pytest
from pydantic import ValidationError

from app.config import Settings

REAL_URL = "postgresql+asyncpg://cigarlog_app:s3cr3t-Long-Value@db:5432/cigarlog_db"
REAL_OIDC = "https://auth.example.com/realms/cigarlog"
REAL_CORS = ["https://app.example.com", "https://admin.example.com"]


def _prod(**kw):
    base = {
        "APP_ENV": "prod",
        "DATABASE_URL": REAL_URL,
        "OIDC_ISSUER": REAL_OIDC,
        "CORS_ORIGINS": REAL_CORS,
    }
    base.update(kw)
    return Settings(_env_file=None, **base)


def test_dev_allows_defaults():
    Settings(_env_file=None, APP_ENV="dev")


def test_prod_accepts_real_credentials():
    _prod()


@pytest.mark.parametrize(
    "url",
    [
        "postgresql+asyncpg://cigarlog_app:CHANGE_ME@127.0.0.1:5433/cigarlog_db",
        "postgresql+asyncpg://cigarlog_app:@db/cigarlog_db",
        "postgresql+asyncpg://cigarlog_app@db/cigarlog_db",
        "postgresql+asyncpg://postgres:s3cr3t-Long-Value@db/cigarlog_db",
        "not a url",
    ],
)
def test_prod_rejects_unsafe_database_url(url):
    with pytest.raises(ValidationError, match="DATABASE_URL"):
        _prod(DATABASE_URL=url)


def test_prod_rejects_all_defaults():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, APP_ENV="prod")
