"""Tests for the onboarding validator — hard gate enforcement."""

import uuid
from dataclasses import dataclass, field

import pytest

from app.onboarding.validator import build_field_map, validate_proposals


@dataclass
class FakeProposal:
    """Lightweight stand-in for OnboardingProposal (no SQLAlchemy session needed)."""
    id: uuid.UUID = field(default_factory=uuid.uuid4)
    session_id: uuid.UUID = field(default_factory=uuid.uuid4)
    cms_field_key: str = "test_field"
    cms_field_label: str | None = "Test Field"
    sample_values: list | None = field(default_factory=lambda: ["sample"])
    proposed_canonical: str | None = None
    combine_with: list | None = field(default_factory=list)
    join_separator: str | None = None
    confidence: str = "high"
    reason: str | None = "test"
    human_decision: str = "accepted"
    human_override_canonical: str | None = None


def _make_proposal(**kwargs) -> FakeProposal:
    return FakeProposal(**kwargs)


class TestValidateProposals:
    def test_valid_mapping_passes(self):
        proposals = [
            _make_proposal(
                cms_field_key="client.name",
                proposed_canonical="client_name",
                confidence="high",
                human_decision="accepted",
            ),
            _make_proposal(
                cms_field_key="display_number",
                proposed_canonical="case_number",
                confidence="high",
                human_decision="accepted",
            ),
        ]
        errors = validate_proposals(proposals)
        assert errors == []

    def test_missing_client_name_fails(self):
        proposals = [
            _make_proposal(
                cms_field_key="display_number",
                proposed_canonical="case_number",
                confidence="high",
                human_decision="accepted",
            ),
        ]
        errors = validate_proposals(proposals)
        assert any("client_name" in e for e in errors)

    def test_unresolved_low_confidence_fails(self):
        proposals = [
            _make_proposal(
                cms_field_key="client.name",
                proposed_canonical="client_name",
                confidence="high",
                human_decision="accepted",
            ),
            _make_proposal(
                cms_field_key="weird_field",
                proposed_canonical="status",
                confidence="low",
                human_decision="pending",
            ),
        ]
        errors = validate_proposals(proposals)
        assert any("low-confidence" in e.lower() for e in errors)

    def test_unresolved_medium_confidence_fails(self):
        proposals = [
            _make_proposal(
                cms_field_key="client.name",
                proposed_canonical="client_name",
                confidence="high",
                human_decision="accepted",
            ),
            _make_proposal(
                cms_field_key="area",
                proposed_canonical="practice_area",
                confidence="medium",
                human_decision="pending",
            ),
        ]
        errors = validate_proposals(proposals)
        assert any("medium-confidence" in e.lower() for e in errors)

    def test_resolved_low_confidence_passes(self):
        """Low confidence accepted by human = no error."""
        proposals = [
            _make_proposal(
                cms_field_key="client.name",
                proposed_canonical="client_name",
                confidence="high",
                human_decision="accepted",
            ),
            _make_proposal(
                cms_field_key="weird_field",
                proposed_canonical="status",
                confidence="low",
                human_decision="accepted",
            ),
        ]
        errors = validate_proposals(proposals)
        assert errors == []

    def test_duplicate_canonical_without_combine_fails(self):
        proposals = [
            _make_proposal(
                cms_field_key="name1",
                proposed_canonical="client_name",
                confidence="high",
                human_decision="accepted",
            ),
            _make_proposal(
                cms_field_key="name2",
                proposed_canonical="client_name",
                confidence="high",
                human_decision="accepted",
            ),
        ]
        errors = validate_proposals(proposals)
        assert any("Multiple fields" in e for e in errors)

    def test_combine_with_valid_reference_passes(self):
        proposals = [
            _make_proposal(
                cms_field_key="first_name",
                proposed_canonical="client_name",
                confidence="high",
                human_decision="accepted",
                combine_with=["last_name"],
                join_separator=" ",
            ),
            _make_proposal(
                cms_field_key="last_name",
                proposed_canonical=None,
                confidence="no_match",
                human_decision="unmapped",
            ),
        ]
        errors = validate_proposals(proposals)
        assert errors == []

    def test_combine_with_invalid_reference_fails(self):
        proposals = [
            _make_proposal(
                cms_field_key="first_name",
                proposed_canonical="client_name",
                confidence="high",
                human_decision="accepted",
                combine_with=["nonexistent_field"],
            ),
        ]
        errors = validate_proposals(proposals)
        assert any("nonexistent_field" in e for e in errors)

    def test_human_override_used(self):
        proposals = [
            _make_proposal(
                cms_field_key="custom_field",
                proposed_canonical="status",
                confidence="medium",
                human_decision="overridden",
                human_override_canonical="client_name",
            ),
        ]
        errors = validate_proposals(proposals)
        assert errors == []


