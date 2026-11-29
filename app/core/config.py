import os

from dotenv import load_dotenv
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings

load_dotenv()

# Секреты, которые нельзя использовать в проде: пустые строки и исторические
# placeholder-значения из README/.env.example.
WEAK_JWT_SECRETS = {
    "",
    "placeholder-secret-change-me",
    "your_super_secret_jwt_key_here",
    "CHANGE_ME",
}
JWT_SECRET_MIN_LENGTH = 32


class Settings(BaseSettings):
    PROJECT_NAME: str = "LyricAI Studio"
    API_V1_STR: str = "/api/v1"

    # Fail-fast: у секрета нет рабочего дефолта. validate_default=True нужен,
    # чтобы проверка срабатывала и когда переменная вообще отсутствует.
    JWT_SECRET: str = Field(default="", validate_default=True)
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24  # 1 day

    DATABASE_URL: str = os.getenv("DATABASE_URL", "sqlite:///./users.db")
    FRONTEND_URL: str = os.getenv("FRONTEND_URL", "http://127.0.0.1:8080")

    # CORS: только явно разрешённые origin'ы фронтенда (через запятую).
    # '*'+credentials недопустимо: браузер отражает любой Origin, и чужой сайт
    # получает доступ к API от имени пользователя.
    CORS_ORIGINS: str = os.getenv(
        "CORS_ORIGINS", "http://127.0.0.1:8080,http://localhost:8080"
    )

    # AI Services. Ключ не имеет дефолта: без него AI-эндпоинты вернут 502,
    # но приложение останется работоспособным для остальных сценариев.
    POLZA_API_KEY: str = ""
    POLZA_BASE_URL: str = os.getenv("POLZA_BASE_URL", "https://polza.ai/api/v1")

    # Защита платного ключа: сколько AI-запросов в минуту разрешено одному пользователю.
    AI_RATE_LIMIT_PER_MINUTE: int = 10

    @field_validator("JWT_SECRET")
    @classmethod
    def _validate_jwt_secret(cls, value: str) -> str:
        secret = (value or "").strip()
        if secret in WEAK_JWT_SECRETS:
            raise RuntimeError(
                "JWT_SECRET не задан или содержит placeholder-значение. "
                'Сгенерируйте секрет: python -c "import secrets;print(secrets.token_urlsafe(48))" '
                "и запишите его в .env как JWT_SECRET=<значение>."
            )
        if len(secret) < JWT_SECRET_MIN_LENGTH:
            raise RuntimeError(
                f"JWT_SECRET слишком короткий: {len(secret)} символов, "
                f"требуется не менее {JWT_SECRET_MIN_LENGTH}."
            )
        return secret

    @field_validator("CORS_ORIGINS")
    @classmethod
    def _validate_cors_origins(cls, value: str) -> str:
        origins = [o.strip().rstrip("/") for o in (value or "").split(",") if o.strip()]
        if not origins:
            raise RuntimeError("CORS_ORIGINS пуст: укажите хотя бы один origin фронтенда.")
        if "*" in origins:
            raise RuntimeError(
                "CORS_ORIGINS не может содержать '*': перечислите origin'ы явно, "
                "например http://127.0.0.1:8080"
            )
        for origin in origins:
            if not origin.startswith(("http://", "https://")):
                raise RuntimeError(
                    f"CORS_ORIGINS: некорректный origin {origin!r}, ожидается http(s)://host[:port]"
                )
        return ",".join(origins)

    @property
    def cors_origins(self) -> list[str]:
        return [o for o in self.CORS_ORIGINS.split(",") if o]

    model_config = {
        "env_file": ".env",
        "case_sensitive": False,
        "extra": "ignore"
    }

settings = Settings()
