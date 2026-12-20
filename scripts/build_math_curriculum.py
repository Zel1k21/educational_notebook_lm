"""Extract lesson-sized entries from the official 2025 base-level FRP text.

Run after extracting the PDF text with page markers (see docs/curriculum-report.md).
Review the generated JSON against the cited PDF pages before publishing it.
"""

import hashlib
import json
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "docs/official/frp-matematika-5-9-base-2025.txt"
OUTPUT = ROOT / "backend/app/data/math_curriculum"
URL = "https://edsoo.ru/wp-content/uploads/2025/07/2025_ooo_frp_matematika-5-9_baza.pdf"

COURSES = {
    "math": (14, 17, [5, 6]),
    "algebra": (41, 44, [7, 8, 9]),
    "geometry": (70, 73, [7, 8, 9]),
    "statistics": (92, 94, [7, 8, 9]),
}
SUBJECTS = {
    "math": "Математика",
    "algebra": "Алгебра",
    "geometry": "Геометрия",
    "statistics": "Вероятность и статистика",
}
SECTIONS = {
    "math": {
        "Натуральные числа и нуль", "Натуральные числа", "Дроби",
        "Решение текстовых задач", "Наглядная геометрия",
        "Положительные и отрицательные числа", "Буквенные выражения",
        "Уравнения", "Координаты на плоскости",
    },
    "algebra": {
        "Числа и вычисления", "Алгебраические выражения",
        "Уравнения и неравенства", "Функции", "Числовые последовательности",
    },
    "geometry": set(),
    "statistics": set(),
}
ALIASES = {
    "дроб": ["доля", "1/2", "1/3"],
    "сложен": ["сумма", "плюс", "+"],
    "вычитан": ["разность", "минус", "-"],
    "умножен": ["произведение", "умножить", "×", "*"],
    "делен": ["частное", "разделить", "÷", "/"],
    "процент": ["%", "сотая часть"],
    "корен": ["√", "радикал"],
    "степен": ["x²", "x³", "показатель степени"],
    "уравнен": ["x=", "решение уравнений"],
    "вероятност": ["шанс", "P(A)"],
    "площад": ["S", "квадратные единицы"],
    "периметр": ["P", "сумма длин сторон"],
    "координат": ["x", "y", "ось"],
    "график": ["y=", "диаграмма"],
}


def normalize(text):
    return re.sub(r"\s+", " ", text.replace("­", "")).strip()


def title_for(sentence):
    title = sentence.rstrip(".").strip()
    for prefix, short in {
        "Представление десятичной дроби в виде обыкновенной дроби и возможность": "Перевод десятичной дроби в обыкновенную и обратно",
        "Свойства арифметических квадратных корней и их применение": "Свойства арифметических квадратных корней",
    }.items():
        if title.startswith(prefix):
            return short
    if len(title) > 105:
        title = title.split(", ")[0]
    if len(title) > 105:
        title = title[:102].rsplit(" ", 1)[0] + "…"
    return title[:1].upper() + title[1:]


def main():
    text = SOURCE.read_text(encoding="utf-8")
    page_chunks = {int(n): content for n, content in re.findall(
        r"=== PAGE (\d+) ===\n(.*?)(?=\n=== PAGE |\Z)", text, re.S
    )}
    OUTPUT.mkdir(parents=True, exist_ok=True)
    for course, (first, last, grades) in COURSES.items():
        collected = {grade: [] for grade in grades}
        grade = None
        section = SUBJECTS[course]
        buffer = ""
        buffer_page = None
        seen = set()

        def finish(page):
            nonlocal buffer, buffer_page
            while ". " in buffer or buffer.endswith("."):
                match = re.search(r"(?<!\d)\.(?:\s|$)", buffer)
                if not match:
                    break
                sentence = normalize(buffer[:match.start() + 1])
                buffer = buffer[match.end():].strip()
                if not grade or len(sentence) < 10:
                    continue
                title = title_for(sentence)
                key = (grade, title.casefold().replace("ё", "е"))
                if key in seen:
                    continue
                seen.add(key)
                digest = hashlib.sha1(f"{grade}|{course}|{section}|{title}".encode()).hexdigest()[:10]
                aliases = [alias for fragment, values in ALIASES.items() if fragment in title.casefold().replace("ё", "е") for alias in values]
                collected[grade].append({
                    "id": f"ru-math-{grade}-{course}-{digest}",
                    "grade": grade,
                    "subject": SUBJECTS[course],
                    "level": "basic",
                    "section": section,
                    "subsection": section,
                    "title": title,
                    "official_content": sentence,
                    "learning_outcomes": [],
                    "key_concepts": [],
                    "learning_activities": [],
                    "prerequisites": [],
                    "search_aliases": list(dict.fromkeys(aliases)),
                    "hours": None,
                    "source_document": "ФРП «Математика», 5–9 классы, базовый уровень (2025)",
                    "source_url": URL,
                    "source_page": buffer_page or page,
                    "source_section": f"{SUBJECTS[course]}. {grade} класс. Содержание обучения. {section}",
                    "document_version": "2025; ФОП ООО в ред. 19.08.2026",
                    "is_methodical_decomposition": True,
                })
                buffer_page = page if buffer else None

        for page in range(first, last + 1):
            lines = page_chunks[page].splitlines()
            for line in lines:
                line = normalize(line)
                if not line or line.startswith("Федеральная рабочая программа |") or line == str(page):
                    continue
                if line in {"СОДЕРЖАНИЕ ОБУЧЕНИЯ", "ПОЯСНИТЕЛЬНАЯ ЗАПИСКА"}:
                    continue
                if line.startswith("ПРЕДМЕТНЫЕ РЕЗУЛЬТАТЫ"):
                    finish(page)
                    grade = None
                    break
                grade_match = re.fullmatch(r"([5-9]) КЛАСС", line)
                if grade_match:
                    finish(page)
                    grade = int(grade_match.group(1))
                    section = SUBJECTS[course]
                    buffer = ""
                    buffer_page = None
                    continue
                if not grade:
                    continue
                if line in SECTIONS[course]:
                    finish(page)
                    section = line
                    buffer = ""
                    buffer_page = None
                    continue
                if buffer_page is None:
                    buffer_page = page
                buffer += (" " if buffer else "") + line
                finish(page)
        for grade, entries in collected.items():
            path = OUTPUT / f"{grade}-{course}.json"
            path.write_text(json.dumps(entries, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(path.name, len(entries))


if __name__ == "__main__":
    main()
