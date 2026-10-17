"""Single shared Jinja2 template environment for every router.

Kept separate so all routers register filters exactly once (a per-router
`Jinja2Templates(...)` would each get its own isolated Jinja Environment,
so a filter registered on one wouldn't exist on another rendering the same
template file).

Localization: `t()` and the `*_label()` helpers are registered as
`pass_context` globals, so they read the active language from
`request.state.lang` (set once per request by the language middleware in
main.py) without every template call site having to pass it explicitly.
This is presentation-only — see app/i18n.py's module docstring for why no
stored/compared value is ever touched here.
"""
from pathlib import Path

import jinja2
from fastapi.templating import Jinja2Templates

from . import jalali, i18n

# Absolute path so templates still resolve if the process starts from a
# different working directory — see the same fix on the static-files mount
# in app/main.py.
_TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
templates = Jinja2Templates(directory=str(_TEMPLATES_DIR))


def _lang_from_context(context) -> str:
    request = context.get("request")
    lang = getattr(request.state, "lang", i18n.DEFAULT_LANGUAGE) if request is not None else i18n.DEFAULT_LANGUAGE
    return i18n.resolve_language(lang)


@jinja2.pass_context
def _jalali_filter(context, value, persian_digits: bool = True):
    """Language-aware replacement for the original `jalali` filter: Persian
    renders exactly as before (jalali.to_jalali_str, unchanged); English
    renders a plain Gregorian ISO date. The underlying Jalali conversion
    logic in app/jalali.py is never modified — only which branch runs."""
    lang = _lang_from_context(context)
    if lang == "en":
        if value is None:
            return None
        try:
            return value.strftime("%Y-%m-%d")
        except AttributeError:
            return value
    return jalali.to_jalali_str(value, persian_digits=persian_digits)


@jinja2.pass_context
def _jalali_label_filter(context, value):
    """Language-aware replacement for the original `jalali_label` filter."""
    lang = _lang_from_context(context)
    if lang == "en":
        if value is None:
            return None
        try:
            return value.strftime("%Y-%m-%d")
        except AttributeError:
            return value
    return jalali.to_jalali_label(value)


@jinja2.pass_context
def _t(context, key: str, **kwargs) -> str:
    return i18n.t(key, _lang_from_context(context), **kwargs)


def _label_global(fn):
    @jinja2.pass_context
    def wrapper(context, value, *args, **kwargs):
        return fn(value, _lang_from_context(context), *args, **kwargs)
    return wrapper


templates.env.filters["jalali"] = _jalali_filter
templates.env.filters["jalali_label"] = _jalali_label_filter

templates.env.globals["t"] = _t
templates.env.globals["reason_label"] = _label_global(i18n.reason_label)
templates.env.globals["status_label"] = _label_global(i18n.status_label)
templates.env.globals["followup_result_label"] = _label_global(i18n.followup_result_label)
templates.env.globals["contact_status_label"] = _label_global(i18n.contact_status_label)
templates.env.globals["action_type_label"] = _label_global(i18n.action_type_label)
templates.env.globals["gender_label"] = _label_global(i18n.gender_label)
templates.env.globals["education_label"] = _label_global(i18n.education_label)
templates.env.globals["quarter_label"] = _label_global(i18n.quarter_label)
templates.env.globals["owner_label"] = _label_global(i18n.owner_label)
templates.env.globals["yes_no"] = _label_global(i18n.yes_no)
templates.env.globals["question_text"] = _label_global(i18n.question_text)
templates.env.globals["question_short_label"] = _label_global(i18n.question_short_label)
templates.env.globals["question_interpretation"] = _label_global(i18n.question_interpretation)
templates.env.globals["question_option_label"] = _label_global(i18n.question_option_label)
templates.env.globals["kpi_category_label"] = _label_global(i18n.kpi_category_label)
templates.env.globals["display_year_month_label"] = _label_global(i18n.display_year_month_label)
templates.env.globals["jalali_month_name"] = _label_global(i18n.jalali_month_name)

# Also registered as filters (not just globals) so `{{ list | map('reason_label') | list }}`
# works for building JS arrays inside <script> blocks — identical functions, just
# usable with Jinja's `map`/pipe syntax too.
for _name in (
    "reason_label", "status_label", "followup_result_label", "contact_status_label",
    "action_type_label", "gender_label", "education_label", "quarter_label", "yes_no",
    "question_short_label", "question_option_label", "kpi_category_label", "owner_label",
):
    templates.env.filters[_name] = templates.env.globals[_name]
