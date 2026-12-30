import base64
import hashlib
import hmac

from .errors import Unauthorized


def _sign(secret, body):
    return hmac.new(secret, body.encode(), hashlib.sha256).digest()


def make_token(settings, user, now):
    body = f"{user}:{int(now) + settings.token_ttl}"
    signature = base64.urlsafe_b64encode(_sign(settings.secret, body)).decode()
    return f"{body}:{signature}"


def check_token(settings, token, now):
    """Returns the user, or raises Unauthorized."""
    try:
        user, expires, signature = token.rsplit(":", 2)
        given = base64.urlsafe_b64decode(signature)
        expires = int(expires)
    except ValueError:
        raise Unauthorized("malformed token") from None
    if not hmac.compare_digest(given, _sign(settings.secret, f"{user}:{expires}")):
        raise Unauthorized("bad signature")
    if expires <= now:
        raise Unauthorized("token expired")
    return user
