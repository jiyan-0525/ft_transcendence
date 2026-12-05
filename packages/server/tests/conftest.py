import pytest
from app import mailer
from tests.mailbox import MESSAGES

@pytest.fixture(autouse=True)
def captured_mail(monkeypatch):
    MESSAGES.clear()
    monkeypatch.setattr(mailer, 'deliver_email', lambda recipient, subject, body: MESSAGES.append((recipient, subject, body)))
    yield MESSAGES
    MESSAGES.clear()
