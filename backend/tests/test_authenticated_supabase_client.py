from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.core.auth import (
    AuthenticatedSupabaseContext,
    get_authenticated_supabase_context,
)


def _app() -> FastAPI:
    app = FastAPI()

    @app.get("/identity")
    def identity(
        context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    ):
        response = (
            context.client.table("client_submissions")
            .select("id")
            .execute()
        )
        return {"user_id": context.user.id, "rows": response.data}

    return app


def _configure_clients(monkeypatch, *, auth_user_for_token, on_postgrest_request):
    import app.core.auth as auth_module
    import app.db.client as db_module

    service_client = Mock()
    service_client.auth.get_user.side_effect = lambda token: SimpleNamespace(
        user=auth_user_for_token(token)
    )
    monkeypatch.setattr(auth_module, "get_supabase_client", lambda: service_client)
    monkeypatch.setattr(
        auth_module,
        "settings",
        SimpleNamespace(
            supabase_url="https://supabase.example.test",
            supabase_service_role_key="service-role-key",
        ),
    )
    monkeypatch.setattr(
        db_module,
        "settings",
        SimpleNamespace(
            supabase_url="https://supabase.example.test",
            supabase_anon_key="anon-api-key",
            supabase_service_role_key="service-role-key",
        ),
    )

    real_httpx_client = httpx.Client
    real_create_client = db_module.create_client

    def create_client_with_mock_transport(url, key, *, options=None):
        assert options is not None
        if options.httpx_client is not None:
            options.httpx_client.close()
        options.httpx_client = real_httpx_client(
            transport=httpx.MockTransport(on_postgrest_request),
        )
        return real_create_client(url, key, options=options)

    monkeypatch.setattr(db_module, "create_client", create_client_with_mock_transport)
    return service_client


def test_validated_token_is_forwarded_unchanged_to_postgrest(monkeypatch):
    token = "eyJ-original.jwt.signature"
    user_id = "0b4ca521-0996-4b13-bb54-c44ea62ea173"
    observed = []

    def handler(request):
        observed.append(
            {
                "authorization": request.headers.get("authorization"),
                "apikey": request.headers.get("apikey"),
            }
        )
        return httpx.Response(200, json=[{"id": "submission-1"}], request=request)

    service_client = _configure_clients(
        monkeypatch,
        auth_user_for_token=lambda value: SimpleNamespace(id=user_id, email="owner@test.invalid")
        if value == token
        else None,
        on_postgrest_request=handler,
    )

    with TestClient(_app()) as client:
        response = client.get("/identity", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    assert response.json() == {"user_id": user_id, "rows": [{"id": "submission-1"}]}
    assert observed == [{"authorization": f"Bearer {token}", "apikey": "anon-api-key"}]
    service_client.auth.get_user.assert_called_once_with(token)


@pytest.mark.parametrize("failure", ["invalid", "expired"])
def test_invalid_or_expired_token_fails_closed(monkeypatch, failure):
    observed = []

    def handler(request):
        observed.append(request)
        return httpx.Response(200, json=[], request=request)

    service_client = _configure_clients(
        monkeypatch,
        auth_user_for_token=lambda _: None,
        on_postgrest_request=handler,
    )
    service_client.auth.get_user.side_effect = RuntimeError(f"{failure} token")

    with TestClient(_app()) as client:
        response = client.get(
            "/identity",
            headers={"Authorization": "Bearer invalid-or-expired"},
        )

    assert response.status_code == 401
    assert observed == []
    assert response.json()["detail"] == "Authentication is required"


def test_missing_authentication_is_rejected_without_database_access(monkeypatch):
    observed = []

    service_client = _configure_clients(
        monkeypatch,
        auth_user_for_token=lambda _: None,
        on_postgrest_request=lambda request: observed.append(request),
    )

    with TestClient(_app()) as client:
        response = client.get("/identity")

    assert response.status_code == 401
    assert observed == []
    service_client.auth.get_user.assert_not_called()


def test_concurrent_users_receive_isolated_postgrest_authorization_headers(monkeypatch):
    users = {
        "token-user-a": "00000000-0000-4000-8000-00000000000a",
        "token-user-b": "00000000-0000-4000-8000-00000000000b",
    }
    observed = {}

    def handler(request):
        authorization = request.headers["authorization"]
        observed[authorization] = request.headers["apikey"]
        user_suffix = "a" if authorization.endswith("token-user-a") else "b"
        return httpx.Response(
            200,
            json=[{"id": f"visible-to-{user_suffix}"}],
            request=request,
        )

    _configure_clients(
        monkeypatch,
        auth_user_for_token=lambda token: SimpleNamespace(
            id=users[token],
            email=None,
        ),
        on_postgrest_request=handler,
    )

    with TestClient(_app()) as client:
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(
                executor.map(
                    lambda token: client.get(
                        "/identity",
                        headers={"Authorization": f"Bearer {token}"},
                    ),
                    users,
                )
            )

    assert [response.status_code for response in results] == [200, 200]
    identities = {response.json()["user_id"]: response.json()["rows"][0]["id"] for response in results}
    assert identities == {
        users["token-user-a"]: "visible-to-a",
        users["token-user-b"]: "visible-to-b",
    }
    assert observed == {
        "Bearer token-user-a": "anon-api-key",
        "Bearer token-user-b": "anon-api-key",
    }


def test_authenticated_client_requires_anon_key_and_does_not_fallback(monkeypatch):
    import app.db.client as db_module

    monkeypatch.setattr(
        db_module,
        "settings",
        SimpleNamespace(supabase_url="https://supabase.example.test", supabase_anon_key=None),
    )
    with pytest.raises(RuntimeError, match="SUPABASE_ANON_KEY"):
        db_module.create_authenticated_supabase_client("validated-token")
