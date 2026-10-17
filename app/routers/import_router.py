from fastapi import APIRouter, Request, Depends, UploadFile, File, Form
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session
from sqlalchemy import select

from ..database import get_db
from .. import models
from ..auth import require_admin
from .. import importer
from .. import analytics
from .. import jalali
from ..templates_env import templates

router = APIRouter(prefix="/import")

MAX_UPLOAD_BYTES = 15 * 1024 * 1024  # 15MB — generous for a dealership-sized export


@router.get("")
def import_page(request: Request, user=Depends(require_admin)):
    return templates.TemplateResponse("import_upload.html", {"request": request, "user": user})


@router.post("")
async def upload_file(request: Request, file: UploadFile = File(...), user=Depends(require_admin)):
    if not (file.filename or "").lower().endswith((".xlsx", ".xls")):
        return templates.TemplateResponse(
            "import_upload.html",
            {"request": request, "user": user, "error": "فقط فایل اکسل (xlsx یا xls) قابل قبول است."},
            status_code=400,
        )
    content = await file.read()
    if len(content) > MAX_UPLOAD_BYTES:
        return templates.TemplateResponse(
            "import_upload.html",
            {"request": request, "user": user, "error": "حجم فایل بیش از حد مجاز (۱۵ مگابایت) است."},
            status_code=400,
        )
    import_id = importer.save_upload(content)
    try:
        importer.load_dataframe(import_id)  # fail fast on a corrupt/unreadable file
    except importer.InvalidExcelFile:
        return templates.TemplateResponse(
            "import_upload.html",
            {"request": request, "user": user, "error": "فایل قابل خواندن نیست یا فرمت آن نامعتبر است. فایل اکسل معتبر بارگذاری کنید."},
            status_code=400,
        )
    return RedirectResponse(f"/import/preview/{import_id}", status_code=303)


@router.get("/preview/{import_id}")
def preview(import_id: str, request: Request, user=Depends(require_admin)):
    df = importer.load_dataframe(import_id)
    mapping = importer.suggest_mapping(df)
    validation = importer.validate(df, mapping)
    return templates.TemplateResponse(
        "import_preview.html",
        {
            "request": request, "user": user, "import_id": import_id,
            "columns": list(df.columns), "mapping": mapping, "validation": validation,
            "preview_rows": df.head(10).to_dict("records"),
            "mappable_fields": importer.MAPPABLE_FIELDS,
        },
    )


@router.post("/preview/{import_id}")
async def revalidate(import_id: str, request: Request, user=Depends(require_admin)):
    form = await request.form()
    df = importer.load_dataframe(import_id)
    mapping = {col: form.get(f"map_{i}", "") for i, col in enumerate(df.columns)}
    validation = importer.validate(df, mapping)
    return templates.TemplateResponse(
        "import_preview.html",
        {
            "request": request, "user": user, "import_id": import_id,
            "columns": list(df.columns), "mapping": mapping, "validation": validation,
            "preview_rows": df.head(10).to_dict("records"),
            "mappable_fields": importer.MAPPABLE_FIELDS,
        },
    )


def _month_report(db: Session, ym: str) -> dict:
    aggregate = analytics.company_monthly_aggregate_from_import(db, ym)
    return {
        "year_month": ym,
        "jalali_label": jalali.gregorian_year_month_to_jalali_label(ym),
        "aggregate": aggregate,
        "has_data": aggregate["csi"] is not None or any(
            d["avg"] is not None for d in aggregate["per_question"].values()
        ),
        "conflict": analytics.existing_company_result_month(db, ym),
    }


@router.post("/commit/{import_id}")
async def commit(import_id: str, request: Request, db: Session = Depends(get_db), user=Depends(require_admin)):
    form = await request.form()
    df = importer.load_dataframe(import_id)
    mapping = {col: form.get(f"map_{i}", "") for i, col in enumerate(df.columns)}
    validation = importer.validate(df, mapping)
    if not validation["can_commit"]:
        return RedirectResponse(f"/import/preview/{import_id}", status_code=303)

    dealership = db.execute(select(models.Dealership)).scalars().first()
    result = importer.commit_import(db, df, mapping, dealership.id, user.id)

    # The imported rows are the raw provenance data (kept for traceability);
    # MonthlyCompanyResult — read by /comparison and /reports — is always
    # derived FROM them using the exact same CSI/CSAT formula as the
    # dealership side, never entered a second, divergent way.
    months = importer.touched_year_months(df, mapping, validation)
    month_reports = []
    for ym in months:
        report = _month_report(db, ym)
        if report["has_data"] and not report["conflict"]:
            agg = report["aggregate"]
            analytics.upsert_monthly_company_result(
                db, ym, agg["csi"], agg["csat"],
                {code: data["avg"] for code, data in agg["per_question"].items()},
                user.id,
            )
            report["applied"] = True
        else:
            report["applied"] = False
        month_reports.append(report)

    return templates.TemplateResponse(
        "import_result.html",
        {"request": request, "user": user, "result": result, "month_reports": month_reports},
    )


@router.post("/apply-company-result")
def apply_company_result(
    request: Request, year_month: str = Form(...), action: str = Form(...),
    db: Session = Depends(get_db), user=Depends(require_admin),
):
    """Explicit admin decision for a month whose company result already
    exists: 'replace' overwrites it with the freshly computed import
    aggregate, 'cancel' leaves the existing MonthlyCompanyResult untouched.
    Always recomputes from the database at the moment of the decision —
    never trusts stale numbers carried in the form."""
    applied = False
    if action == "replace":
        agg = analytics.company_monthly_aggregate_from_import(db, year_month)
        analytics.upsert_monthly_company_result(
            db, year_month, agg["csi"], agg["csat"],
            {code: data["avg"] for code, data in agg["per_question"].items()},
            user.id,
        )
        applied = True
    report = _month_report(db, year_month)
    report["applied"] = applied
    report["action_taken"] = action
    return templates.TemplateResponse(
        "import_apply_result.html", {"request": request, "user": user, "report": report},
    )
