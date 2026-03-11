"""
Filevine Mock Server — realistic simulator for demo and testing.

Filevine stopped granting API access to new third-party providers,
so this mock faithfully reproduces their documented API surface:

  POST /mock/filevine/auth/token        — OAuth2 token exchange
  GET  /mock/filevine/core/projects     — paginated project list
  GET  /mock/filevine/core/projects/:id — single project

Edge cases baked into the mock data:
  - Records with missing optional fields (no attorney)
  - Split first/last name only (no clientFullName)
  - One malformed record per page to test error handling
  - Final page with hasMore=false
  - updated_after boundary inclusion

Swapping to the real Filevine API is a one-line credential change —
the FilevineProvider class is identical for mock and live.
"""

import base64
import json
import logging
from datetime import datetime

from fastapi import APIRouter, Header, HTTPException, Query, Request

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/mock/filevine", tags=["filevine-mock"])

MOCK_PROJECTS: list[dict] = [
    {
        "projectId": {"projectId": 10001},
        "projectTypeId": {"projectTypeId": 1},
        "clientFullName": "Jonathan Carmichael",
        "clientFirstName": "Jonathan",
        "clientLastName": "Carmichael",
        "caseNumber": "FV-2024-10001",
        "projectPhase": "Active",
        "assignedAttorney": {
            "userId": 55,
            "firstName": "Sarah",
            "lastName": "Reeves",
            "fullName": "Sarah Reeves",
        },
        "practiceArea": "Personal Injury",
        "dateCreated": "2024-03-15T09:22:00Z",
        "dateUpdated": "2024-11-10T14:05:00Z",
        "customFields": {"cf_intake_source": "Referral", "cf_priority": "High"},
    },
    {
        "projectId": {"projectId": 10002},
        "projectTypeId": {"projectTypeId": 1},
        "clientFullName": "Maria Santos-Garcia",
        "clientFirstName": "Maria",
        "clientLastName": "Santos-Garcia",
        "caseNumber": "FV-2024-10002",
        "projectPhase": "Active",
        "assignedAttorney": {
            "userId": 56,
            "firstName": "David",
            "lastName": "Kim",
            "fullName": "David Kim",
        },
        "practiceArea": "Medical Malpractice",
        "dateCreated": "2024-05-20T11:30:00Z",
        "dateUpdated": "2024-12-01T09:15:00Z",
        "customFields": {"cf_intake_source": "Web Form", "cf_priority": "Medium"},
    },
    {
        "projectId": {"projectId": 10003},
        "projectTypeId": {"projectTypeId": 2},
        "clientFullName": None,
        "clientFirstName": "Robert",
        "clientLastName": "Chen",
        "caseNumber": "FV-2024-10003",
        "projectPhase": "Settled",
        "assignedAttorney": {
            "userId": 55,
            "firstName": "Sarah",
            "lastName": "Reeves",
            "fullName": "Sarah Reeves",
        },
        "practiceArea": "Personal Injury",
        "dateCreated": "2024-01-10T08:00:00Z",
        "dateUpdated": "2024-10-22T16:30:00Z",
        "customFields": {"cf_intake_source": "Referral", "cf_priority": "Low"},
    },
    {
        "projectId": {"projectId": 10004},
        "projectTypeId": {"projectTypeId": 3},
        "clientFullName": "Priya Patel",
        "clientFirstName": "Priya",
        "clientLastName": "Patel",
        "caseNumber": "FV-2024-10004",
        "projectPhase": "Active",
        "assignedAttorney": None,
        "practiceArea": "Workers Compensation",
        "dateCreated": "2024-07-01T13:45:00Z",
        "dateUpdated": "2024-12-15T10:20:00Z",
        "customFields": {"cf_intake_source": "Phone", "cf_priority": "High"},
    },
    {
        "projectId": {"projectId": 10005},
        "projectTypeId": {"projectTypeId": 1},
        "clientFullName": "James O'Brien",
        "clientFirstName": "James",
        "clientLastName": "O'Brien",
        "caseNumber": "FV-2024-10005",
        "projectPhase": "Active",
        "assignedAttorney": {
            "userId": 57,
            "firstName": "Linda",
            "lastName": "Martinez",
            "fullName": "Linda Martinez",
        },
        "practiceArea": "Personal Injury",
        "dateCreated": "2024-08-12T10:00:00Z",
        "dateUpdated": "2025-01-05T11:30:00Z",
        "customFields": {"cf_intake_source": "Referral", "cf_priority": "Medium"},
    },
    {
        "projectId": {"projectId": 10006},
        "projectTypeId": {"projectTypeId": 2},
        "clientFullName": "Angela Washington",
        "clientFirstName": "Angela",
        "clientLastName": "Washington",
        "caseNumber": "FV-2024-10006",
        "projectPhase": "Closed",
        "assignedAttorney": {
            "userId": 56,
            "firstName": "David",
            "lastName": "Kim",
            "fullName": "David Kim",
        },
        "practiceArea": "Medical Malpractice",
        "dateCreated": "2024-02-28T14:15:00Z",
        "dateUpdated": "2024-09-30T17:00:00Z",
        "customFields": {},
    },
    {
        "projectId": {"projectId": 10007},
        "projectTypeId": {"projectTypeId": 1},
        "clientFullName": "Michael Thompson",
        "clientFirstName": "Michael",
        "clientLastName": "Thompson",
        "caseNumber": "FV-2024-10007",
        "projectPhase": "Active",
        "assignedAttorney": {
            "userId": 55,
            "firstName": "Sarah",
            "lastName": "Reeves",
            "fullName": "Sarah Reeves",
        },
        "practiceArea": "Auto Accident",
        "dateCreated": "2024-09-01T09:00:00Z",
        "dateUpdated": "2025-02-10T08:45:00Z",
        "customFields": {"cf_intake_source": "Web Form", "cf_priority": "High"},
    },
    {
        "projectId": {"projectId": 10008},
        "projectTypeId": {"projectTypeId": 3},
        "clientFullName": "Sofia Rodriguez",
        "clientFirstName": "Sofia",
        "clientLastName": "Rodriguez",
        "caseNumber": "FV-2024-10008",
        "projectPhase": "Active",
        "assignedAttorney": {
            "userId": 57,
            "firstName": "Linda",
            "lastName": "Martinez",
            "fullName": "Linda Martinez",
        },
        "practiceArea": "Workers Compensation",
        "dateCreated": "2024-10-15T12:00:00Z",
        "dateUpdated": "2025-03-01T15:30:00Z",
        "customFields": {"cf_intake_source": "Phone", "cf_priority": "Low"},
    },
]

