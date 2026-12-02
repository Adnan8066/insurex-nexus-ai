"""Account security helpers: client IP, per-account login lockout, session revocation, token hashing."""
import hashlib

from django.conf import settings
from django.core.cache import cache


def client_ip(request):
    """The caller's IP, trusting X-Forwarded-For only for the configured number of proxies.

    Matches rest_framework.throttling: with NUM_PROXIES = 0 the socket address is used, so a client
    cannot pick its own IP by sending the header. Behind one load balancer (Render), set NUM_PROXIES=1.
    """
    num_proxies = settings.REST_FRAMEWORK.get('NUM_PROXIES') or 0
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR')
    if num_proxies and forwarded:
        addresses = [address.strip() for address in forwarded.split(',') if address.strip()]
        if addresses:
            return addresses[-min(num_proxies, len(addresses))]
    return request.META.get('REMOTE_ADDR')


def _lockout_key(email):
    digest = hashlib.sha256((email or '').strip().lower().encode()).hexdigest()
    return f'login-failures:{digest}'


def login_locked(email):
    """True after LOGIN_MAX_FAILURES failed password attempts within LOGIN_LOCKOUT_SECONDS."""
    return cache.get(_lockout_key(email), 0) >= settings.LOGIN_MAX_FAILURES


def record_login_failure(email):
    key = _lockout_key(email)
    if cache.add(key, 1, settings.LOGIN_LOCKOUT_SECONDS):
        return
    try:
        cache.incr(key)
    except ValueError:  # expired between add and incr
        cache.set(key, 1, settings.LOGIN_LOCKOUT_SECONDS)


def clear_login_failures(email):
    cache.delete(_lockout_key(email))


def revoke_all_sessions(user):
    """Blacklist every refresh token issued to the user (after a password change or reset)."""
    from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

    for token in OutstandingToken.objects.filter(user=user):
        BlacklistedToken.objects.get_or_create(token=token)


def hash_token(raw_token):
    """Password-reset tokens are stored as SHA-256 digests, never in plain text."""
    return hashlib.sha256(raw_token.encode()).hexdigest()
