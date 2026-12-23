"""Sends results to the team dashboard, and asks it for earlier ones."""

import os
from collections.abc import Mapping
from typing import Any

from forkodds.project import Project
from forkodds.study import Report
from forkodds.world import WorldError

TOKEN = "FORKODDS_TEAM_TOKEN"
ADDRESS = "FORKODDS_TEAM_URL"


def check_access(project: Project) -> None:
    _ask(project, "GET", "/api/ci/hello")


def send(project: Project, report: Report, where: Mapping[str, str]) -> str:
    """Returns the address of the result on the dashboard."""
    body = {
        "project": project.name,
        "branch": where["branch"],
        "version": where["commit"],
        "report": report.as_dict(),
    }
    return f"{_address(project)}/#/results/{_ask(project, 'POST', '/api/ci/results', body)['id']}"


def latest(project: Project, branch: str) -> tuple[dict[str, Any] | None, list[str]]:
    """The newest report from a branch, and the branches that have any."""
    found = _ask(
        project, "GET", "/api/ci/latest", params={"project": project.name, "branch": branch}
    )
    report: dict[str, Any] | None = found["report"]
    return report, found.get("branches", [])


def _address(project: Project) -> str:
    address = os.environ.get(ADDRESS) or project.team
    if not address:
        raise WorldError(
            f"Where is the team dashboard? Set {ADDRESS}, or url under [team] in the settings."
        )
    return address.rstrip("/")


def _ask(
    project: Project,
    method: str,
    path: str,
    body: Any = None,
    params: Mapping[str, str] | None = None,
) -> Any:
    try:
        import httpx
    except ImportError:
        raise WorldError(
            'The team dashboard needs more parts. In the ForkOdds folder: pip install ".[llm]"'
        ) from None

    token = os.environ.get(TOKEN)
    if not token:
        raise WorldError(f"Put a token from the team dashboard in the variable {TOKEN}.")
    url = _address(project) + path
    try:
        response = httpx.request(
            method,
            url,
            json=body,
            params=params,
            headers={"Authorization": f"Bearer {token}"},
            timeout=60,
        )
    except httpx.HTTPError as problem:
        raise WorldError(f"The team dashboard didn't answer: {problem}") from None
    if response.status_code == 401:
        raise WorldError(f"The team dashboard didn't accept the token in {TOKEN}.")
    if not response.is_success:
        reason = response.text[:300]
        raise WorldError(f"The team dashboard refused ({response.status_code}): {reason}")
    return response.json()
