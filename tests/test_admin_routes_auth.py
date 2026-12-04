"""管理类接口必须要求登录，且只允许全省管理员。"""

from __future__ import annotations

from fastapi.testclient import TestClient

from api.main import app

ADMIN_PATHS = ("/users", "/roles", "/permissions")


def test_admin_routes_reject_anonymous_reads() -> None:
    client = TestClient(app)
    for path in ADMIN_PATHS:
        response = client.get(path)
        assert response.status_code == 401, f"{path} 应要求认证，实际 {response.status_code}"


def test_admin_routes_reject_anonymous_writes() -> None:
    client = TestClient(app)
    for path in ADMIN_PATHS:
        response = client.post(path, json={})
        assert response.status_code == 401, f"{path} 应要求认证，实际 {response.status_code}"
