"""Associated contacts: wording and checks (student_organizer/contacts.py)."""

import unittest

from student_organizer import contacts
from student_organizer.contact_roles import ROLE_COUNSELOR, ROLE_PRIMARY
from student_organizer.contacts import SELF


def contact(**values):
    return {"relationship": "", "name": "", "email": "", "phone": "", **values}


class Checks(unittest.TestCase):
    def test_incomplete_contacts_are_refused(self):
        """Catches: contacts saved with nobody's name, no relationship, or a
        'student themself' entry with no way to reach them."""
        for bad in (contact(name="Pat"), contact(relationship="Mother", email="p@example.com"),
                    contact(relationship=SELF)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                contacts.validate_contact(bad)

    def test_good_contacts_are_accepted(self):
        """Catches: the student themself needing a name typed again, or a
        relationship that isn't on the suggestion list being refused."""
        for good in (contact(relationship=SELF, phone="555-0100"),
                     contact(relationship="Aunt", name="Kim")):
            with self.subTest(good=good):
                self.assertEqual(contacts.validate_contact(dict(good)), good)


class Wording(unittest.TestCase):
    def test_one_line_description(self):
        """Catches: blank brackets or stray dots when a detail is missing."""
        describe = contacts.describe_contact
        self.assertEqual(describe(contact(relationship="Mother", name="Pat", phone="555-0100")),
                         "Pat (Mother)  ·  555-0100")
        self.assertEqual(describe(contact(relationship="Parent", email="p@example.com"), "Ana"),
                         "Parent  ·  p@example.com")
        self.assertEqual(describe(contact(relationship=SELF, phone="1"), "Ana"),
                         f"Ana ({SELF})  ·  1")

    def test_what_someone_is_called_after_hi(self):
        """Catches: "Hi Mrs." or "Hi Dr." for a name with a title, half of a last name of
        several words, or an email address or a bare title used as a name."""
        for name, expected in (
                ("Maria Lopez", "Maria"), ("  Maria ", "Maria"), ("Lopez, Maria", "Maria"),
                ("Mrs. Lee", "Mrs. Lee"), ("Dr. Ana Ruiz", "Dr. Ruiz"), ("ms Ana Ruiz", "ms Ruiz"),
                ("Dr. Ana Ruiz, PhD", "Dr. Ruiz"), ("Mrs. Ana de la Cruz", "Mrs. de la Cruz"),
                ("Mr. and Mrs. Lee", "Mr. and Mrs. Lee"), ("Mrs.", ""), ("", ""), (None, ""),
                ("pat@example.com", "")):
            with self.subTest(name=name):
                self.assertEqual(contacts.greeting_name(name), expected)

    def test_no_contacts_means_no_suggestions(self):
        """Catches: logging a message crashing for a student without contacts."""
        self.assertEqual(contacts.recipients([], "Ana"), [])

    def test_a_greyed_contact_is_never_the_default_recipient(self):
        """Catches: 'Log parent message' starting with the primary parent's details when
        'No parent' is ticked (or the counselor's when 'No counselor' is); the list also
        keeps them, last, so they can still be chosen; the order is otherwise unchanged."""
        pat = contact(relationship="Mother", name="Pat", email="pat@example.com", role=ROLE_PRIMARY)
        sam = contact(relationship="Counselor", name="Sam", email="sam@example.com",
                      role=ROLE_COUNSELOR)
        me = contact(relationship=SELF, email="ana@example.com", role="")
        people = [pat, sam, me]
        self.assertEqual(contacts.recipients(people, "Ana")[0], "Pat")
        self.assertEqual(contacts.recipients(people, "Ana", {ROLE_PRIMARY}),
                         ["Sam", "sam@example.com", "Ana", "ana@example.com",
                          "Pat", "pat@example.com"])
        self.assertEqual(contacts.recipients(people, "Ana", {ROLE_COUNSELOR})[0], "Pat")
        self.assertEqual(contacts.recipients([pat], "Ana", {ROLE_PRIMARY})[0], "Pat")   # only one


if __name__ == "__main__":
    unittest.main()


class OwnEmail(unittest.TestCase):
    ME = contact(relationship=SELF, email="ana@example.com")
    PAT = contact(relationship="Mother", name="Pat", email="pat@example.com")

    def test_the_box_shows_the_first_own_contact_with_an_email(self):
        """Catches: the Email box showing a parent's email, a phone-only contact hiding the
        real one, or a blank box when only a phone is saved."""
        self.assertEqual(contacts.own_email([self.PAT, self.ME]), "ana@example.com")
        self.assertEqual(contacts.own_email([contact(relationship=SELF, phone="555"), self.ME]),
                         "ana@example.com")
        self.assertEqual(contacts.own_email([contact(relationship=SELF, phone="555")]), "")
        self.assertEqual(contacts.own_email([self.PAT]), "")

    def test_only_the_changed_one_wins(self):
        """Catches: the box silently overwriting a contact edit made in the list (or the
        list overwriting the box), and a new email creating a duplicate contact."""
        start = "ana@example.com"
        # Box changed only: written to the existing contact, the other untouched.
        out = contacts.merge_own_email(start, "new@example.com", [self.PAT, dict(self.ME)])
        self.assertEqual([c["email"] for c in out], ["pat@example.com", "new@example.com"])
        # List changed only: kept.
        listed = [dict(self.ME, email="edited@example.com")]
        self.assertEqual(contacts.merge_own_email(start, start, listed), listed)
        # Both changed to different emails: refused; to the same email: fine.
        with self.assertRaises(ValueError):
            contacts.merge_own_email(start, "box@example.com", listed)
        self.assertEqual(contacts.merge_own_email(start, "edited@example.com", listed), listed)

    def test_new_cleared_and_phone_only(self):
        """Catches: no contact made for a new email, a phone lost when the email is cleared,
        or an empty contact left behind."""
        out = contacts.merge_own_email("", "ana@example.com", [self.PAT])
        self.assertEqual([c["relationship"] for c in out], ["Mother", SELF])
        phone_only = [contact(relationship=SELF, phone="555")]
        self.assertEqual(contacts.merge_own_email("", "a@example.com", phone_only)[0]["phone"], "555")
        self.assertEqual(len(phone_only), 1)
        both = [contact(relationship=SELF, email="a@example.com", phone="555")]
        self.assertEqual(contacts.merge_own_email("a@example.com", "", both)[0],
                         contact(relationship=SELF, phone="555"))
        self.assertEqual(contacts.merge_own_email("ana@example.com", "", [self.ME]), [])

    def test_two_own_contacts_only_the_first_with_an_email_is_edited(self):
        """Catches: the box changing, or deleting, the wrong one of several own contacts."""
        two = [contact(relationship=SELF, email="a@example.com"),
               contact(relationship=SELF, email="b@example.com")]
        out = contacts.merge_own_email("a@example.com", "", [dict(c) for c in two])
        self.assertEqual([c["email"] for c in out], ["b@example.com"])
