from email import policy
from email.parser import BytesParser
import socketserver
import threading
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
        try:
            REAL_DELIVERY('alice@example.test', 'Verify your email', 'A one-use link belongs here.')
        finally:
            server.shutdown(); thread.join(timeout=2)
    parsed = BytesParser(policy=policy.default).parsebytes(messages[0])
    assert parsed['To'] == 'alice@example.test'
    assert parsed['Subject'] == 'Verify your email'
    assert 'one-use link' in parsed.get_content()
