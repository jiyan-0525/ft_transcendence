"""Public identifiers are stable labels, never authentication credentials."""
from secrets import token_hex


def new_public_id() -> str:
    return 'SN-' + token_hex(8).upper()
