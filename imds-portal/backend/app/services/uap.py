"""KSD-UAP OIDC 客户端。

移植自 70.Config_Search_Ref 的生产验证实现(源头 69.QuickChecklis):
OIDC Authorization Code + S256 PKCE, JWKS 本地验签, 无 introspection。
接入规则见 66.KSD-UAP/docs/KSD UAP 接入技术文档.md:
禁止 iframe UAP 页面;state/nonce/verifier 一次性;不记录 token/code/verifier。
"""

import base64
import hashlib
import hmac
import json
import secrets
import time
from typing import Any
from urllib.parse import urlencode

import httpx
import jwt
from pydantic import BaseModel

from app.core.config import Settings, get_settings


class UapTokenResponse(BaseModel):
    access_token: str
    id_token: str | None = None
    token_type: str = "Bearer"
    expires_in: int | None = None


class UapIdentity(BaseModel):
    sub: str
    preferred_username: str | None = None
    name: str | None = None
    email: str | None = None
    employee_number: str | None = None

    @property
    def display_name(self) -> str:
        return self.name or self.preferred_username or self.sub


class UapState(BaseModel):
    state: str
    nonce: str
    verifier: str
    return_to: str = "/"


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def new_pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    challenge = _b64url(hashlib.sha256(verifier.encode()).digest())
    return verifier, challenge


def hmac_sha256_hex(data: bytes, secret: str) -> str:
    return hmac.new(secret.encode(), data, hashlib.sha256).hexdigest()


def sign_uap_state(payload: dict, *, secret: str) -> str:
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()
    return _b64url(raw) + "." + hmac_sha256_hex(raw, secret)


def verify_uap_state(token: str | None, *, secret: str) -> dict | None:
    if not token or "." not in token:
        return None
    body_b64, sig = token.rsplit(".", 1)
    try:
        pad = "=" * (-len(body_b64) % 4)
        raw = base64.urlsafe_b64decode(body_b64 + pad)
    except (ValueError, TypeError):
        return None
    if not hmac.compare_digest(hmac_sha256_hex(raw, secret), sig):
        return None
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        return None
    if data.get("exp") and data["exp"] < time.time():
        return None
    return data


