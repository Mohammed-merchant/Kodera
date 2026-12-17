"""Outgoing e-mail. No provider is configured yet (PLAN.md decision 5), so messages are written to
the log (without the recipient's address in full) instead of being sent. Phase 7 adds SMTP."""

from app.core.logging import get_logger

log = get_logger(__name__)
_outbox: list[dict[str, str]] = []  # the last messages, for tests and local development


async def send(to: str, subject: str, body: str) -> None:
    masked = to[:2] + "***@" + to.split("@")[-1] if "@" in to else "***"
    log.info("email_not_sent_no_provider", to=masked, subject=subject)
    _outbox.append({"to": to, "subject": subject, "body": body})
    del _outbox[:-50]


def outbox() -> list[dict[str, str]]:
    return list(_outbox)
