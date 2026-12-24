"""Use Supabase Auth for password verification only. Genie owns web sessions."""

import json
from contextlib import closing
from http import client
from urllib.parse import urlsplit
from uuid import UUID


class Rejected(Exception):
    """Supabase rejected the supplied credentials."""


class Unavailable(Exception):
    """Authentication service unavailable or misconfigured."""


class Provider:
    def __init__(self, url: str, publishable_key: str):
        try:
            project = urlsplit(url)
            if (
                project.scheme != "https"
                or not project.hostname
                or project.username is not None
                or project.path.rstrip("/")
                or project.query
                or project.fragment
                or not publishable_key
            ):
                raise Unavailable
            self._host = project.netloc
            self._key = publishable_key
        except ValueError:
            raise Unavailable from None

    def signup(self, email: str, password: str) -> UUID | None:
        result = self._post("signup", {"email": email, "password": password})
        # Confirmation-required and obfuscated signups return a bare user.
        if "id" in result and "access_token" not in result:
            return None
        return self._identity(result)

    def login(self, email: str, password: str) -> UUID:
        result = self._post("token?grant_type=password", {"email": email, "password": password})
        return self._identity(result)

    def _identity(self, result: dict) -> UUID:
        token = result.get("access_token")
        if not isinstance(token, str) or not token.strip():
            raise Unavailable
        # Revoke only this temporary session before handing off the identity.
        self._post("logout?scope=local", bearer=token)
        try:
            return UUID(result["user"]["id"])
        except (KeyError, TypeError, AttributeError, ValueError):
            raise Unavailable from None

    def _post(
        self, endpoint: str, credentials: dict | None = None, *, bearer: str | None = None
    ) -> dict:
        headers = {"apikey": self._key, "Content-Type": "application/json"}
        if bearer is not None:
            headers["Authorization"] = f"Bearer {bearer}"
        body = json.dumps(credentials).encode() if credentials else None
        try:
            with closing(client.HTTPSConnection(self._host, timeout=5)) as conn:
                conn.request("POST", f"/auth/v1/{endpoint}", body=body, headers=headers)
                response = conn.getresponse()
                if bearer is not None:
                    if response.status != 204:
                        raise Unavailable
                    return {}
                if response.status in (400, 422):
                    raise Rejected
                if response.status != 200:
                    raise Unavailable
                result = json.loads(response.read())
                if not isinstance(result, dict):
                    raise Unavailable
                return result
        except (OSError, client.HTTPException, ValueError, RecursionError):
            # Upstream errors and malformed responses can include secrets.
            raise Unavailable from None
