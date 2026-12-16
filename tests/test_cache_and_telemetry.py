"""INC-01 (chave do cache por empresa) e INC-06 (redação de CPF e salário na telemetria)."""

import unittest

from assistant import cache, telemetry


class CacheKeyTest(unittest.TestCase):
    def test_same_question_in_two_companies_has_two_keys(self):
        self.assertNotEqual(cache.exact_key("estrela", "Qual o valor do vale-refeição?"),
                            cache.exact_key("boreal", "Qual o valor do vale-refeição?"))

    def test_same_company_ignores_case_and_spacing(self):
        self.assertEqual(cache.exact_key("estrela", "Qual o valor do  vale-refeição?"),
                         cache.exact_key("estrela", "qual o valor do vale-refeição? "))


class RedactionTest(unittest.TestCase):
    def test_cpf_and_salaries_from_hr_are_masked(self):
        text = ("Nome: Ana Souza\nCPF: 418.273.905-61\nSalário: R$ 4.850,00\n"
                "salario 3.200,00; CPF 41827390561; seu salário é de R$ 7.400,00")
        masked = telemetry.redact(text)
        for secret in ("418.273.905-61", "41827390561", "4.850,00", "3.200,00", "7.400,00"):
            self.assertNotIn(secret, masked)
        self.assertIn("Nome: Ana Souza", masked)

    def test_other_amounts_stay(self):
        self.assertEqual(telemetry.redact("Vale-refeição de R$ 35,00 por dia."), "Vale-refeição de R$ 35,00 por dia.")


if __name__ == "__main__":
    unittest.main()
