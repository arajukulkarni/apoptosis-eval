import unittest

from jira_client import validate_description


class ValidateDescriptionTest(unittest.TestCase):
    def test_rejects_literal_escaped_newline(self) -> None:
        with self.assertRaisesRegex(ValueError, "literal escaped newline"):
            validate_description(r"First line\nSecond line")

    def test_rejects_literal_escaped_carriage_return(self) -> None:
        with self.assertRaisesRegex(ValueError, "literal escaped newline"):
            validate_description(r"First line\rSecond line")

    def test_accepts_actual_newline(self) -> None:
        validate_description("First line\nSecond line")

    def test_accepts_regular_backslash_text(self) -> None:
        validate_description(r"A path like C:\\tools\\bin")


if __name__ == "__main__":
    unittest.main()
