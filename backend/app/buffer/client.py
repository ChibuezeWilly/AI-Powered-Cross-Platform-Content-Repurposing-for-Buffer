"""Buffer GraphQL client. Queries follow the public docs at developers.buffer.com."""

import json
import time
from typing import Callable

import httpx

from app.config import settings


class BufferError(Exception):
    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class BufferAuthError(BufferError):
    pass


class BufferRateLimitError(BufferError):
    pass


def gql_string(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


class BufferClient:
    def __init__(self, token: str, transport: httpx.BaseTransport | None = None, sleep: Callable[[float], None] = time.sleep):
        kwargs: dict = {"timeout": 30}
        if transport is not None:
            kwargs["transport"] = transport
        self.http = httpx.Client(**kwargs)
        self.token = token
        self.sleep = sleep

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def close(self) -> None:
        self.http.close()

    def execute(self, query: str) -> dict:
        last_error: Exception | None = None
        for attempt in range(3):
            response = self.http.post(
                settings.buffer_api_url,
                headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"},
                json={"query": query},
            )
            if response.status_code == 401:
                raise BufferAuthError("Buffer rejected the access token.", 401)
            if response.status_code == 429:
                if attempt < 2:
                    retry_after = float(response.headers.get("Retry-After", "1") or 1)
                    self.sleep(min(retry_after, 5))
                    continue
                raise BufferRateLimitError("Buffer rate limit reached.", 429)
            if response.status_code >= 500 and attempt < 2:
                self.sleep(0.2 * (attempt + 1))
                last_error = BufferError(f"Buffer returned HTTP {response.status_code}.", response.status_code)
                continue
            if response.status_code >= 400:
                raise BufferError(response.text[:500], response.status_code)
            payload = response.json()
            if payload.get("errors"):
                message = payload["errors"][0].get("message") or "Buffer GraphQL error"
                lowered = message.lower()
                if "unauthorized" in lowered or "unauthenticated" in lowered or "invalid token" in lowered:
                    raise BufferAuthError(message, 401)
                if "rate limit" in lowered:
                    if attempt < 2:
                        self.sleep(1)
                        continue
                    raise BufferRateLimitError(message, 429)
                raise BufferError(message)
            return payload.get("data") or {}
        raise last_error or BufferError("Buffer request failed after retries.")

    def account(self) -> dict:
        query = """
        query { account { id email organizations { id name } } }
        """
        try:
            return self.execute(query).get("account") or {}
        except BufferError as exc:
            if isinstance(exc, BufferAuthError):
                raise
            fallback = self.execute("query { account { id organizations { id name } } }")
            account = fallback.get("account") or {}
            account.setdefault("email", None)
            return account

    def channels(self, organization_id: str) -> list[dict]:
        full = f"""
        query {{
          channels(input: {{ organizationId: {gql_string(organization_id)} }}) {{
            id name displayName service type avatar isQueuePaused
          }}
        }}
        """
        try:
            data = self.execute(full)
        except BufferError as exc:
            if isinstance(exc, BufferAuthError):
                raise
            data = self.execute(
                f"""
                query {{
                  channels(input: {{ organizationId: {gql_string(organization_id)} }}) {{
                    id name displayName service avatar isQueuePaused
                  }}
                }}
                """
            )
        return data.get("channels") or []

    def scheduled_posts(self, organization_id: str) -> list[dict]:
        posts: list[dict] = []
        cursor = None
        for _ in range(5):
            after = f', after: {gql_string(cursor)}' if cursor else ""
            query = f"""
            query {{
              posts(
                first: 50
                {after}
                input: {{
                  organizationId: {gql_string(organization_id)}
                  filter: {{ status: [scheduled] }}
                  sort: [{{ field: dueAt, direction: asc }}]
                }}
              ) {{
                edges {{ node {{ id text dueAt channelId status }} }}
                pageInfo {{ hasNextPage endCursor }}
              }}
            }}
            """
            try:
                data = self.execute(query).get("posts") or {}
            except BufferError as exc:
                if isinstance(exc, BufferAuthError):
                    raise
                data = self.execute(
                    f"""
                    query {{
                      posts(first: 50, input: {{ organizationId: {gql_string(organization_id)}, filter: {{ status: [scheduled] }} }}) {{
                        edges {{ node {{ id text dueAt channelId status }} }}
                        pageInfo {{ hasNextPage endCursor }}
                      }}
                    }}
                    """
                ).get("posts") or {}
            for edge in data.get("edges") or []:
                node = edge.get("node") or {}
                if node:
                    posts.append(node)
            page = data.get("pageInfo") or {}
            if not page.get("hasNextPage") or not page.get("endCursor"):
                break
            cursor = page["endCursor"]
        return posts

    def create_idea(self, organization_id: str, title: str, text: str) -> str:
        query = f"""
        mutation {{
          createIdea(input: {{
            organizationId: {gql_string(organization_id)}
            content: {{ title: {gql_string(title)}, text: {gql_string(text)} }}
          }}) {{
            ... on Idea {{ id }}
            ... on MutationError {{ message }}
          }}
        }}
        """
        node = self.execute(query).get("createIdea") or {}
        if node.get("id"):
            return str(node["id"])
        raise BufferError(node.get("message") or "Buffer did not return an idea id.")

    def create_post(
        self,
        *,
        channel_id: str,
        text: str,
        scheduling_type: str,
        mode: str,
        save_to_draft: bool,
        due_at: str | None = None,
    ) -> dict:
        if mode == "shareNow":
            raise BufferError("Immediate publishing is disabled in Content Radar.")
        fields = [
            f"text: {gql_string(text)}",
            f"channelId: {gql_string(channel_id)}",
            f"schedulingType: {scheduling_type}",
            f"mode: {mode}",
            f"saveToDraft: {'true' if save_to_draft else 'false'}",
        ]
        if due_at:
            fields.append(f"dueAt: {gql_string(due_at)}")
        query = f"""
        mutation {{
          createPost(input: {{
            {chr(10).join(fields)}
          }}) {{
            ... on PostActionSuccess {{ post {{ id status dueAt text }} }}
            ... on MutationError {{ message }}
          }}
        }}
        """
        node = self.execute(query).get("createPost") or {}
        post = node.get("post")
        if post and post.get("id"):
            return post
        raise BufferError(node.get("message") or "Buffer did not return a post id.")
