"""
Mapping Validator — enforces hard gates before saving field_map to a firm.

Validation rules:
1. client_name must be mapped — primary lookup field, required
2. All combine_with references must exist in the fetched schema
3. No two CMS fields mapped to same canonical without explicit combine
4. Zero unresolved low-confidence proposals remaining

The builder handles three disposition types:
- canonical: maps to a typed column (client_name, status, etc.)
- extra: maps to extra_fields JSONB (useful domain data)
- discard: ignored entirely
"""


def validate_proposals(proposals: list) -> list[str]:
    """
    Return a list of validation error strings.
    Empty list = valid, safe to apply.
    """
    errors: list[str] = []

    resolved = [p for p in proposals if p.human_decision not in ("unmapped", "discarded")]
    canonical_assignments: dict[str, list[str]] = {}

    client_name_mapped = False

    for p in proposals:
        effective = _effective_canonical(p)

        if p.human_decision == "pending" and p.confidence == "low":
            errors.append(
                f"Unresolved low-confidence field: '{p.cms_field_key}' — "
                f"must be accepted, overridden, or marked unmapped/discarded"
            )

        if p.human_decision == "pending" and p.confidence == "medium":
            errors.append(
                f"Unresolved medium-confidence field: '{p.cms_field_key}' — "
                f"must be confirmed or overridden"
            )

        if effective is None:
            continue

        if effective == "client_name":
            client_name_mapped = True

        # Extra fields don't conflict with canonical columns
        if effective.startswith("extra_fields."):
            continue

        if effective not in canonical_assignments:
            canonical_assignments[effective] = []
        canonical_assignments[effective].append(p.cms_field_key)

    if not client_name_mapped:
        errors.append("client_name must be mapped — it is the primary lookup field")

    for canonical, cms_fields in canonical_assignments.items():
        if len(cms_fields) > 1:
            has_combine = any(
                p.combine_with
                for p in resolved
                if _effective_canonical(p) == canonical
            )
            if not has_combine:
                errors.append(
                    f"Multiple fields mapped to '{canonical}' without combine config: "
                    f"{cms_fields}. Use combine_with or resolve the conflict."
                )

    schema_keys = {p.cms_field_key for p in proposals}
    for p in proposals:
        if p.combine_with:
            combine_list = p.combine_with if isinstance(p.combine_with, list) else []
            for ref in combine_list:
                if ref not in schema_keys:
                    errors.append(
                        f"combine_with reference '{ref}' on '{p.cms_field_key}' "
                        f"does not exist in the schema"
                    )

    return errors


def build_field_map(proposals: list) -> dict:
    """
    Convert resolved proposals into the JSONB field_map config
    that FieldMapper consumes at sync time.

    Canonical fields go at the top level.
    Extra fields go under the "extra_fields" key.
    Discarded fields are excluded entirely.
    """
    field_map: dict = {}
    extra_fields_map: dict = {}
    combine_targets: set[str] = set()

    for p in proposals:
        if p.combine_with and isinstance(p.combine_with, list):
            for ref in p.combine_with:
                combine_targets.add(ref)

    for p in proposals:
        effective = _effective_canonical(p)
        if effective is None:
            continue
        if p.human_decision in ("unmapped", "discarded"):
            continue
        if p.cms_field_key in combine_targets:
            continue

        config: dict = {"source": [p.cms_field_key]}

        if p.combine_with and isinstance(p.combine_with, list) and p.combine_with:
            config["source"] = [p.cms_field_key] + p.combine_with
            config["join"] = p.join_separator or " "

        if effective.startswith("extra_fields."):
            extra_key = effective.replace("extra_fields.", "", 1)
            extra_fields_map[extra_key] = config
        else:
            field_map[effective] = config

    if extra_fields_map:
        field_map["extra_fields"] = extra_fields_map

    if "external_id" not in field_map:
        for p in proposals:
            if p.cms_field_key.lower() in ("id", "projectid.projectid"):
                field_map["external_id"] = {"source": [p.cms_field_key]}
                break

    return field_map


def _effective_canonical(p) -> str | None:
    """Get the canonical field, respecting human overrides."""
    if p.human_decision in ("unmapped", "discarded"):
        return None
    if p.human_decision == "overridden" and p.human_override_canonical:
        return p.human_override_canonical
    return p.proposed_canonical
