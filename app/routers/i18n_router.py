"""Demo language switcher. Stores the chosen language in the existing
session (key "lang", additive alongside auth.py's own "user_id" key) and
redirects back to wherever the switcher was used from — no new page, no
change to any other route's path or method."""
from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse

from .. import i18n

router = APIRouter()


@router.get("/set-language")
def set_language(request: Request, lang: str = "en", next: str = "/"):
    request.session["lang"] = i18n.resolve_language(lang)
    # Only ever redirect to a same-site relative path — never follow an
    # externally-supplied absolute/protocol-relative URL (open-redirect guard).
    safe_next = next if next.startswith("/") and not next.startswith("//") else "/"
    return RedirectResponse(safe_next, status_code=303)
