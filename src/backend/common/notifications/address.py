"""B1A: single-mailbox validation for every actual email destination.

A destination must be exactly ONE mailbox: either a bare address (``user@example.com``) or a
display-name form (``Jane Doe <user@example.com>``, ``"Doe, Jane" <user@example.com>``).
Embedded recipient lists, group syntax, malformed addresses and control characters (CR/LF
header injection) are rejected, so a singleton list can never carry more than one recipient.
"""
import re
from email.utils import getaddresses

_ADDR_SPEC = re.compile(
    r"^[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+(?:\.[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+)*@"
    r"(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,63}$"
)
# Optional display name: a quoted string, or plain text without address/list delimiters.
_DISPLAY_FORM = r'(?:"[^"\\]*"|[^"<>@,;:]*?)\s*<{addr}>'


def single_mailbox(value):
    """Return the stripped destination if it is exactly one valid mailbox, else None."""
    if not isinstance(value, str):
        return None
    if any(ord(ch) < 0x20 or ord(ch) == 0x7f for ch in value):
        return None  # CR/LF/NUL and other control characters anywhere (header injection)
    candidate = value.strip(' ')
    if not candidate or len(candidate) > 320:
        return None
    pairs = getaddresses([candidate])
    if len(pairs) != 1:
        return None
    addr = pairs[0][1]
    if not addr or not _ADDR_SPEC.match(addr):
        return None
    if candidate == addr or re.fullmatch(_DISPLAY_FORM.format(addr=re.escape(addr)), candidate):
        return candidate
    return None
