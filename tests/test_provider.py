import json
from http import client
from unittest.mock import Mock
from uuid import UUID

import pytest

from app import provider

EMAIL = "alice@example.test"
PASSWORD = "synthetic password"
USER = "9bfe508b-59b0-479a-8e72-058c4cd301dc"
SESSION = {
    "access_token": "synthetic-access",
    "refresh_token": "synthetic-refresh",
    "user": {"id": USER},
}


def response(status, payload):
    return Mock(status=status, read=lambda: json.dumps(payload).encode())


@pytest.fixture
def auth(monkeypatch):
    connection = Mock()
    monkeypatch.setattr(client, "HTTPSConnection", connection)
    return provider.Provider("https://project.supabase.co/", "synthetic-key"), connection


@pytest.mark.parametrize("action, endpoint", [
    ("signup", "/auth/v1/signup"),
    ("login", "/auth/v1/token?grant_type=password"),
])
def test_only_returns_uuid_and_closes_current_provider_session(auth, action, endpoint):
    adapter, connection = auth
    transport = connection.return_value
    transport.getresponse.side_effect = [response(200, SESSION), response(204, None)]
    assert getattr(adapter, action)(EMAIL, PASSWORD) == UUID(USER)

    credentials, logout = transport.request.call_args_list
    assert credentials.args == ("POST", endpoint)
    assert json.loads(credentials.kwargs["body"]) == {"email": EMAIL, "password": PASSWORD}
    assert credentials.kwargs["headers"]["apikey"] == "synthetic-key"
    assert logout.args == ("POST", "/auth/v1/logout?scope=local")
    assert logout.kwargs["headers"]["Authorization"] == "Bearer synthetic-access"
    assert not logout.kwargs.get("body")
    for request in connection.call_args_list:
        assert request.args == ("project.supabase.co",)
        assert 0 < request.kwargs["timeout"] <= 10


def test_pending_or_obfuscated_signup_id_never_grants_access(auth):
    adapter, connection = auth
    connection.return_value.getresponse.return_value = response(200, {"id": USER})
    assert adapter.signup(EMAIL, PASSWORD) is None


@pytest.mark.parametrize("status, error", [
    (400, provider.Rejected),
    (422, provider.Rejected),
    (401, provider.Unavailable),
    (429, provider.Unavailable),
    (503, provider.Unavailable),
    (307, provider.Unavailable),
])
def test_credentials_and_service_errors_are_sanitized(auth, status, error):
    adapter, connection = auth
    connection.return_value.getresponse.return_value = response(status, {"msg": PASSWORD})
    with pytest.raises(error) as caught:
        adapter.login(EMAIL, PASSWORD)
    assert PASSWORD not in str(caught.value)


@pytest.mark.parametrize("payload", [
    None, {}, {"id": USER}, {"user": {"id": USER}}, {**SESSION, "user": {"id": 42}},
    {**SESSION, "user": {"id": "invalid"}}, {**SESSION, "access_token": ""},
])
def test_incomplete_login_response_fails_closed(auth, payload):
    adapter, connection = auth
    connection.return_value.getresponse.return_value = response(200, payload)
    with pytest.raises(provider.Unavailable):
        adapter.login(EMAIL, PASSWORD)


def test_provider_timeout_does_not_expose_details(auth):
    adapter, connection = auth
    connection.return_value.getresponse.side_effect = TimeoutError(PASSWORD)
    with pytest.raises(provider.Unavailable) as caught:
        adapter.login(EMAIL, PASSWORD)
    assert PASSWORD not in str(caught.value)
    assert caught.value.__suppress_context__ or caught.value.__context__ is None


def test_failed_provider_logout_prevents_new_session(auth):
    adapter, connection = auth
    connection.return_value.getresponse.side_effect = [
        response(200, SESSION), response(401, {"msg": PASSWORD})
    ]
    with pytest.raises(provider.Unavailable):
        adapter.login(EMAIL, PASSWORD)


def test_reject_insecure_configuration():
    with pytest.raises(provider.Unavailable):
        provider.Provider("http://project.supabase.co", "synthetic-key")
