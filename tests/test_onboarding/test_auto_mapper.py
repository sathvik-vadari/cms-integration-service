"""Tests for auto_mapper — LLM response parsing and edge cases."""

import pytest

from app.onboarding.auto_mapper import _parse_llm_response


class TestParseLLMResponse:
    def test_valid_json_array(self):
        raw = '[{"cms_field_key": "name", "proposed_canonical": "client_name", "confidence": "high", "reason": "direct match"}]'
        result = _parse_llm_response(raw)
        assert len(result) == 1
        assert result[0]["cms_field_key"] == "name"

    def test_strips_markdown_fences(self):
        raw = '```json\n[{"cms_field_key": "name", "confidence": "high"}]\n```'
        result = _parse_llm_response(raw)
        assert len(result) == 1

    def test_strips_markdown_fences_no_lang(self):
        raw = '```\n[{"cms_field_key": "name", "confidence": "high"}]\n```'
        result = _parse_llm_response(raw)
        assert len(result) == 1

    def test_invalid_json_raises(self):
        with pytest.raises(ValueError, match="invalid JSON"):
            _parse_llm_response("not json at all")

    def test_non_array_raises(self):
        with pytest.raises(ValueError, match="not a JSON array"):
            _parse_llm_response('{"key": "value"}')

    def test_empty_array(self):
        result = _parse_llm_response("[]")
        assert result == []

    def test_whitespace_handling(self):
        raw = '  \n  [{"cms_field_key": "id", "confidence": "no_match"}]  \n  '
        result = _parse_llm_response(raw)
        assert len(result) == 1
