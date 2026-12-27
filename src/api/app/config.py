from pydantic import NonNegativeInt, PositiveInt, model_validator
from sqlalchemy.engine import make_url
from pydantic_settings import BaseSettings, SettingsConfigDict

_DEV_DATABASE_URL = "postgresql+asyncpg://cigarlog_app:CHANGE_ME@127.0.0.1:5433/cigarlog_db"


class Settings(BaseSettings):
    # "dev" allows the local defaults below. Anything else (the default) refuses
    # to start with them, so a deployed container can't silently use dev creds.
    APP_ENV: str = "prod"
    DATABASE_URL: str = _DEV_DATABASE_URL
    OIDC_ISSUER: str = "http://localhost:8081/realms/cigarlog"
    JWT_AUDIENCE: str = "cigarlog"
    DEBUG: bool = False
    CORS_ORIGINS: list[str] = ["http://localhost:5173", "http://localhost:3000"]
    # Per user (spec NFR-X7)
    RATE_LIMIT_READS_PER_MINUTE: PositiveInt = 600
    RATE_LIMIT_WRITES_PER_MINUTE: PositiveInt = 60
    # Per client IP, signed in or not. Above one user's reads + writes.
    RATE_LIMIT_IP_REQUESTS_PER_MINUTE: PositiveInt = 1500
    # Proxies we run in front of the API (AWS: 1, the ALB). Too high a value lets
    # clients forge their IP.
    TRUSTED_PROXIES: NonNegativeInt = 0
    MAX_BODY_BYTES: PositiveInt = 256 * 1024
    MAX_IMPORT_BODY_BYTES: PositiveInt = 10 * 1024 * 1024

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @model_validator(mode="after")
    def _no_dev_credentials_outside_dev(self) -> "Settings":
        if self.APP_ENV == "dev":
            return self
        problems = []
        try:
            db = make_url(self.DATABASE_URL)
        except Exception:
            db = None
        if (
            db is None
            or self.DATABASE_URL == _DEV_DATABASE_URL
            or not db.password
            or db.password in ("CHANGE_ME", "changeme", "password")
            or db.username == "postgres"  # superuser bypasses RLS
        ):
            problems.append("DATABASE_URL")
        if self.OIDC_ISSUER.startswith("http://localhost"):
            problems.append("OIDC_ISSUER (localhost)")
        if any(o.startswith("http://localhost") for o in self.CORS_ORIGINS):
            problems.append("CORS_ORIGINS (localhost)")
        if problems:
            raise ValueError(
                f"APP_ENV={self.APP_ENV!r} but {', '.join(problems)} still use dev defaults. "
                "Set real values, or APP_ENV=dev for local runs."
            )
        return self


settings = Settings()
