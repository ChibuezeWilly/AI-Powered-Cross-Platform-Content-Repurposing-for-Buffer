"""Content Radar MCPServer configuration and Starlette ASGI app builder."""

from __future__ import annotations

from urllib.parse import urlparse

from mcp.server.auth.settings import AuthSettings, ClientRegistrationOptions, RevocationOptions
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import AnyHttpUrl

from app.config import settings
from app.mcp.oauth import MCP_SCOPES, ContentRadarOAuthProvider
from app.mcp.tools import register_tools


def _build_transport_security() -> TransportSecuritySettings:
    allowed_hosts = ["127.0.0.1:*", "localhost:*", "[::1]:*"]
    allowed_origins = ["http://127.0.0.1:*", "http://localhost:*", "http://[::1]:*"]

    parsed_api = urlparse(settings.public_api_url)
    if parsed_api.netloc:
        allowed_hosts.append(parsed_api.netloc)
        allowed_origins.append(f"{parsed_api.scheme}://{parsed_api.netloc}")

    parsed_app = urlparse(settings.public_app_url)
    if parsed_app.netloc:
        allowed_origins.append(f"{parsed_app.scheme}://{parsed_app.netloc}")

    for item in settings.mcp_allowed_hosts.split(","):
        host = item.strip()
        if host:
            allowed_hosts.append(host)

    if settings.app_env != "production":
        allowed_hosts.extend(["testserver", "*.trycloudflare.com"])
        allowed_origins.append("https://*.trycloudflare.com")

    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=list(dict.fromkeys(allowed_hosts)),
        allowed_origins=list(dict.fromkeys(allowed_origins)),
    )


def create_mcp_server() -> tuple[MCPServer, ContentRadarOAuthProvider]:
    provider = ContentRadarOAuthProvider()
    base_api = settings.public_api_url.rstrip("/")

    server = MCPServer(
        name="Content Radar",
        title="Content Radar MCP",
        instructions=(
            "Content Radar provides brand intelligence, industry research, audience insights, "
            "content opportunities, and voice-matched draft generation. "
            "For Buffer channels, publishing queues, and Buffer drafts, use the official Buffer MCP "
            "server (https://mcp.buffer.com/mcp) if connected by the user. Always ask for user "
            "confirmation before overwriting brand configuration or publishing content."
        ),
        auth_server_provider=provider,
        auth=AuthSettings(
            issuer_url=AnyHttpUrl(base_api),
            resource_server_url=AnyHttpUrl(f"{base_api}/mcp"),
            client_registration_options=ClientRegistrationOptions(
                enabled=True,
                valid_scopes=MCP_SCOPES,
                default_scopes=MCP_SCOPES,
            ),
            revocation_options=RevocationOptions(enabled=True),
            required_scopes=None,
            validate_token_resource=False,
        ),
    )
    register_tools(server)
    return server, provider


mcp_server, mcp_oauth_provider = create_mcp_server()


def build_mcp_http_app():
    return mcp_server.streamable_http_app(
        streamable_http_path="/mcp",
        json_response=True,
        stateless_http=False,
        transport_security=_build_transport_security(),
    )


class McpMountProxy:
    def __init__(self) -> None:
        self.asgi_app = build_mcp_http_app()

    async def __call__(self, scope, receive, send) -> None:
        await self.asgi_app(scope, receive, send)


mcp_proxy = McpMountProxy()


def refresh_mcp_session_manager_if_needed() -> None:
    manager = getattr(mcp_server._lowlevel_server, "_session_manager", None)
    if manager is None or getattr(manager, "_has_started", False):
        mcp_proxy.asgi_app = build_mcp_http_app()

