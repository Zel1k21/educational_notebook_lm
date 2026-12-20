"""Resolve trusted folder metadata against the same catalogue as autocomplete."""
import json
import re
from functools import lru_cache
from pathlib import Path

ROOT = Path("/frontend/curriculum")
if not ROOT.is_dir():
    ROOT = Path(__file__).resolve().parents[3] / "frontend/curriculum"
COURSES = {"математика": "math", "алгебра": "algebra", "геометрия": "geometry",
           "вероятность и статистика": "probability"}
SYNONYMS = {
    "обыкновенные дроби": "Обыкновенная дробь как часть величины",
    "простые дроби": "Обыкновенная дробь как часть величины",
    "числа меньше нуля": "Положительные и отрицательные числа",
    "отрицательные числа": "Положительные и отрицательные числа",
    "линейные уравнения": "Решение линейных уравнений с одной переменной",
    "уравнения первой степени": "Решение линейных уравнений с одной переменной",
    "уравнения второй степени": "Квадратное уравнение",
    "последовательность с постоянной разностью": "Арифметическая прогрессия",
    "вероятность случайного события": "Вероятность и частота события",
}
GUIDES = {
    "math": ("Действия с натуральными числами", "Наглядная модель, арифметические действия"),
    "algebra": ("Числовые выражения и свойства действий", "Пошаговые преобразования с проверкой"),
    "geometry": ("Точка, отрезок, угол", "Чертёж и обоснование каждого шага известными свойствами"),
    "probability": ("Чтение таблиц и сравнение чисел", "Таблица наблюдений или перебор исходов"),
}
@lru_cache(maxsize=11)
def catalogue(key):
    return json.loads((ROOT / (key + ".json")).read_text(encoding="utf8"))


@lru_cache(maxsize=1)
def prerequisite_names():
    return {t["id"]: t["title"] for path in ROOT.glob("*.json")
            for t in catalogue(path.stem)["topics"]}


def norm(s):
    return " ".join(s.lower().replace("ё", "е").split())


def words(s):
    tokens = re.findall(r"[а-яa-z0-9]+", norm(s))
    return {re.sub(r"(ыми|ого|ой|ые|ий|ый|ых|ая|ое|ия|ие|ий|ей|ами|ями|и|а|ь)$", "", w)
            for w in tokens if len(w) > 2 and w not in {"урок", "теме", "тема", "повторение", "изучение"}}


def resolve(title, topics, selected):
    def one(q):
        q = norm(q)
        target = norm(SYNONYMS.get(q, q))
        for t in topics:
            if norm(t["title"]) in (q, target):
                return t
        aliases = [t for t in topics if q in map(norm, t["search_aliases"])]
        if len(aliases) == 1:
            return aliases[0]
        terms = words(q)
        if len(terms) < 2 or re.search(r"\b(?:не|кроме|без)\b", q):
            return
        scores = []
        for t in topics:
            name = words(t["title"])
            scores.append((2 * len(name & terms) / (len(name) + len(terms)), t))
        scores.sort(key=lambda x: -x[0])
        if scores[0][0] >= .8 and scores[0][0] - scores[1][0] >= .12:
            return scores[0][1]

    for t in topics:
        if t["id"] == selected and norm(t["title"]) == norm(title):
            return [t]
    if not title.strip():
        return []
    if any(norm(t["title"]) == norm(title) for t in topics):
        return [one(title)]
    parts = re.split(r"[,;]|\s+и\s+", title, flags=re.I)
    if 1 < len(parts) <= 3:
        matches = [one(part) for part in parts]
        if all(matches):
            return list({t["id"]: t for t in matches}.values())
    match = one(title)
    return [match] if match else []


def context(grade, course, title, selected=None):
    m = re.fullmatch(r"([5-9])(?:\s*класс)?", norm(str(grade)))
    number = int(m[1]) if m else None
    code = COURSES.get(norm(course))
    ctx = dict(grade=number or grade, subject="Математика" if code else course,
               course=course, topic=title, level=None, matched=False, fragments=[],
               difficulty_limits=f"В пределах {grade}, без методов последующих классов")
    if not number or not code or (number < 7) != (code == "math"):
        return ctx
    data = catalogue(code + str(number))
    for t in resolve(title, data["topics"], selected):
        terms = words(title + " " + t["title"])
        def rank(items):
            return sorted(items, key=lambda x: -len(terms & words(x["text"])))
        block = next(b for b in data["plan"] if b["name"] == t["subsection"])
        activities = rank([block["activities"][i] for i in t["learning_activities"]])
        outcomes = rank([dict(code=k, **data["outcomes"][k]) for k in t["learning_outcomes"]])
        prior, method = GUIDES[code]
        fields = ("id", "title", "section", "subsection", "official_content", "content_code",
                  "key_concepts", "source_document", "source_url", "source_page", "document_version")
        fragment = {k: t[k] for k in fields}
        fragment.update(learning_outcomes=outcomes[:2], learning_activities=activities[:2],
                        methodology=dict(prerequisites=[prerequisite_names()[i] for i in t["prerequisites"]] or [prior],
                                         allowed_methods=[method, "Только способы, обоснованные материалом учителя"]))
        ctx["fragments"].append(fragment)
        ctx.update(matched=True, level=t["level"])
    return ctx


