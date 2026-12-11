import json
import re
import time

import httpx
from fastapi import HTTPException

from app.core.config import settings
from app.core.logging import log
from app.core.prompts import (
    DEEP_POLISH_PROMPT,
    HARMONY_ANALYSIS_PROMPT,
    LYRICS_ANALYSIS_PROMPT,
    POET_AGENT_PROMPT,
)

# Available Models (verified against Polza catalog + benchmark; prices in RUB per 1M tokens)
MODELS = {
    "lyrics": "google/gemini-3.1-flash-lite",           # 14.9 / 89.4 — анализ текста + построчник
    "harmony": "tencent/hy-mt2-1.8b",                   # 5.2 / 21.0  — Musical Harmony (выбор заказчика)
    "agent_manuscript": "thedrummer/skyfall-36b-v2",    # 65.1 / 94.7 — поэтическая обработка
    # Замена агента, когда Skyfall недоступна (постоянный 429 у Parasail).
    # Замер на реальной задаче: 2.3 с и 0.41 ₽ за черновик, стих естественный,
    # смысл сохранён — быстрее и точнее, чем haiku.
    "agent_fallback": "anthropic/claude-sonnet-5.5",    # 191.9 / 959.7
    "edited_results": "google/gemini-4-neon",           # 177.6 / 887.8 — литературная редактура (reasoning обязателен)
    "fallback": "anthropic/claude-haiku-5.5"            # 12.1 / 60.4 — страховка в бюджете 500 ₽/1M
}

# Транскрипция речи: openai/whisper-large-v3-turbo — самый дешёвый STT
# в каталоге провайдера (0.048 ₽ за минуту аудио, проверено по каталогу и
# живому вызову). Для сравнения: gigaam-v3 0.25 ₽/мин, whisper-1 0.73 ₽/мин.
STT_MODEL = "openai/whisper-large-v3-turbo"
STT_TIMEOUT = 180.0

# Короткий «карантин» для модели, которая только что ответила 429/5xx.
# Провайдеры вроде Parasail держат лимит не секундами, поэтому повторять
# запрос к той же модели на каждом действии пользователя бессмысленно: это
# только добавляет задержку. После серии отказов пауза растёт (10 мин → 20 →
# 40 → 1 час), а успешный ответ сбрасывает счётчик.
MODEL_COOLDOWN_SECONDS = 600
MODEL_COOLDOWN_MAX_SECONDS = 3600
_unavailable_until: dict[str, float] = {}
_failure_strikes: dict[str, int] = {}


def _mark_unavailable(model: str, reason: str = "") -> None:
    strikes = _failure_strikes.get(model, 0) + 1
    _failure_strikes[model] = strikes
    seconds = min(MODEL_COOLDOWN_SECONDS * (2 ** (strikes - 1)), MODEL_COOLDOWN_MAX_SECONDS)
    _unavailable_until[model] = time.monotonic() + seconds
    log.warning("llm.cooldown model=%s reason=%s seconds=%d strikes=%d",
                model, reason or "unknown", seconds, strikes)


def _is_cooling_down(model: str) -> bool:
    return _unavailable_until.get(model, 0.0) > time.monotonic()


def _mark_available(model: str) -> None:
    _unavailable_until.pop(model, None)
    _failure_strikes.pop(model, None)


def reset_model_cooldowns() -> None:
    """Сбрасывает карантин — нужен тестам и ручной проверке моделей."""
    _unavailable_until.clear()
    _failure_strikes.clear()


