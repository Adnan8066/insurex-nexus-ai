from rest_framework_simplejwt.authentication import JWTAuthentication

from apps.auditlog.context import set_current_actor


class AuditedJWTAuthentication(JWTAuthentication):
    """JWT authentication that also records the user as the audit actor for this request."""

    def authenticate(self, request):
        result = super().authenticate(request)
        if result is not None:
            set_current_actor(result[0])
        return result
