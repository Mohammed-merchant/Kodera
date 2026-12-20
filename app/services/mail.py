"""Outgoing e-mail through SMTP (SMTP_HOST and friends in .env). Without a host the message is
only logged (the recipient's address masked), so local development and tests send nothing.

    await mail.send("owner@clinic.example", "New lead", "Ravi wants a 2 BHK in Powai.")

Sending never raises: a mail server that is down must not fail an invitation or a call job.
The return value says whether the message left.
"""

import asyncio
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

from app.core.config import Settings, get_settings
from app.core.logging import get_logger

log = get_logger(__name__)
_outbox: list[dict[str, str]] = []  # the last messages, for tests and local development
TIMEOUT_SECONDS = 15


def _mask(to: str) -> str:
    return to[:2] + "***@" + to.split("@")[-1] if "@" in to else "***"


def _send_now(settings: Settings, message: EmailMessage) -> None:
    password = settings.smtp_password.get_secret_value()
    context = ssl.create_default_context()
    if settings.smtp_port == 465:
        with smtplib.SMTP_SSL(
            settings.smtp_host, settings.smtp_port, timeout=TIMEOUT_SECONDS, context=context
        ) as smtp:
            if settings.smtp_user:
                smtp.login(settings.smtp_user, password)
            smtp.send_message(message)
        return
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=TIMEOUT_SECONDS) as smtp:
        smtp.starttls(context=context)
        if settings.smtp_user:
            smtp.login(settings.smtp_user, password)
        smtp.send_message(message)


async def send(to: str, subject: str, body: str, settings: Settings | None = None) -> bool:
    settings = settings or get_settings()
    _outbox.append({"to": to, "subject": subject, "body": body})
    del _outbox[:-50]
    if not settings.smtp_host:
        log.info("email_not_sent_no_provider", to=_mask(to), subject=subject)
        return False
    message = EmailMessage()
    message["From"] = settings.smtp_from
    message["To"] = to
    message["Subject"] = subject.replace("\n", " ")[:200]
    message["Date"] = formatdate(localtime=False)
    message["Message-ID"] = make_msgid(domain=settings.smtp_from.rsplit("@", 1)[-1].strip("> "))
    message.set_content(body)
    try:
        await asyncio.to_thread(_send_now, settings, message)
    except Exception as exc:
        log.warning("email_failed", to=_mask(to), subject=subject, error=type(exc).__name__)
        return False
    log.info("email_sent", to=_mask(to), subject=subject)
    return True


def outbox() -> list[dict[str, str]]:
    return list(_outbox)
