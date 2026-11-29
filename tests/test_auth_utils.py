import unittest
from unittest.mock import patch

from app.core.config import settings
from app.core.security import create_access_token, decode_access_token

# Секрет только для тестов: длиннее 32 символов (PyJWT не предупреждает)
# и не зависит от боевого значения из .env.
TEST_SECRET = "unit-test-secret-0123456789abcdef-0123"


class TestAuthUtils(unittest.TestCase):
    def setUp(self):
        # Раньше тест молча переписывал глобальный settings.JWT_SECRET и не
        # возвращал его обратно: остальные тесты получали чужой секрет.
        patcher = patch.object(settings, "JWT_SECRET", TEST_SECRET)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_create_and_decode_token(self):
        email = "test@example.com"
        token = create_access_token(subject=email)
        decoded = decode_access_token(token)

        self.assertIsNotNone(token)
        self.assertEqual(decoded["sub"], email)
        self.assertIn("exp", decoded)

    def test_decode_invalid_token(self):
        invalid_token = "invalid-token-string"
        decoded = decode_access_token(invalid_token)
        self.assertIsNone(decoded)

    def test_secret_is_restored(self):
        # После запуска предыдущих тестов настройка не должна остаться изменённой.
        self.assertEqual(settings.JWT_SECRET, TEST_SECRET)


if __name__ == '__main__':
    unittest.main()
