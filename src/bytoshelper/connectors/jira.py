"""Read-only Jira Cloud client.

Search uses the current JQL endpoint. Issue descriptions are flattened from
Atlassian document format into plain text.
"""

from __future__ import annotations

from typing import Any

import httpx

from bytoshelper.errors import ToolError

USER_AGENT = "BytosHelper/0.1"


class JiraClient:
    def __init__(
        self,
        *,
        site: str,
        email: str,
        api_token: str,
        transport: httpx.BaseTransport | None = None,
        timeout: float = 30.0,
    ) -> None:
        if not site or not email or not api_token:
            raise ToolError("Jira needs a site, an email address, and an API token in Settings.")
        self.site = site.rstrip("/")
        self._client = httpx.Client(
            base_url=self.site,
            auth=(email, api_token),
            transport=transport,
            timeout=timeout,
            headers={"Accept": "application/json", "User-Agent": USER_AGENT},
        )

    def close(self) -> None:
        self._client.close()

    def search(self, jql: str, max_results: int = 20) -> str:
        if not jql.strip():
            raise ToolError("A JQL query is required.")
        limit = max(1, min(int(max_results), 50))
        response = self._request(
            "POST",
            "/rest/api/3/search/jql",
            json={
                "jql": jql,
                "maxResults": limit,
                "fields": ["summary", "status", "assignee", "issuetype", "priority"],
            },
        )
        issues = response.get("issues") or []
        if not issues:
            return "Jira returned no issues."
        lines = [f"Jira issues ({len(issues)}):"]
        for issue in issues:
            fields = issue.get("fields") or {}
            status = (fields.get("status") or {}).get("name") or ""
            assignee = (fields.get("assignee") or {}).get("displayName") or "unassigned"
            lines.append(
                f"- {issue.get('key')}: {fields.get('summary', '')} [{status}] ({assignee})"
            )
        return "\n".join(lines)

    def get_issue(self, key: str) -> str:
        cleaned = key.strip().upper()
        if not cleaned or " " in cleaned:
            raise ToolError("Provide a Jira issue key such as SAP-12.")
        payload = self._request(
            "GET",
            f"/rest/api/3/issue/{cleaned}",
            params={"fields": "summary,status,description,assignee,issuetype,priority,comment"},
        )
        fields = payload.get("fields") or {}
        description = adf_to_text(fields.get("description"))
        comments = ((fields.get("comment") or {}).get("comments") or [])[-5:]
        lines = [
            f"{payload.get('key', cleaned)}: {fields.get('summary', '')}",
            f"Type: {(fields.get('issuetype') or {}).get('name', '')}",
            f"Status: {(fields.get('status') or {}).get('name', '')}",
            f"Assignee: {(fields.get('assignee') or {}).get('displayName', 'unassigned')}",
            "",
            description or "(no description)",
        ]
        if comments:
            lines.append("")
            lines.append("Recent comments:")
            for comment in comments:
                author = (comment.get("author") or {}).get("displayName") or ""
                lines.append(f"- {author}: {adf_to_text(comment.get('body'))[:500]}")
        return "\n".join(lines)[:8000]

    def _request(self, method: str, url: str, **kwargs: Any) -> dict[str, Any]:
        try:
            response = self._client.request(method, url, **kwargs)
        except httpx.HTTPError as exc:
            raise ToolError(f"Jira could not be reached ({exc.__class__.__name__}).") from exc
        if response.status_code == 401:
            raise ToolError("Jira rejected the credentials stored in Settings.")
        if response.status_code == 404:
            raise ToolError("Jira could not find that issue or site.")
        if response.status_code >= 400:
            raise ToolError(f"Jira returned status {response.status_code}.")
        try:
            data = response.json()
        except ValueError as exc:
            raise ToolError("Jira returned a response that was not JSON.") from exc
        if not isinstance(data, dict):
            raise ToolError("Jira returned an unexpected response.")
        return data


def adf_to_text(node: Any) -> str:
    if node is None:
        return ""
    if isinstance(node, str):
        return node
    if isinstance(node, list):
        return " ".join(part for part in (adf_to_text(item) for item in node) if part)
    if isinstance(node, dict):
        parts: list[str] = []
        if node.get("type") == "text":
            parts.append(str(node.get("text") or ""))
        for child in node.get("content") or []:
            rendered = adf_to_text(child)
            if rendered:
                parts.append(rendered)
        joiner = "\n" if node.get("type") in {"paragraph", "heading", "listItem"} else " "
        return joiner.join(parts).strip()
    return ""
