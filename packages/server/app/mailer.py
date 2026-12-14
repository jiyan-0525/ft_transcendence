"""Email delivery via the Brevo HTTP API or SMTP.

No raw action tokens, message bodies or credentials are logged.
"""
from email.message import EmailMessage
from email.utils import parseaddr
import smtplib
import ssl
from urllib.parse import urlsplit

import httpx

from app.config import settings


class MailDeliveryError(Exception):
    pass


def _deliver_via_brevo(recipient: str, subject: str, body: str) -> None:
    api_key = settings.brevo_api_key.get_secret_value() if settings.brevo_api_key else ''
    name, address = parseaddr(settings.smtp_from)
    if not api_key or '@' not in address:
        raise MailDeliveryError('Email delivery is unavailable.')
    payload = {
        'sender': {'name': name or 'Social Network', 'email': address},
        'to': [{'email': recipient}],
        'subject': subject,
        'textContent': body,
    }
    try:
        response = httpx.post(
            settings.brevo_api_url,
            json=payload,
            headers={
                'api-key': api_key,
                'Content-Type': 'application/json',
                'Accept': 'application/json',
            },
            timeout=10,
        )
    except httpx.HTTPError as exc:
        raise MailDeliveryError('Email delivery is unavailable.') from exc
    if response.status_code not in (200, 201, 202):
        raise MailDeliveryError(f'Email API returned HTTP {response.status_code}.')


def deliver_email(recipient: str, subject: str, body: str) -> None:
    if settings.brevo_api_key and settings.brevo_api_key.get_secret_value().strip():
        _deliver_via_brevo(recipient, subject, body)
        return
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
    # Used after the generic response, so delivery latency does not identify accounts.
    try:
        deliver_email(recipient, subject, body)
    except MailDeliveryError:
        import logging
        logging.getLogger(__name__).warning('Account email delivery failed; request a new link.')
