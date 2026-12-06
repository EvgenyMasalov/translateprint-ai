from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.core.languages import LANGUAGE_VALUES

# Пределы для пароля: bcrypt учитывает максимум 72 байта (в 5.x на большем
# значении бросает ValueError), поэтому длина ограничена сверху, а не «как-нибудь».
PASSWORD_MIN = 12
PASSWORD_MAX = 72

# User Schemas
class UserBase(BaseModel):
    email: EmailStr
    first_name: str
    last_name: str

class _EmailInput(BaseModel):
    email: EmailStr

    @field_validator("email")
    @classmethod
    def _normalize_email(cls, value: str) -> str:
        # SQLite сравнивает строки с учётом регистра: без нормализации
        # "User@x.com" и "user@x.com" — два разных аккаунта на один ящик.
        return value.strip().lower()

class UserRegister(_EmailInput):
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=PASSWORD_MIN, max_length=PASSWORD_MAX)

class UserLogin(_EmailInput):
    # Верхняя граница защищает от исключения bcrypt; нижнюю не ставим,
    # чтобы не отрезать от входа пользователей со старыми короткими паролями.
    password: str = Field(min_length=1, max_length=200)

class UserUpdate(BaseModel):
    first_name: str | None = None
    last_name: str | None = None

class UserResponse(UserBase):
    id: str
    avatar_url: str | None = None
    contribution_level: str
    stats: dict

    model_config = ConfigDict(from_attributes=True)

# Song Schemas
class SongBase(BaseModel):
    title: str
    lyrics: str

class SongCreate(SongBase):
    id: str | None = None
    structure: str | None = None
    metaphors: str | None = None
    mood: str | None = None
    translation: str | None = None
    refined_lyrics: str | None = None
    target_language: str | None = None
    musical_key: str | None = None
    bpm: str | None = None
    chords_verse: str | None = None
    chords_chorus: str | None = None

class SongResponse(SongCreate):
    id: str
    user_id: str
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)

# Other Schemas
class Token(BaseModel):
    access_token: str
    token_type: str

# Лимиты для AI-эндпоинтов: ограничивают размер промпта (стоимость вызова)
# и защищают от запросов-«бомб» на мегабайты текста.
MAX_AI_TEXT = 20_000
MAX_LANGUAGE = 50
# ~6 МБ аудио после декодирования: минута opus весит порядка 100-200 КБ,
# запас покрывает длинную запись, но не превращает запрос в бомбу.
MAX_AUDIO_BASE64 = 8_000_000


class _TargetLanguageInput(BaseModel):
    """Общая часть запросов, которым нужен язык перевода.

    Список языков живёт в одном месте — app/core/languages.py. Неизвестный
    язык отвергается с 422: иначе он молча уходит в промпт, и модель начинает
    выдумывать перевод на несуществующий язык.
    """

    targetLanguage: str = Field(min_length=2, max_length=MAX_LANGUAGE)

    @field_validator("targetLanguage")
    @classmethod
    def _supported_language(cls, value: str) -> str:
        if value not in LANGUAGE_VALUES:
            raise ValueError("Unsupported target language.")
        return value


class WebhookLyricsRequest(_TargetLanguageInput):
    chatInput: str = Field(min_length=1, max_length=MAX_AI_TEXT)

class WebhookHarmonyRequest(BaseModel):
    lyrics: str = Field(min_length=1, max_length=MAX_AI_TEXT)

class WebhookPoetRequest(_TargetLanguageInput):
    analysis: str = Field(default="", max_length=MAX_AI_TEXT)
    literalTranslation: str = Field(default="", max_length=MAX_AI_TEXT)
    originalLyrics: str = Field(min_length=1, max_length=MAX_AI_TEXT)
    metaphors: str = Field(default="", max_length=MAX_AI_TEXT)

class WebhookEditorRequest(_TargetLanguageInput):
    poetDraft: str = Field(min_length=1, max_length=MAX_AI_TEXT)
    structure: str = Field(default="", max_length=MAX_AI_TEXT)
    mood: str = Field(default="", max_length=MAX_AI_TEXT)

class WebhookTranscribeRequest(BaseModel):
    # Аудио приходит в base64: это избавляет от зависимости python-multipart
    # и позволяет переиспользовать общий JSON-путь apiFetch на клиенте.
    audio_base64: str = Field(min_length=16, max_length=MAX_AUDIO_BASE64)
    mime_type: str = Field(default="audio/webm", max_length=64)
    language: str | None = Field(default=None, max_length=MAX_LANGUAGE)

#
# Поддержка проекта: тестовый режим.
# Суммы тарифов и цель кампании живут здесь, чтобы фронтенд и бэкенд считали
# прогресс одинаково. Деньги не списываются — записывается только факт вклада.
DONATION_TIERS: dict[str, int] = {"Supporter": 5, "Artist": 15, "Label": 49}
DONATION_GOAL_USD = 1000
DONATION_MAX_USD = 1000


class DonationCreate(BaseModel):
    tier: str = Field(min_length=3, max_length=32)
    # Необязательно: если не передано, берётся цена тарифа.
    amount_usd: int | None = Field(default=None, ge=1, le=DONATION_MAX_USD)

    @field_validator("tier")
    @classmethod
    def _known_tier(cls, value: str) -> str:
        if value not in DONATION_TIERS:
            raise ValueError("Unknown support tier.")
        return value