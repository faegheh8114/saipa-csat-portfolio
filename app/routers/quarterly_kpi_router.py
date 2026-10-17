"""UI integration for the quarterly company KPI Excel import
(app/quarterly_kpi_importer.py). This router only handles the web
upload -> validate -> preview -> confirm -> persist flow; all Excel
parsing, header/row validation, and persistence logic lives in the
importer module and is never duplicated here.

Mirrors the existing import_router.py / contact_center_router.py shape
(save upload to a uuid-named file, validate on GET preview, commit only
on an explicit POST) but is kept as its own router/prefix/templates so
the official quarterly KPI import stays clearly separate from the
per-customer Excel import and the ALT admissions import.
"""
import logging
import uuid
from pathlib import Path

from fastapi import APIRouter, Request, Depends, UploadFile, File, Form
from fastapi.responses import RedirectResponse, Response
from sqlalchemy.orm import Session

from ..database import get_db
from ..auth import require_admin
from .. import quarterly_kpi_importer, quarterly_kpi_sample
from ..templates_env import templates

logger = logging.getLogger("saipa_csat")

router = APIRouter(prefix="/quarterly-kpi")

MAX_UPLOAD_BYTES = 15 * 1024 * 1024  # matches the existing Excel import limits

# Shared uploads/ directory (already used by importer.py and alt_importer.py),
# distinguished by a "qkpi_" filename prefix — same convention alt_importer.py
# uses ("alt_") to keep the three importers' temp files apart without a
# separate storage subsystem.
UPLOAD_DIR = Path(__file__).resolve().parent.parent.parent / "uploads"
UPLOAD_DIR.mkdir(exist_ok=True)

_DUPLICATE_MARKER = "قبلاً ثبت شده است"


def _upload_path(import_id: str) -> Path:
    return UPLOAD_DIR / f"qkpi_{import_id}.xlsx"


def _save_upload(content: bytes) -> str:
    import_id = uuid.uuid4().hex
    _upload_path(import_id).write_bytes(content)
    return import_id


def _only_duplicate_issues(validation: dict) -> bool:
    """True when every row that failed validation failed solely because a
    (dealership_code, year, quarter) record already exists in the database
    — i.e. the file itself is otherwise clean and replacing the existing
    record(s) is the only thing standing between this file and can_commit.
    Any other issue (bad header, invalid number, in-file duplicate, ...)
    disqualifies the file from the explicit-replace path entirely."""
    if not validation["row_issues"]:
        return False
    return all(
        _DUPLICATE_MARKER in issue
        for ri in validation["row_issues"]
        for issue in ri["issues"]
    )


@router.get("")
def quarterly_kpi_import_page(request: Request, user=Depends(require_admin)):
    return templates.TemplateResponse("quarterly_kpi_import_upload.html", {"request": request, "user": user})


@router.get("/sample")
def quarterly_kpi_sample_download(user=Depends(require_admin)):
    """Serves a freshly-generated, fully synthetic sample workbook (see
    app/quarterly_kpi_sample.py) so an evaluator can exercise the real
    upload -> validate -> preview -> confirm -> persist pipeline below
    without needing any real dealership data. No filesystem path is
    accepted from the client — the bytes are built in memory on every
    request, so there is no path-traversal surface here at all."""
    content = quarterly_kpi_sample.build_sample_quarterly_kpi_workbook()
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{quarterly_kpi_sample.SAMPLE_FILENAME}"'},
    )