class UapIdentityClient:
    """discovery/JWKS 各缓存 600s;kid 未命中时强制刷新一次。

    缓存必须进程级共享:auth.py 每请求新建实例,实例级缓存永不命中,
    每次登录都打一轮 OIDC 发现往返。带 transport(测试注入)的实例
    不读写共享缓存,防用例间串扰。
    """

    _CACHE_TTL = 600.0

    _shared_discovery: tuple[float, dict] | None = None
    _shared_jwks: tuple[float, dict] | None = None

    def __init__(
        self,
        *,
        issuer: str | None = None,
        client_id: str | None = None,
        audience: str | None = None,
        redirect_uri: str | None = None,
        scope: str | None = None,
        timeout: float | None = None,
        transport: httpx.BaseTransport | None = None,
        settings: Settings | None = None,
    ) -> None:
        s = settings or get_settings()
        self.issuer = (issuer or s.uap_issuer).rstrip("/")
        self.client_id = client_id or s.uap_client_id
        self.audience = audience or s.uap_audience
        self.redirect_uri = redirect_uri or s.uap_redirect_uri
        self.scope = scope or s.uap_scope
        self.timeout = timeout or s.http_timeout_seconds
        self._transport = transport
        self._discovery: dict | None = None
        self._discovery_at = 0.0
        self._jwks: dict | None = None
        self._jwks_at = 0.0

    def _client(self) -> httpx.Client:
        kwargs: dict[str, Any] = {"timeout": self.timeout, "follow_redirects": True}
        if self._transport is not None:
            kwargs["transport"] = self._transport
        return httpx.Client(**kwargs)

    def discovery(self) -> dict:
        now = time.time()
        if self._transport is None:
            shared = UapIdentityClient._shared_discovery
            if shared and now - shared[0] < self._CACHE_TTL:
                self._discovery, self._discovery_at = shared[1], shared[0]
                return self._discovery
        elif self._discovery and now - self._discovery_at < self._CACHE_TTL:
            return self._discovery
        with self._client() as client:
            resp = client.get(f"{self.issuer}/.well-known/openid-configuration")
            resp.raise_for_status()
            self._discovery = resp.json()
        self._discovery_at = now
        if self._transport is None:
            UapIdentityClient._shared_discovery = (now, self._discovery)
        return self._discovery

    def jwks(self, *, force_refresh: bool = False) -> dict:
        now = time.time()
        if not force_refresh:
            if self._transport is None:
                shared = UapIdentityClient._shared_jwks
                if shared and now - shared[0] < self._CACHE_TTL:
                    self._jwks, self._jwks_at = shared[1], shared[0]
                    return self._jwks
            elif self._jwks and now - self._jwks_at < self._CACHE_TTL:
                return self._jwks
        jwks_uri = self.discovery().get("jwks_uri") or f"{self.issuer}/.well-known/jwks.json"
        with self._client() as client:
            resp = client.get(jwks_uri)
            resp.raise_for_status()
            self._jwks = resp.json()
        self._jwks_at = now
        if self._transport is None:
            UapIdentityClient._shared_jwks = (now, self._jwks)
        return self._jwks

    def authorize_url(self, *, state: str, nonce: str, code_challenge: str) -> str:
        endpoint = self.discovery().get("authorization_endpoint")
        endpoint = endpoint or f"{self.issuer}/oauth/authorize"
        params = {
            "response_type": "code",
            "client_id": self.client_id,
            "redirect_uri": self.redirect_uri,
            "scope": self.scope,
            "state": state,
            "nonce": nonce,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        }
        return f"{endpoint}?{urlencode(params)}"

    def exchange_code(self, *, code: str, verifier: str) -> UapTokenResponse:
        token_uri = self.discovery().get("token_endpoint") or f"{self.issuer}/oauth/token"
        data = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": self.redirect_uri,
            "client_id": self.client_id,
            "code_verifier": verifier,
        }
        with self._client() as client:
            resp = client.post(token_uri, data=data)
            resp.raise_for_status()
            return UapTokenResponse(**resp.json())

    def _find_key(self, kid: str | None) -> dict | None:
        keys = self.jwks().get("keys") or []
        if kid:
            for key in keys:
                if key.get("kid") == kid:
                    return key
            # kid 未命中:签名轮换场景,强制刷新一次
            for key in self.jwks(force_refresh=True).get("keys") or []:
                if key.get("kid") == kid:
                    return key
        return keys[0] if len(keys) == 1 else None

    def verify_id_token(self, id_token: str, *, nonce: str | None = None) -> dict:
        header = jwt.get_unverified_header(id_token)
        key = self._find_key(header.get("kid"))
        if key is None:
            raise ValueError("UAP ID token key not found")
        public_key = jwt.algorithms.RSAAlgorithm.from_jwk(json.dumps(key))
        claims = jwt.decode(
            id_token,
            public_key,
            algorithms=[header.get("alg", "RS256")],
            audience=self.audience,
            issuer=self.issuer,
            leeway=30,
            options={"require": ["exp", "iss", "aud", "sub"]},
        )
        if nonce is not None and claims.get("nonce") != nonce:
            raise ValueError("UAP ID token nonce mismatch")
        return claims

    def userinfo(self, access_token: str) -> dict:
        userinfo_uri = self.discovery().get("userinfo_endpoint") or f"{self.issuer}/oauth/userinfo"
        with self._client() as client:
            resp = client.get(userinfo_uri, headers={"Authorization": f"Bearer {access_token}"})
            resp.raise_for_status()
            return resp.json()

    def resolve_identity(self, token: UapTokenResponse, *, nonce: str) -> UapIdentity:
        """优先验 id_token(含 nonce 校验),再用 userinfo 补全显示字段。"""
        claims: dict[str, Any] = {}
        if token.id_token:
            claims = self.verify_id_token(token.id_token, nonce=nonce)
        if claims.get("sub"):
            try:
                info = self.userinfo(token.access_token)
                claims = {**info, **{k: v for k, v in claims.items() if v is not None}}
            except Exception:
                pass
        else:
            claims = self.userinfo(token.access_token)
            if not claims.get("sub"):
                raise ValueError("UAP userinfo missing sub")
        return UapIdentity(
            sub=claims["sub"],
            preferred_username=claims.get("preferred_username"),
            name=claims.get("name"),
            email=claims.get("email"),
            employee_number=claims.get("employee_number"),
        )
