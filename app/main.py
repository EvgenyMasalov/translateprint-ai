from contextlib import asynccontextmanager
from datetime import UTC, datetime

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import inspect

from app.api.routers import auth, monetize, songs, webhooks
from app.core.config import settings
from app.core.db_session import engine
from app.core.logging import log


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Схему создаёт Alembic, а не приложение: create_all маскировал отсутствие
    # ревизий и расхождение моделей с миграциями. Если база пустая — падаем
    # сразу с понятным сообщением вместо 500 на первом запросе.
    if "users" not in set(inspect(engine).get_table_names()):
        log.critical("db.schema_missing hint='alembic upgrade head'")
        raise RuntimeError(
            "Схема БД не создана. Выполните: alembic upgrade head"
        )

    # Только схема и список origin'ов: в DSN может быть пароль.
    log.info("app.started db=%s cors_origins=%s",
             settings.DATABASE_URL.split(":", 1)[0], ",".join(settings.cors_origins))
    yield
    log.info("app.stopped")

app = FastAPI(title=settings.PROJECT_NAME, lifespan=lifespan)

# CORS: только явно разрешённые origin'ы фронтенда (settings.CORS_ORIGINS).
# allow_credentials=False, потому что токен передаётся в заголовке
# Authorization и cookie-сессии не используются: сочетание '*' с credentials
# заставляло браузер отражать любой Origin.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

# SessionMiddleware удалён осознанно: OAuth-роутов нет, request.session нигде
# не читается, а cookie подписывалась тем же секретом, что и JWT.

# Routers
app.include_router(auth.router, tags=["Authentication"])
app.include_router(songs.router, tags=["Songs"])
app.include_router(webhooks.router, tags=["Webhooks"])
app.include_router(monetize.router, tags=["Monetization"])

@app.get("/ping")
async def ping():
    return {"status": "pong", "timestamp": datetime.now(UTC)}

if __name__ == "__main__":
    import uvicorn
    # Локальный запуск: только loopback и без autoreload (dev-режим не должен
    # быть доступен из сети и не должен перезапускать процесс на проде).
    uvicorn.run("app.main:app", host="127.0.0.1", port=5678, reload=False)