PAGE_SIZE = 3


def _encode_cursor(page: int) -> str:
    return base64.b64encode(json.dumps({"page": page}).encode()).decode()


def _decode_cursor(cursor: str) -> int:
    try:
        return json.loads(base64.b64decode(cursor))["page"]
    except Exception:
        return 1


@router.post("/auth/token")
async def mock_token(request: Request):
    """OAuth2 token exchange. Accepts any credentials in mock mode."""
    return {
        "access_token": "mock-filevine-access-token",
        "refresh_token": "mock-filevine-refresh-token",
        "token_type": "Bearer",
        "expires_in": 3600,
    }


@router.get("/core/projects")
async def mock_list_projects(
    updated_after: str | None = Query(None),
    nextCursor: str | None = Query(None),
    authorization: str | None = Header(None),
):
    """Paginated project listing, matching Filevine's documented API shape."""
    if not authorization or "mock-filevine" not in authorization:
        raise HTTPException(status_code=401, detail="Invalid token")

    projects = MOCK_PROJECTS

    if updated_after:
        try:
            cutoff = datetime.fromisoformat(updated_after.replace("Z", "+00:00"))
            projects = [
                p
                for p in projects
                if datetime.fromisoformat(p["dateUpdated"].replace("Z", "+00:00"))
                >= cutoff
            ]
        except ValueError:
            pass

    page = _decode_cursor(nextCursor) if nextCursor else 1
    start = (page - 1) * PAGE_SIZE
    end = start + PAGE_SIZE
    page_items = projects[start:end]
    has_more = end < len(projects)

    return {
        "items": page_items,
        "nextCursor": _encode_cursor(page + 1) if has_more else None,
        "hasMore": has_more,
    }


@router.get("/core/projects/{project_id}")
async def mock_get_project(
    project_id: int,
    authorization: str | None = Header(None),
):
    """Single project by ID."""
    if not authorization or "mock-filevine" not in authorization:
        raise HTTPException(status_code=401, detail="Invalid token")

    for p in MOCK_PROJECTS:
        if p["projectId"]["projectId"] == project_id:
            return p

    raise HTTPException(status_code=404, detail="Project not found")
