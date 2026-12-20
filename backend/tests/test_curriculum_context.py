import json
import unittest
from unittest.mock import AsyncMock, Mock

from app.services.curriculum import context, ROOT, catalogue
from app.services.generation_context import FORMAT
from app.services.pedagogy import check_text_sources, check, SourceIssue, INSUFFICIENT
from app.services.prompt_loader import build_prompt


class CurriculumTest(unittest.IsolatedAsyncioTestCase):
    def test_topics(self):
        for grade, course, topic, code in [
            (5, "Математика", "Обыкновенные дроби", "2.1"),
            (6, "Математика", "Отрицательные числа", "3.1"),
            (7, "Алгебра", "Линейные уравнения", "3.2"),
            (8, "Алгебра", "Квадратные уравнения", "3.1"),
            (9, "Алгебра", "Арифметическая прогрессия", "4.2"),
            (8, "Геометрия", "Теорема Пифагора", "6.10"),
            (7, "Вероятность и статистика", "Вероятность случайного события", "5.3"),
        ]:
            with self.subTest(topic=topic):
                fragment = context(grade, course, topic)["fragments"][0]
                self.assertEqual(fragment["content_code"], code)
                self.assertTrue(fragment["learning_outcomes"] and fragment["learning_activities"])
        self.assertFalse(context(5, "Математика", "Бюджет нашей поездки")["matched"])
        self.assertFalse(context(5, "Математика", "Квадратные уравнения")["matched"])
        self.assertEqual(len(context(9, "Алгебра", "Арифметическая прогрессия и геометрическая прогрессия")["fragments"]), 2)

    def test_catalogue(self):
        for path in ROOT.glob("*.json"):
            for t in catalogue(path.stem)["topics"]:
                ctx = context(t["grade"], t["subject"], t["title"], t["id"])
                self.assertEqual(ctx["fragments"][0]["id"], t["id"])

    def test_prompts(self):
        for kind in FORMAT:
            prompt = build_prompt(kind, dict(grade="8 класс", subject="Алгебра", topic="Квадратные уравнения"), "SOURCE_MARK")
            request = prompt["user_prompt"]
            self.assertEqual(request.count("SOURCE_MARK"), 1)
            self.assertEqual(json.loads(request.splitlines()[0])["teacher_settings"]["topic"], "Квадратные уравнения")
            self.assertNotIn("curriculum", str(prompt))

    def test_key(self):
        with self.assertRaisesRegex(ValueError, "questions.0"):
            check("quiz", dict(questions=[dict(question="2 · 3", options=["5", "6"], correct_index=0)]))

    def test_source_warnings(self):
        check_text_sources(["11 класс. Производная функции"])
        with self.assertRaisesRegex(SourceIssue, INSUFFICIENT):
            check_text_sources(["Титульный лист"])
