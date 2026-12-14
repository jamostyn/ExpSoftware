"""Phone numbers: typing, deleting, pasting and what is stored (student_organizer/phone_format.py).
Made-up numbers only; no window needed."""

import unittest

from student_organizer import phone_format as pf


def type_keys(keys: str) -> str:
    """What the number box shows after these keys are typed one at a time at the end."""
    shown = ""
    for key in keys:
        shown, _ = pf.edit(shown, shown + key, len(shown) + 1)
    return shown


class Typing(unittest.TestCase):
    def test_digits_are_formatted_as_they_are_typed_and_stop_at_ten(self):
        """Catches: a bracket or dash that appears too early (stopping a backspace), letters or
        an eleventh digit getting in."""
        self.assertEqual([type_keys("5"), type_keys("555"), type_keys("5551"), type_keys("555123"),
                          type_keys("5551234")], ["(5", "(555", "(555) 1", "(555) 123", "(555) 123-4"])
        self.assertEqual(type_keys("5551234567"), "(555) 123-4567")
        self.assertEqual(type_keys("55512a34-5.67 89"), "(555) 123-4567")

    def test_inserting_in_the_middle_keeps_the_cursor_after_the_typed_digit(self):
        """Catches: the cursor jumping to the end (or back) when a digit is added or removed
        in the middle of a number."""
        self.assertEqual(pf.edit("(555) 123-4567", "(5955) 123-4567", 3), ("(595) 512-3456", 3))
        # Backspace after the '2': the rest shifts left and the cursor stays after the '1'.
        self.assertEqual(pf.edit("(555) 123-4567", "(555) 13-4567", 7), ("(555) 134-567", 7))

    def test_backspace_over_a_bracket_space_or_dash_removes_the_digit_before_it(self):
        """Catches: backspace getting stuck on a formatting character (it would be put back)."""
        self.assertEqual(pf.edit("(555) 1", "(555)1", 5), ("(551", 3))          # over the space
        self.assertEqual(pf.edit("(555) 123-4", "(555) 1234", 9), ("(555) 124", 8))   # over the dash
        self.assertEqual(pf.edit("(555", "555", 0), ("(555", 0))                # opening bracket, nothing before it

    def test_country_code_is_digits_only_up_to_three(self):
        """Catches: letters, '+' or a fourth digit in the country code box."""
        self.assertEqual([pf.limit_country(t) for t in ("1", "+44", "a1b2c3d4", "")],
                         ["1", "44", "123", ""])


class Pasting(unittest.TestCase):
    def test_each_way_of_writing_a_number_fills_both_boxes(self):
        """Catches: a pasted '+1 555-123-4567' putting the 1 into the number, or other characters
        being kept."""
        for text, want in (("+1 555-123-4567", ("1", "5551234567")),
                           ("1-555-123-4567", ("1", "5551234567")),
                           ("555.123.4567", (None, "5551234567")),
                           ("+44 207 946 0958", ("44", "2079460958")),
                           ("tel: (555) 123-4567", (None, "5551234567")),   # other characters are dropped
                           ("55", (None, "55"))):
            with self.subTest(text):
                self.assertEqual(pf.split_pasted(text), want)


class Stored(unittest.TestCase):
    def test_clear_numbers_are_read_and_odd_ones_are_left_alone(self):
        """Catches: an extension, a short number, a note, or a foreign length being cut or
        reshaped (real numbers must never be lost)."""
        for text in ("555-123-4567", "1 555 123 4567", "(555)1234567", "+1 (555) 123-4567"):
            with self.subTest(text):
                self.assertEqual(pf.parse_stored(text), ("1", "5551234567"))
        self.assertEqual(pf.parse_stored("+44 207 946 0958"), ("44", "2079460958"))
        for odd in ("", "555-0100", "555-123-4567 x12", "call after 5", "+1 555 1234", "0155512345",
                    "+0 555 123 4567", "1 055 123 4567", "5551234567890"):
            with self.subTest(odd):
                self.assertIsNone(pf.parse_stored(odd))
                self.assertEqual(pf.display(odd), odd)

    def test_what_is_stored_and_what_is_refused(self):
        """Catches: a half number being saved, an empty number saving a stray '+1', a country
        code alone counting as a phone, or the stored text not matching what is shown."""
        self.assertEqual(pf.format_stored("1", "5551234567"), "+1 (555) 123-4567")
        self.assertEqual(pf.format_stored("44", "(207) 946-0958"), "+44 (207) 946-0958")
        self.assertEqual(pf.format_stored("", "5551234567"), "+1 (555) 123-4567")
        self.assertEqual(pf.format_stored("1", ""), "")
        self.assertIn("needs 10 digits (it has 4)", pf.problem("1", "5551"))
        self.assertEqual(pf.problem("1", ""), "")
        self.assertIn("country code", pf.problem("0", "5551234567"))
        self.assertIn("area code", pf.problem("1", "0551234567"))
        with self.assertRaises(ValueError):
            pf.format_stored("1", "555")
        self.assertEqual(pf.display("555-123-4567"), "+1 (555) 123-4567")

    def test_a_saved_phone_is_kept_replaced_or_removed_only_on_purpose(self):
        """Catches: an odd saved phone (a note, an extension) lost when only the country code or
        nothing was touched, no way to remove it, or a removed one coming back."""
        note, empty, full = "call after 5", ("1", ""), ("1", "5551234567")
        cases = [  # saved, boxes at load, boxes now, Remove clicked -> stored
            (note, empty, empty, False, note),
            (note, empty, ("44", ""), False, note),
            (note, empty, empty, True, ""),
            (note, empty, full, False, "+1 (555) 123-4567"),
            (note, empty, full, True, "+1 (555) 123-4567"),
            ("555-123-4567", full, full, False, "555-123-4567"),
            ("555-123-4567", full, empty, False, ""),
        ]
        for saved, at_load, boxes, remove, stored in cases:
            with self.subTest(saved=saved, boxes=boxes, remove=remove):
                self.assertEqual(pf.to_store(saved, at_load, boxes, remove), (stored, ""))
        text, why = pf.to_store(note, empty, ("1", "555"), False)
        self.assertEqual(text, "")
        self.assertIn("10 digits", why)


if __name__ == "__main__":
    unittest.main()
