"""Unit tests for the student data functions. Run:  python -m unittest -v"""
import unittest

from app import changed_keys, validate_students


def student(roll, name="Ali Hassan"):
    return {"a": [roll, name, "BSCS", 90]}


class StudentDataTests(unittest.TestCase):
    def test_valid_students_pass(self):          # normal case
        self.assertIsNone(validate_students([student("2026-BSCS-0001"), student("2026-BSCS-0002")]))

    def test_empty_list_is_valid(self):          # edge case
        self.assertIsNone(validate_students([]))

    def test_duplicate_roll_is_rejected(self):   # edge case
        error = validate_students([student("2026-BSCS-0001"), student("2026-bscs-0001")])
        self.assertIn("Duplicate", error)

    def test_blank_name_is_rejected(self):       # invalid value
        self.assertIsNotNone(validate_students([student("2026-BSCS-0001", "  ")]))

    def test_missing_record_is_rejected(self):   # invalid value
        self.assertIsNotNone(validate_students([{"u": "ali"}]))

    def test_changed_keys_reports_only_changes(self):
        old = {"students": [], "DB": {"fees": {}, "n": 1}}
        new = {"students": [], "DB": {"fees": {}, "n": 2}}
        self.assertEqual(changed_keys(old, new), ["DB.n"])


if __name__ == "__main__":
    unittest.main()
