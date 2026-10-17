"""Data-grounded corrective-action suggestion generator.

Every suggestion is built from real computed numbers (question averages,
dissatisfaction-reason frequencies) — never a generic canned statement.
Management reviews a suggestion and explicitly turns it into a tracked
CorrectiveAction; nothing is auto-created.
"""
import datetime as dt

from sqlalchemy.orm import Session

from . import analytics, i18n
from .question_bank import QUESTION_TO_REASON, REASON_OWNER_MAP

ACTION_TEMPLATES = {
    "پذیرش": "بازبینی فرآیند پذیرش خودرو و کاهش زمان انتظار مشتری در زمان پذیرش",
    "تأخیر در تعمیر": "بررسی علل تأخیر در تعمیر و اطمینان از تطابق زمان تحویل با زمان اعلام‌شده در پذیرش",
    "کیفیت خدمات": "استقرار بازرسی کیفی مجدد خودروهای تعمیر شده پیش از ترخیص توسط سرپرست فنی",
    "تأمین قطعه": "بررسی و تأیید موجودی قطعه پیش از پذیرش خودروهایی که نیاز به قطعه مشخص دارند",
    "هزینه": "شفاف‌سازی برآورد هزینه در زمان پذیرش و تطبیق دقیق آن با صورت‌حساب نهایی",
    "امکانات رفاهی": "بهبود امکانات رفاهی سالن انتظار مشتریان",
    "توضیحات ناکافی": "الزام مشاوران خدمات به ارائه توضیح کامل کارهای انجام‌شده و قطعات تعویضی به مشتری",
    "رفتار پرسنل": "برگزاری دوره آموزش رفتار حرفه‌ای با مشتری برای پرسنل تعمیرگاه",
    "پیگیری پس از ترخیص": "استقرار فرآیند تماس/پیامک پیگیری منظم با مشتری پس از ترخیص خودرو",
    "دسترسی": "بررسی راهکارهای افزایش سهولت دسترسی مشتریان به نمایندگی",
    "سختی فرآیند": "ساده‌سازی مراحل دریافت خدمات پس از فروش",
    "سایر": "بررسی موردی هر مورد و تعیین اقدام متناسب با شرح مشتری",
}

# English equivalents, same meaning, keyed by the exact same (unchanged)
# Persian reason string used everywhere else as the business/lookup key —
# never used for storage or comparison, only to pick display text.
ACTION_TEMPLATES_EN = {
    "پذیرش": "Review the vehicle admission process and reduce customer waiting time at admission",
    "تأخیر در تعمیر": "Investigate the causes of repair delays and ensure delivery time matches the time announced at admission",
    "کیفیت خدمات": "Introduce a second quality inspection of repaired vehicles before delivery, performed by the technical supervisor",
    "تأمین قطعه": "Verify parts inventory before admitting vehicles that require a specific part",
    "هزینه": "Clarify the cost estimate given at admission and reconcile it precisely with the final invoice",
    "امکانات رفاهی": "Improve the customer waiting area facilities",
    "توضیحات ناکافی": "Require service advisors to fully explain the work performed and any replaced parts to the customer",
    "رفتار پرسنل": "Hold a professional customer-interaction training course for repair shop staff",
    "پیگیری پس از ترخیص": "Set up a regular call/SMS follow-up process with customers after vehicle delivery",
    "دسترسی": "Review ways to make it easier for customers to access the dealership",
    "سختی فرآیند": "Simplify the steps for receiving after-sales service",
    "سایر": "Review each case individually and determine an action suited to the customer's description",
}


def action_template_for(reason: str, lang: str = "fa") -> str:
    table = ACTION_TEMPLATES_EN if lang == "en" else ACTION_TEMPLATES
    return table.get(reason, table["سایر"])


