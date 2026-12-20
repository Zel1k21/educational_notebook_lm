from fastapi import APIRouter, HTTPException

from app.services.math_curriculum import get_topics


router = APIRouter()


@router.get("/topics")
def list_curriculum_topics(grade: int, course: str) -> dict:
    try:
        topics = get_topics(grade, course)
    except ValueError:
        raise HTTPException(404, "Курс не найден.") from None
    return {"items": topics, "total": len(topics)}
