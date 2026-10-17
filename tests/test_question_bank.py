"""Section 1: official question bank integrity."""
from app.question_bank import (
    OFFICIAL_QUESTIONS, QUESTION_BY_CODE, CSI_QUESTION_CODES, SCORE_QUESTION_CODES,
    SCORE_0_10, YES_NO, DATETIME, TEXT, CHOICE,
)

SPEC_TEXT = {
    "Q1": "به طور کلی تا چه میزان از خدمات پس از فروش ارائه شده توسط نمایندگی ...... در تاریخ ......... رضایت دارید؟",
    "Q2": "دلیل مراجعه شما به نمایندگی … در این تاریخ چه بوده است؟",
    "Q3": "از فرآیند پذیرش خودرو (زمان و نحوه پذیرش) در نمایندگی چقدر رضایت دارید؟",
    "Q4": "از مدت زمان تعمیر خودرو مطابق زمان اعلام شده در زمان پذیرش خودرو چقدر رضایت دارید؟",
    "Q5": "در این مراجعه خودرو را چه زمانی به شما تحویل دادند؟",
    "Q6": "میزان رضایت شما از کیفیت خدمات ارائه شده از قبیل تعمیرات و سرویس های نمایندگی مطابق خدمات درخواست شده در زمان پذیرش چقدر است؟",
    "Q7": "برای تعمیر خودرویتان قطعه مصرفی و غیر مصرفی نیاز بود؟",
    "Q8": "از اقدامات و پیگیری نمایندگی در خصوص تأمین قطعات چقدر رضایت دارید؟",
    "Q9": "آیا در این مراجعه هزینه ای بابت خدمات ارائه شده پرداخت نموده اید؟",
    "Q10": "از هزینه پرداختی (قطعه و اجرت) متناسب با خدمات انجام شده چقدر رضایت دارید؟",
    "Q11": "از امکانات رفاهی ارائه شده در نمایندگی چقدر رضایت دارید؟",
    "Q12": "از توضیحات ارائه شده در خصوص کارهای انجام شده روی خودرو چقدر رضایت دارید؟",
    "Q13": "از نحوه رفتار و برخورد پرسنل تعمیرگاه چقدر رضایت دارید؟",
    "Q14": "از نحوه پیگیری نمایندگی از طریق تماس، پیامک، اپ و .... در خصوص کیفیت خدمات ارائه شده پس از ترخیص چقدر رضایت دارید؟",
    "Q15": "از سهولت دسترسی به نمایندگی های این شرکت چقدر رضایت دارید؟",
    "Q16": "با توجه به خدماتی که این نمایندگی تاکنون به شما ارائه داده تا چه میزان تمایل دارید این نمایندگی را به دیگران معرفی کنید؟",
    "Q17": "چقدر فرآیند دریافت خدمات پس از فروش برای شما راحت بوده است؟",
    "Q18": "انتقادات و پیشنهادات:",
}


def test_all_official_question_texts_match_spec_exactly():
    for code, spec_text in SPEC_TEXT.items():
        assert QUESTION_BY_CODE[code].text == spec_text, f"{code} wording was altered from spec"


def test_question_bank_covers_exactly_q1_to_q18_plus_q9b():
    codes = {q.code for q in OFFICIAL_QUESTIONS}
    expected = {f"Q{i}" for i in range(1, 19)} | {"Q9b"}
    assert codes == expected


def test_q1_is_score_and_included_in_csi():
    assert QUESTION_BY_CODE["Q1"].qtype == SCORE_0_10
    assert "Q1" in CSI_QUESTION_CODES


def test_q5_is_not_a_score_question():
    assert QUESTION_BY_CODE["Q5"].qtype == DATETIME
    assert "Q5" not in SCORE_QUESTION_CODES
    assert "Q5" not in CSI_QUESTION_CODES


def test_q7_is_yes_no_and_excluded_from_csi():
    assert QUESTION_BY_CODE["Q7"].qtype == YES_NO
    assert "Q7" not in CSI_QUESTION_CODES


def test_q8_is_conditional_on_q7_yes():
    q8 = QUESTION_BY_CODE["Q8"]
    assert q8.conditional_on == "Q7"
    assert q8.conditional_value is True
    assert "Q8" in CSI_QUESTION_CODES


def test_q9_is_yes_no():
    assert QUESTION_BY_CODE["Q9"].qtype == YES_NO
    assert "Q9" not in CSI_QUESTION_CODES


def test_q10_is_conditional_on_q9_yes():
    q10 = QUESTION_BY_CODE["Q10"]
    assert q10.conditional_on == "Q9"
    assert q10.conditional_value is True
    assert "Q10" in CSI_QUESTION_CODES


def test_q18_is_free_text_and_excluded_from_csi():
    assert QUESTION_BY_CODE["Q18"].qtype == TEXT
    assert "Q18" not in CSI_QUESTION_CODES


def test_csi_question_set_matches_expected_thirteen_core_questions():
    expected = {"Q1", "Q3", "Q4", "Q6", "Q8", "Q10", "Q11", "Q12", "Q13", "Q14", "Q15", "Q16", "Q17"}
    assert set(CSI_QUESTION_CODES) == expected
