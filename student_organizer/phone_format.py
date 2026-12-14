"""Phone numbers: how they are typed, shown and stored. No window code (phone_box.py has the box).

A phone is stored as text in ``contacts.phone``, the one home: '+1 (555) 123-4567'. Older copies of
the app show that text as it is. A stored value that is not clearly a country code and ten digits
(an extension, a short number, a note like 'call after 5') is never parsed, changed or cut: the
form shows it as it is and saves it back unchanged unless a new number is typed or the saved one
is removed with its button.
"""

from __future__ import annotations

import re

DEFAULT_COUNTRY = "1"      # the country code a number starts with (the owner's students are in the US)
NUMBER_DIGITS = 10         # digits in the number box
COUNTRY_DIGITS = 3         # most digits in the country code box
# Characters an older, hand-typed number may use and still be "clearly a number".
PLAIN_NUMBER = re.compile(r"^\+?[\d\s().\-]+$")


def digits(text: str | None) -> str:
    return "".join(ch for ch in (text or "") if ch.isdigit())


def format_number(number: str) -> str:
    """The first digits of a number as shown while typing: '5' -> '(5', '5551' -> '(555) 1',
    '5551234567' -> '(555) 123-4567'. The closing bracket and dash appear with the next digit."""
    d = digits(number)[:NUMBER_DIGITS]
    out = f"({d[:3]}" if d else ""
    if len(d) > 3:
        out += f") {d[3:6]}"
    if len(d) > 6:
        out += f"-{d[6:]}"
    return out


def _cursor_after(formatted: str, count: int) -> int:
    """Where the cursor goes to sit just after the ``count``-th digit of ``formatted``."""
    if count <= 0:
        return 0
    seen = 0
    for i, ch in enumerate(formatted):
        seen += ch.isdigit()
        if seen == count:
            return i + 1
    return len(formatted)


def edit(old: str, new: str, cursor: int) -> tuple[str, int]:
    """What the number box shows, and where its cursor goes, after the text changed from ``old``
    to ``new`` with the cursor at ``cursor`` (in ``new``). Only digits are kept, at most ten,
    shown as (555) 123-4567; the cursor stays after the same digit. Deleting only a bracket,
    space or dash (backspace over it) deletes the digit before the cursor instead, so
    backspace never gets stuck."""
    d = digits(new)
    before = len(digits(new[:cursor]))
    if d == digits(old) and len(new) < len(old) and before > 0:
        d = d[:before - 1] + d[before:]
        before -= 1
    d = d[:NUMBER_DIGITS]
    shown = format_number(d)
    return shown, _cursor_after(shown, min(before, len(d)))


def limit_country(text: str) -> str:
    """The country code box: digits only, at most three."""
    return digits(text)[:COUNTRY_DIGITS]


def split_pasted(text: str) -> tuple[str | None, str]:
    """(country code or None, number digits) from pasted text: '+1 555-123-4567',
    '1-555-123-4567', '555.123.4567'. Other characters are dropped. With more than ten digits the
    last ten are the number and the rest (up to three) the country code; ten or fewer: just a number."""
    d = digits(text)
    if len(d) > NUMBER_DIGITS and len(d) - NUMBER_DIGITS <= COUNTRY_DIGITS:
        return d[:-NUMBER_DIGITS], d[-NUMBER_DIGITS:]
    return None, d[:NUMBER_DIGITS]


def parse_stored(text: str | None) -> tuple[str, str] | None:
    """(country code, ten digits) if the stored text is clearly that, else None (leave it alone).
    Clear: only digits and ( ) . - + space; ten digits, or a leading 1 and ten, or a '+' and ten
    digits after one to three of country code."""
    text = (text or "").strip()
    if not PLAIN_NUMBER.match(text):
        return None
    d = digits(text)
    found = None
    if text.startswith("+") and NUMBER_DIGITS < len(d) <= NUMBER_DIGITS + COUNTRY_DIGITS:
        found = d[:-NUMBER_DIGITS], d[-NUMBER_DIGITS:]
    elif len(d) == NUMBER_DIGITS and not text.startswith("+"):
        found = DEFAULT_COUNTRY, d
    elif len(d) == NUMBER_DIGITS + 1 and d[0] == "1" and not text.startswith("+"):
        found = "1", d[1:]
    return found if found and not problem(*found) else None


def problem(country: str, number: str) -> str:
    """Why a country code and number can't be saved, in plain words; '' when they can (an empty
    number is fine: the country code alone is no phone)."""
    country, number = limit_country(country) or DEFAULT_COUNTRY, digits(number)
    if country.startswith("0"):
        return "The country code can't start with 0."
    if not number:
        return ""
    if len(number) != NUMBER_DIGITS:
        return f"The phone number needs {NUMBER_DIGITS} digits (it has {len(number)})."
    if country == "1" and number[0] in "01":
        return "A phone number's area code can't start with 0 or 1."
    return ""


def format_stored(country: str, number: str) -> str:
    """The text to store: '+1 (555) 123-4567', or '' when there is no number."""
    number = digits(number)
    if not number:
        return ""
    if message := problem(country, number):
        raise ValueError(message)
    return f"+{limit_country(country) or DEFAULT_COUNTRY} {format_number(number)}"


def to_store(saved: str, at_load: tuple[str, str], boxes: tuple[str, str],
             remove: bool) -> tuple[str, str]:
    """(the text to store, why it can't be saved or ''). ``at_load`` and ``boxes`` are the country
    code and number digits when the form opened and now. Boxes left alone, or still without a
    number, keep the ``saved`` text exactly; ``remove`` (the Remove button) drops it instead."""
    if boxes == at_load or not (boxes[1] or at_load[1]):
        return "" if remove else saved, ""
    message = problem(*boxes)
    return "" if message else format_stored(*boxes), message


def display(text: str | None) -> str:
    """How a stored phone is shown anywhere: formatted when it is clearly a number, else as it is."""
    parsed = parse_stored(text)
    return format_stored(*parsed) if parsed else (text or "")
