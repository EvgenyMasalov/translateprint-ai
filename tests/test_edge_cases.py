import asyncio
import os
import unittest
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, patch

import httpx
import jwt
from app.core.config import settings
from app.core.db_session import Base, get_db
from app.core.rate_limit import limiter

# Import app components
from app.main import app
from app.models.database_models import Song, User
from app.services import llm
from app.services.llm import MODELS
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

SECRET_KEY = settings.JWT_SECRET
ALGORITHM = settings.ALGORITHM
TEST_PASSWORD = "correct-horse-battery"   # >= PASSWORD_MIN (12)

# Test Database setup (File-based for reliability across connections)
TEST_DB_FILE = "./test_edge_cases_v5.db"
SQLALCHEMY_DATABASE_URL = f"sqlite:///{TEST_DB_FILE}"
engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()

app.dependency_overrides[get_db] = override_get_db

class TestEdgeCases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        Base.metadata.create_all(bind=engine)
        # Manually initialize app state for tests
        app.state.client = httpx.AsyncClient()

    @classmethod
    def tearDownClass(cls):
        # We try to close it, but in sync tests it might be tricky.
        # Just dispose the engine.
        engine.dispose()
        if os.path.exists(TEST_DB_FILE):
            try:
                os.remove(TEST_DB_FILE)
            except OSError:
                pass

    def setUp(self):
        self.client = TestClient(app)
        limiter.reset()  # изоляция счётчиков между тестами
        # Clear DB before each test
        db = TestingSessionLocal()
        db.query(Song).delete()
        db.query(User).delete()
        db.commit()
        db.close()

    # --- Authentication Edge Cases ---

    def test_expired_token(self):
        payload = {"sub": "expired@test.com", "exp": datetime.now(UTC) - timedelta(hours=1)}
        token = jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)
        
        response = self.client.get("/me", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["detail"], "Invalid token")

    def test_malformed_token(self):
        token = "invalid.token.here"
        response = self.client.get("/me", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(response.status_code, 401)

    def test_token_missing_sub(self):
        payload = {"name": "No Sub", "exp": datetime.now(UTC) + timedelta(hours=1)}
        token = jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)
        
        response = self.client.get("/me", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["detail"], "Invalid token")

    # --- Registration & login contract (R3: TOCTOU и статусы) ---

    def _register(self, email="new@test.com", password=None, **overrides):
        payload = {
            "first_name": "N",
            "last_name": "T",
            "email": email,
            "password": password or TEST_PASSWORD,
        }
        payload.update(overrides)
        return self.client.post("/register", json=payload)

    def test_register_returns_201(self):
        response = self._register("created@test.com")
        self.assertEqual(response.status_code, 201)
        self.assertIn("access_token", response.json())

    def test_register_duplicate_email_returns_409(self):
        self.assertEqual(self._register("dup@test.com").status_code, 201)
        duplicate = self._register("dup@test.com")
        self.assertEqual(duplicate.status_code, 409)
        self.assertIn("already registered", duplicate.json()["detail"])

    def test_register_duplicate_email_is_case_insensitive(self):
        self.assertEqual(self._register("case@test.com").status_code, 201)
        # Без нормализации "CASE@Test.com" стал бы вторым аккаунтом на тот же ящик
        self.assertEqual(self._register("CASE@Test.com").status_code, 409)

    def test_register_normalizes_email(self):
        self._register("Mixed@Test.com")
        login = self.client.post("/login", json={"email": "mixed@test.com", "password": TEST_PASSWORD})
        self.assertEqual(login.status_code, 200)
        me = self.client.get("/me", headers={"Authorization": f"Bearer {login.json()['access_token']}"})
        self.assertEqual(me.json()["email"], "mixed@test.com")

    def test_login_unknown_email_returns_401(self):
        response = self.client.post("/login", json={"email": "nobody@test.com", "password": TEST_PASSWORD})
        self.assertEqual(response.status_code, 401)

    def test_login_wrong_password_returns_same_message_as_unknown_email(self):
        self._register("wrongpw@test.com")
        unknown = self.client.post("/login", json={"email": "ghost@test.com", "password": TEST_PASSWORD})
        wrong = self.client.post("/login", json={"email": "wrongpw@test.com", "password": "definitely-wrong"})
        self.assertEqual(wrong.status_code, 401)
        self.assertEqual(unknown.json()["detail"], wrong.json()["detail"])

    def test_register_rejects_short_password(self):
        response = self._register("short@test.com", password="short")
        self.assertEqual(response.status_code, 422)

    def test_register_rejects_password_over_bcrypt_limit(self):
        # Раньше >72 байт давало ValueError из bcrypt и 500
        response = self._register("long@test.com", password="A" * 73)
        self.assertEqual(response.status_code, 422)

    def test_register_rejects_empty_name(self):
        response = self._register("noname@test.com", first_name="")
        self.assertEqual(response.status_code, 422)

    # --- Song Management Edge Cases ---

    def test_access_another_users_song(self):
        # Register user 1
        user1 = {"first_name": "U1", "last_name": "T", "email": "u1@t.com", "password": "correct-horse-battery"}
        self.client.post("/register", json=user1)
        token1 = self.client.post("/login", json={"email": "u1@t.com", "password": "correct-horse-battery"}).json()["access_token"]
        
        # Register user 2
        user2 = {"first_name": "U2", "last_name": "T", "email": "u2@t.com", "password": "correct-horse-battery"}
        self.client.post("/register", json=user2)
        token2 = self.client.post("/login", json={"email": "u2@t.com", "password": "correct-horse-battery"}).json()["access_token"]
        
        # User 1 creates song
        res_song = self.client.post("/songs", json={"title": "Private", "lyrics": "secret"}, headers={"Authorization": f"Bearer {token1}"})
        song_id = res_song.json()["id"]
        
        # User 2 tries to get it
        response = self.client.get(f"/songs/{song_id}", headers={"Authorization": f"Bearer {token2}"})
        self.assertEqual(response.status_code, 404)

    def test_create_song_with_extremely_large_lyrics(self):
        email = "large@test.com"
        password = "correct-horse-battery"
        self.client.post("/register", json={"first_name": "L", "last_name": "T", "email": email, "password": password})
        token = self.client.post("/login", json={"email": email, "password": password}).json()["access_token"]
        
        large_lyrics = "A" * (100 * 1024)
        song_data = {"title": "Large Song", "lyrics": large_lyrics}
        
        response = self.client.post("/songs", json=song_data, headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["lyrics"]), 100 * 1024)

    # --- Webhook Edge Cases (auth + rate limit + provider failure) ---

    def _auth_headers(self, email="webhook@test.com"):
        password = "correct-horse-battery"
        self.client.post("/register", json={
            "first_name": "W", "last_name": "T", "email": email, "password": password,
        })
        token = self.client.post("/login", json={"email": email, "password": password}).json()["access_token"]
        return {"Authorization": f"Bearer {token}"}

    def test_webhook_requires_auth(self):
        response = self.client.post(
            "/webhook/analyze-lyrics",
            json={"chatInput": "hello", "targetLanguage": "Russian"},
        )
        self.assertEqual(response.status_code, 401)

    def test_webhook_harmony_requires_auth(self):
        response = self.client.post("/webhook/analyze-harmony", json={"lyrics": "hello"})
        self.assertEqual(response.status_code, 401)

    def test_webhook_provider_failure_returns_502(self):
        headers = self._auth_headers()
        # Мокаем сервисный слой, а не httpx: тест не зависит от транспорта
        # и проверяет, что отказ провайдера превращается в 502.
        with patch("app.services.llm.call_polza_ai", new=AsyncMock(return_value=None)):
            response = self.client.post(
                "/webhook/analyze-harmony", json={"lyrics": "fail me"}, headers=headers
            )
        self.assertEqual(response.status_code, 502)
        self.assertIn("AI Provider failed", response.json()["detail"])

    def test_literary_editor_falls_back_when_primary_is_down(self):
        headers = self._auth_headers("polishfallback@test.com")
        # Провайдер ответил 503 на основную модель: сервис должен повторить
        # стадию на резервной и вернуть имя той модели, что реально ответила.
        primary_down = AsyncMock(side_effect=[None, {"editor_output": "Отполировано."}])
        with patch("app.services.llm.call_polza_ai", new=primary_down):
            response = self.client.post(
                "/webhook/literary-editor",
                json={"poetDraft": "Черновик", "targetLanguage": "Russian"},
                headers=headers,
            )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["editor_output"], "Отполировано.")
        self.assertEqual(body["model_used"], MODELS["fallback"])
        self.assertEqual(primary_down.await_count, 2)

    def test_literary_editor_reports_primary_model_when_it_answers(self):
        headers = self._auth_headers("polishprimary@test.com")
        primary_ok = AsyncMock(return_value={"editor_output": "Готово."})
        with patch("app.services.llm.call_polza_ai", new=primary_ok):
            response = self.client.post(
                "/webhook/literary-editor",
                json={"poetDraft": "Черновик", "targetLanguage": "Russian"},
                headers=headers,
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["model_used"], MODELS["edited_results"])
        self.assertEqual(primary_ok.await_count, 1)

    def test_failed_model_is_put_into_cooldown(self):
        llm.reset_model_cooldowns()
        self.addCleanup(llm.reset_model_cooldowns)

        self.assertFalse(llm._is_cooling_down("vendor/model"))
        llm._mark_unavailable("vendor/model", reason="http_429")
        self.assertTrue(llm._is_cooling_down("vendor/model"))

    def test_chain_skips_model_that_is_cooling_down(self):
        # Skyfall упирается в лимит Parasail: повторять к нему запрос на каждом
        # действии пользователя бессмысленно, поэтому модель пропускается, и
        # стадия сразу идёт на резервную.
        llm.reset_model_cooldowns()
        self.addCleanup(llm.reset_model_cooldowns)
        llm._mark_unavailable(llm.MODELS["agent_manuscript"], reason="http_429")

        calls = AsyncMock(return_value={"poetDraft": "Готово."})
        with patch("app.services.llm.call_polza_ai", new=calls):
            result, model_used = asyncio.run(
                llm._call_with_fallback("prompt", llm.MODELS["agent_manuscript"], "test_phase")
            )

        self.assertEqual(result, {"poetDraft": "Готово."})
        self.assertEqual(model_used, llm.MODELS["fallback"])
        self.assertEqual(calls.await_count, 1)

    def test_cooldown_grows_with_repeated_failures(self):
        # Долгий сбой не должен проверяться каждые 10 минут: пауза удваивается.
        llm.reset_model_cooldowns()
        self.addCleanup(llm.reset_model_cooldowns)
        model = "vendor/flaky"

        llm._mark_unavailable(model, reason="http_429")
        self.assertEqual(llm._failure_strikes[model], 1)
        llm._mark_unavailable(model, reason="http_429")
        llm._mark_unavailable(model, reason="http_429")
        self.assertEqual(llm._failure_strikes[model], 3)

        # После успеха счётчик сбрасывается.
        llm._mark_available(model)
        self.assertFalse(llm._is_cooling_down(model))
        self.assertNotIn(model, llm._failure_strikes)

    def test_poet_agent_uses_sonnet_when_skyfall_is_down(self):
        # Skyfall упирается в лимит провайдера, поэтому замена для этой стадии —
        # Claude Sonnet 5.5, а не общая страховка haiku.
        headers = self._auth_headers("agentfallback@test.com")
        skyfall_down = AsyncMock(side_effect=[None, {"poetDraft": "Черновик от Sonnet."}])

        with patch("app.services.llm.call_polza_ai", new=skyfall_down):
            response = self.client.post(
                "/webhook/poet-agent",
                json={"originalLyrics": "line", "targetLanguage": "Russian"},
                headers=headers,
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["model_used"], "anthropic/claude-sonnet-5.5")
        self.assertEqual(skyfall_down.await_count, 2)

    def test_poet_prompt_demands_original_line_count(self):
        # Sonnet и Skyfall иногда дробили строки; промпт обязан требовать
        # равенства числа строк, иначе перевод «плывёт» по структуре.
        from app.core.prompts import POET_AGENT_PROMPT

        self.assertIn("LINE COUNT IS MANDATORY", POET_AGENT_PROMPT)
        self.assertIn("One source line = one output line", POET_AGENT_PROMPT)
        self.assertIn("BEFORE YOU ANSWER", POET_AGENT_PROMPT)

    def test_webhook_rate_limit_returns_429(self):
        headers = self._auth_headers("ratelimit@test.com")
        with patch.object(settings, "AI_RATE_LIMIT_PER_MINUTE", 1), \
                patch("app.services.llm.call_polza_ai", new=AsyncMock(return_value={"key": "C major"})):
            first = self.client.post("/webhook/analyze-harmony", json={"lyrics": "hello"}, headers=headers)
            second = self.client.post("/webhook/analyze-harmony", json={"lyrics": "hello"}, headers=headers)
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 429)
        self.assertIn("Retry-After", second.headers)

    def test_webhook_rejects_oversized_payload(self):
        headers = self._auth_headers("bigpayload@test.com")
        response = self.client.post(
            "/webhook/analyze-lyrics",
            json={"chatInput": "A" * 20_001, "targetLanguage": "Russian"},
            headers=headers,
        )
        self.assertEqual(response.status_code, 422)

    # --- CORS ---

    def test_cors_allows_configured_origin(self):
        origin = settings.cors_origins[0]
        response = self.client.options(
            "/songs",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "authorization",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers.get("access-control-allow-origin"), origin)
        # credentials выключены: токен идёт в заголовке, cookie-сессий нет
        self.assertIsNone(response.headers.get("access-control-allow-credentials"))

    def test_cors_rejects_unknown_origin(self):
        response = self.client.options(
            "/songs",
            headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"},
        )
        self.assertNotEqual(response.status_code, 200)
        self.assertIsNone(response.headers.get("access-control-allow-origin"))

    def test_cors_simple_request_from_foreign_origin_has_no_acao_header(self):
        response = self.client.get("/ping", headers={"Origin": "https://evil.example"})
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.headers.get("access-control-allow-origin"))

if __name__ == "__main__":
    unittest.main()
