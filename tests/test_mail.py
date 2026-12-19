"""Email alerts, with the mail server faked."""

import smtplib

import pytest

from app import mail
from app.config import Settings, load_settings
from app.mail import Mailer

SET_UP = {
    "smtp_host": "smtp.example.com",
    "smtp_username": "me@example.com",
    "smtp_password": "app-password",
    "alert_email": "me@example.com",
}


class FakeServer:
    instances = []

    def __init__(self, host, port, timeout, context=None, fail=None):
        self.host, self.port, self.calls = host, port, []
        FakeServer.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.calls.append("quit")

    def starttls(self, context):
        self.calls.append("starttls")

    def login(self, username, password):
        self.calls.append(("login", username, password))

    def send_message(self, message):
        self.calls.append(("send", message["From"], message["To"], message["Subject"], message.get_content()))


@pytest.fixture
def servers(monkeypatch):
    FakeServer.instances = []
    monkeypatch.setattr(mail.smtplib, "SMTP", FakeServer)
    monkeypatch.setattr(mail.smtplib, "SMTP_SSL", lambda *a, **kw: FakeServer(*a, **kw, fail=None))
    return FakeServer.instances


def test_alert_is_sent_encrypted_and_signed_in(servers):
    outcome = Mailer(Settings(**SET_UP)).send("Subject", "Body")
    assert outcome == "sent"
    (server,) = servers
    assert (server.host, server.port) == ("smtp.example.com", 587)
    assert server.calls == [
        "starttls",
        ("login", "me@example.com", "app-password"),
        ("send", "me@example.com", "me@example.com", "Subject", "Body\n"),
        "quit",
    ]


def test_port_465_is_encrypted_from_the_start(servers):
    settings = Settings(**SET_UP, smtp_port=465, mail_from="Stash Match <site@example.com>")
    assert Mailer(settings).send("S", "B") == "sent"
    (server,) = servers
    assert server.port == 465 and "starttls" not in server.calls
    assert server.calls[1][1] == "Stash Match <site@example.com>"


def test_a_server_without_sign_in(servers):
    settings = Settings(smtp_host="relay.local", mail_from="site@example.com", alert_email="me@example.com")
    assert Mailer(settings).send("S", "B") == "sent"
    assert not any(isinstance(c, tuple) and c[0] == "login" for c in servers[0].calls)


@pytest.mark.parametrize(
    "missing", [{"smtp_host": ""}, {"alert_email": ""}, {"smtp_username": ""}]
)
def test_nothing_is_sent_when_mail_isnt_set_up(servers, missing):
    assert Mailer(Settings(**{**SET_UP, **missing})).send("S", "B") == "not_set_up"
    assert servers == []


@pytest.mark.parametrize("error", [smtplib.SMTPAuthenticationError(535, b"bad"), OSError("refused")])
def test_failures_are_reported_not_raised(monkeypatch, error):
    class Broken(FakeServer):
        def login(self, username, password):
            raise error

    monkeypatch.setattr(mail.smtplib, "SMTP", Broken)
    assert Mailer(Settings(**SET_UP)).send("S", "B") == "failed"


def test_mail_settings_come_from_the_environment(tmp_path, monkeypatch):
    for name, value in {
        "SMTP_HOST": "smtp.gmail.com",
        "SMTP_PORT": "465",
        "SMTP_USERNAME": "me@example.com",
        "SMTP_PASSWORD": "secret-app-password",
        "MAIL_FROM": "site@example.com",
        "ALERT_EMAIL": "me@example.com",
    }.items():
        monkeypatch.setenv(name, value)
    settings = load_settings(tmp_path / "missing.env")
    assert (settings.smtp_host, settings.smtp_port, settings.alert_email) == ("smtp.gmail.com", 465, "me@example.com")
    assert "secret-app-password" not in repr(settings)
    monkeypatch.setenv("SMTP_PORT", "")
    assert load_settings(tmp_path / "missing.env").smtp_port == 587
