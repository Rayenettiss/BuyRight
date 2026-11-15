import logging
import smtplib
import ssl
from email.message import EmailMessage

from app.core.config import settings

logger = logging.getLogger(__name__)

SMTP_TIMEOUT_SECONDS = 10


def send_email(to: str, subject: str, text: str) -> None:
    """Send a plain-text email. Never raises: it runs in a background task.

    With no SMTP_HOST: in development the whole message is logged (so the
    developer can click the link); elsewhere an error is logged without the
    message body, which may hold a secret link.
    """
    if not settings.smtp_host:
        if settings.environment == "development":
            logger.info(
                "SMTP not configured, email logged instead.\nTo: %s\nSubject: %s\n\n%s",
                to,
                subject,
                text,
            )
        else:
            logger.error("SMTP not configured, reset email not sent")
        return

    message = EmailMessage()
    message["From"] = settings.smtp_from
    message["To"] = to
    message["Subject"] = subject
    message.set_content(text)
    try:
        tls = ssl.create_default_context()  # verifies the server certificate
        if settings.smtp_port == 465:
            smtp: smtplib.SMTP = smtplib.SMTP_SSL(
                settings.smtp_host,
                settings.smtp_port,
                timeout=SMTP_TIMEOUT_SECONDS,
                context=tls,
            )
        else:
            smtp = smtplib.SMTP(
                settings.smtp_host, settings.smtp_port, timeout=SMTP_TIMEOUT_SECONDS
            )
        with smtp:
            if settings.smtp_port != 465:
                smtp.starttls(context=tls)
            if settings.smtp_user:
                smtp.login(settings.smtp_user, settings.smtp_password)
            smtp.send_message(message)
    except Exception:  # a failed email must never crash the background task
        logger.exception("Could not send email")


def send_password_reset_email(to: str, link: str) -> None:
    send_email(
        to,
        "Reset your BuyRight password",
        "Someone asked to reset the password of your BuyRight account.\n\n"
        f"Choose a new password here:\n{link}\n\n"
        f"This link is valid for {settings.reset_token_minutes} minutes and "
        "stops working once your password is changed.\n\n"
        "If you did not ask for this, you can ignore this email: "
        "your password stays the same.\n",
    )
