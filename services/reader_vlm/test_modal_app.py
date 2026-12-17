"""Tests for the reader's own code (no GPU, no Modal account): the JSON parsing and the field guards.

    cd services/reader_vlm
    python -m pytest -q test_modal_app.py
"""
import sys
import types

# modal_app.py builds a Modal image and app at import time; a stand-in module lets the pure functions be tested.
fake = types.ModuleType("modal")


class _Any:
    def __init__(self, *a, **k):
        pass

    def __getattr__(self, name):
        return _Any()

    def __call__(self, *a, **k):
        if len(a) == 1 and callable(a[0]) and not k:
            return a[0]  # used as a decorator
        return _Any()


for name in ("Image", "Volume", "App", "Secret", "enter", "asgi_app"):
    setattr(fake, name, _Any())
sys.modules["modal"] = fake

import modal_app as m  # noqa: E402


def test_json_from_plain_fenced_and_trailing_comma():
    assert m._json_from('{"a": 1}') == {"a": 1}
    assert m._json_from('```json\n{"a": 1}\n```') == {"a": 1}
    assert m._json_from('Here: {"a": [1, 2,],}') == {"a": [1, 2]}
    assert m._json_from("no json at all") == {}


def test_amount_without_digits_is_dropped():
    assert m.check_extracted_value("TAX", "Nil", "Income tax") == (None, "no digits")


def test_sales_tax_is_never_income_tax():
    value, why = m.check_extracted_value("TAX", "1,200", "Sales Tax")
    assert value is None and "not income tax" in why
    assert m.check_extracted_value("TAX", "1,200", "Advance Income Tax") == ("1,200", None)
    # a label naming both keeps the value (income tax wins)
    assert m.check_extracted_value("TAX", "500", "WHT / GST")[0] == "500"


def test_section_number_is_cut_out():
    assert m.check_extracted_value("SECTION", "u/s 236A of ITO", "Section") == ("236A", None)
    assert m.check_extracted_value("SECTION", "149", "") == ("149", None)


def test_every_type_has_a_description():
    assert set(m.FIELDS) == set(m.TYPES)
