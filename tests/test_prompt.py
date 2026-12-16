"""INC-04: o system prompt é igual em toda chamada e a data e a hora vão na mensagem do usuário."""

import re
import unittest

from assistant import prompt

EMPLOYEE = {"name": "Ana Souza", "cpf": "418.273.905-61", "salary": "R$ 4.850,00", "vacation_days": 18,
            "benefits": ["vale-refeição"]}
CHUNKS = [{"doc_id": "ferias", "title": "Férias", "content": "# Férias\nPeça com 30 dias de antecedência."}]


class SystemPromptTest(unittest.TestCase):
    def test_system_prompt_is_static_and_long_enough_for_the_provider_cache(self):
        first = prompt.build_messages("estrela", "Pergunta um?", CHUNKS, None)[0]["content"]
        second = prompt.build_messages("boreal", "Outra pergunta?", [], EMPLOYEE)[0]["content"]
        self.assertEqual(first, second)
        # O provider aproveita prefixos de pelo menos 1.024 tokens (4 caracteres por token).
        self.assertGreaterEqual(len(first) / 4, 1024)
        self.assertNotRegex(first, r"\d{4}-\d{2}-\d{2}T")

    def test_date_and_time_go_in_the_user_message_before_the_context(self):
        user = prompt.build_messages("estrela", "Pergunta?", CHUNKS, None)[1]["content"]
        match = re.search(r"^DATA E HORA ATUAL: (\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}-03:00)$", user, re.MULTILINE)
        self.assertIsNotNone(match)
        self.assertLess(user.index("DATA E HORA ATUAL"), user.index("CONTEXT:"))


class EmployeeBlockTest(unittest.TestCase):
    def test_cpf_and_salary_only_when_asked(self):
        block = prompt.employee_block(EMPLOYEE, "Quantos dias de férias eu tenho?")
        self.assertNotIn("418.273.905-61", block)
        self.assertNotIn("4.850,00", block)
        self.assertIn("18 dias", block)
        self.assertIn("418.273.905-61", prompt.employee_block(EMPLOYEE, "Qual é o meu CPF?"))
        self.assertIn("4.850,00", prompt.employee_block(EMPLOYEE, "Qual o meu salário?"))


if __name__ == "__main__":
    unittest.main()
