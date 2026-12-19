"""Email alerts to the site owner, sent through an outgoing mail server set in .env."""

from __future__ import annotations

import logging
import smtplib
import ssl
from email.message import EmailMessage
from typing import Literal

from .config import Settings

log = logging.getLogger("uvicorn.error")

TIMEOUT_SECONDS = 15

Outcome = Literal["sent", "not_set_up", "failed"]


class Mailer:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    @property
    def set_up(self) -> bool:
        s = self._settings
        return bool(s.smtp_host and s.alert_email and (s.mail_from or s.smtp_username))

    def send(self, subject: str, body: str) -> Outcome:
        """Email the owner. Never raises: the outcome says what happened."""
        s = self._settings
        if not self.set_up:
            log.warning("Email alert not sent, because mail isn't set up: %s", subject)
            return "not_set_up"
        message = EmailMessage()
        message["From"] = s.mail_from or s.smtp_username
        message["To"] = s.alert_email
        message["Subject"] = subject
        message.set_content(body)
        context = ssl.create_default_context()
        try:
            if s.smtp_port == 465:  # encrypted from the start
                server = smtplib.SMTP_SSL(
                    s.smtp_host, s.smtp_port, timeout=TIMEOUT_SECONDS, context=context
                )
            else:  # plain, then upgraded to encrypted before signing in
                server = smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=TIMEOUT_SECONDS)
            with server:
                if s.smtp_port != 465:
                    server.starttls(context=context)
                if s.smtp_username:
                    server.login(s.smtp_username, s.smtp_password)
                server.send_message(message)
        except (OSError, smtplib.SMTPException) as exc:
            log.error("Email alert failed: %r", exc)
            return "failed"
        return "sent"
