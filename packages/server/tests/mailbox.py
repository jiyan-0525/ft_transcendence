from urllib.parse import parse_qs, urlsplit

MESSAGES = []

def token_for(email, path='verify-email'):
    for recipient, subject, body in reversed(MESSAGES):
        if recipient == email:
            for line in body.splitlines():
                if f'/{path}#token=' in line:
                    return parse_qs(urlsplit(line).fragment)['token'][0]
    raise AssertionError('No matching email in test mailbox')


def verify_account(client, email):
    response = client.post('/api/auth/verify-email', json={'token': token_for(email)})
    assert response.status_code == 204, response.text
