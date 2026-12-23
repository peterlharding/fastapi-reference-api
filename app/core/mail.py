"""Sending email: by SMTP, or in development into files in MAIL_DIR, where a mail program can open them.

A message is sent after the answer, never while a request waits: how long that takes must not tell anyone whether an
address is known.  So a failure can only be logged, without the message, as it may hold a link that signs somebody in.
"""

import logging
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import make_msgid, parseaddr

from app.core.config import get_settings
from app.core.version import ROOT

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 30


def message(to: str, subject: str, body: str) -> EmailMessage:
    settings = get_settings()
    email = EmailMessage()
    # EmailMessage refuses a line break in a header, so a stored address cannot add headers of its own.
    email["From"] = settings.mail_from
    email["To"] = to
    email["Subject"] = subject
    email["Message-ID"] = make_msgid(domain=parseaddr(settings.mail_from)[1].rpartition("@")[2] or None)
    # Plain text, unencoded, so that no line break falls inside a link.
    email.set_content(body, cte="7bit")
    return email


def send(email: EmailMessage) -> None:
    settings = get_settings()
    try:
        if settings.mail_dir:
            folder = ROOT / settings.mail_dir
            folder.mkdir(parents=True, exist_ok=True)
            (folder / f"{email['Message-ID'].strip('<>')}.eml").write_bytes(bytes(email))
            return
        context = ssl.create_default_context()
        server = (smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=TIMEOUT_SECONDS, context=context)
                  if settings.smtp_security == "tls"
                  else smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=TIMEOUT_SECONDS))
        with server:
            if settings.smtp_security == "starttls":
                server.starttls(context=context)
            if settings.smtp_username:
                server.login(settings.smtp_username, settings.smtp_password.get_secret_value())
            server.send_message(email)
    except (OSError, smtplib.SMTPException):
        logger.exception("an email to %s could not be sent", email["To"])

