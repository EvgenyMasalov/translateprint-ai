import unittest
import os
import uuid
import jwt
from datetime import datetime, timedelta, timezone
from unittest.mock import patch, AsyncMock
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
import httpx

# Import app components
from app.main import app
from app.core.db_session import get_db, Base
from app.models.database_models import User, Song
from app.core.config import settings
from app.core.rate_limit import limiter

SECRET_KEY = settings.JWT_SECRET
ALGORITHM = settings.ALGORITHM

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
            except:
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
        payload = {"sub": "expired@test.com", "exp": datetime.now(timezone.utc) - timedelta(hours=1)}
        token = jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)
        
        response = self.client.get("/me", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["detail"], "Invalid token")

    def test_malformed_token(self):
        token = "invalid.token.here"
        response = self.client.get("/me", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(response.status_code, 401)

    def test_token_missing_sub(self):
        payload = {"name": "No Sub", "exp": datetime.now(timezone.utc) + timedelta(hours=1)}
        token = jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)
        
        response = self.client.get("/me", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["detail"], "Invalid token")

    # --- Song Management Edge Cases ---

    def test_access_another_users_song(self):
        # Register user 1
        user1 = {"first_name": "U1", "last_name": "T", "email": "u1@t.com", "password": "password123"}
        self.client.post("/register", json=user1)
        token1 = self.client.post("/login", json={"email": "u1@t.com", "password": "password123"}).json()["access_token"]
        
        # Register user 2
        user2 = {"first_name": "U2", "last_name": "T", "email": "u2@t.com", "password": "password123"}
        self.client.post("/register", json=user2)
        token2 = self.client.post("/login", json={"email": "u2@t.com", "password": "password123"}).json()["access_token"]
        
        # User 1 creates song
        res_song = self.client.post("/songs", json={"title": "Private", "lyrics": "secret"}, headers={"Authorization": f"Bearer {token1}"})
        song_id = res_song.json()["id"]
        
        # User 2 tries to get it
        response = self.client.get(f"/songs/{song_id}", headers={"Authorization": f"Bearer {token2}"})
        self.assertEqual(response.status_code, 404)

    def test_create_song_with_extremely_large_lyrics(self):
        email = "large@test.com"
        password = "password123"
        self.client.post("/register", json={"first_name": "L", "last_name": "T", "email": email, "password": password})
        token = self.client.post("/login", json={"email": email, "password": password}).json()["access_token"]
        
        large_lyrics = "A" * (100 * 1024)
        song_data = {"title": "Large Song", "lyrics": large_lyrics}
        
        response = self.client.post("/songs", json=song_data, headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["lyrics"]), 100 * 1024)

    # --- Webhook Edge Cases (auth + rate limit + provider failure) ---

    def _auth_headers(self, email="webhook@test.com"):
        password = "password123"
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
        with patch("app.api.routers.webhooks.analyze_harmony_ai", new=AsyncMock(return_value=None)):
            response = self.client.post(
                "/webhook/analyze-harmony", json={"lyrics": "fail me"}, headers=headers
            )
        self.assertEqual(response.status_code, 502)
        self.assertIn("AI Provider failed", response.json()["detail"])

    def test_webhook_rate_limit_returns_429(self):
        headers = self._auth_headers("ratelimit@test.com")
        with patch.object(settings, "AI_RATE_LIMIT_PER_MINUTE", 1), \
                patch("app.api.routers.webhooks.analyze_harmony_ai", new=AsyncMock(return_value={"key": "C major"})):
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

if __name__ == "__main__":
    unittest.main()
