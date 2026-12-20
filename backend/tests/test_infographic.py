import pytest
from fastapi import HTTPException
from app.services.artifact_validation import validate_content


@pytest.mark.parametrize("kind", ["comparison", "steps", "timeline", "cause_effect", "cycle", "hierarchy", "bars", "pie"])
def test_infographic_types(kind):
    item = {"title": "A", "text": "Description"}
    if kind in ("bars", "pie"):
        item.update(value=3, evidence="A: 3")
    validate_content("infographic", {"type": kind, "items": [item]})


def test_infographic_legacy_and_invalid():
    validate_content("infographic", {"sections": [{"heading": "A", "text": "B"}]})
    for item in ({"title": "A", "text": "", "value": 4, "evidence": "A: 3"},
                 {"title": "A", "text": ""}):
        with pytest.raises(HTTPException):
            validate_content("infographic", {"type": "bars", "items": [item]})
