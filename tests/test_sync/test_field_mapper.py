"""Tests for the FieldMapper — the transformation layer."""

import pytest

from app.sync.field_mapper import FieldMapper


class TestDirectMapping:
    def test_simple_field(self):
        mapper = FieldMapper({"client_name": {"source": ["name"]}})
        result = mapper.map({"name": "John Smith"})
        assert result["client_name"] == "John Smith"

    def test_nested_field(self):
        mapper = FieldMapper({"attorney": {"source": ["responsible_attorney.name"]}})
        result = mapper.map({"responsible_attorney": {"name": "Sarah Johnson"}})
        assert result["attorney"] == "Sarah Johnson"

    def test_deeply_nested(self):
        mapper = FieldMapper({"area": {"source": ["practice_area.category.name"]}})
        result = mapper.map({"practice_area": {"category": {"name": "Personal Injury"}}})
        assert result["area"] == "Personal Injury"

    def test_missing_field_returns_none(self):
        mapper = FieldMapper({"phone": {"source": ["contact.phone"]}})
        result = mapper.map({"contact": {}})
        assert result["phone"] is None

    def test_missing_parent_returns_none(self):
        mapper = FieldMapper({"phone": {"source": ["contact.phone"]}})
        result = mapper.map({})
        assert result["phone"] is None

    def test_array_index_access(self):
        mapper = FieldMapper({"lead": {"source": ["team.0.name"]}})
        result = mapper.map({"team": [{"name": "Alice"}, {"name": "Bob"}]})
        assert result["lead"] == "Alice"

    def test_array_index_out_of_bounds(self):
        mapper = FieldMapper({"lead": {"source": ["team.5.name"]}})
        result = mapper.map({"team": [{"name": "Alice"}]})
        assert result["lead"] is None


class TestConcatMapping:
    def test_first_last_name_join(self):
        mapper = FieldMapper({
            "client_name": {
                "source": ["first_name", "last_name"],
                "join": " ",
            }
        })
        result = mapper.map({"first_name": "John", "last_name": "Smith"})
        assert result["client_name"] == "John Smith"

    def test_nested_concat(self):
        mapper = FieldMapper({
            "client_name": {
                "source": ["client.first_name", "client.last_name"],
                "join": " ",
            }
        })
        result = mapper.map({"client": {"first_name": "Maria", "last_name": "Garcia"}})
        assert result["client_name"] == "Maria Garcia"

    def test_partial_null_skips_null(self):
        """If one part is missing, just use what's available."""
        mapper = FieldMapper({
            "client_name": {
                "source": ["first_name", "last_name"],
                "join": " ",
            }
        })
        result = mapper.map({"first_name": "John"})
        assert result["client_name"] == "John"

    def test_all_null_returns_default(self):
        mapper = FieldMapper({
            "client_name": {
                "source": ["first_name", "last_name"],
                "join": " ",
                "default": "Unknown",
            }
        })
        result = mapper.map({})
        assert result["client_name"] == "Unknown"


class TestRemapMapping:
    def test_value_remapping(self):
        mapper = FieldMapper({
            "status": {
                "source": ["status"],
                "map": {"Open": "active", "Closed": "closed"},
                "default": "unknown",
            }
        })
        assert mapper.map({"status": "Open"})["status"] == "active"
        assert mapper.map({"status": "Closed"})["status"] == "closed"

    def test_unmapped_value_uses_default(self):
        mapper = FieldMapper({
            "status": {
                "source": ["status"],
                "map": {"Open": "active"},
                "default": "unknown",
            }
        })
        result = mapper.map({"status": "Pending"})
        assert result["status"] == "unknown"

    def test_null_source_uses_default(self):
        mapper = FieldMapper({
            "status": {
                "source": ["status"],
                "map": {"Open": "active"},
                "default": "unknown",
            }
        })
        result = mapper.map({})
        assert result["status"] == "unknown"


