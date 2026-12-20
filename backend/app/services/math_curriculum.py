import json
import re
from functools import lru_cache
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.class_folder import ClassFolder
from app.models.project import Project
from app.models.topic_folder import TopicFolder


DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "math_curriculum"
COURSES = {5: {"math"}, 6: {"math"}, 7: {"algebra", "geometry", "statistics"}, 8: {"algebra", "geometry", "statistics"}, 9: {"algebra", "geometry", "statistics"}}


@lru_cache(maxsize=11)
def get_topics(grade: int, course: str) -> list[dict]:
    if course not in COURSES.get(grade, set()):
        raise ValueError("Unknown grade and course")
    return json.loads((DATA_DIR / f"{grade}-{course}.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def topic_ids() -> set[str]:
    return {topic["id"] for grade, courses in COURSES.items() for course in courses for topic in get_topics(grade, course)}


def _words(value: str) -> set[str]:
    value = value.casefold().replace("ё", "е")
    words = re.findall(r"[а-яa-z0-9%√]+", value)
    return {re.sub(r"(иями|ями|ами|ого|ему|ыми|ими|ой|ей|ые|ие|ых|их|ам|ям|ах|ях|ов|ев|ом|ем|ия|ий|ый|ая|ое|ую|юю|а|я|ы|и|е|у|ю|ь)$", "", word) for word in words if len(word) > 2}


def match_topics(grade: int, course: str, title: str) -> list[dict]:
    """Return only strong title/alias matches; an uncertain match stays unmatched."""
    query = _words(title)
    if not query:
        return []
    scored = []
    for topic in get_topics(grade, course):
        candidate = _words(" ".join([topic["title"], *topic["search_aliases"]]))
        if query == _words(topic["title"]) or any(query == _words(alias) for alias in topic["search_aliases"]):
            score = 1.0
        else:
            score = len(query & candidate) / len(query) if len(query) >= 2 else 0
        if score >= 0.8:
            scored.append((score, topic))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    if len(query) == 1 and len(scored) > 1:
        return []
    return [topic for _, topic in scored[:3]]


def source_grade_warnings(files: list[tuple[str, bytes]], grade: int | None) -> list[str]:
    """Flag explicit grade labels in selected text files; this is only a warning."""
    if grade is None:
        return []
    warnings = []
    for filename, raw in files:
        if not filename.lower().endswith(".txt"):
            continue
        text = raw[:10000].decode("utf-8-sig", errors="replace").casefold()
        mentioned = {int(value) for value in re.findall(r"\b([5-9])\s*(?:-\s*го\s*)?класс", text)}
        if mentioned and grade not in mentioned:
            values = ", ".join(str(value) for value in sorted(mentioned))
            warnings.append(f"Источник «{filename}» упоминает {values} класс, а урок создан для {grade} класса. Проверьте соответствие материала программе.")
    return warnings


async def build_curriculum_context(db: AsyncSession, project_id, topic_folder_id) -> dict:
    project = await db.get(Project, project_id)
    folder = await db.get(TopicFolder, topic_folder_id)
    class_folder = await db.get(ClassFolder, project.class_folder_id) if project else None
    title = folder.name if folder else ""
    grade_match = re.fullmatch(r"\s*([5-9])(?:\s*класс)?\s*", class_folder.name.casefold()) if class_folder else None
    grade = int(grade_match.group(1)) if grade_match else None
    course = next((key for key, label in {"math": "математика", "algebra": "алгебра", "geometry": "геометрия", "statistics": "вероятность и статистика"}.items() if project and project.name.strip().casefold().replace("ё", "е") == label), None)
    matched = []
    status = "unmatched"
    if grade and course in COURSES.get(grade, set()):
        entries = get_topics(grade, course)
        if folder and folder.curriculum_topic_id:
            matched = [item for item in entries if item["id"] == folder.curriculum_topic_id]
            if matched:
                status = "selected"
        if not matched:
            matched = match_topics(grade, course, title)
            if matched:
                status = "matched"
    return {
        "grade": grade,
        "subject": project.name if project else None,
        "course": course,
        "level": "basic" if grade and course else None,
        "lesson_topic": title,
        "match_status": status,
        "matched_topic_ids": [item["id"] for item in matched],
        "section": list(dict.fromkeys(item["section"] for item in matched)),
        "official_content": [item["official_content"] for item in matched],
        "learning_outcomes": list(dict.fromkeys(value for item in matched for value in item["learning_outcomes"])),
        "key_concepts": list(dict.fromkeys(value for item in matched for value in item["key_concepts"])),
        "allowed_methods": [],
        "prerequisites": list(dict.fromkeys(value for item in matched for value in item["prerequisites"])),
        "learning_activities": list(dict.fromkeys(value for item in matched for value in item["learning_activities"])),
        "difficulty_constraints": ["Материал соответствует указанному классу и базовому уровню; усложнение не переносит его в программу следующего класса."],
        "document_version": "ФРП 2025; ФОП ООО в редакции 19.08.2026" if matched else None,
        "sources": [{"url": item["source_url"], "page": item["source_page"], "section": item["source_section"]} for item in matched],
    }