async def call_polza_ai(prompt: str, model: str, temperature: float = 0.1):
    """Один вызов провайдера.

    В логи уходят только метрики (модель, размеры, тайминги, токены):
    текст промпта и ответа — это пользовательский контент.
    """
    api_key = settings.POLZA_API_KEY.strip("<> ")
    if not api_key or "placeholder" in api_key:
        log.error("llm.not_configured reason=missing_or_placeholder_key")
        raise HTTPException(
            status_code=503,
            detail="AI provider is not configured: POLZA_API_KEY is missing. "
                   "Set it in .env and restart the backend.",
        )

    started = time.monotonic()
    log.info("llm.request model=%s prompt_chars=%d temperature=%.1f",
             model, len(prompt), temperature)

    async with httpx.AsyncClient(timeout=300.0, trust_env=False) as client:
        try:
            headers = {
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json"
            }

            payload = {
                "model": model,
                "messages": [
                    {"role": "system", "content": "You are a specialized musical and poetic assistant. You MUST return your response as a valid JSON object ONLY. DO NOT use conversational text. ALL KEYS MUST BE IN ENGLISH."},
                    {"role": "user", "content": prompt}
                ],
                # Потолок, а не расход: платим за фактические токены. Большой запас
                # нужен reasoning-моделям: у claude-haiku уходит ~1100 токенов на
                # размышления, а у gemini-4-neon reasoning обязателен и на коротком
                # черновике съедает ~1500-2000 токенов, иначе ответ обрезается.
                "max_tokens": 12000,
                "temperature": temperature
            }

            if "claude" in model or "gpt" in model:
                payload["response_format"] = { "type": "json_object" }

            response = await client.post(
                f"{settings.POLZA_BASE_URL}/chat/completions",
                headers=headers,
                json=payload
            )

            elapsed_ms = int((time.monotonic() - started) * 1000)

            if response.is_error:
                # Тело ошибки провайдера не логируем: оно может эхом содержать
                # фрагменты запроса. Достаточно статуса и размера.
                log.error("llm.http_error model=%s status=%d body_chars=%d elapsed_ms=%d",
                          model, response.status_code, len(response.text), elapsed_ms)
                if response.status_code in (401, 403):
                    raise HTTPException(
                        status_code=503,
                        detail="AI provider rejected the credentials (POLZA_API_KEY). "
                               "Check the key in .env and restart the backend.",
                    )
                # 429 — исчерпан лимит у вышестоящего провайдера (например,
                # Parasail), 5xx — его шлюз лежит. Обе ситуации не проходят за
                # секунды, поэтому модель временно исключаем из цепочки.
                if response.status_code == 429 or response.status_code >= 500:
                    _mark_unavailable(model, reason=f"http_{response.status_code}")
                return None

            result = response.json()
            if 'choices' not in result or not result['choices']:
                log.error("llm.empty_choices model=%s elapsed_ms=%d", model, elapsed_ms)
                return None

            content = result['choices'][0]['message']['content'].strip()
            usage = result.get("usage") or {}
            log.info(
                "llm.response model=%s status=%d content_chars=%d prompt_tokens=%s "
                "completion_tokens=%s elapsed_ms=%d",
                model, response.status_code, len(content),
                usage.get("prompt_tokens"), usage.get("completion_tokens"), elapsed_ms,
            )

            # --- GIBBERISH DETECTION ---
            weird_markers = ["╨", "╤", "тА", "╥Р", "╢"]
            weird_count = sum(content.count(m) for m in weird_markers)
            if weird_count > 50 or "KilledByNotEnoughNGrams" in content:
                log.warning("llm.gibberish model=%s content_chars=%d markers=%d",
                            model, len(content), weird_count)
                return None

            # JSON extraction
            if "```json" in content:
                content = content.split("```json")[1].split("```")[0].strip()
            elif "```" in content:
                content = content.split("```")[1].split("```")[0].strip()

            if not content.startswith("{"):
                start = content.find("{")
                end = content.rfind("}")
                if start != -1 and end != -1:
                    content = content[start:end+1]

            def repair_json(bad_json):
                fixed = bad_json.strip()
                try:
                    return json.loads(fixed)
                except json.JSONDecodeError:
                    pass

                # Repair newlines and commas
                fixed = re.sub(r'("\s*)\n\s*("[\w_]+"\s*:)', r'\1,\n\2', fixed)
                fixed = fixed.replace('\\n', '[[_NL_]]').replace('\\"', '[[_Q_]]')
                fixed = fixed.replace('\n', '\\n').replace('\r', '')
                fixed = re.sub(r'\\n\s*([\{\}\[\]\:\,])', r'\1', fixed)
                fixed = re.sub(r'([\{\}\[\]\:\,])\s*\\n', r'\1', fixed)
                fixed = fixed.replace('[[_NL_]]', '\\n').replace('[[_Q_]]', '\\"')
                fixed = re.sub(r',\s*([\}\]])', r'\1', fixed)

                try:
                    return json.loads(fixed)
                except Exception:
                    schema_keys = ["poetDraft", "metaphors", "structure_output", "mood_output", "poet_output", "key", "bpm", "chords_verse", "chords_chorus", "editor_output"]
                    extracted = {}
                    for key in schema_keys:
                        m = re.search(f'"{key}"\\s*:\\s*"(.+?)"(?=\\s*,\\s*"|\\s*\\}})', fixed, re.DOTALL)
                        if m:
                            extracted[key] = m.group(1).replace('\\n', '\n')
                    return extracted if extracted else None

            parsed = repair_json(content)
            if parsed:
                log.debug("llm.json_parsed model=%s", model)
                return parsed

            log.warning("llm.json_unparsed model=%s content_chars=%d", model, len(content))
            return None

        except HTTPException:
            # Явные ошибки конфигурации ключа не должны превращаться в безликий 502.
            raise
        except httpx.TimeoutException as exc:
            # P9: раньше таймаут был неотличим от «модель вернула мусор».
            log.error("llm.timeout model=%s elapsed_ms=%d",
                      model, int((time.monotonic() - started) * 1000))
            raise HTTPException(
                status_code=504,
                detail="AI provider timed out. Try again later.",
            ) from exc
        except httpx.RequestError as exc:
            log.error("llm.network_error model=%s error=%s elapsed_ms=%d",
                      model, type(exc).__name__, int((time.monotonic() - started) * 1000))
            raise HTTPException(
                status_code=503,
                detail="AI provider is unreachable. Try again later.",
            ) from exc
        except Exception:
            log.exception("llm.unexpected_error model=%s", model)
            return None
        finally:
            log.debug("llm.finished model=%s elapsed_ms=%d",
                      model, int((time.monotonic() - started) * 1000))


