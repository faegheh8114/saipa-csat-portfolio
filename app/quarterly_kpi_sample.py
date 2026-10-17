"""Synthetic sample Quarterly KPI Excel workbook for the public demo.

This produces a one-row `.xlsx` with exactly the real header set the
company's own importer (app/quarterly_kpi_importer.py) expects — reusing
its HEADER_FIELDS / TRIPLE_CATEGORY_COLUMNS / SINGLE_VALUE_CATEGORY_COLUMNS
constants directly, so the sample always matches whatever that module
currently defines and never drifts into a second, incompatible schema.

Every value below is fabricated for demonstration only: the dealership
identity reuses this project's own already-public fictional demo identity
(the same "سایپا مشایخ" / dealership code "DEMO-0001" / "DEMO-0000" warranty
code already used throughout app/seed.py), never real company data. The
"facilities" category is deliberately left blank, mirroring seed.py's own
convention of demonstrating a genuine missing-value case alongside filled
ones, rather than inventing a number for every single cell.

This module only builds bytes in memory. It never reads or writes the
database and never touches app/quarterly_kpi_importer.py's parsing/
validation/persistence logic — the generated file is simply handed to that
same, unmodified import pipeline once an evaluator uploads it back.
"""
import io

import pandas as pd

from .quarterly_kpi_importer import HEADER_FIELDS, TRIPLE_CATEGORY_COLUMNS, SINGLE_VALUE_CATEGORY_COLUMNS

SAMPLE_FILENAME = "sample_quarterly_kpi.xlsx"

_HEADER_VALUES = {
    "سال": 1401,
    "دوره": "سه ماهه اول",
    "کد گارانتی": "DEMO-0000",
    "کد تابلو": "DEMO-0001",
    "نام نمایندگی": "سایپا مشایخ",
    "سايت توليد خودرو": "سایت نمونه (داده مصنوعی نمایشی)",
    "رتبه": 250,
    "تعداد نمونه": 180,
    "رضایت کل": 735,
    "وضعیت": "فعال",
}

# Keyed by the stable category_key (not the Persian header text) so this
# stays correct even if a header's exact wording changes upstream.
_TRIPLE_CATEGORY_VALUES: dict[str, dict[str, object]] = {
    "admission_process": {"score": 760, "corrective_action_priority": 4, "average_index": 755},
    "repair_duration": {"score": 690, "corrective_action_priority": 1, "average_index": 680},
    "parts_on_time_supply": {"score": 710, "corrective_action_priority": 1, "average_index": 700},
    "service_quality": {"score": 770, "corrective_action_priority": 4, "average_index": 765},
    "cost_paid": {"score": 700, "corrective_action_priority": 1, "average_index": 690},
    "dealership_followup": {"score": 745, "corrective_action_priority": 4, "average_index": 740},
    "facilities": {"score": None, "corrective_action_priority": None, "average_index": None},
    "repair_explanation": {"score": 720, "corrective_action_priority": 4, "average_index": 715},
    "dealership_behavior": {"score": 800, "corrective_action_priority": 4, "average_index": 795},
}

_SINGLE_VALUE_CATEGORY_VALUES: dict[str, object] = {
    "time_spent": 730,
    "responsiveness": 750,
    "cost_and_service_quality": 715,
    "efficiency": 740,
}


def _build_sample_row() -> dict[str, object]:
    row: dict[str, object] = dict(
        (header, _HEADER_VALUES.get(header)) for header in HEADER_FIELDS
    )
    for key, (score_h, prio_h, avg_h) in TRIPLE_CATEGORY_COLUMNS.items():
        vals = _TRIPLE_CATEGORY_VALUES.get(key, {})
        row[score_h] = vals.get("score")
        row[prio_h] = vals.get("corrective_action_priority")
        row[avg_h] = vals.get("average_index")
    for key, header in SINGLE_VALUE_CATEGORY_COLUMNS.items():
        row[header] = _SINGLE_VALUE_CATEGORY_VALUES.get(key)
    return row


def build_sample_quarterly_kpi_workbook() -> bytes:
    """Returns the sample workbook's raw .xlsx bytes, ready to serve as a
    download or to feed straight into quarterly_kpi_importer.load_dataframe
    (via a temporary file) / validate() / commit_import() unmodified."""
    df = pd.DataFrame([_build_sample_row()])
    buffer = io.BytesIO()
    df.to_excel(buffer, index=False)
    return buffer.getvalue()
