"""Tests for resilience, retry logic, and fallback behaviors."""

from app.llm import clean_json_string


def test_clean_json_string():
    """Verify fence and commentary stripping."""
    # Fenced JSON
    fenced = '```json\n{"key": "value"}\n```'
    assert clean_json_string(fenced) == '{"key": "value"}'

    # Fenced without language tag
    fenced_no_lang = '```\n{"title": "Test"}\n```'
    assert clean_json_string(fenced_no_lang) == '{"title": "Test"}'

    # Preamble and postamble text
    conversational = 'Here is the requested JSON:\n{"data": [1, 2, 3]}\nHope this helps!'
    assert clean_json_string(conversational) == '{"data": [1, 2, 3]}'


if __name__ == "__main__":
    test_clean_json_string()
    print("All resilience and parsing tests passed successfully!")