@router.post("")
async def quarterly_kpi_upload(request: Request, file: UploadFile = File(...), user=Depends(require_admin)):
    if not (file.filename or "").lower().endswith(".xlsx"):
        return templates.TemplateResponse(
            "quarterly_kpi_import_upload.html",
            {"request": request, "user": user, "error": "فقط فایل اکسل (xlsx) قابل قبول است."},
            status_code=400,
        )
    content = await file.read()
    if len(content) > MAX_UPLOAD_BYTES:
        return templates.TemplateResponse(
            "quarterly_kpi_import_upload.html",
            {"request": request, "user": user, "error": "حجم فایل بیش از حد مجاز (۱۵ مگابایت) است."},
            status_code=400,
        )
    import_id = _save_upload(content)
    try:
        quarterly_kpi_importer.load_dataframe(_upload_path(import_id))  # fail fast on a corrupt/unreadable file
    except quarterly_kpi_importer.InvalidExcelFile:
        _upload_path(import_id).unlink(missing_ok=True)
        return templates.TemplateResponse(
            "quarterly_kpi_import_upload.html",
            {"request": request, "user": user, "error": "فایل قابل خواندن نیست یا فرمت آن نامعتبر است. فایل اکسل معتبر بارگذاری کنید."},
            status_code=400,
        )
    return RedirectResponse(f"/quarterly-kpi/preview/{import_id}", status_code=303)


@router.get("/preview/{import_id}")
def quarterly_kpi_preview(
    import_id: str, request: Request, conflict: bool = False,
    db: Session = Depends(get_db), user=Depends(require_admin),
):
    path = _upload_path(import_id)
    if not path.exists():
        return RedirectResponse("/quarterly-kpi", status_code=303)
    df = quarterly_kpi_importer.load_dataframe(path)
    validation = quarterly_kpi_importer.validate(df, db, replace_existing=False)

    # Only offer the explicit-replace path when the sole reason the file
    # can't commit is that its record(s) already exist — never for a file
    # that also has real data problems.
    replace_validation = None
    if not validation["can_commit"] and not validation["errors"] and _only_duplicate_issues(validation):
        candidate = quarterly_kpi_importer.validate(df, db, replace_existing=True)
        if candidate["can_commit"]:
            replace_validation = candidate

    return templates.TemplateResponse(
        "quarterly_kpi_import_preview.html",
        {
            "request": request, "user": user, "import_id": import_id,
            "validation": validation, "replace_validation": replace_validation,
            "category_labels": quarterly_kpi_importer.CATEGORY_KEY_LABELS,
            "conflict": conflict,
        },
    )


@router.post("/commit/{import_id}")
async def quarterly_kpi_commit(
    import_id: str, request: Request, replace_existing: str = Form("0"),
    db: Session = Depends(get_db), user=Depends(require_admin),
):
    path = _upload_path(import_id)
    if not path.exists():
        return RedirectResponse("/quarterly-kpi", status_code=303)
    df = quarterly_kpi_importer.load_dataframe(path)
    do_replace = replace_existing == "1"

    # Re-validate at commit time rather than trusting the preview request's
    # result — the database (and thus duplicate status) may have changed
    # between the two requests, mirroring import_router.commit's own
    # re-validate-before-write pattern.
    validation = quarterly_kpi_importer.validate(df, db, replace_existing=do_replace)
    if not validation["can_commit"]:
        return RedirectResponse(f"/quarterly-kpi/preview/{import_id}", status_code=303)

    try:
        result = quarterly_kpi_importer.commit_import(db, df, created_by=user.id, replace_existing=do_replace)
    except Exception:
        logger.exception("Quarterly KPI import commit failed (import_id=%s)", import_id)
        return templates.TemplateResponse(
            "quarterly_kpi_import_upload.html",
            {
                "request": request, "user": user,
                "error": "خطایی در ثبت اطلاعات در پایگاه داده رخ داد. هیچ اطلاعاتی ذخیره نشد.",
            },
            status_code=500,
        )

    if not result["committed"]:
        # commit_import() re-validates internally right before writing, and
        # can legitimately find can_commit now False even though our own
        # validate() call above just passed — e.g. another admin committed
        # the same (dealership_code, year, quarter) in the moment between
        # the two checks. This is never an exception, so it must be checked
        # explicitly: showing the success page here would be a false
        # positive, and deleting the file would strand the admin with
        # nothing to retry or inspect.
        return RedirectResponse(f"/quarterly-kpi/preview/{import_id}?conflict=1", status_code=303)

    path.unlink(missing_ok=True)  # validated file no longer needed once safely persisted
    return templates.TemplateResponse(
        "quarterly_kpi_import_result.html",
        {"request": request, "user": user, "result": result},
    )