async def transcribe_audio(audio: bytes, mime_type: str = "audio/webm",
                           language: str | None = None) -> str:
    """Распознаёт речь из аудио через провайдера и возвращает текст.

    Бросает HTTPException с понятным кодом: 503 — ключ/сеть, 504 — таймаут,
    422 — провайдер отверг файл (слишком длинный, битый контейнер).
    """
    api_key = settings.POLZA_API_KEY.strip("<> ")
    if not api_key or "placeholder" in api_key:
        log.error("stt.not_configured reason=missing_or_placeholder_key")
        raise HTTPException(
            status_code=503,
            detail="AI provider is not configured: POLZA_API_KEY is missing.",
        )

    started = time.monotonic()
    log.info("stt.request model=%s bytes=%d mime=%s", STT_MODEL, len(audio), mime_type)

    # Имя файла с расширением: провайдер определяет формат по нему.
    extension = {
        "audio/webm": "webm", "audio/ogg": "ogg", "audio/wav": "wav",
        "audio/x-wav": "wav", "audio/mpeg": "mp3", "audio/mp4": "m4a",
    }.get(mime_type, "webm")

    data = {"model": STT_MODEL, "response_format": "json"}
    if language:
        data["language"] = language

    async with httpx.AsyncClient(timeout=STT_TIMEOUT, trust_env=False) as client:
        try:
            response = await client.post(
                f"{settings.POLZA_BASE_URL}/audio/transcriptions",
                headers={"Authorization": f"Bearer {api_key}"},
                files={"file": (f"audio.{extension}", audio, mime_type)},
                data=data,
            )
        except httpx.TimeoutException as exc:
            log.error("stt.timeout elapsed_ms=%d", int((time.monotonic() - started) * 1000))
            raise HTTPException(status_code=504, detail="Speech recognition timed out.") from exc
        except httpx.RequestError as exc:
            log.error("stt.network_error error=%s", type(exc).__name__)
            raise HTTPException(status_code=503, detail="Speech recognition is unreachable.") from exc

    elapsed_ms = int((time.monotonic() - started) * 1000)

    if response.is_error:
        log.error("stt.http_error status=%d elapsed_ms=%d", response.status_code, elapsed_ms)
        if response.status_code in (401, 403):
            raise HTTPException(
                status_code=503,
                detail="AI provider rejected the credentials (POLZA_API_KEY).",
            )
        if 400 <= response.status_code < 500:
            raise HTTPException(
                status_code=422,
                detail="Audio was rejected by the recognition service. Try a shorter recording.",
            )
        raise HTTPException(status_code=502, detail="Speech recognition failed.")

    try:
        text = (response.json().get("text") or "").strip()
    except ValueError:
        log.error("stt.bad_json elapsed_ms=%d", elapsed_ms)
        raise HTTPException(status_code=502, detail="Speech recognition returned malformed data.")

    log.info("stt.response chars=%d elapsed_ms=%d", len(text), elapsed_ms)
    return text


