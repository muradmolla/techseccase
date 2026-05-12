"""JWT authentication for DRF."""

import jwt
from django.conf import settings
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed


class TenantUser:
    """Minimal user-like object that carries tenant_id."""

    def __init__(self, tenant_id: str, username: str):
        self.tenant_id = tenant_id
        self.username = username
        self.is_authenticated = True


class JWTAuthentication(BaseAuthentication):
    def authenticate(self, request):
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer "):
            return None

        token = header[7:]
        try:
            payload = jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
        except jwt.ExpiredSignatureError:
            raise AuthenticationFailed("Token expired")
        except jwt.InvalidTokenError as e:
            raise AuthenticationFailed(f"Invalid token: {e}")

        tenant_id = payload.get("tenant_id")
        if not tenant_id:
            raise AuthenticationFailed("Token missing tenant_id claim")

        return TenantUser(tenant_id=tenant_id, username=payload.get("sub", tenant_id)), token