class TestBuildFieldMap:
    def test_basic_mapping(self):
        proposals = [
            _make_proposal(
                cms_field_key="client.name",
                proposed_canonical="client_name",
                human_decision="accepted",
            ),
            _make_proposal(
                cms_field_key="display_number",
                proposed_canonical="case_number",
                human_decision="accepted",
            ),
        ]
        field_map = build_field_map(proposals)
        assert field_map["client_name"] == {"source": ["client.name"]}
        assert field_map["case_number"] == {"source": ["display_number"]}

    def test_combine_mapping(self):
        proposals = [
            _make_proposal(
                cms_field_key="first_name",
                proposed_canonical="client_name",
                human_decision="accepted",
                combine_with=["last_name"],
                join_separator=" ",
            ),
            _make_proposal(
                cms_field_key="last_name",
                proposed_canonical=None,
                human_decision="unmapped",
            ),
        ]
        field_map = build_field_map(proposals)
        assert field_map["client_name"] == {
            "source": ["first_name", "last_name"],
            "join": " ",
        }
        assert "last_name" not in str(field_map.get("last_name", ""))

    def test_override_uses_human_canonical(self):
        proposals = [
            _make_proposal(
                cms_field_key="custom_field",
                proposed_canonical="status",
                human_decision="overridden",
                human_override_canonical="practice_area",
            ),
        ]
        field_map = build_field_map(proposals)
        assert "practice_area" in field_map
        assert "status" not in field_map

    def test_unmapped_excluded(self):
        proposals = [
            _make_proposal(
                cms_field_key="description",
                proposed_canonical=None,
                human_decision="unmapped",
            ),
        ]
        field_map = build_field_map(proposals)
        assert field_map == {} or "description" not in str(field_map)

    def test_discarded_excluded(self):
        proposals = [
            _make_proposal(
                cms_field_key="etag",
                proposed_canonical=None,
                human_decision="discarded",
            ),
            _make_proposal(
                cms_field_key="client.name",
                proposed_canonical="client_name",
                human_decision="accepted",
            ),
        ]
        field_map = build_field_map(proposals)
        assert "etag" not in str(field_map)
        assert "client_name" in field_map

    def test_extra_fields_mapping(self):
        proposals = [
            _make_proposal(
                cms_field_key="client.name",
                proposed_canonical="client_name",
                human_decision="accepted",
            ),
            _make_proposal(
                cms_field_key="insurance_co",
                proposed_canonical="extra_fields.insurance_company",
                human_decision="accepted",
            ),
            _make_proposal(
                cms_field_key="accident_dt",
                proposed_canonical="extra_fields.accident_date",
                human_decision="accepted",
            ),
        ]
        field_map = build_field_map(proposals)
        assert "client_name" in field_map
        assert "extra_fields" in field_map
        assert "insurance_company" in field_map["extra_fields"]
        assert field_map["extra_fields"]["insurance_company"] == {"source": ["insurance_co"]}
        assert field_map["extra_fields"]["accident_date"] == {"source": ["accident_dt"]}

    def test_extra_fields_no_conflict_with_canonical(self):
        """Extra fields that share a key name with a canonical field should not conflict."""
        proposals = [
            _make_proposal(
                cms_field_key="client.name",
                proposed_canonical="client_name",
                human_decision="accepted",
            ),
            _make_proposal(
                cms_field_key="billing_status",
                proposed_canonical="extra_fields.status",
                human_decision="accepted",
            ),
        ]
        errors = validate_proposals(proposals)
        assert errors == []
