"""Base interface for publishing and analytics integration adapters."""

from __future__ import annotations

from typing import Any, Protocol


class PublishingAdapter(Protocol):
    provider: str

    def get_status(self, db: Any, workspace_id: str) -> dict[str, Any]:
        ...

    def list_channels(self, db: Any, workspace_id: str) -> list[dict[str, Any]]:
        ...

    def list_posts(
        self,
        db: Any,
        workspace_id: str,
        *,
        statuses: list[str] | None = None,
        limit: int = 40,
    ) -> list[dict[str, Any]]:
        ...

    def send_post(
        self,
        db: Any,
        *,
        workspace_id: str,
        user_id: str,
        idea_id: str,
        channel_id: str,
        action: str,
        due_at: str | None = None,
        confirm_publish: bool = False,
    ) -> dict[str, Any]:
        ...
