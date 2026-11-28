from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.security import create_access_token, get_password_hash
from app.main import app
from app.models.user import UserInDB, UserRole
from app.repositories.asset_repository import get_image_asset_repository
from app.repositories.image_data_repository import get_image_data_repository
from app.repositories.user_repository import get_user_repository
from app.services import llm_service

settings = get_settings()
client = TestClient(app)
API = settings.API_V1_STR


class FakeImageDataRepo:
    async def get_newest_per_filename(self):
        return []


class FakeUserRepo:
    def __init__(self, user):
        self.user = user

    async def get_by_email(self, email):
        return self.user if email == self.user.email else None


def test_role_based_rate_limit_does_not_crash():
    app.dependency_overrides[get_image_data_repository] = lambda: FakeImageDataRepo()
    try:
        anonymous = client.get(f"{API}/jenko/export")
        token = create_access_token({"sub": "admin@example.com", "role": UserRole.ADMIN})
        admin = client.get(f"{API}/jenko/export", headers={"Authorization": f"Bearer {token}"})
    finally:
        app.dependency_overrides.clear()

    assert anonymous.status_code == 200
    assert admin.status_code == 200


def test_role_based_rate_limit_uses_role_from_token():
    app.dependency_overrides[get_image_data_repository] = lambda: FakeImageDataRepo()
    try:
        free_headers = {"Authorization": "Bearer " + create_access_token({"sub": "free-limit@example.com", "role": UserRole.FREE})}
        admin_headers = {"Authorization": "Bearer " + create_access_token({"sub": "admin-limit@example.com", "role": UserRole.ADMIN})}
        free_statuses = [client.get(f"{API}/jenko/export", headers=free_headers).status_code for _ in range(11)]
        admin_statuses = [client.get(f"{API}/jenko/export", headers=admin_headers).status_code for _ in range(11)]
    finally:
        app.dependency_overrides.clear()

    assert free_statuses == [200] * 10 + [429]
    assert admin_statuses == [200] * 11


def test_login_response_does_not_expose_password_hash():
    user = UserInDB(email="user@example.com", hashed_password=get_password_hash("secretpassword123"))
    app.dependency_overrides[get_user_repository] = lambda: FakeUserRepo(user)
    try:
        response = client.post(f"{API}/auth/login", json={"email": "user@example.com", "password": "secretpassword123"})
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["user"]["email"] == "user@example.com"
    assert "hashed_password" not in body["user"]


def test_generate_from_scenario_reports_not_implemented():
    app.dependency_overrides[get_image_asset_repository] = lambda: None
    try:
        response = client.post(f"{API}/assets/generate_from_scenario", json={"scenario": {}})
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 501


def test_get_llm_builds_model_from_configured_key(monkeypatch):
    monkeypatch.setattr(llm_service.settings, "GOOGLE_API_KEY", "test-key")

    llm = llm_service.get_llm()

    assert llm is not None


def test_generate_prompt_accepts_null_optional_fields():
    from unittest.mock import AsyncMock
    from app.services.prompt_service import get_prompt_service

    mock_service = AsyncMock()
    mock_service.generate_optimized_prompt.return_value = "ok"
    app.dependency_overrides[get_prompt_service] = lambda: mock_service
    try:
        response = client.post(f"{API}/prompts/generate-prompt", json={
            "song_title": "Test Song",
            "song_text": "Lyrics",
            "style": "pastel-cartoon",
            "feedback": None,
            "scene_index": None,
            "current_prompts": None,
        })
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
