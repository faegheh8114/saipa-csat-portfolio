"""
Jalali (Solar Hijri) presentation layer.

IMPORTANT — architecture: this module is display/input-only. Every stored
date and every internal analytics/filtering computation in this app stays
Gregorian (`Survey.survey_date`, `MonthlyCompanyResult.year_month`, all
date_from/date_to range queries). Nothing here changes the database schema
or the format of any stored value. This module only converts:

  - a Jalali date/month a user typed or picked -> Gregorian, before it
    touches the database or any query, and
  - a Gregorian date already in the database -> Jalali, only at the moment
    it is rendered for display.

Uses the `jdatetime` library (a well-tested, widely used pure-Python Solar
Hijri calendar implementation) rather than hand-rolling calendar math.

MONTH-BOUNDARY RULE: a Jalali month does not align with a single Gregorian
month (e.g. Mordad 1405 spans 2026-07-23 to 2026-08-22, crossing a Gregorian
month boundary). Since every other part of this app buckets data by
Gregorian calendar month, a Jalali month selection is resolved to **the
Gregorian month containing the 16th day of that Jalali month** — i.e. the
Gregorian month that contains the majority of that Jalali month's days.
This is a deterministic, documented convention (see
`jalali_month_to_gregorian_year_month`), not a silent approximation: the UI
that offers Jalali month selection always shows the resolved Gregorian
range next to it.
"""
import datetime as dt
from calendar import monthrange

import jdatetime

PERSIAN_MONTH_NAMES = [
    "فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
    "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند",
]

_PERSIAN_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")


def to_persian_digits(s: str) -> str:
    return s.translate(_PERSIAN_DIGITS)


def _as_date(value: dt.date | dt.datetime) -> dt.date:
    return value.date() if isinstance(value, dt.datetime) else value


def to_jalali_str(value: dt.date | dt.datetime | None, persian_digits: bool = True) -> str | None:
    """Gregorian date -> 'YYYY/MM/DD' Jalali string for display. None-safe."""
    if value is None:
        return None
    j = jdatetime.date.fromgregorian(date=_as_date(value))
    s = f"{j.year}/{j.month:02d}/{j.day:02d}"
    return to_persian_digits(s) if persian_digits else s


def to_jalali_label(value: dt.date | dt.datetime | None) -> str | None:
    """Gregorian date -> 'D مرداد YYYY' Jalali label for display. None-safe."""
    if value is None:
        return None
    j = jdatetime.date.fromgregorian(date=_as_date(value))
    return to_persian_digits(f"{j.day} {PERSIAN_MONTH_NAMES[j.month - 1]} {j.year}")


def current_jalali_year_month() -> tuple[int, int]:
    j = jdatetime.date.fromgregorian(date=dt.date.today())
    return j.year, j.month


def jalali_month_to_gregorian_year_month(jalali_year: int, jalali_month: int) -> str:
    """The Gregorian 'YYYY-MM' that contains the majority of the given
    Jalali month's days (anchored at that Jalali month's 16th day) — the
    single canonical Gregorian-month key this app uses everywhere
    (MonthlyCompanyResult.year_month, survey_date grouping, etc.)."""
    if not (1 <= jalali_month <= 12):
        raise ValueError(f"ماه شمسی نامعتبر است: {jalali_month} (باید بین ۱ تا ۱۲ باشد)")
    if not (1200 <= jalali_year <= 1500):
        raise ValueError(f"سال شمسی نامعتبر است: {jalali_year}")
    g = jdatetime.date(jalali_year, jalali_month, 16).togregorian()
    return g.strftime("%Y-%m")


def jalali_month_gregorian_range(jalali_year: int, jalali_month: int) -> tuple[dt.date, dt.date]:
    """The exact Gregorian start/end date span of a Jalali month, for
    transparent display next to a Jalali month picker (never used for
    filtering — filtering always uses the resolved Gregorian calendar
    month from jalali_month_to_gregorian_year_month)."""
    if not (1 <= jalali_month <= 12):
        raise ValueError(f"ماه شمسی نامعتبر است: {jalali_month} (باید بین ۱ تا ۱۲ باشد)")
    start = jdatetime.date(jalali_year, jalali_month, 1).togregorian()
    if jalali_month == 12:
        next_start = jdatetime.date(jalali_year + 1, 1, 1).togregorian()
    else:
        next_start = jdatetime.date(jalali_year, jalali_month + 1, 1).togregorian()
    return start, next_start - dt.timedelta(days=1)


