from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import get_rate_limited_user
from app.models.database_models import User
from app.models.schemas import (
    WebhookLyricsRequest, WebhookHarmonyRequest,
    WebhookPoetRequest, WebhookEditorRequest
)
from app.services.llm import (
    analyze_lyrics_ai, analyze_harmony_ai,
    literary_editor_ai, poet_agent_ai
)

router = APIRouter()

# Все AI-эндпоинты дорогие (платный ключ провайдера) и работают с текстом
# пользователя, поэтому требуют аутентификации и подчиняются лимиту
# AI_RATE_LIMIT_PER_MINUTE (см. app/core/rate_limit.py).


@router.post("/webhook/analyze-lyrics")
async def analyze_lyrics(req: WebhookLyricsRequest, _user: User = Depends(get_rate_limited_user)):
    result = await analyze_lyrics_ai(req.chatInput, req.targetLanguage)
    if not result:
        raise HTTPException(status_code=502, detail="AI Provider failed to return valid analysis. Check backend logs.")
    return result


@router.post("/webhook/analyze-harmony")
async def analyze_harmony(req: WebhookHarmonyRequest, _user: User = Depends(get_rate_limited_user)):
    result = await analyze_harmony_ai(req.lyrics)
    if not result:
        raise HTTPException(status_code=502, detail="AI Provider failed to return harmony data.")
    return result


@router.post("/webhook/poet-agent")
async def poet_agent(req: WebhookPoetRequest, _user: User = Depends(get_rate_limited_user)):
    result = await poet_agent_ai(
        req.originalLyrics, req.analysis,
        req.metaphors, req.targetLanguage,
        req.literalTranslation
    )
    if not result:
        raise HTTPException(status_code=502, detail="AI Provider failed in Poet Agent phase.")
    return result


@router.post("/webhook/literary-editor")
async def literary_editor(req: WebhookEditorRequest, _user: User = Depends(get_rate_limited_user)):
    result = await literary_editor_ai(
        req.poetDraft, req.structure,
        req.mood, req.targetLanguage
    )
    if not result:
        raise HTTPException(status_code=502, detail="AI Provider failed in Literary Editor phase.")
    return result


@router.post("/mock-webhook")
async def mock_webhook():
    raise HTTPException(status_code=403, detail="Mocking is disabled.")
