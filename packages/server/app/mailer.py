"""SMTP delivery. No raw action tokens, message bodies or credentials are logged."""
from email.message import EmailMessage
import smtplib
import ssl
from urllib.parse import urlsplit
from app.config import settings


class MailDeliveryError(Exception):
    pass


def deliver_email(recipient: str, subject: str, body: str) -> None:
    msg = EmailMessage()
    msg['From'] = settings.smtp_from
    msg['To'] = recipient
    msg['Subject'] = subject
    msg.set_content(body)
    try:
        if settings.app_env == 'production' and settings.smtp_username and not settings.smtp_starttls:
            raise MailDeliveryError('Authenticated production SMTP requires STARTTLS.')
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=5) as smtp:
            if settings.smtp_starttls:
                smtp.starttls(context=ssl.create_default_context())
            if settings.smtp_username:
                smtp.login(settings.smtp_username, settings.smtp_password.get_secret_value() if settings.smtp_password else '')
            smtp.send_message(msg)
    except (OSError, smtplib.SMTPException, ValueError) as exc:
        raise MailDeliveryError('Email delivery is unavailable.') from exc


def action_link(path: str, token: str) -> str:
    base = settings.public_app_url.rstrip('/')
    parsed = urlsplit(base)
    if parsed.scheme not in ('http', 'https') or not parsed.netloc or parsed.query or parsed.fragment:
        raise MailDeliveryError('Configure PUBLIC_APP_URL before sending account emails.')
    if settings.app_env == 'production' and parsed.scheme != 'https':
        raise MailDeliveryError('Production account links require HTTPS.')
    # Fragments are not sent in HTTP requests or normal Referer headers.
    return f'{base}/{path}#token={token}'


def deliver_safely(recipient: str, subject: str, body: str) -> None:
    # Used after the generic response, so SMTP latency does not identify accounts.
    try:
        deliver_email(recipient, subject, body)
    except MailDeliveryError:
        import logging
        logging.getLogger(__name__).warning('Account email delivery failed; request a new link.')