def jalali_quarter_gregorian_range(jalali_year: int, quarter: int) -> tuple[dt.date, dt.date]:
    """The Gregorian date span covering a full Jalali quarter (three
    consecutive Jalali months: 1-3, 4-6, 7-9, 10-12), composed entirely from
    jalali_month_gregorian_range() above — no new calendar math. Used to
    scope Survey/ALT queries to the same real-world period a
    QuarterlyCompanyKPI record was reported for (the company publishes
    quarters in the Jalali calendar; every other date in this app stays
    Gregorian internally, per this module's own architecture note)."""
    if quarter not in (1, 2, 3, 4):
        raise ValueError(f"دوره نامعتبر است: {quarter} (باید بین ۱ تا ۴ باشد)")
    first_month = (quarter - 1) * 3 + 1
    last_month = first_month + 2
    start, _ = jalali_month_gregorian_range(jalali_year, first_month)
    _, end = jalali_month_gregorian_range(jalali_year, last_month)
    return start, end


def gregorian_year_month_to_jalali_year_month(year_month: str) -> tuple[int, int]:
    """Inverse of jalali_month_to_gregorian_year_month: '2026-08' -> (1405, 5)
    — anchored the same way (16th of the Gregorian month) so it round-trips
    with the month a user actually picked."""
    year, month = (int(x) for x in year_month.split("-"))
    last_day = monthrange(year, month)[1]
    anchor_day = min(16, last_day)
    j = jdatetime.date.fromgregorian(date=dt.date(year, month, anchor_day))
    return j.year, j.month


def gregorian_year_month_to_jalali_label(year_month: str) -> str:
    """Inverse convenience for display: '2026-08' -> 'مرداد ۱۴۰۵'."""
    jy, jm = gregorian_year_month_to_jalali_year_month(year_month)
    return to_persian_digits(f"{PERSIAN_MONTH_NAMES[jm - 1]} {jy}")


def parse_jalali_date(raw: str) -> dt.date:
    """Parses a free-typed Jalali date ('1405/05/12', '1405-05-12',
    '۱۴۰۵/۰۵/۱۲') into a Gregorian date. Raises ValueError with a Persian
    message on anything invalid — never silently guesses. Sibling to
    parse_jalali_year_month above, same normalization/validation shape,
    just one field deeper (day)."""
    if not raw or not raw.strip():
        raise ValueError("تاریخ شمسی وارد نشده است.")
    normalized = raw.strip().translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")).replace("-", "/")
    parts = normalized.split("/")
    if len(parts) != 3:
        raise ValueError(f"فرمت تاریخ شمسی نامعتبر است: «{raw}». باید به‌صورت YYYY/MM/DD باشد (مثال: 1405/05/12).")
    try:
        jy, jm, jd = int(parts[0]), int(parts[1]), int(parts[2])
    except ValueError:
        raise ValueError(f"فرمت تاریخ شمسی نامعتبر است: «{raw}». باید به‌صورت YYYY/MM/DD باشد (مثال: 1405/05/12).")
    if not (1 <= jm <= 12):
        raise ValueError(f"ماه شمسی نامعتبر است: {jm} (باید بین ۱ تا ۱۲ باشد).")
    if not (1200 <= jy <= 1500):
        raise ValueError(f"سال شمسی نامعتبر است: {jy}.")
    try:
        return jdatetime.date(jy, jm, jd).togregorian()
    except ValueError as exc:
        raise ValueError(f"روز شمسی نامعتبر است: «{raw}» ({exc}).")


def parse_jalali_year_month(raw: str) -> tuple[int, int]:
    """Parses a free-typed Jalali month string ('1405/05', '1405-05',
    '۱۴۰۵/۰۵') into (year, month). Raises ValueError with a Persian message
    on anything invalid — never silently guesses."""
    if not raw or not raw.strip():
        raise ValueError("ماه شمسی وارد نشده است.")
    normalized = raw.strip().translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")).replace("-", "/")
    parts = normalized.split("/")
    if len(parts) != 2:
        raise ValueError(f"فرمت ماه شمسی نامعتبر است: «{raw}». باید به‌صورت YYYY/MM باشد (مثال: 1405/05).")
    try:
        jy, jm = int(parts[0]), int(parts[1])
    except ValueError:
        raise ValueError(f"فرمت ماه شمسی نامعتبر است: «{raw}». باید به‌صورت YYYY/MM باشد (مثال: 1405/05).")
    if not (1 <= jm <= 12):
        raise ValueError(f"ماه شمسی نامعتبر است: {jm} (باید بین ۱ تا ۱۲ باشد).")
    if not (1200 <= jy <= 1500):
        raise ValueError(f"سال شمسی نامعتبر است: {jy}.")
    return jy, jm
