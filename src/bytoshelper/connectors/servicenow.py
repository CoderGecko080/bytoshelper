"""Read-only ServiceNow Table API client for incidents."""

from __future__ import annotations

from typing import Any

import httpx

from bytoshelper.errors import ToolError

USER_AGENT = "BytosHelper/0.1"
INCIDENT_FIELDS = "number,short_description,state,priority,urgency,sys_id,assigned_to,description"
STATE_LABELS = {
    "1": "New",
    "2": "In Progress",
    "3": "On Hold",
    "6": "Resolved",
    "7": "Closed",
}


class ServiceNowClient:
    def __init__(
        self,
        *,
        instance: str,
        username: str,
        password: str,
        transport: httpx.BaseTransport | None = None,
        timeout: float = 30.0,
    ) -> None:
        if not instance or not username or not password:
            raise ToolError("ServiceNow needs an instance URL, a user name, and a password in Settings.")
        self.instance = instance.rstrip("/")
        self._client = httpx.Client(
            base_url=self.instance,
            auth=(username, password),
            transport=transport,
            timeout=timeout,
            headers={"Accept": "application/json", "User-Agent": USER_AGENT},
        )

    def close(self) -> None:
        self._client.close()

    def search_incidents(self, query: str = "", max_results: int = 20) -> str:
        limit = max(1, min(int(max_results), 50))
        params = {
            "sysparm_limit": str(limit),
            "sysparm_fields": INCIDENT_FIELDS,
            "sysparm_display_value": "true",
        }
        if query.strip():
            params["sysparm_query"] = query.strip()
        payload = self._request("GET", "/api/now/table/incident", params=params)
        rows = payload.get("result") or []
        if not rows:
            return "ServiceNow returned no incidents."
        lines = [f"ServiceNow incidents ({len(rows)}):"]
        for row in rows:
            number = row.get("number") or row.get("sys_id")
            state = _state(row.get("state"))
            summary = row.get("short_description") or ""
            lines.append(f"- {number}: {summary} [{state}] priority {row.get('priority', '')}")
        return "\n".join(lines)

    def get_incident(self, number_or_sys_id: str) -> str:
        key = number_or_sys_id.strip()
        if not key:
            raise ToolError("Provide an incident number such as INC0010001.")
        if key.upper().startswith("INC"):
            query = f"number={key.upper()}"
            payload = self._request(
                "GET",
                "/api/now/table/incident",
                params={
                    "sysparm_query": query,
                    "sysparm_limit": "1",
                    "sysparm_fields": INCIDENT_FIELDS,
                    "sysparm_display_value": "true",
                },
            )
            rows = payload.get("result") or []
            if not rows:
                raise ToolError(f"ServiceNow has no incident {key}.")
            row = rows[0]
        else:
            payload = self._request(
                "GET",
                f"/api/now/table/incident/{key}",
                params={"sysparm_fields": INCIDENT_FIELDS, "sysparm_display_value": "true"},
            )
            row = payload.get("result") or {}
        assignee = row.get("assigned_to") or "unassigned"
        if isinstance(assignee, dict):
            assignee = assignee.get("display_value") or assignee.get("value") or "unassigned"
        lines = [
            f"{row.get('number', key)}: {row.get('short_description', '')}",
            f"State: {_state(row.get('state'))}",
            f"Priority: {row.get('priority', '')}",
            f"Assigned to: {assignee}",
            "",
            str(row.get("description") or "(no description)"),
        ]
        return "\n".join(lines)[:8000]

    def _request(self, method: str, url: str, **kwargs: Any) -> dict[str, Any]:
        try:
            response = self._client.request(method, url, **kwargs)
        except httpx.HTTPError as exc:
            raise ToolError(f"ServiceNow could not be reached ({exc.__class__.__name__}).") from exc
        if response.status_code == 401:
            raise ToolError("ServiceNow rejected the credentials stored in Settings.")
        if response.status_code == 404:
            raise ToolError("ServiceNow could not find that record.")
        if response.status_code >= 400:
            raise ToolError(f"ServiceNow returned status {response.status_code}.")
        try:
            data = response.json()
        except ValueError as exc:
            raise ToolError("ServiceNow returned a response that was not JSON.") from exc
        if not isinstance(data, dict):
            raise ToolError("ServiceNow returned an unexpected response.")
        return data


def _state(value: Any) -> str:
    if isinstance(value, dict):
        return str(value.get("display_value") or value.get("value") or "")
    text = str(value or "")
    return STATE_LABELS.get(text, text)
