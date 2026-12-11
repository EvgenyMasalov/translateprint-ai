import base64
import binascii

from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import get_rate_limited_user
from app.core.logging import log
from app.models.database_models import User
from app.models.schemas import (
    WebhookEditorRequest,
    WebhookHarmonyRequest,
    WebhookLyricsRequest,
    WebhookPoetRequest,
    WebhookTranscribeRequest,
)
from app.services.llm import (
    analyze_harmony_ai,
    analyze_lyrics_ai,
    literary_editor_ai,
    poet_agent_ai,
    transcribe_audio,
)

router = APIRouter()

# Все AI-эндпоинты дорогие (платный ключ провайдера) и работают с текстом
# пользователя, поэтому требуют аутентификации и подчиняются лимиту
# AI_RATE_LIMIT_PER_MINUTE (см. app/core/rate_limit.py).


# Подсказка для 502: чаще всего это не наш баг, а недоступная модель.
# Провайдер отвечает 503 SERVICE_UNAVAILABLE или 429, и обе стадии (основная
# и резервная) могут упереться в это одновременно.
_PROVIDER_HINT = " The provider may be temporarily unavailable — try again later."


@router.post("/webhook/analyze-lyrics")
async def analyze_lyrics(req: WebhookLyricsRequest, _user: User = Depends(get_rate_limited_user)):
    result, model_used = await analyze_lyrics_ai(req.chatInput, req.targetLanguage)
    if not result:
        raise HTTPException(
            status_code=502,
            detail="AI Provider failed to return valid analysis. Check backend logs." + _PROVIDER_HINT,
        )
    return {**result, "model_used": model_used}


@router.post("/webhook/analyze-harmony")
async def analyze_harmony(req: WebhookHarmonyRequest, _user: User = Depends(get_rate_limited_user)):
    result = await analyze_harmony_ai(req.lyrics)
    if not result:
        raise HTTPException(
            status_code=502,
            detail="AI Provider failed to return harmony data." + _PROVIDER_HINT,
        )
    return result


@router.post("/webhook/poet-agent")
async def poet_agent(req: WebhookPoetRequest, _user: User = Depends(get_rate_limited_user)):
    result, model_used = await poet_agent_ai(
        req.originalLyrics, req.analysis,
        req.metaphors, req.targetLanguage,
        req.literalTranslation
    )
    if not result:
        raise HTTPException(
            status_code=502,
            detail="AI Provider failed in Poet Agent phase." + _PROVIDER_HINT,
        )
    return {**result, "model_used": model_used}


@router.post("/webhook/transcribe")
async def transcribe(req: WebhookTranscribeRequest, user: User = Depends(get_rate_limited_user)):
    """Речь в текст: кнопка Record в редакторе.

    Аудио приходит в base64 (см. WebhookTranscribeRequest), дальше уходит
    провайдеру как multipart. Стоимость зависит от длительности записи
    (whisper-large-v3-turbo — 0.048 ₽/мин), поэтому лимит тот же, что у
    остальных AI-вызовов.
    """
    try:
        audio = base64.b64decode(req.audio_base64, validate=True)
    except (binascii.Error, ValueError):
        log.warning("stt.invalid_base64 user_id=%s", user.id)
        raise HTTPException(status_code=422, detail="Audio payload is not valid base64.")

    if not audio:
        raise HTTPException(status_code=422, detail="Audio payload is empty.")

    text = await transcribe_audio(audio, req.mime_type, req.language)
    return {"text": text}


@router.post("/webhook/literary-editor")
async def literary_editor(req: WebhookEditorRequest, _user: User = Depends(get_rate_limited_user)):
    result, model_used = await literary_editor_ai(
        req.poetDraft, req.structure,
        req.mood, req.targetLanguage
    )
    if not result:
        raise HTTPException(
            status_code=502,
            detail="AI Provider failed in Literary Editor phase." + _PROVIDER_HINT,
        )
    return {**result, "model_used": model_used}
