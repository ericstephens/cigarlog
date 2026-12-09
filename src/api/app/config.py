from pydantic import model_validator
from sqlalchemy.engine import make_url
from pydantic_settings import BaseSettings, SettingsConfigDict

_DEV_DATABASE_URL = "postgresql+asyncpg://cigarlog_app:CHANGE_ME@127.0.0.1:5433/cigarlog_db"
_DEV_KEYCLOAK_ADMIN_PASSWORD = "admin"


class Settings(BaseSettings):
    # "dev" allows the local defaults below. Anything else (the default) refuses
    # to start with them, so a deployed container can't silently use dev creds.
    APP_ENV: str = "prod"
    DATABASE_URL: str = _DEV_DATABASE_URL
    OIDC_ISSUER: str = "http://localhost:8081/realms/cigarlog"
    JWT_AUDIENCE: str = "cigarlog"
    DEBUG: bool = False
    CORS_ORIGINS: list[str] = ["http://localhost:5173", "http://localhost:3000"]

    # Keycloak admin — used by the registration endpoint to create new users.
    # Set KEYCLOAK_ADMIN_URL="" to disable (e.g. when using mock OIDC).
    KEYCLOAK_ADMIN_URL: str = "http://localhost:8081"
    KEYCLOAK_REALM: str = "cigarlog"
    KEYCLOAK_ADMIN_USER: str = "admin"
    KEYCLOAK_ADMIN_PASSWORD: str = _DEV_KEYCLOAK_ADMIN_PASSWORD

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
        if self.KEYCLOAK_ADMIN_URL and self.KEYCLOAK_ADMIN_PASSWORD == _DEV_KEYCLOAK_ADMIN_PASSWORD:
            problems.append("KEYCLOAK_ADMIN_PASSWORD")
        if problems:
            raise ValueError(
                f"APP_ENV={self.APP_ENV!r} but {', '.join(problems)} still use dev defaults. "
                "Set real values, or APP_ENV=dev for local runs."
            )
        return self


settings = Settings()
