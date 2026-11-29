from pydantic import Field, field_validator
from pydantic_settings import BaseSettings
import os
from dotenv import load_dotenv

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

    # AI Services. Ключ не имеет дефолта: без него AI-эндпоинты вернут 502,
    # но приложение останется работоспособным для остальных сценариев.
    POLZA_API_KEY: str = ""
    POLZA_BASE_URL: str = os.getenv("POLZA_BASE_URL", "https://polza.ai/api/v1")

    # Защита платного ключа: сколько AI-запросов в минуту разрешено одному пользователю.
    AI_RATE_LIMIT_PER_MINUTE: int = 10

    # LLM Webhooks (legacy, оставлены для обратной совместимости)
    N8N_ANALYZE_LYRICS_URL: str = os.getenv("N8N_ANALYZE_LYRICS_URL", "https://your-n8n.instance/webhook/analyze-lyrics")
    N8N_POET_AGENT_URL: str = os.getenv("N8N_POET_AGENT_URL", "https://your-n8n.instance/webhook/poet-agent")
    N8N_LITERARY_EDITOR_URL: str = os.getenv("N8N_LITERARY_EDITOR_URL", "https://your-n8n.instance/webhook/literary-editor")
    N8N_ANALYZE_HARMONY_URL: str = os.getenv("N8N_ANALYZE_HARMONY_URL", "https://your-n8n.instance/webhook/analyze-harmony")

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

    model_config = {
        "env_file": ".env",
        "case_sensitive": False,
        "extra": "ignore"
    }

settings = Settings()