class TestFullClioMapping:
    """End-to-end test with a realistic Clio Matter payload."""

    CLIO_MATTER = {
        "id": 12345,
        "etag": "abc123def",
        "display_number": "PI-2025-001",
        "description": "Smith v. ABC Corp",
        "status": "Open",
        "open_date": "2025-01-15",
        "close_date": None,
        "client": {
            "id": 100,
            "name": "John Smith",
            "first_name": "John",
            "last_name": "Smith",
            "primary_email_address": "john@example.com",
            "primary_phone_number": "555-0101",
        },
        "responsible_attorney": {"id": 200, "name": "Sarah Johnson"},
        "practice_area": {"id": 5, "name": "Personal Injury"},
    }

    CLIO_FIELD_MAP = {
        "client_name": {"source": ["client.name"]},
        "case_number": {"source": ["display_number"]},
        "status": {
            "source": ["status"],
            "map": {"Open": "open", "Closed": "closed"},
            "default": "open",
        },
        "practice_area": {"source": ["practice_area.name"]},
        "assigned_attorney": {"source": ["responsible_attorney.name"]},
        "phone": {"source": ["client.primary_phone_number"]},
        "email": {"source": ["client.primary_email_address"]},
        "external_id": {"source": ["id"]},
    }

    def test_full_clio_mapping(self):
        mapper = FieldMapper(self.CLIO_FIELD_MAP)
        result = mapper.map(self.CLIO_MATTER)

        assert result["client_name"] == "John Smith"
        assert result["case_number"] == "PI-2025-001"
        assert result["status"] == "open"
        assert result["practice_area"] == "Personal Injury"
        assert result["assigned_attorney"] == "Sarah Johnson"
        assert result["phone"] == "555-0101"
        assert result["email"] == "john@example.com"
        assert result["external_id"] == 12345


class TestEdgeCases:
    def test_empty_field_map(self):
        mapper = FieldMapper({})
        result = mapper.map({"name": "test"})
        assert result == {}

    def test_empty_raw_data(self):
        mapper = FieldMapper({"name": {"source": ["name"]}})
        result = mapper.map({})
        assert result["name"] is None

    def test_malformed_config_doesnt_crash(self):
        """A broken mapping should degrade, not raise."""
        mapper = FieldMapper({"name": {"bad_key": "bad_value"}})
        result = mapper.map({"name": "test"})
        assert result["name"] is None


class TestExtraFieldsMapping:
    """Tests for the extra_fields bucket in field maps."""

    def test_extra_fields_extracted(self):
        mapper = FieldMapper({
            "client_name": {"source": ["name"]},
            "extra_fields": {
                "insurance_company": {"source": ["insurance_co"]},
                "accident_date": {"source": ["accident_dt"]},
            },
        })
        result = mapper.map({
            "name": "John Smith",
            "insurance_co": "Acme Insurance",
            "accident_dt": "2025-06-15",
        })
        assert result["client_name"] == "John Smith"
        assert result["extra_fields"]["insurance_company"] == "Acme Insurance"
        assert result["extra_fields"]["accident_date"] == "2025-06-15"

    def test_extra_fields_missing_gracefully(self):
        mapper = FieldMapper({
            "client_name": {"source": ["name"]},
            "extra_fields": {
                "insurance_company": {"source": ["insurance_co"]},
            },
        })
        result = mapper.map({"name": "John"})
        assert result["extra_fields"]["insurance_company"] is None

    def test_no_extra_fields_key_when_absent(self):
        mapper = FieldMapper({"client_name": {"source": ["name"]}})
        result = mapper.map({"name": "John"})
        assert "extra_fields" not in result

    def test_extra_fields_with_concat(self):
        mapper = FieldMapper({
            "extra_fields": {
                "full_address": {
                    "source": ["street", "city", "state"],
                    "join": ", ",
                },
            },
        })
        result = mapper.map({"street": "123 Main", "city": "Springfield", "state": "IL"})
        assert result["extra_fields"]["full_address"] == "123 Main, Springfield, IL"