def generate_suggestions(db: Session, top_n: int = 3, lang: str = "fa") -> list[dict]:
    """`lang` only selects which language the generated title/problem/
    evidence/root_cause/kpi_name sentences use — the underlying statistics
    (lowest_scoring_questions, dissatisfaction_reasons, baseline/target
    values) are computed identically regardless of `lang`."""
    lowest = analytics.lowest_scoring_questions(db, top_n=top_n)
    reasons = {r["reason"]: r for r in analytics.dissatisfaction_reasons(db, source="direct_call")}

    suggestions = []
    for item in lowest:
        code = item["code"]
        reason = QUESTION_TO_REASON.get(code, "سایر")
        reason_stat = reasons.get(reason)
        label_disp = i18n.question_short_label(code, lang)
        reason_disp = i18n.reason_label(reason, lang)

        if lang == "en":
            evidence_parts = [
                f"Average customer satisfaction with \"{label_disp}\" is {item['avg']} out of 10 "
                f"(based on {item['n']} direct phone-call responses)."
            ]
        else:
            evidence_parts = [
                f"میانگین رضایت مشتریان از «{item['label']}» برابر {item['avg']} از ۱۰ است "
                f"(بر اساس {item['n']} پاسخ مستقیم تماس تلفنی)."
            ]
        if reason_stat:
            evidence_parts.append(i18n.pick(
                lang,
                f"{reason_stat['pct']}% از موارد نارضایتی ثبت‌شده در پیگیری‌های داخلی، علت اصلی «{reason}» را دلیل نارضایتی ذکر کرده‌اند "
                f"({reason_stat['count']} مورد).",
                f"{reason_stat['pct']}% of dissatisfaction cases recorded in internal follow-ups cited \"{reason_disp}\" as the main reason "
                f"({reason_stat['count']} case(s)).",
            ))

        target = round(min(10.0, item["avg"] + 1.5), 1) if item["avg"] is not None else None

        # The question→reason mapping (QUESTION_TO_REASON) is a fixed category
        # guess, not something derived from the data itself. Only claim it as an
        # established driver when internal follow-ups actually corroborate it
        # with real frequency data; otherwise hedge explicitly so the label
        # never overstates what the evidence supports.
        if lang == "en":
            if reason_stat:
                root_cause_text = f"{reason_disp} (associated with {reason_stat['pct']}% of dissatisfaction cases recorded in internal follow-ups)"
            else:
                root_cause_text = f"{reason_disp} (a probable category based on question type; no internal follow-up has yet confirmed this link)"
            title = f"Improve \"{label_disp}\""
            problem = f"Indicator \"{label_disp}\" with an average of {item['avg']} out of 10 is one of the lowest scores in the official questionnaire."
            kpi_name = f"Average score for \"{label_disp}\" ({code})"
        else:
            if reason_stat:
                root_cause_text = f"{reason} (مرتبط با {reason_stat['pct']}% از موارد نارضایتی ثبت‌شده در پیگیری‌های داخلی)"
            else:
                root_cause_text = f"{reason} (دسته‌بندی احتمالی بر اساس نوع سؤال؛ هنوز پیگیری داخلی ثبت‌شده‌ای این ارتباط را تأیید نکرده است)"
            title = f"بهبود «{item['label']}»"
            problem = f"شاخص «{item['label']}» با میانگین {item['avg']} از ۱۰ یکی از پایین‌ترین امتیازات پرسش‌نامه رسمی است."
            kpi_name = f"میانگین امتیاز «{item['label']}» ({code})"

        suggestions.append({
            "title": title,
            "problem": problem,
            "evidence": " ".join(evidence_parts),
            "root_cause": root_cause_text,
            "action": action_template_for(reason, lang),
            "owner": REASON_OWNER_MAP.get(reason, "مدیریت نمایندگی"),
            "deadline": (dt.date.today() + dt.timedelta(days=7)).isoformat(),
            "related_question_code": code,
            "related_reason": reason,
            "kpi_name": kpi_name,
            "baseline_value": item["avg"],
            "target_value": target,
        })
    return suggestions
