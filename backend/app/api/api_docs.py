"""What Swagger (/docs) shows besides the endpoints themselves: the intro, the groups and who may call what."""
from __future__ import annotations

import secrets
from typing import Any, Callable, Dict, Iterator, Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.dependencies.models import Dependant
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import HTMLResponse
from fastapi.routing import APIRoute
from fastapi.security import HTTPBasic, HTTPBasicCredentials

from app.api.calendar import require_calendar_admin, require_calendar_feature
from app.api.gradebook import require_gradebook_autofill, require_gradebook_feature
from app.core.config import settings
from app.core.security import LoginRateLimiter, get_current_user, require_admin, require_superadmin

API_DESCRIPTION = """
Uploads Zoom lesson recordings to YouTube and adds them to the right lessons in the SendPulse LMS.

**How to send requests from this page**

1. Run `POST /api/auth/login` with your email and password (**Try it out → Execute**).
2. Copy `access_token` from the response.
3. Press **Authorize** above, paste the token without the word `Bearer` and confirm.

⚠️ Requests are real and change the data of the server this page is opened on. Run the app locally to experiment.

**Errors** come as `{"detail": "text in Ukrainian"}`:
`400` wrong data · `401` not signed in or the token has expired · `403` not allowed · `404` not found ·
`409` conflict · `422` wrong field format (`detail` is a list here) · `429` too many sign-in attempts ·
`502` YouTube, Google or SendPulse did not answer.
"""

API_TAGS = [
    {"name": "auth", "description": "Sign-in, account, invites"},
    {"name": "uploads", "description": "Uploading videos to YouTube, and the history"},
    {"name": "lms", "description": "SendPulse token and adding videos to lessons"},
    {"name": "schedule", "description": "The teacher's weekly schedule"},
    {"name": "thumbnails", "description": "Video covers"},
    {"name": "youtube", "description": "Connecting a channel"},
    {"name": "calendar", "description": "Keeping the schedule in step with Google Calendar"},
    {"name": "gradebook", "description": "Gradebook in Google Sheets"},
    {"name": "error-guides", "description": "What a teacher should do about an error"},
    {"name": "admin", "description": "Statistics, disk, errors, features, covers"},
    {"name": "system", "description": "Is the server up"},
]

# The strictest check comes first: an endpoint is described by the first one it depends on
ACCESS: Tuple[Tuple[Callable[..., Any], str], ...] = (
    (require_superadmin, "superadmin only"),
    (require_calendar_admin, "admin or superadmin with the calendar feature on"),
    (require_admin, "admin or superadmin"),
    (require_gradebook_autofill, "accounts with the gradebook autofill feature"),
    (require_gradebook_feature, "accounts with the gradebook feature"),
    (require_calendar_feature, "accounts with the calendar feature"),
    (get_current_user, "any signed-in user"),
)
PUBLIC = "no sign-in"


def _checks(dependant: Dependant) -> Iterator[Any]:
    for dep in dependant.dependencies:
        yield dep.call
        yield from _checks(dep)


def access_of(route: APIRoute) -> str:
    """Read from the route's real permission checks, so that the documentation cannot drift from the code."""
    checks = set(_checks(route.dependant))
    return next((label for check, label in ACCESS if check in checks), PUBLIC)


def describe_access(router: APIRouter) -> None:
    for route in router.routes:
        if isinstance(route, APIRoute):
            route.description = f"{route.description}\n\n**Access:** {access_of(route)}".strip()


# --- The pages themselves: the browser asks for the login and password from .env --------------------

docs_router = APIRouter(include_in_schema=False)
_basic = HTTPBasic(auto_error=False)
_limiter = LoginRateLimiter()


def _same(given: str, expected: str) -> bool:
    return secrets.compare_digest(given.encode(), expected.encode())


def require_docs_access(request: Request, creds: Optional[HTTPBasicCredentials] = Depends(_basic)) -> None:
    if not settings.SWAGGER_LOGIN or not settings.SWAGGER_PASSWORD:
        raise HTTPException(status_code=404, detail="Not Found")  # never open by accident
    client = request.client.host if request.client else "unknown"
    wait = _limiter.retry_after(client)
    if wait:
        raise HTTPException(
            status_code=429,
            detail=f"Забагато невдалих спроб. Спробуйте через {max(1, wait // 60)} хв.",
            headers={"Retry-After": str(wait)},
        )
    if creds and _same(creds.username, settings.SWAGGER_LOGIN) & _same(creds.password, settings.SWAGGER_PASSWORD):
        return
    if creds:
        _limiter.register_failure(client)
    raise HTTPException(
        status_code=401,
        detail="Потрібні логін і пароль до документації API",
        headers={"WWW-Authenticate": 'Basic realm="VideoITK API docs"'},
    )


@docs_router.get("/openapi.json", dependencies=[Depends(require_docs_access)])
def openapi_schema(request: Request) -> Dict[str, Any]:
    return request.app.openapi()


@docs_router.get("/docs", dependencies=[Depends(require_docs_access)])
def swagger_page(request: Request) -> HTMLResponse:
    return get_swagger_ui_html(
        openapi_url="/openapi.json",
        title=request.app.title,
        swagger_ui_parameters={"docExpansion": "none", "filter": True, "displayRequestDuration": True},
    )