async def _call_with_fallback(prompt: str, primary: str, phase: str,
                              fallback: str | None = None) -> tuple[dict | None, str]:
    """Проходит цепочку моделей, пока какая-нибудь не ответит.

    Провайдер регулярно отвечает 429 (исчерпан лимит у вышестоящего
    провайдера) или 503 на отдельные модели — например, Skyfall-36B-v2
    стабильно упирается в лимит Parasail. Одна недоступная модель не должна
    ломать сценарий, поэтому стадия повторяется на резервной, а вызывающий
    код получает имя модели, которая реально ответила: подписывать результат
    именем неработающей модели нельзя.

    `fallback` задаёт замену под конкретную стадию (у агента это Sonnet).
    Дальше идут общие страховки, чтобы действие не упало, если недоступны и
    они.

    Модель, которая только что отказала, попадает в карантин и пропускается
    в следующих вызовах, иначе каждое действие пользователя платило бы
    лишние секунды за заведомо неудачный запрос.
    """
    chain = [primary]
    for candidate in (fallback, MODELS["fallback"], MODELS["lyrics"]):
        if candidate and candidate not in chain:
            chain.append(candidate)

    for model in chain:
        if _is_cooling_down(model):
            log.info("llm.skip model=%s reason=cooldown phase=%s", model, phase)
            continue

        result = await call_polza_ai(prompt, model)
        if result:
            _mark_available(model)
            return result, model

        if model != chain[-1]:
            log.warning("llm.fallback phase=%s failed=%s next=%s",
                        phase, model, chain[chain.index(model) + 1])

    # Все модели остывают — сбрасываем карантин и пробуем основную ещё раз,
    # чтобы действие пользователя не упало окончательно.
    reset_model_cooldowns()
    log.warning("llm.cooldown_reset phase=%s retry=%s", phase, primary)
    result = await call_polza_ai(prompt, primary)
    return (result, primary) if result else (None, primary)


async def analyze_lyrics_ai(chat_input: str, target_language: str):
    prompt = LYRICS_ANALYSIS_PROMPT.format(lyrics=chat_input, target_language=target_language)
    return await _call_with_fallback(prompt, MODELS["lyrics"], "analyze_lyrics")


async def analyze_harmony_ai(lyrics: str):
    return await call_polza_ai(HARMONY_ANALYSIS_PROMPT.format(lyrics=lyrics), MODELS["harmony"])


async def literary_editor_ai(poet_draft: str, structure: str, mood: str, target_language: str):
    prompt = DEEP_POLISH_PROMPT.format(
        poet_draft=poet_draft, structure=structure, mood=mood, target_language=target_language
    )
    return await _call_with_fallback(prompt, MODELS["edited_results"], "literary_editor")


async def poet_agent_ai(original_lyrics: str, analysis: str, metaphors: str, target_language: str, literal_translation: str):
    prompt = POET_AGENT_PROMPT.format(
        original_lyrics=original_lyrics,
        analysis=analysis,
        metaphors=metaphors,
        target_language=target_language,
        literal_translation=literal_translation
    )
    return await _call_with_fallback(
        prompt,
        MODELS["agent_manuscript"],
        "poet_agent",
        fallback=MODELS["agent_fallback"],
    )
