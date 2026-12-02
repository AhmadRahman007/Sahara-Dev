"""The tax year Nisaab is working on: TY2027 by default, TY2026 when the caller asks for it.

Set once per analysis with `with tax_year(2026): ...`; the dates below then follow that year. A context variable
keeps two requests running at the same time from seeing each other's year.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date

SUPPORTED = (2026, 2027)
_year: ContextVar[int] = ContextVar("nisaab_tax_year", default=2027)


def year() -> int:
    return _year.get()


def first() -> date:
    return date(year() - 1, 7, 1)


def last() -> date:
    return date(year(), 6, 30)


@contextmanager
def tax_year(y: int):
    if y not in SUPPORTED:
        raise ValueError(f"Nisaab covers tax years {', '.join(map(str, SUPPORTED))}")
    token = _year.set(y)
    try:
        yield
    finally:
        _year.reset(token)
