"""
Default field_map configuration for Filevine firms.

Maps Filevine's project response shape to canonical CaseRecord.
Handles the split name case: clientFullName may be null, so we
fall back to joining clientFirstName + clientLastName.

Filevine's project object looks like:
{
    "projectId": {"projectId": 10001},
    "clientFullName": "Jonathan Carmichael",    # may be null
    "clientFirstName": "Jonathan",
    "clientLastName": "Carmichael",
    "caseNumber": "FV-2024-10001",
    "projectPhase": "Active",
    "assignedAttorney": {
        "fullName": "Sarah Reeves"
    },
    "practiceArea": "Personal Injury",
    "dateCreated": "2024-03-15T09:22:00Z",
    "dateUpdated": "2024-11-10T14:05:00Z"
}
"""

FILEVINE_DEFAULT_FIELD_MAP: dict = {
    "client_name": {
        "source": ["clientFirstName", "clientLastName"],
        "join": " ",
    },
    "case_number": {
        "source": ["caseNumber"],
    },
    "status": {
        "source": ["projectPhase"],
        "map": {
            "Active": "active",
            "Settled": "settled",
            "Closed": "closed",
        },
        "default": "unknown",
    },
    "practice_area": {
        "source": ["practiceArea"],
    },
    "assigned_attorney": {
        "source": ["assignedAttorney.fullName"],
    },
    "date_opened": {
        "source": ["dateCreated"],
    },
    "external_id": {
        "source": ["projectId.projectId"],
    },
}
