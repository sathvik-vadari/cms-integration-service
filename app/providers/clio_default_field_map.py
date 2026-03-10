"""
Default field_map configuration for Clio firms.

This maps Clio's /api/v4/matters response shape to our canonical CaseRecord.
Firms can override this by saving a custom field_map on their firm row.

Clio's Matter object (with our requested fields) looks like:
{
    "id": 12345,
    "etag": "abc123",
    "display_number": "PI-2025-001",
    "description": "Smith v. ABC Corp",
    "status": "Open",
    "open_date": "2025-01-15",
    "close_date": null,
    "client": {
        "id": 100,
        "name": "John Smith",
        "first_name": "John",
        "last_name": "Smith",
        "primary_email_address": "john@example.com",
        "primary_phone_number": "555-0101"
    },
    "responsible_attorney": {
        "id": 200,
        "name": "Sarah Johnson"
    },
    "practice_area": {
        "id": 5,
        "name": "Personal Injury"
    }
}
"""

CLIO_DEFAULT_FIELD_MAP: dict = {
    "client_name": {
        "source": ["client.name"],
    },
    "case_number": {
        "source": ["display_number"],
    },
    "status": {
        "source": ["status"],
        "map": {
            "Open": "open",
            "Closed": "closed",
            "Pending": "pending",
        },
        "default": "open",
    },
    "practice_area": {
        "source": ["practice_area.name"],
    },
    "assigned_attorney": {
        "source": ["responsible_attorney.name"],
    },
    "phone": {
        "source": ["client.primary_phone_number"],
    },
    "email": {
        "source": ["client.primary_email_address"],
    },
    "date_opened": {
        "source": ["open_date"],
    },
    "date_closed": {
        "source": ["close_date"],
    },
    "external_id": {
        "source": ["id"],
    },
}
