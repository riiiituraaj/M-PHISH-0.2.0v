import secrets
import sys

import pytest

from backend.app import manage


@pytest.mark.parametrize("command,role", [("create-user", "user"), ("create-admin", "admin")])
def test_operator_accounts_with_public_signup_closed(client, monkeypatch, command, role, capsys):
    monkeypatch.setenv("ALLOW_REGISTRATION", "false")
    credentials = {"email": "account@example.test", "password": secrets.token_urlsafe(24)}
    assert client.post("/api/v1/auth/register", json=credentials).status_code == 403
    monkeypatch.setattr(sys, "argv", ["manage", command, "--email", credentials["email"]])
    monkeypatch.setattr(manage.getpass, "getpass", lambda _: credentials["password"])
    manage.main()
    assert credentials["password"] not in capsys.readouterr().out
    logged_in = client.post("/api/v1/auth/login", json=credentials)
    assert logged_in.status_code == 200
    assert logged_in.json()["data"]["user"]["role"] == role
    if role == "user":
        assert client.get("/api/v1/admin/status").status_code == 403
