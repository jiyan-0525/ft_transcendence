from email import policy
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import socketserver
import threading

import pytest
from pydantic import SecretStr

from app import mailer
from app.config import settings

REAL_DELIVERY = mailer.deliver_email


def test_smtp_transport_sends_real_mime_message_to_local_server(monkeypatch):
    messages = []
    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            self.wfile.write(b'220 localhost SMTP\r\n')
            while line := self.rfile.readline():
                command = line.split(b' ', 1)[0].strip().upper()
                if command in (b'EHLO', b'HELO'):
                    self.wfile.write(b'250 localhost\r\n')
                elif command in (b'MAIL', b'RCPT', b'RSET'):
                    self.wfile.write(b'250 OK\r\n')
                elif command == b'DATA':
                    self.wfile.write(b'354 Send message\r\n')
                    body = []
                    while (chunk := self.rfile.readline()) != b'.\r\n':
                        if not chunk: return
                        body.append(chunk)
                    messages.append(b''.join(body)); self.wfile.write(b'250 Accepted\r\n')
                elif command == b'QUIT':
                    self.wfile.write(b'221 Bye\r\n'); return
                else:
                    self.wfile.write(b'250 OK\r\n')
    with socketserver.ThreadingTCPServer(('127.0.0.1', 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': .05}, daemon=True)
        thread.start()
        monkeypatch.setattr(settings, 'smtp_host', '127.0.0.1')
        monkeypatch.setattr(settings, 'smtp_port', server.server_address[1])
        monkeypatch.setattr(settings, 'smtp_username', None)
        monkeypatch.setattr(settings, 'smtp_starttls', False)
        monkeypatch.setattr(settings, 'brevo_api_key', None)
        try:
            REAL_DELIVERY('alice@example.test', 'Verify your email', 'A one-use link belongs here.')
        finally:
            server.shutdown(); thread.join(timeout=2)
    parsed = BytesParser(policy=policy.default).parsebytes(messages[0])
    assert parsed['To'] == 'alice@example.test'
    assert parsed['Subject'] == 'Verify your email'
    assert 'one-use link' in parsed.get_content()


def _brevo_server(status):
    captured = {}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get('Content-Length') or 0)
            captured['path'] = self.path
            captured['api_key'] = self.headers.get('api-key')
            captured['body'] = json.loads(self.rfile.read(length) or b'{}')
            payload = b'{"messageId":"test-1"}' if status < 300 else b'{"message":"bad sender"}'
            self.send_response(status)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': .05}, daemon=True)
    thread.start()
    return server, thread, captured


def _use_brevo(monkeypatch, server):
    monkeypatch.setattr(settings, 'brevo_api_key', SecretStr('xkeysib-test-key'))
    monkeypatch.setattr(settings, 'brevo_api_url', f'http://127.0.0.1:{server.server_address[1]}/v3/smtp/email')
    monkeypatch.setattr(settings, 'smtp_from', 'Social Network <noreply@example.test>')


def test_brevo_transport_sends_json_over_http(monkeypatch):
    server, thread, captured = _brevo_server(201)
    _use_brevo(monkeypatch, server)
    try:
        REAL_DELIVERY('alice@example.test', 'Verify your email', 'A one-use link belongs here.')
    finally:
        server.shutdown()
        thread.join(timeout=2)
    assert captured['path'] == '/v3/smtp/email'
    assert captured['api_key'] == 'xkeysib-test-key'
    assert captured['body']['sender'] == {'name': 'Social Network', 'email': 'noreply@example.test'}
    assert captured['body']['to'] == [{'email': 'alice@example.test'}]
    assert captured['body']['subject'] == 'Verify your email'
    assert 'one-use link' in captured['body']['textContent']


def test_brevo_transport_rejects_with_delivery_error(monkeypatch):
    server, thread, _captured = _brevo_server(400)
    _use_brevo(monkeypatch, server)
    try:
        with pytest.raises(mailer.MailDeliveryError):
            REAL_DELIVERY('alice@example.test', 'Verify your email', 'A one-use link belongs here.')
    finally:
        server.shutdown()
        thread.join(timeout=2)
