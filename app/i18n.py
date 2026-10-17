"""Lightweight presentation-layer localization (English default, Persian
secondary) for the Demo.

CRITICAL ARCHITECTURAL RULE — read before touching this file:
Nothing here changes a stored or compared database value. Every
DISSATISFACTION_REASONS / CorrectiveAction.status / FOLLOWUP_RESULT_STATUSES /
CONTACT_* constant defined in question_bank.py (and the STATUSES list in
actions_router.py) keeps storing and being compared (`==`, `.in_()`, dict-key
lookups in corrective_actions.py / cross_source_analysis.py) as the exact same
Persian string it always has. The *_label()/reason_label()/status_label()
helpers below only choose what to *display* for that stored value — they are
never used anywhere a value is written to the database or compared in
business logic. Translating a label here does not, and must never, change
what is written to a column or what an `==`/`in` check matches against.

No external i18n framework is used (no gettext/.po files, no Flask-Babel) —
this project is a small FastAPI/Jinja2 app with two languages and a bounded,
enumerable set of strings, so a plain Python dictionary is the simplest
correct tool. See the Localization Audit for the architecture rationale.
"""
from . import question_bank as qb

DEFAULT_LANGUAGE = "en"
LANGUAGES = ("en", "fa")


def resolve_language(raw: str | None) -> str:
    return raw if raw in LANGUAGES else DEFAULT_LANGUAGE


# ---------------------------------------------------------------------------
# General UI strings — nav, buttons, table headers, empty states, messages.
# Keys are namespaced by page/area so similar labels in different contexts
# can read naturally in each language without forcing one literal string to
# serve every page.
# ---------------------------------------------------------------------------
UI: dict[str, dict[str, str]] = {
    "en": {
        "app.title": "Customer Satisfaction System",
        "app.subtitle": "Saipa Mashayekh — Dealership Code DEMO-0001",
        "brand.name": "Saipa Mashayekh",
        "brand.code": "Dealership Code DEMO-0001",

        "nav.group_workflow": "Workflow",
        "nav.dashboard": "Management Dashboard",
        "nav.customers": "Customers & Calls",
        "nav.followups": "Follow-up Center",
        "nav.contact_center": "Customer Contact Center",
        "nav.actions": "Corrective Actions",
        "nav.group_analysis": "Analysis",
        "nav.comparison": "Company Comparison",
        "nav.reports": "Monthly Report",
        "nav.quarterly_kpi_dashboard": "Quarterly KPI Dashboard",
        "nav.analysis": "Satisfaction & KPI Analysis",
        "nav.group_admin": "Admin",
        "nav.import": "Excel Data Import",
        "nav.alt_import": "ALT Report Import",
        "nav.quarterly_kpi_import": "Quarterly Company KPI Import",
        "nav.admin_users": "User Management",
        "nav.role_admin": "Administrator",
        "nav.role_staff": "Call Center Employee",
        "nav.logout": "Log out",
        "nav.lang_en": "English",
        "nav.lang_fa": "فارسی",

        "login.title": "Customer Satisfaction System",
        "login.subtitle": "Saipa Mashayekh — Dealership Code DEMO-0001",
        "login.about": (
            "A portfolio demonstration of a bilingual customer-satisfaction analytics platform: "
            "CSI/CSAT survey scoring, statistical correlation analysis, cross-source evidence "
            "detection, and corrective-action tracking for an automotive dealership."
        ),
        "login.synthetic_notice": "All customer records, surveys, and company figures in this demo are synthetic — generated for demonstration purposes, not real dealership data.",
        "login.demo_access": "This demo does not expose sign-in credentials publicly. For demo access or a guided walkthrough, see the setup instructions in the project's README on GitHub, or contact the developer.",
        "login.username": "Username",
        "login.password": "Password",
        "login.submit": "Log in",
        "login.error": "Incorrect username or password",

        "common.view": "View",
        "common.search": "Search",
        "common.save": "Save",
        "common.submit": "Submit",
        "common.edit": "Edit",
        "common.back": "Back",
        "common.status": "Status",
        "common.date": "Date",
        "common.customer": "Customer",
        "common.phone": "Phone",
        "common.vehicle": "Vehicle",
        "common.owner": "Owner",
        "common.deadline": "Deadline",
        "common.yes": "Yes",
        "common.no": "No",
        "common.unassigned": "Unassigned",
        "common.unknown": "Unknown",
        "common.none": "-",
        "common.details": "Details",
        "common.apply": "Apply",
        "common.select": "Select",
        "common.list_sep": ", ",
        "common.list_sep_semi": "; ",
        "common.not_selected": "Not set",

        "dashboard.title": "Customer Satisfaction Management Dashboard",
        "dashboard.subtitle": "Saipa Mashayekh — Dealership Code DEMO-0001 · based on direct-call data",
        "dashboard.export_surveys": "Export Calls (Excel)",
        "dashboard.new_call": "+ New Call",
        "dashboard.tier_overview": "Overview",
        "dashboard.tier_trends": "Trends",
        "dashboard.tier_evidence": "Evidence",
        "dashboard.tier_actions": "Actions & Follow-up",
        "dashboard.tier_insights": "Additional Insights & Details",
        "dashboard.customers_reviewed": "Customers Reviewed",
        "dashboard.satisfaction_pct": "Satisfaction Rate (CSI≥7)",
        "dashboard.dissatisfaction_pct": "Dissatisfaction Rate (CSI<6)",
        "dashboard.pct_sample_size": "Based on {n} survey(s) with a computed score",
        "dashboard.unresolved_complaints": "Unresolved Complaints",
        "dashboard.followups_due": "Follow-ups Due",
        "dashboard.low_score_calls": "Low-Score Calls",
        "dashboard.company_comparison": "Comparison with Official Company Result",
        "dashboard.company_comparison_month": "month {month}",
        "dashboard.company_csi": "Company CSI",
        "dealership.csi": "Dealership CSI",
        "dashboard.diff": "Difference",
        "dashboard.view_comparison": "View comparison details",
        "dashboard.no_company_result": "No official monthly company result has been recorded yet.",
        "dashboard.record_result": "Record result",
        "dashboard.question_performance": "Performance by Question",
        "dashboard.main_reasons": "Main Dissatisfaction Reasons (internal data)",
        "dashboard.no_records_yet": "No records yet.",
        "dashboard.delivery_time": "Vehicle Delivery Time (internal data — optional)",
        "dashboard.delivery_time_hint": "Only computed for calls where both the promised time at admission and the actual delivery time (Q5) were recorded.",
        "dashboard.analyzable_cases": "Analyzable Cases",
        "dashboard.avg_delay_hours": "Average Delay (hours)",
        "dashboard.on_time_rate": "On-Time Delivery Rate",
        "dashboard.trend_over_time": "Satisfaction Trend Over Time",
        "dashboard.csi_by_gender": "Average CSI by Gender",
        "dashboard.csi_by_education": "Average CSI by Education",
        "dashboard.group": "Group",
        "dashboard.avg_csi": "Average CSI",
        "dashboard.count": "Count",
        "dashboard.no_data": "No data.",
        "dashboard.open_actions": "Open Corrective Actions",
        "dashboard.completed_actions": "Completed Actions",
        "dashboard.improved_actions": "Actions with Measured Improvement",
        "dashboard.followup_center": "Follow-up Center",
        "dashboard.followup_center_hint": "See today's due, overdue, and unresolved items in the {link}.",
        "dashboard.view_suggestions": "View all suggestions in Corrective Actions",
        "dashboard.view_analysis": "View full Satisfaction & KPI Analysis",
        "dashboard.insights": "Data-Driven Insights",
        "dashboard.insights_methodology_hint": (
            "Spearman rank correlation (appropriate for 0-10 ordinal ratings), with approximate 95% confidence "
            "intervals and p-values adjusted for testing multiple relationships at once. Strength labels "
            "(weak/moderate/strong) describe magnitude only, separately from statistical significance. "
            "Correlation never implies causation."
        ),
        "dashboard.top_issues_suggestions": "Lowest-Scoring Indicators & Suggested Action",
        "dashboard.suggested_action": "Suggested action",
        "dashboard.chart_avg_score": "Average Score",
        "dashboard.chart_case_count": "Number of Cases",

        "customers.title": "Customers & Calls",
        "customers.subtitle": "Search for or add a customer to start a call and complete the satisfaction survey",
        "customers.new": "+ New Customer / New Call",
        "customers.search_placeholder": "Search by name or phone number...",
        "customers.table_name": "Customer Name",
        "customers.table_vehicle": "Vehicle",
        "customers.table_calls": "Number of Calls",
        "customers.new_call": "New Call",
        "customers.not_found": "No customer found.",
        "customer.new_title": "Register New Customer",
        "customer.new_subtitle": "Enter the customer's details, then you'll be taken to the official satisfaction survey.",
        "customer.full_name": "Full Name *",
        "customer.phone_required": "Phone Number *",
        "customer.vehicle_model": "Vehicle Model",
        "customer.vehicle_plate": "License Plate",
        "customer.demographics": "Demographic Details (optional)",
        "customer.gender": "Gender",
        "customer.age": "Age",
        "customer.education": "Education",
        "customer.job": "Occupation",
        "customer.continue_to_survey": "Continue to Survey",
        "customer.no_selection": "Not selected",
        "customer.new_contact": "+ New Call / New Survey",
        "customer.call_history": "Call History",
        "customer.no_calls_yet": "No calls recorded yet.",

        "survey.title": "Satisfaction Survey",
        "survey.header": "Satisfaction Call — {name}",
        "survey.header_hint": "The questions below are exactly the company's official questions; please read the question text to the customer verbatim.",
        "survey.call_info": "Call Information",
        "survey.call_date": "Call / Visit Date",
        "survey.demographics_update": "Customer Demographics (update if needed)",
        "survey.no_change": "No change",
        "survey.question_label": "Question {code}",
        "survey.scale_min": "0 = Least satisfied",
        "survey.scale_max": "10 = Fully satisfied",
        "survey.internal_data_optional": "Dealership internal data (optional, not part of the official survey)",
        "survey.promised_delivery": "Delivery time promised to the customer at admission",
        "survey.promised_delivery_hint": "Used to calculate the on-time delivery rate and delay — if left blank, this analysis simply won't be available for this call.",
        "survey.free_text_placeholder": "If applicable, note the customer's comment verbatim...",
        "survey.step_prev": "Previous",
        "survey.step_next": "Next",
        "survey.step_submit": "Submit Survey",
        "survey.official_questions": "Official Company Questions (Q1 - Q18)",
        "survey.validation.answer_required": "Please answer this question before continuing.",
        "survey.validation.answer_required_submit": "Please answer this question before final submission.",
        "survey.detail_title": "Call Details",
        "survey.recorded_by": "Recorded by {name}",
        "survey.back_to_customer": "Back to Customer",
        "survey.duplicate_notice": "A survey for this customer on this same date already existed; no new record was created and the existing survey is shown.",
        "survey.official_answers": "Official Answers",
        "survey.col_code": "Code",
        "survey.col_question": "Question",
        "survey.col_answer": "Answer",
        "survey.internal_data": "Dealership Internal Data (Low-Score Follow-up)",
        "survey.main_reason": "Main dissatisfaction reason",
        "survey.actionable": "Actionable",
        "survey.action_taken": "Action taken",
        "survey.needs_followup": "Needs follow-up",
        "survey.followup_date": "Follow-up date",
        "survey.followup_result": "Follow-up result",
        "survey.customer_explanation": "Customer's explanation",
        "survey.edit_followup": "Edit Follow-up",
        "survey.low_score_no_followup": "This call has a low score but no internal follow-up data has been recorded yet.",
        "survey.complete_followup_form": "Complete Internal Follow-up Form",
        "survey.status_favorable": "Favorable",
        "survey.status_needs_followup": "Needs Follow-up",
        "survey.status_low_score": "Low Score",

        "followup.title": "Follow-up Center",
        "followup.subtitle": "Tracking dissatisfaction cases and overdue follow-ups",
        "followup.due_today": "Due Today",
        "followup.overdue": "Overdue",
        "followup.recently_dissatisfied": "Recently Dissatisfied Customers",
        "followup.resolved": "Resolved",
        "followup.unresolved": "Unresolved",
        "followup.col_customer": "Customer",
        "followup.col_issue": "Issue",
        "followup.col_initial_score": "Initial Score",
        "followup.col_action_taken": "Action Taken",
        "followup.col_staff": "Handling Staff",
        "followup.col_followup_date": "Follow-up Date",
        "followup.col_result": "Result",
        "followup.col_latest_score": "Latest Score",
        "followup.status_pending": "Pending",
        "followup.no_records": "No records found.",
        "followup.internal_data_title": "Dealership Internal Data — {customer}",
        "followup.internal_data_subtitle": "This section is separate from the official questionnaire and is used only for internal dissatisfaction management.",
        "followup.low_score_questions": "Low-Scoring Questions",
        "followup.main_reason_label": "1. Main dissatisfaction reason",
        "followup.explanation_label": "2. Customer's explanation (free text)",
        "followup.actionable_label": "3. Is this actionable?",
        "followup.action_taken_label": "4. What action was taken?",
        "followup.action_desc_label": "5. Description of action",
        "followup.needs_followup_label": "6. Does the customer need another follow-up?",
        "followup.followup_date_label": "7. Follow-up date",
        "followup.followup_score_label": "9. Satisfaction score after follow-up (optional, 0-10)",
        "followup.followup_result_label": "8. Follow-up result",
        "followup.result_not_set": "Not yet determined",
        "followup.select_option": "Select",
        "followup.submit": "Save Internal Data",
        "followup.create_action": "Create Corrective Action",
        "followup.select_reason": "Select",
        "prefill.action_title": "Resolve dissatisfaction for {name}",
        "prefill.survey_problem": "The customer reported dissatisfaction in the official survey dated {date}.",
        "prefill.contact_problem": "The customer reported dissatisfaction during the post-service satisfaction call (admission {admission}).",
        "prefill.evidence_stated_reason": "Stated reason: {reason}.",
        "prefill.evidence_stated_reason_call": "Reason stated during the call: {reason}.",
        "prefill.unknown_reason": "Unknown",

        "actions.title": "Corrective Action Center",
        "actions.subtitle": "Every action must be tied to real data: problem, evidence, root cause, action, owner, deadline, and KPI.",
        "actions.new": "+ New Action",
        "actions.suggestions": "Data-Driven Suggestions",
        "actions.suggestions_hint": "Generated from the lowest-scoring official indicators and recorded dissatisfaction reasons.",
        "actions.problem": "Problem",
        "actions.evidence": "Evidence",
        "actions.root_cause": "Root cause",
        "actions.suggested_owner": "Suggested owner",
        "actions.suggested_deadline": "Suggested deadline",
        "actions.convert_to_action": "Convert to Corrective Action",
        "actions.all_statuses": "All Statuses",
        "actions.col_owner": "Owner",
        "actions.col_deadline": "Deadline",
        "actions.col_kpi": "KPI",
        "actions.baseline_to_current": "baseline: {baseline} → current: {current} (target: {target})",
        "actions.result": "Result",
        "actions.target_achieved": "Target Achieved",
        "actions.no_actions_yet": "No corrective action has been recorded yet.",
        "actions.detail_and_measure": "Details & Record Measurement",
        "actions.new_title": "Record Corrective Action",
        "actions.new_subtitle": "Every field should be tied to real data, not a generic recommendation.",
        "actions.form_title": "Title",
        "actions.form_problem": "Problem",
        "actions.form_evidence": "Evidence",
        "actions.form_root_cause": "Root Cause",
        "actions.form_action": "Proposed Action",
        "actions.action_label": "Action",
        "actions.form_owner": "Owner",
        "actions.form_deadline": "Deadline",
        "actions.form_kpi": "Monitored KPI",
        "actions.form_baseline": "Baseline Value",
        "actions.form_target": "Target Value",
        "actions.submit": "Record Action",
        "actions.created_at": "Created on {date}",
        "actions.measurement": "KPI Monitoring: {kpi}",
        "actions.baseline": "Baseline",
        "actions.latest_measurement": "Latest Measurement",
        "actions.target": "Target",
        "actions.change_vs_baseline": "Change vs. baseline:",
        "actions.target_not_achieved": "Target Not Yet Achieved",
        "actions.measure_date": "Date",
        "actions.measure_value": "Value",
        "actions.measure_note": "Note",
        "actions.record_measurement": "Record New Measurement",
        "actions.history_date": "Date",
        "actions.history_value": "Value",
        "actions.history_note": "Note",
        "actions.suggestion_reason": "Suggested action: {action} | Owner: {owner}",

        "contact.title": "Customer Satisfaction Contact Center",
        "contact.subtitle": "Proactive outreach to customers whose vehicle was recently delivered — separate from the complaint follow-up center",
        "contact.import_alt": "+ Import ALT Report",
        "contact.all_statuses": "All Statuses",
        "contact.col_customer": "Customer",
        "contact.col_phone": "Phone",
        "contact.col_admission": "Admission No.",
        "contact.col_invoice": "Invoice No.",
        "contact.col_admission_date": "Admission Date",
        "contact.col_delivery_date": "Delivery/Completion Date",
        "contact.col_call_status": "Call Status",
        "contact.col_attempts": "Attempts",
        "contact.no_records": "No records in your call queue.",
        "contact.unknown_phone": "Unknown phone number",
        "contact.back_to_queue": "Back to Call Queue",
        "contact.admission_info": "Admission Information (ALT)",
        "contact.customer_name": "Customer Name",
        "contact.vehicle": "Vehicle",
        "contact.admission_no": "Admission No.",
        "contact.invoice_no": "Invoice No.",
        "contact.admission_date": "Admission Date",
        "contact.delivery_date": "Delivery/Completion Date",
        "contact.vin": "VIN",
        "contact.national_code": "National ID",
        "contact.cash_noncash": "Cash / Non-Cash",
        "contact.deposit_discount": "Deposit / Discount",
        "contact.call_status": "Call Status",
        "contact.current_status": "Current Status",
        "contact.attempts": "Attempts",
        "contact.assigned_staff": "Assigned Staff",
        "contact.last_call": "Last Call",
        "contact.last_call_by": "by {name}",
        "contact.saved_answers": "Saved Answers (Last Call)",
        "contact.needs_followup_short": "Needs Follow-up",
        "contact.followup_explanation": "Follow-up Explanation",
        "contact.assign": "Assign",
        "contact.manual_status_update": "Update Status Manually",
        "contact.internal_followup_case": "Internal Follow-up Case",
        "contact.view_edit_followup": "View/Edit Internal Follow-up",
        "contact.record_call_result": "Record Call Result (Questions 1-7 of the Official Survey)",
        "contact.record_call_result_hint": "Questions 1-7 are exactly the company's official questions; answers are recorded separately (source=\"daily_contact\") and never enter official CSI/CSAT reports.",
        "contact.call_result": "Call Result",
        "contact.result_satisfied": "Customer is satisfied",
        "contact.result_problem_solved": "Problem resolved",
        "contact.result_needs_followup": "Needs follow-up",
        "contact.result_dissatisfied": "Customer is dissatisfied",
        "contact.result_no_answer": "No answer",
        "contact.needs_followup_question": "Is there anything that needs follow-up?",
        "contact.needs_followup_hint": "This is an operational question, separate from the official survey.",
        "contact.short_explanation": "Short explanation",
        "contact.dissatisfaction_reason": "Main dissatisfaction reason",
        "contact.dissatisfaction_explanation": "Customer's explanation of dissatisfaction",
        "contact.dissatisfaction_auto_note": "This reason and explanation are automatically entered into the internal follow-up case.",
        "contact.submit_result": "Submit Call Result",
        "contact.forbidden_title": "Access Denied",
        "contact.forbidden_text": "This call record is assigned to another staff member and you do not have permission to view it.",

        "comparison.title": "Comparison with Official Company Result",
        "comparison.subtitle": "Monthly comparison of the overall indicator and breakdown indicators{month}",
        "comparison.subtitle_month": " — month {month}",
        "comparison.record_result": "+ Record Monthly Company Result",
        "comparison.no_result": "No official company result has been recorded for this month yet.",
        "comparison.col_indicator": "Indicator",
        "comparison.col_company": "Company",
        "comparison.col_dealership": "Dealership",
        "comparison.col_diff": "Difference",
        "comparison.largest_negative_gaps": "Largest Negative Gaps (dealership weaker)",
        "comparison.largest_positive_gaps": "Strengths vs. the Company",
        "comparison.no_data": "No data available.",
        "comparison.no_positive_gaps": "The dealership did not outperform the company on any indicator this month.",
        "comparison.csi_trend": "CSI Comparison Trend Over Time",
        "comparison.chart_company": "Company",
        "comparison.chart_dealership": "Dealership",
        "comparison.form_title": "Record Official Monthly Company Result",
        "comparison.form_subtitle": "This data is never changed automatically and forms the basis of the comparison.",
        "comparison.jalali_year": "Jalali Year",
        "comparison.jalali_month": "Jalali Month",
        "comparison.jalali_month_hint": "Since every Jalali month overlaps two Gregorian months, the selected month is converted to whichever Gregorian month contains the majority of that Jalali month's days, and that same month is used to compare against dealership calls.",
        "comparison.company_csi": "Overall Company CSI",
        "comparison.company_csat": "Overall Company CSAT (%)",
        "comparison.per_question": "Company Score by Question (optional)",
        "comparison.submit": "Save",

        "reports.title": "Monthly Management Report — {month}",
        "reports.subtitle": "A clear summary for dealership management, no technical knowledge required",
        "reports.apply": "Apply",
        "reports.section1": "1-3. Overall Satisfaction, CSI and CSAT",
        "reports.section4": "4. Comparison with Official Company Result",
        "reports.section4_empty": "No official company result has been recorded for this month.",
        "reports.section5": "5. Largest Negative Gaps",
        "reports.section5_empty": "No comparison data available.",
        "reports.section6": "6. Most Significant Complaints",
        "reports.section6_empty": "No cases recorded.",
        "reports.section7": "7. Root Causes (Lowest Official Indicators)",
        "reports.section7_empty": "No data available.",
        "reports.cases_count": "{count} case(s)",
        "reports.avg_responses": "average {avg} ({n} responses)",
        "reports.section8": "8. Open Corrective Actions",
        "reports.col_title": "Title",
        "reports.section8_empty": "There are no open actions.",
        "reports.section9": "9. Result of Completed Actions",
        "reports.col_baseline": "Baseline",
        "reports.col_current": "Current",
        "reports.col_target": "Target",
        "reports.col_result": "Result",
        "reports.section9_empty": "There are no completed actions.",
        "reports.result_achieved": "Target Achieved",
        "reports.result_partial": "Partial Improvement",
        "reports.result_none": "No Improvement",
        "reports.section10": "10. Unresolved Cases",
        "reports.col_reason": "Reason",
        "reports.section10_empty": "There are no unresolved cases.",
        "reports.section11": "11. Next Suggested Actions",
        "reports.section11_empty": "No suggestions available.",
        "reports.action_line": "Action: {action} | Owner: {owner} | Suggested deadline: {deadline}",
        "reports.contact_performance": "Daily Satisfaction Call Performance (Contact Center)",
        "reports.contact_performance_hint": "Based on admissions imported from the ALT report in this period — separate from the official CSI/CSAT survey.",
        "reports.total_imported": "Total Imported from ALT",
        "reports.total_completed": "Calls Completed",
        "reports.no_answer": "No Answer",
        "reports.satisfaction_rate": "Satisfaction Rate",
        "reports.dissatisfied_customers": "Dissatisfied Customers",
        "reports.followups_created": "Follow-up Cases Created",
        "reports.followup_requested_rate": "Operational Follow-up Requested",
        "reports.daily_questions_results": "Results of Questions 1-7 of the Official Survey (Daily Call)",
        "reports.q1_avg": "Average Q1 (Overall Satisfaction)",
        "reports.q3_avg": "Average Q3 (Admission Process)",
        "reports.q4_avg": "Average Q4 (Repair Time)",
        "reports.q6_avg": "Average Q6 (Service Quality)",
        "reports.q7_pct": "Q7 (Needed Parts)",
        "reports.daily_top_reasons": "Most Significant Dissatisfaction Reasons (Daily Call)",
        "reports.view_contact_center": "View Customer Contact Center",

        "kpi.title": "Quarterly KPI Dashboard",
        "kpi.subtitle": "Descriptive, read-only display of raw Quarterly Company KPI values — no scale conversion, percentage, or qualitative interpretation.",
        "kpi.no_data": "No Quarterly KPI records have been entered into the system yet.",
        "kpi.select_period": "Select Year / Period / Indicator",
        "kpi.year": "Year",
        "kpi.period": "Period",
        "kpi.indicator": "Indicator (for selected-indicator trend)",
        "kpi.no_indicator": "— None selected —",
        "kpi.show": "Show",
        "kpi.select_prompt": "Please select a year and period to view details.",
        "kpi.no_record_found": "No record found for the selected year and period.",
        "kpi.quarter_summary": "Quarter Summary",
        "kpi.overall_score": "Overall Satisfaction",
        "kpi.rank": "Rank",
        "kpi.sample_size": "Sample Size",
        "kpi.status": "Status",
        "kpi.dealership_info": "Dealership / Report Information",
        "kpi.dealership_code": "Dealership Code",
        "kpi.dealership_name": "Dealership Name",
        "kpi.warranty_code": "Warranty Code",
        "kpi.production_site": "Vehicle Production Site",
        "kpi.year_label": "Year",
        "kpi.period_label": "Period",
        "kpi.categories_raw": "13 KPI Categories (Raw Values)",
        "kpi.col_indicator": "Indicator",
        "kpi.col_score": "Score",
        "kpi.col_avg_index": "Average Index",
        "kpi.col_priority": "Corrective Action Priority",
        "kpi.raw_scores_chart": "Raw Indicator Scores",
        "kpi.chart_hint": "Indicators whose \"score\" is blank in the file are not shown in this chart (never converted to zero) — their value is shown as \"-\" in the table above.",
        "kpi.no_score_recorded": "No \"score\" value has been recorded for any indicator this quarter.",
        "kpi.quarterly_history": "Quarterly History",
        "kpi.single_quarter_hint": "Only one real quarter is recorded in the system — not enough data to plot a trend.",
        "kpi.overall_trend": "Raw Overall Satisfaction Trend",
        "kpi.need_two_quarters": "At least 2 real quarters are needed to plot the overall satisfaction trend.",
        "kpi.overall_trend_hint": "This chart shows only the raw recorded \"overall satisfaction\" value over time and does not imply improvement or decline in performance.",
        "kpi.no_overall_value": "No \"overall satisfaction\" value has been recorded for the available quarters.",
        "kpi.selected_indicator_trend": "Raw Selected-Indicator Trend",
        "kpi.need_two_quarters_indicator": "At least 2 real quarters are needed to plot the indicator trend.",
        "kpi.select_indicator_prompt": "Select an indicator from the filter above to show its raw value trend.",
        "kpi.insufficient_data_indicator": "Not enough data (at least 2 non-blank values) to plot the trend for \"{label}\".",
        "kpi.indicator_trend_hint": "This chart shows only the raw \"score\" value of indicator \"{label}\" over time and does not interpret the direction of change.",
        "kpi.chart_score_label": "Raw Score Value",

        "analysis.title": "Satisfaction & KPI Analysis",
        "analysis.subtitle": "Combined, evidence-based analysis of Quarterly KPI, the official survey, and the Customer Contact Center (ALT) — purely descriptive and read-only.",
        "analysis.no_data": "No Quarterly KPI records exist; this analysis requires at least one real KPI period.",
        "analysis.select_period": "Select Year / Period",
        "analysis.show": "Show Analysis",
        "analysis.select_prompt": "Please select a year and period to view the analysis.",
        "analysis.management_summary": "Management Summary",
        "analysis.based_on_data": "Based on real data recorded for {quarter} {year} (dealership {code}).",
        "analysis.issues_identified": "Issues identified:",
        "analysis.multi_source_issues": "Issues with multi-source evidence:",
        "analysis.needs_review": "Needs review (no open action currently):",
        "analysis.has_open_action": "Has an open corrective action:",
        "analysis.owner_label": "owner: {owner}",
        "analysis.review_hint": "The owner and deadline for each suggested action appear under \"Recommended Action\" for that issue; reviewing the outcome in the next reporting period (next quarter) is recommended.",
        "analysis.kpi_trend": "Quarterly KPI Trend Analysis (Raw Values)",
        "analysis.compared_to": "Compared with the latest available real period: {quarter} {year}.",
        "analysis.overall_prev_curr": "Overall Satisfaction — Previous → Current",
        "analysis.rank_prev_curr": "Rank — Previous → Current",
        "analysis.sample_prev_curr": "Sample Size — Previous → Current",
        "analysis.raw_change": "Raw change: {delta}",
        "analysis.details_13": "Raw comparison of all 13 KPI categories vs. previous period (score / average index / corrective-action priority)",
        "analysis.col_indicator": "Indicator",
        "analysis.col_score_change": "Score: Previous → Current (change)",
        "analysis.col_avg_change": "Average Index: Previous → Current (change)",
        "analysis.col_priority_change": "Priority: Previous → Current (change)",
        "analysis.unmapped_hint": "The following indicators have no identified equivalent in the survey/dissatisfaction reasons and are only visible on the Quarterly KPI dashboard: {labels}.",
        "analysis.source_comparison": "Source Comparison — Customer Contact Center (ALT) in the Same Period",
        "analysis.no_contact_data": "Not enough data — no ALT/Contact Center record exists for this period.",
        "analysis.imported_admissions": "Admissions Imported",
        "analysis.calls_completed": "Calls Completed",
        "analysis.dissatisfaction_cases": "Dissatisfaction Cases",
        "analysis.satisfaction_pct_answered": "Satisfaction Rate (of those who answered)",
        "analysis.issues_identified_title": "Issues Identified",
        "analysis.issues_hint": "A topic appears in this list only when at least one real recorded complaint (survey or contact center) exists for it in this same period; the display order is based only on the visible evidence below, not a hidden score.",
        "analysis.no_issues": "No issue was identified in this period based on complaints recorded in the survey or contact center.",
        "analysis.topic_label": "Topic: {reason}",
        "analysis.multi_source_badge": "Evidence from multiple sources is available",
        "analysis.single_source_badge": "Evidence is available from only one source",
        "analysis.open_action_badge": "An open corrective action exists",
        "analysis.why_shown": "Why this was shown:",
        "analysis.direct_evidence": "Direct Evidence (direct_evidence):",
        "analysis.supporting_evidence": "Supporting Evidence (supporting_evidence):",
        "analysis.historical_evidence": "Historical Evidence (historical_evidence):",
        "analysis.hypothesis": "Testable Hypothesis (hypothesis):",
        "analysis.limitation": "Limitation:",
        "analysis.action_tracking": "Corrective Action Tracking:",
        "analysis.existing_action_status": "— status: {status} — owner: {owner}",
        "analysis.recommended_action": "Recommended Action (recommended_action):",
        "analysis.recommended_owner": "— suggested owner: {owner}",
        "analysis.convert_button": "Convert to Recommended Corrective Action",
        "analysis.kpi_priority_note": "Corrective-action priority recorded in the Quarterly KPI for this indicator: {priority} (the direction of this number is not documented in this project).",

        "admin.title": "User Management",
        "admin.subtitle": "Administrators have full access; Call Center Employees only access call logging and follow-up.",
        "admin.current_users": "Current Users",
        "admin.col_username": "Username",
        "admin.col_name": "Name",
        "admin.col_role": "Role",
        "admin.deactivate": "Deactivate",
        "admin.activate": "Activate",
        "admin.active": "Active",
        "admin.inactive": "Inactive",
        "admin.add_user": "Add New User",
        "admin.password": "Password",
        "admin.role": "Role",

        "import.title_excel": "Excel Data Import",
        "import.title_alt": "ALT Report Import",
        "import.title_kpi": "Quarterly Company KPI Import",
        "import.upload": "Upload & Preview",
        "import.confirm": "Confirm & Save to System",
        "import.excel_upload_h1": "Import Official Company Results from Excel",
        "import.excel_upload_p": "Upload the company's Excel file to see a preview and validation.",
        "import.excel_file_label": "Excel File (xlsx)",
        "import.excel_upload_hint": "Imported data is stored labeled as \"Excel Company Import\" and never replaces direct-contact data.",
        "import.excel_preview_title": "Import Preview",
        "import.excel_preview_h1": "Preview & Column Mapping",
        "import.excel_preview_p": "Map the Excel file's columns to system fields and review validation.",
        "import.excel_result_title": "Import Result",
        "import.excel_result_h1": "Company Results Imported Successfully",
        "import.excel_result_p": "The raw data was recorded and the official monthly company result was computed from it.",
        "import.apply_result_title": "Decision on Month's Result",
        "import.alt_upload_h1": "Import Daily ALT Report",
        "import.alt_upload_p": "Upload the file of completed (delivered) admissions so the satisfaction call queue is updated.",
        "import.alt_file_label": "ALT Excel File (xlsx)",
        "import.alt_upload_hint": "The admission number is each row's unique identifier; rows that have already been imported are ignored as duplicates and are never imported again.",
        "import.alt_preview_title": "ALT Import Preview",
        "import.alt_preview_h1": "Preview & Column Mapping — ALT Report",
        "import.alt_preview_p": "Map the file's columns to the system's fields and review the validation.",
        "import.alt_result_title": "ALT Import Result",
        "import.alt_result_h1": "ALT Report Imported Successfully",
        "import.kpi_upload_h1": "Import Quarterly Company KPI",
        "import.kpi_upload_p": "Upload the dealership's Quarterly KPI Excel file (published by the company) to see validation and a preview.",
        "import.kpi_file_label": "Quarterly KPI Excel File (xlsx)",
        "import.kpi_upload_button": "Upload & Validate",
        "import.kpi_upload_hint": "This import is completely separate from customer data and ALT report imports, and never creates a customer or survey record. KPI values are stored exactly as they appear in the company's file, with no scale conversion.",
        "import.kpi_sample_title": "Try It With Sample Data",
        "import.kpi_sample_hint": "New here? Download the synthetic sample file below, then upload it using the form underneath to see the full workflow: validation, preview, and explicit confirmation before anything is saved.",
        "import.kpi_sample_download": "Download Sample KPI Excel",
        "import.kpi_preview_title": "Quarterly KPI Import Preview",
        "import.kpi_preview_h1": "Quarterly KPI Preview & Validation",
        "import.kpi_preview_p": "Review the file's validation result. No data is saved to the system until you click \"Confirm & Save\".",
        "import.kpi_result_title": "Quarterly KPI Import Result",
        "import.kpi_result_h1": "Quarterly Company KPI Imported Successfully",
        "import.kpi_result_p": "The data was saved to the Quarterly KPI table exactly as it appeared in the uploaded file.",

        "error.not_found_survey": "Survey not found",
        "error.not_found_action": "Corrective action not found",
        "error.forbidden_admin": "This area is restricted to administrators",
    },
    "fa": {
        "app.title": "سامانه رضایت مشتری",
        "app.subtitle": "سایپا مشایخ — کد نمایندگی DEMO-0001",
        "brand.name": "سایپا مشایخ",
        "brand.code": "کد نمایندگی DEMO-0001",

        "nav.group_workflow": "گردش کار",
        "nav.dashboard": "داشبورد مدیریت",
        "nav.customers": "مشتریان و تماس‌ها",
        "nav.followups": "مرکز پیگیری",
        "nav.contact_center": "مرکز تماس رضایت‌سنجی",
        "nav.actions": "اقدامات اصلاحی",
        "nav.group_analysis": "تحلیل",
        "nav.comparison": "مقایسه با شرکت",
        "nav.reports": "گزارش ماهانه",
        "nav.quarterly_kpi_dashboard": "داشبورد KPI فصلی",
        "nav.analysis": "تحلیل رضایت و KPI",
        "nav.group_admin": "مدیریت سامانه",
        "nav.import": "ورود اطلاعات اکسل",
        "nav.alt_import": "ورود گزارش ALT",
        "nav.quarterly_kpi_import": "ورود KPI فصلی شرکت",
        "nav.admin_users": "مدیریت کاربران",
        "nav.role_admin": "مدیر سیستم",
        "nav.role_staff": "کارشناس تماس",
        "nav.logout": "خروج",
        "nav.lang_en": "English",
        "nav.lang_fa": "فارسی",

        "login.title": "سامانه رضایت مشتری",
        "login.subtitle": "نمایندگی سایپا مشایخ — کد DEMO-0001",
        "login.about": (
            "نمونه‌کار یک پلتفرم دوزبانه تحلیل رضایت مشتری: امتیازدهی نظرسنجی CSI/CSAT، "
            "تحلیل همبستگی آماری، شناسایی شواهد میان‌منبعی و پیگیری اقدامات اصلاحی برای "
            "یک نمایندگی خودرو."
        ),
        "login.synthetic_notice": "تمام مشتریان، نظرسنجی‌ها و ارقام شرکتی در این نسخه نمایشی مصنوعی هستند — صرفاً برای نمایش تولید شده‌اند و داده واقعی نمایندگی نیستند.",
        "login.demo_access": "اطلاعات ورود این نسخه نمایشی به‌صورت عمومی نمایش داده نمی‌شود. برای دسترسی یا راهنمای کامل، به بخش راه‌اندازی در README مخزن پروژه در گیت‌هاب مراجعه کنید یا با توسعه‌دهنده تماس بگیرید.",
        "login.username": "نام کاربری",
        "login.password": "رمز عبور",
        "login.submit": "ورود",
        "login.error": "نام کاربری یا رمز عبور اشتباه است",

        "common.view": "مشاهده",
        "common.search": "جست‌وجو",
        "common.save": "ذخیره",
        "common.submit": "ثبت",
        "common.edit": "ویرایش",
        "common.back": "بازگشت",
        "common.status": "وضعیت",
        "common.date": "تاریخ",
        "common.customer": "مشتری",
        "common.phone": "تلفن",
        "common.vehicle": "خودرو",
        "common.owner": "مسئول",
        "common.deadline": "مهلت",
        "common.yes": "بله",
        "common.no": "خیر",
        "common.unassigned": "تخصیص‌نیافته",
        "common.unknown": "نامشخص",
        "common.none": "-",
        "common.details": "جزئیات",
        "common.apply": "اعمال",
        "common.select": "انتخاب کنید",
        "common.list_sep": "، ",
        "common.list_sep_semi": "؛ ",
        "common.not_selected": "انتخاب نشده",

        "dashboard.title": "داشبورد مدیریت رضایت مشتری",
        "dashboard.subtitle": "سایپا مشایخ — کد نمایندگی DEMO-0001 · بر اساس داده‌های تماس مستقیم",
        "dashboard.export_surveys": "خروجی اکسل تماس‌ها",
        "dashboard.new_call": "+ تماس جدید",
        "dashboard.tier_overview": "نمای کلی",
        "dashboard.tier_trends": "روندها",
        "dashboard.tier_evidence": "شواهد",
        "dashboard.tier_actions": "اقدامات و پیگیری",
        "dashboard.tier_insights": "تحلیل‌های تکمیلی و جزئیات",
        "dashboard.customers_reviewed": "تعداد مشتریان بررسی‌شده",
        "dashboard.satisfaction_pct": "درصد رضایت (CSI≥۷)",
        "dashboard.dissatisfaction_pct": "درصد نارضایتی (CSI<۶)",
        "dashboard.pct_sample_size": "بر اساس {n} نظرسنجی با امتیاز محاسبه‌شده",
        "dashboard.unresolved_complaints": "شکایات حل‌نشده",
        "dashboard.followups_due": "پیگیری‌های سررسیدشده",
        "dashboard.low_score_calls": "تماس‌های با نمره پایین",
        "dashboard.company_comparison": "مقایسه با نتیجه رسمی شرکت",
        "dashboard.company_comparison_month": "ماه {month}",
        "dashboard.company_csi": "CSI شرکت",
        "dealership.csi": "CSI نمایندگی",
        "dashboard.diff": "اختلاف",
        "dashboard.view_comparison": "مشاهده جزئیات مقایسه",
        "dashboard.no_company_result": "هنوز نتیجه ماهانه شرکتی ثبت نشده است.",
        "dashboard.record_result": "ثبت نتیجه",
        "dashboard.question_performance": "عملکرد به تفکیک سؤال",
        "dashboard.main_reasons": "علل اصلی نارضایتی (داده داخلی)",
        "dashboard.no_records_yet": "هنوز موردی ثبت نشده است.",
        "dashboard.delivery_time": "زمان تحویل خودرو (داده داخلی — اختیاری)",
        "dashboard.delivery_time_hint": "فقط برای تماس‌هایی محاسبه شده که هم زمان اعلام‌شده در پذیرش و هم زمان تحویل واقعی (سؤال ۵) ثبت شده باشد.",
        "dashboard.analyzable_cases": "تعداد موارد قابل تحلیل",
        "dashboard.avg_delay_hours": "میانگین تأخیر (ساعت)",
        "dashboard.on_time_rate": "نرخ تحویل به‌موقع",
        "dashboard.trend_over_time": "روند رضایت در طول زمان",
        "dashboard.csi_by_gender": "میانگین CSI به تفکیک جنسیت",
        "dashboard.csi_by_education": "میانگین CSI به تفکیک تحصیلات",
        "dashboard.group": "گروه",
        "dashboard.avg_csi": "میانگین CSI",
        "dashboard.count": "تعداد",
        "dashboard.no_data": "داده‌ای نیست.",
        "dashboard.open_actions": "اقدامات اصلاحی باز",
        "dashboard.completed_actions": "اقدامات تکمیل‌شده",
        "dashboard.improved_actions": "اقدامات با بهبود اندازه‌گیری‌شده",
        "dashboard.followup_center": "مرکز پیگیری",
        "dashboard.followup_center_hint": "مشاهده موارد سررسید امروز، عقب‌افتاده و حل‌نشده در {link}.",
        "dashboard.view_suggestions": "مشاهده همه پیشنهادها در اقدامات اصلاحی",
        "dashboard.view_analysis": "مشاهده کامل تحلیل رضایت و KPI",
        "dashboard.insights": "تحلیل‌های داده‌محور",
        "dashboard.insights_methodology_hint": (
            "همبستگی رتبه‌ای اسپیرمن (متناسب با امتیازهای ترتیبی ۰ تا ۱۰)، همراه با فاصله اطمینان ۹۵٪ تقریبی و "
            "مقدار p تصحیح‌شده برای آزمون هم‌زمان چند رابطه. برچسب‌های شدت (ضعیف/متوسط/قوی) فقط بزرگی رابطه را "
            "توصیف می‌کنند و از معناداری آماری جدا هستند. همبستگی به معنای رابطه علّی نیست."
        ),
        "dashboard.top_issues_suggestions": "پایین‌ترین شاخص‌ها و پیشنهاد اقدام",
        "dashboard.suggested_action": "اقدام پیشنهادی",
        "dashboard.chart_avg_score": "میانگین امتیاز",
        "dashboard.chart_case_count": "تعداد موارد",

        "customers.title": "مشتریان و تماس‌ها",
        "customers.subtitle": "جست‌وجو یا افزودن مشتری برای شروع تماس و تکمیل پرسش‌نامه رضایت‌سنجی",
        "customers.new": "+ مشتری جدید / تماس جدید",
        "customers.search_placeholder": "جست‌وجو بر اساس نام یا شماره تماس...",
        "customers.table_name": "نام مشتری",
        "customers.table_vehicle": "خودرو",
        "customers.table_calls": "تعداد تماس‌ها",
        "customers.new_call": "تماس جدید",
        "customers.not_found": "مشتری‌ای یافت نشد.",
        "customer.new_title": "ثبت مشتری جدید",
        "customer.new_subtitle": "اطلاعات مشتری را وارد کنید، سپس به پرسش‌نامه رسمی رضایت‌سنجی هدایت می‌شوید.",
        "customer.full_name": "نام و نام خانوادگی *",
        "customer.phone_required": "شماره تماس *",
        "customer.vehicle_model": "مدل خودرو",
        "customer.vehicle_plate": "پلاک خودرو",
        "customer.demographics": "مشخصات جمعیت‌شناختی (اختیاری)",
        "customer.gender": "جنسیت",
        "customer.age": "سن",
        "customer.education": "میزان تحصیلات",
        "customer.job": "شغل",
        "customer.continue_to_survey": "ادامه به پرسش‌نامه",
        "customer.no_selection": "انتخاب نشده",
        "customer.new_contact": "+ تماس / رضایت‌سنجی جدید",
        "customer.call_history": "تاریخچه تماس‌ها",
        "customer.no_calls_yet": "هنوز تماسی ثبت نشده است.",

        "survey.title": "پرسش‌نامه رضایت‌سنجی",
        "survey.header": "تماس رضایت‌سنجی — {name}",
        "survey.header_hint": "پرسش‌های زیر عیناً همان پرسش‌های رسمی شرکت هستند؛ لطفاً متن سؤال را دقیقاً برای مشتری بخوانید.",
        "survey.call_info": "اطلاعات تماس",
        "survey.call_date": "تاریخ تماس / مراجعه",
        "survey.demographics_update": "مشخصات جمعیت‌شناختی مشتری (در صورت نیاز به‌روزرسانی)",
        "survey.no_change": "بدون تغییر",
        "survey.question_label": "سؤال {code}",
        "survey.scale_min": "۰ = کمترین رضایت",
        "survey.scale_max": "۱۰ = صد درصد رضایت",
        "survey.internal_data_optional": "داده داخلی نمایندگی (اختیاری، جزو پرسش‌نامه رسمی نیست)",
        "survey.promised_delivery": "زمان تحویل اعلام‌شده به مشتری در زمان پذیرش",
        "survey.promised_delivery_hint": "برای محاسبه نرخ تحویل به‌موقع و میزان تأخیر استفاده می‌شود؛ اگر ثبت نشود، این تحلیل صرفاً برای این تماس در دسترس نخواهد بود.",
        "survey.free_text_placeholder": "در صورت وجود، نظر مشتری را عیناً یادداشت کنید...",
        "survey.step_prev": "مرحله قبل",
        "survey.step_next": "مرحله بعد",
        "survey.step_submit": "ثبت پرسش‌نامه",
        "survey.official_questions": "پرسش‌های رسمی شرکت (Q1 - Q18)",
        "survey.validation.answer_required": "لطفاً پیش از ادامه، پاسخ این سؤال را ثبت کنید.",
        "survey.validation.answer_required_submit": "لطفاً پیش از ثبت نهایی، پاسخ این سؤال را ثبت کنید.",
        "survey.detail_title": "جزئیات تماس",
        "survey.recorded_by": "ثبت‌شده توسط {name}",
        "survey.back_to_customer": "بازگشت به مشتری",
        "survey.duplicate_notice": "برای این مشتری، در همین تاریخ پیش‌تر یک پرسش‌نامه ثبت شده بود؛ رکورد جدید ایجاد نشد و پرسش‌نامه موجود نمایش داده می‌شود.",
        "survey.official_answers": "پاسخ‌های رسمی",
        "survey.col_code": "کد",
        "survey.col_question": "سؤال",
        "survey.col_answer": "پاسخ",
        "survey.internal_data": "داده‌های داخلی نمایندگی (پیگیری نمره پایین)",
        "survey.main_reason": "علت اصلی نارضایتی",
        "survey.actionable": "قابل اقدام",
        "survey.action_taken": "اقدام انجام‌شده",
        "survey.needs_followup": "نیاز به پیگیری",
        "survey.followup_date": "تاریخ پیگیری",
        "survey.followup_result": "نتیجه پیگیری",
        "survey.customer_explanation": "توضیح مشتری",
        "survey.edit_followup": "ویرایش پیگیری",
        "survey.low_score_no_followup": "این تماس دارای نمره پایین است اما هنوز داده داخلی پیگیری ثبت نشده.",
        "survey.complete_followup_form": "تکمیل فرم پیگیری داخلی",
        "survey.status_favorable": "مطلوب",
        "survey.status_needs_followup": "نیازمند پیگیری",
        "survey.status_low_score": "نمره پایین",

        "followup.title": "مرکز پیگیری مشتریان",
        "followup.subtitle": "پیگیری موارد نارضایتی و پیگیری‌های عقب‌افتاده",
        "followup.due_today": "پیگیری‌های امروز",
        "followup.overdue": "پیگیری‌های عقب‌افتاده",
        "followup.recently_dissatisfied": "مشتریان اخیراً ناراضی",
        "followup.resolved": "حل‌شده",
        "followup.unresolved": "حل‌نشده",
        "followup.col_customer": "مشتری",
        "followup.col_issue": "مسئله",
        "followup.col_initial_score": "نمره اولیه",
        "followup.col_action_taken": "اقدام انجام‌شده",
        "followup.col_staff": "کارشناس رسیدگی",
        "followup.col_followup_date": "تاریخ پیگیری",
        "followup.col_result": "وضعیت",
        "followup.col_latest_score": "آخرین نمره",
        "followup.status_pending": "در انتظار",
        "followup.no_records": "موردی ثبت نشده است.",
        "followup.internal_data_title": "داده‌های داخلی نمایندگی — {customer}",
        "followup.internal_data_subtitle": "این بخش جدا از پرسش‌نامه رسمی است و صرفاً برای مدیریت داخلی نارضایتی استفاده می‌شود.",
        "followup.low_score_questions": "سؤالات دارای نمره پایین",
        "followup.main_reason_label": "۱. علت اصلی نارضایتی",
        "followup.explanation_label": "۲. توضیح مشتری (متن آزاد)",
        "followup.actionable_label": "۳. آیا مشکل قابل اقدام است؟",
        "followup.action_taken_label": "۴. چه اقدامی انجام شد؟",
        "followup.action_desc_label": "۵. شرح اقدام",
        "followup.needs_followup_label": "۶. آیا مشتری نیاز به پیگیری مجدد دارد؟",
        "followup.followup_date_label": "۷. تاریخ پیگیری",
        "followup.followup_score_label": "۹. نمره رضایت پس از پیگیری (اختیاری، ۰ تا ۱۰)",
        "followup.followup_result_label": "۸. نتیجه پیگیری",
        "followup.result_not_set": "هنوز مشخص نیست",
        "followup.select_option": "انتخاب کنید",
        "followup.submit": "ثبت داده داخلی",
        "followup.create_action": "ایجاد اقدام اصلاحی",
        "followup.select_reason": "انتخاب کنید",
        "prefill.action_title": "رفع نارضایتی {name}",
        "prefill.survey_problem": "مشتری در نظرسنجی رسمی مورخ {date} نارضایتی ثبت کرد.",
        "prefill.contact_problem": "مشتری در تماس رضایت‌سنجی پس از تحویل خودرو (پذیرش {admission}) نارضایتی اعلام کرد.",
        "prefill.evidence_stated_reason": "علت اعلام‌شده: {reason}.",
        "prefill.evidence_stated_reason_call": "علت اعلام‌شده در تماس: {reason}.",
        "prefill.unknown_reason": "نامشخص",

        "actions.title": "مرکز اقدامات اصلاحی",
        "actions.subtitle": "هر اقدام باید به داده واقعی متصل باشد: مسئله، شواهد، علت ریشه‌ای، اقدام، مسئول، مهلت و KPI.",
        "actions.new": "+ اقدام جدید",
        "actions.suggestions": "پیشنهادهای مبتنی بر داده",
        "actions.suggestions_hint": "بر اساس پایین‌ترین شاخص‌های رسمی و علل نارضایتی ثبت‌شده تولید شده‌اند.",
        "actions.problem": "مسئله",
        "actions.evidence": "شواهد",
        "actions.root_cause": "علت ریشه‌ای",
        "actions.suggested_owner": "مسئول پیشنهادی",
        "actions.suggested_deadline": "مهلت پیشنهادی",
        "actions.convert_to_action": "تبدیل به اقدام اصلاحی",
        "actions.all_statuses": "همه وضعیت‌ها",
        "actions.col_owner": "مسئول",
        "actions.col_deadline": "مهلت",
        "actions.col_kpi": "KPI",
        "actions.baseline_to_current": "پایه: {baseline} ← فعلی: {current} (هدف: {target})",
        "actions.result": "نتیجه",
        "actions.target_achieved": "هدف محقق شد",
        "actions.no_actions_yet": "هنوز اقدام اصلاحی ثبت نشده است.",
        "actions.detail_and_measure": "جزئیات و ثبت اندازه‌گیری",
        "actions.new_title": "ثبت اقدام اصلاحی",
        "actions.new_subtitle": "هر فیلد باید به داده واقعی متصل باشد، نه توصیه کلی.",
        "actions.form_title": "عنوان",
        "actions.form_problem": "مسئله (Problem)",
        "actions.form_evidence": "شواهد (Evidence)",
        "actions.form_root_cause": "علت ریشه‌ای (Root Cause)",
        "actions.form_action": "اقدام پیشنهادی (Action)",
        "actions.action_label": "اقدام",
        "actions.form_owner": "مسئول اجرا (Owner)",
        "actions.form_deadline": "مهلت انجام (Deadline)",
        "actions.form_kpi": "شاخص پایش (KPI)",
        "actions.form_baseline": "مقدار پایه",
        "actions.form_target": "مقدار هدف",
        "actions.submit": "ثبت اقدام",
        "actions.created_at": "ایجادشده در {date}",
        "actions.measurement": "پایش KPI: {kpi}",
        "actions.baseline": "پایه",
        "actions.latest_measurement": "آخرین اندازه‌گیری",
        "actions.target": "هدف",
        "actions.change_vs_baseline": "تغییر نسبت به پایه:",
        "actions.target_not_achieved": "هدف هنوز محقق نشده",
        "actions.measure_date": "تاریخ",
        "actions.measure_value": "مقدار",
        "actions.measure_note": "یادداشت",
        "actions.record_measurement": "ثبت اندازه‌گیری جدید",
        "actions.history_date": "تاریخ",
        "actions.history_value": "مقدار",
        "actions.history_note": "یادداشت",
        "actions.suggestion_reason": "اقدام پیشنهادی: {action} | مسئول: {owner}",

        "contact.title": "مرکز تماس رضایت‌سنجی مشتریان",
        "contact.subtitle": "تماس فعالانه با مشتریانی که خودرویشان اخیراً تحویل داده شده — جدا از مرکز پیگیری شکایات",
        "contact.import_alt": "+ ورود گزارش ALT",
        "contact.all_statuses": "همه وضعیت‌ها",
        "contact.col_customer": "مشتری",
        "contact.col_phone": "تلفن",
        "contact.col_admission": "شماره پذیرش",
        "contact.col_invoice": "شماره فاکتور",
        "contact.col_admission_date": "تاریخ پذیرش",
        "contact.col_delivery_date": "تاریخ تحویل/تکمیل",
        "contact.col_call_status": "وضعیت تماس",
        "contact.col_attempts": "تعداد تلاش",
        "contact.no_records": "موردی در صف تماس شما وجود ندارد.",
        "contact.unknown_phone": "شماره تماس نامشخص",
        "contact.back_to_queue": "بازگشت به صف تماس",
        "contact.admission_info": "اطلاعات پذیرش (ALT)",
        "contact.customer_name": "نام مشتری",
        "contact.vehicle": "خودرو",
        "contact.admission_no": "شماره پذیرش",
        "contact.invoice_no": "شماره فاکتور",
        "contact.admission_date": "تاریخ پذیرش",
        "contact.delivery_date": "تاریخ تحویل/تکمیل",
        "contact.vin": "شماره شاسی (VIN)",
        "contact.national_code": "کد ملی",
        "contact.cash_noncash": "نقدی / غیرنقدی",
        "contact.deposit_discount": "بیعانه / تخفیف",
        "contact.call_status": "وضعیت تماس",
        "contact.current_status": "وضعیت فعلی",
        "contact.attempts": "تعداد تلاش",
        "contact.assigned_staff": "کارشناس مسئول",
        "contact.last_call": "آخرین تماس",
        "contact.last_call_by": "توسط {name}",
        "contact.saved_answers": "پاسخ‌های ثبت‌شده (آخرین تماس)",
        "contact.needs_followup_short": "نیاز به پیگیری",
        "contact.followup_explanation": "توضیح پیگیری",
        "contact.assign": "تخصیص",
        "contact.manual_status_update": "به‌روزرسانی دستی وضعیت",
        "contact.internal_followup_case": "پرونده پیگیری داخلی",
        "contact.view_edit_followup": "مشاهده/ویرایش پیگیری داخلی",
        "contact.record_call_result": "ثبت نتیجه تماس (سوالات ۱ تا ۷ پرسش‌نامه رسمی)",
        "contact.record_call_result_hint": "سوالات ۱ تا ۷ عیناً همان پرسش‌های رسمی شرکت هستند؛ پاسخ‌ها به‌صورت جداگانه (source=\"daily_contact\") ثبت می‌شوند و هرگز وارد گزارش‌های رسمی CSI/CSAT نمی‌شوند.",
        "contact.call_result": "نتیجه تماس",
        "contact.result_satisfied": "مشتری راضی است",
        "contact.result_problem_solved": "مشکل برطرف شد",
        "contact.result_needs_followup": "نیازمند پیگیری",
        "contact.result_dissatisfied": "مشتری ناراضی است",
        "contact.result_no_answer": "پاسخ نداد",
        "contact.needs_followup_question": "آیا موضوعی وجود دارد که نیاز به پیگیری داشته باشد؟",
        "contact.needs_followup_hint": "این پرسش عملیاتی و مجزا از پرسش‌نامه رسمی است.",
        "contact.short_explanation": "توضیح کوتاه",
        "contact.dissatisfaction_reason": "علت اصلی نارضایتی",
        "contact.dissatisfaction_explanation": "توضیح نارضایتی مشتری",
        "contact.dissatisfaction_auto_note": "این علت و توضیح به‌صورت خودکار وارد پرونده پیگیری داخلی می‌شود.",
        "contact.submit_result": "ثبت نتیجه تماس",
        "contact.forbidden_title": "عدم دسترسی",
        "contact.forbidden_text": "این پرونده تماس به کارشناس دیگری تخصیص داده شده و شما اجازه مشاهده آن را ندارید.",

        "comparison.title": "مقایسه نتایج نمایندگی با نتایج رسمی شرکت",
        "comparison.subtitle": "مقایسه ماهانه شاخص کلی و شاخص‌های تفکیکی{month}",
        "comparison.subtitle_month": " — ماه {month}",
        "comparison.record_result": "+ ثبت نتیجه ماهانه شرکت",
        "comparison.no_result": "برای این ماه هنوز نتیجه رسمی شرکت ثبت نشده است.",
        "comparison.col_indicator": "شاخص",
        "comparison.col_company": "شرکت",
        "comparison.col_dealership": "نمایندگی",
        "comparison.col_diff": "اختلاف",
        "comparison.largest_negative_gaps": "بزرگ‌ترین شکاف‌های منفی (نمایندگی ضعیف‌تر)",
        "comparison.largest_positive_gaps": "نقاط قوت نسبت به شرکت",
        "comparison.no_data": "داده‌ای موجود نیست.",
        "comparison.no_positive_gaps": "در این ماه نمایندگی در هیچ شاخصی از شرکت بهتر عمل نکرده است.",
        "comparison.csi_trend": "روند مقایسه‌ای CSI در طول زمان",
        "comparison.chart_company": "شرکت",
        "comparison.chart_dealership": "نمایندگی",
        "comparison.form_title": "ثبت نتیجه رسمی ماهانه شرکت",
        "comparison.form_subtitle": "این اطلاعات هرگز به‌صورت خودکار تغییر داده نمی‌شوند و مبنای مقایسه قرار می‌گیرند.",
        "comparison.jalali_year": "سال شمسی",
        "comparison.jalali_month": "ماه شمسی",
        "comparison.jalali_month_hint": "چون هر ماه شمسی بین دو ماه میلادی مشترک است، ماه انتخابی به ماه میلادی‌ای تبدیل می‌شود که بیشتر روزهای آن ماه شمسی را در بر دارد و همان ماه برای مقایسه با تماس‌های نمایندگی استفاده خواهد شد.",
        "comparison.company_csi": "CSI کلی شرکت",
        "comparison.company_csat": "CSAT کلی شرکت (%)",
        "comparison.per_question": "امتیاز شرکت به تفکیک سؤال (اختیاری)",
        "comparison.submit": "ثبت",

        "reports.title": "گزارش ماهانه مدیریت — ماه {month}",
        "reports.subtitle": "خلاصه‌ای قابل‌فهم برای مدیریت نمایندگی، بدون نیاز به دانش فنی",
        "reports.apply": "اعمال",
        "reports.section1": "۱ تا ۳. رضایت کلی، CSI و CSAT",
        "reports.section4": "۴. مقایسه با نتیجه رسمی شرکت",
        "reports.section4_empty": "نتیجه رسمی شرکت برای این ماه ثبت نشده است.",
        "reports.section5": "۵. بزرگ‌ترین شکاف‌های منفی",
        "reports.section5_empty": "داده مقایسه‌ای موجود نیست.",
        "reports.section6": "۶. مهم‌ترین شکایات",
        "reports.section6_empty": "موردی ثبت نشده.",
        "reports.section7": "۷. علل ریشه‌ای (پایین‌ترین شاخص‌های رسمی)",
        "reports.section7_empty": "داده‌ای موجود نیست.",
        "reports.cases_count": "{count} مورد",
        "reports.avg_responses": "میانگین {avg} (تعداد پاسخ {n})",
        "reports.section8": "۸. اقدامات اصلاحی باز",
        "reports.col_title": "عنوان",
        "reports.section8_empty": "اقدام بازی وجود ندارد.",
        "reports.section9": "۹. نتیجه اقدامات تکمیل‌شده",
        "reports.col_baseline": "پایه",
        "reports.col_current": "فعلی",
        "reports.col_target": "هدف",
        "reports.col_result": "نتیجه",
        "reports.section9_empty": "اقدام تکمیل‌شده‌ای وجود ندارد.",
        "reports.result_achieved": "هدف محقق شد",
        "reports.result_partial": "بهبود جزئی",
        "reports.result_none": "بدون بهبود",
        "reports.section10": "۱۰. موارد حل‌نشده",
        "reports.col_reason": "علت",
        "reports.section10_empty": "مورد حل‌نشده‌ای وجود ندارد.",
        "reports.section11": "۱۱. اقدامات پیشنهادی بعدی",
        "reports.section11_empty": "پیشنهادی موجود نیست.",
        "reports.action_line": "اقدام: {action} | مسئول: {owner} | مهلت پیشنهادی: {deadline}",
        "reports.contact_performance": "عملکرد تماس رضایت‌سنجی روزانه (مرکز تماس)",
        "reports.contact_performance_hint": "بر اساس پذیرش‌های وارد شده از گزارش ALT در این بازه — جدا از پرسش‌نامه رسمی CSI/CSAT.",
        "reports.total_imported": "کل مشتریان وارد شده از ALT",
        "reports.total_completed": "تماس‌های تکمیل‌شده",
        "reports.no_answer": "عدم پاسخ",
        "reports.satisfaction_rate": "درصد رضایت",
        "reports.dissatisfied_customers": "مشتریان ناراضی",
        "reports.followups_created": "پرونده‌های پیگیری ایجادشده",
        "reports.followup_requested_rate": "درخواست پیگیری عملیاتی",
        "reports.daily_questions_results": "نتایج سوالات ۱ تا ۷ پرسش‌نامه رسمی (تماس روزانه)",
        "reports.q1_avg": "میانگین Q1 (رضایت کلی)",
        "reports.q3_avg": "میانگین Q3 (فرآیند پذیرش)",
        "reports.q4_avg": "میانگین Q4 (زمان تعمیر)",
        "reports.q6_avg": "میانگین Q6 (کیفیت خدمات)",
        "reports.q7_pct": "Q7 (نیاز به قطعه)",
        "reports.daily_top_reasons": "مهم‌ترین علل نارضایتی (تماس روزانه)",
        "reports.view_contact_center": "مشاهده مرکز تماس رضایت‌سنجی",

        "kpi.title": "داشبورد KPI فصلی",
        "kpi.subtitle": "نمایش توصیفی و فقط‌خواندنی مقادیر خام KPI فصلی شرکت — بدون تبدیل مقیاس، درصد یا تفسیر کیفی.",
        "kpi.no_data": "هنوز هیچ رکورد KPI فصلی‌ای در سامانه ثبت نشده است.",
        "kpi.select_period": "انتخاب سال / دوره / شاخص",
        "kpi.year": "سال",
        "kpi.period": "دوره",
        "kpi.indicator": "شاخص (برای روند شاخص منتخب)",
        "kpi.no_indicator": "— بدون انتخاب —",
        "kpi.show": "نمایش",
        "kpi.select_prompt": "لطفاً سال و دوره را برای مشاهده جزئیات انتخاب کنید.",
        "kpi.no_record_found": "برای سال و دوره انتخاب‌شده رکوردی یافت نشد.",
        "kpi.quarter_summary": "خلاصه فصل",
        "kpi.overall_score": "رضایت کل",
        "kpi.rank": "رتبه",
        "kpi.sample_size": "تعداد نمونه",
        "kpi.status": "وضعیت",
        "kpi.dealership_info": "اطلاعات نمایندگی / گزارش",
        "kpi.dealership_code": "کد نمایندگی",
        "kpi.dealership_name": "نام نمایندگی",
        "kpi.warranty_code": "کد گارانتی",
        "kpi.production_site": "سایت تولید خودرو",
        "kpi.year_label": "سال",
        "kpi.period_label": "فصل",
        "kpi.categories_raw": "۱۳ شاخص KPI (مقادیر خام)",
        "kpi.col_indicator": "شاخص",
        "kpi.col_score": "امتیاز",
        "kpi.col_avg_index": "میانگین شاخص",
        "kpi.col_priority": "اولویت اقدام اصلاحی",
        "kpi.raw_scores_chart": "مقادیر خام امتیاز شاخص‌ها",
        "kpi.chart_hint": "شاخص‌هایی که مقدار «امتیاز» آن‌ها در فایل خالی بوده، در این نمودار نمایش داده نمی‌شوند (بدون تبدیل به صفر) — مقدار آن‌ها در جدول بالا به‌صورت «—» قابل مشاهده است.",
        "kpi.no_score_recorded": "برای این فصل مقدار «امتیاز» ثبت‌شده‌ای برای هیچ‌یک از شاخص‌ها وجود ندارد.",
        "kpi.quarterly_history": "تاریخچه فصلی",
        "kpi.single_quarter_hint": "فقط یک فصل واقعی در سامانه ثبت شده است — داده کافی برای رسم نمودار روند وجود ندارد.",
        "kpi.overall_trend": "روند مقدار خام رضایت کل",
        "kpi.need_two_quarters": "برای رسم روند رضایت کل به حداقل ۲ فصل واقعی نیاز است.",
        "kpi.overall_trend_hint": "این نمودار صرفاً مقدار خام ثبت‌شده «رضایت کل» را در طول زمان نشان می‌دهد و به معنای بهبود یا افت عملکرد نیست.",
        "kpi.no_overall_value": "مقدار «رضایت کل» برای فصل‌های موجود ثبت نشده است.",
        "kpi.selected_indicator_trend": "روند مقدار خام شاخص منتخب",
        "kpi.need_two_quarters_indicator": "برای رسم روند شاخص به حداقل ۲ فصل واقعی نیاز است.",
        "kpi.select_indicator_prompt": "یک شاخص را از فیلتر بالا انتخاب کنید تا روند مقدار خام آن نمایش داده شود.",
        "kpi.insufficient_data_indicator": "داده کافی (حداقل ۲ مقدار غیرخالی) برای رسم روند شاخص «{label}» وجود ندارد.",
        "kpi.indicator_trend_hint": "این نمودار صرفاً مقدار خام «امتیاز» شاخص «{label}» را در طول زمان نشان می‌دهد و جهت تغییر را تفسیر نمی‌کند.",
        "kpi.chart_score_label": "مقدار خام امتیاز",

        "analysis.title": "تحلیل رضایت و KPI",
        "analysis.subtitle": "تحلیل ترکیبی و شواهد-محور از KPI فصلی، نظرسنجی رسمی و مرکز تماس رضایت‌سنجی (ALT) — صرفاً توصیفی و فقط‌خواندنی.",
        "analysis.no_data": "هیچ رکورد KPI فصلی‌ای ثبت نشده است؛ این تحلیل نیازمند حداقل یک دوره واقعی KPI است.",
        "analysis.select_period": "انتخاب سال / دوره",
        "analysis.show": "نمایش تحلیل",
        "analysis.select_prompt": "لطفاً سال و دوره را برای مشاهده تحلیل انتخاب کنید.",
        "analysis.management_summary": "خلاصه مدیریتی",
        "analysis.based_on_data": "بر اساس داده‌های واقعی ثبت‌شده برای {quarter} {year} (نمایندگی {code}).",
        "analysis.issues_identified": "مسائل شناسایی‌شده:",
        "analysis.multi_source_issues": "مسائل با شواهد چندمنبعی:",
        "analysis.needs_review": "نیازمند بررسی (بدون اقدام باز فعلی):",
        "analysis.has_open_action": "دارای اقدام اصلاحی باز:",
        "analysis.owner_label": "مسئول: {owner}",
        "analysis.review_hint": "مسئول و مهلت هر اقدام پیشنهادی در بخش «اقدام اصلاحی پیشنهادی» هر مسئله آمده و بازبینی نتیجه در دوره گزارش‌دهی بعدی (فصل بعد) توصیه می‌شود.",
        "analysis.kpi_trend": "تحلیل روند KPI فصلی (مقادیر خام)",
        "analysis.compared_to": "مقایسه با آخرین دوره واقعی موجود: {quarter} {year}.",
        "analysis.overall_prev_curr": "رضایت کل — قبلی ← فعلی",
        "analysis.rank_prev_curr": "رتبه — قبلی ← فعلی",
        "analysis.sample_prev_curr": "تعداد نمونه — قبلی ← فعلی",
        "analysis.raw_change": "تغییر خام: {delta}",
        "analysis.details_13": "مقایسه خام ۱۳ شاخص KPI با دوره قبل (امتیاز / میانگین شاخص / اولویت اقدام اصلاحی)",
        "analysis.col_indicator": "شاخص",
        "analysis.col_score_change": "امتیاز: قبلی ← فعلی (تغییر)",
        "analysis.col_avg_change": "میانگین شاخص: قبلی ← فعلی (تغییر)",
        "analysis.col_priority_change": "اولویت: قبلی ← فعلی (تغییر)",
        "analysis.unmapped_hint": "شاخص‌های زیر معادل شناسایی‌شده‌ای در نظرسنجی/دلایل نارضایتی ندارند و صرفاً در داشبورد KPI فصلی قابل مشاهده‌اند: {labels}.",
        "analysis.source_comparison": "مقایسه منابع — مرکز تماس رضایت‌سنجی (ALT) در همین بازه",
        "analysis.no_contact_data": "داده کافی موجود نیست — هیچ رکورد ALT/مرکز تماسی برای این بازه ثبت نشده است.",
        "analysis.imported_admissions": "پذیرش‌های وارد شده",
        "analysis.calls_completed": "تماس‌های انجام‌شده",
        "analysis.dissatisfaction_cases": "موارد نارضایتی",
        "analysis.satisfaction_pct_answered": "درصد رضایت (از پاسخ‌داده‌شده‌ها)",
        "analysis.issues_identified_title": "مسائل شناسایی‌شده",
        "analysis.issues_hint": "یک موضوع فقط زمانی در این فهرست می‌آید که حداقل یک شکایت واقعی ثبت‌شده (نظرسنجی یا مرکز تماس) در همین بازه برای آن وجود داشته باشد؛ ترتیب نمایش صرفاً بر اساس شواهد قابل مشاهده زیر است، نه یک امتیاز پنهان.",
        "analysis.no_issues": "در این بازه، بر اساس شکایات ثبت‌شده در نظرسنجی یا مرکز تماس، مسئله‌ای شناسایی نشد.",
        "analysis.topic_label": "موضوع: {reason}",
        "analysis.multi_source_badge": "شواهد از چند منبع موجود است",
        "analysis.single_source_badge": "شواهد فقط از یک منبع موجود است",
        "analysis.open_action_badge": "اقدام اصلاحی باز موجود است",
        "analysis.why_shown": "چرا این مسئله نمایش داده شد:",
        "analysis.direct_evidence": "شاهد مستقیم (direct_evidence):",
        "analysis.supporting_evidence": "شاهد پشتیبان (supporting_evidence):",
        "analysis.historical_evidence": "شاهد تاریخی (historical_evidence):",
        "analysis.hypothesis": "فرضیه قابل بررسی (hypothesis):",
        "analysis.limitation": "محدودیت:",
        "analysis.action_tracking": "پیگیری اقدام اصلاحی:",
        "analysis.existing_action_status": "— وضعیت: {status} — مسئول: {owner}",
        "analysis.recommended_action": "اقدام اصلاحی پیشنهادی (recommended_action):",
        "analysis.recommended_owner": "— مسئول پیشنهادی: {owner}",
        "analysis.convert_button": "تبدیل به اقدام اصلاحی پیشنهادی",
        "analysis.kpi_priority_note": "اولویت اقدام اصلاحی ثبت‌شده در KPI فصلی برای این شاخص: {priority} (جهت این عدد در این پروژه مستند نیست).",

        "admin.title": "مدیریت کاربران",
        "admin.subtitle": "مدیران دسترسی کامل دارند؛ کارشناسان تماس فقط به ثبت تماس و پیگیری دسترسی دارند.",
        "admin.current_users": "کاربران فعلی",
        "admin.col_username": "نام کاربری",
        "admin.col_name": "نام",
        "admin.col_role": "نقش",
        "admin.deactivate": "غیرفعال کردن",
        "admin.activate": "فعال کردن",
        "admin.active": "فعال",
        "admin.inactive": "غیرفعال",
        "admin.add_user": "افزودن کاربر جدید",
        "admin.password": "رمز عبور",
        "admin.role": "نقش",

        "import.title_excel": "ورود اطلاعات اکسل",
        "import.title_alt": "ورود گزارش ALT",
        "import.title_kpi": "ورود KPI فصلی شرکت",
        "import.upload": "بارگذاری و پیش‌نمایش",
        "import.confirm": "تأیید نهایی و ثبت در سامانه",
        "import.excel_upload_h1": "ورود نتایج رسمی شرکت از اکسل",
        "import.excel_upload_p": "فایل اکسل شرکت را بارگذاری کنید تا پیش‌نمایش و اعتبارسنجی نمایش داده شود.",
        "import.excel_file_label": "فایل اکسل (xlsx)",
        "import.excel_upload_hint": "داده وارد شده با برچسب «ورود از اکسل شرکت» ذخیره شده و هرگز جایگزین داده‌های تماس مستقیم نمی‌شود.",
        "import.excel_preview_title": "پیش‌نمایش ورود اطلاعات",
        "import.excel_preview_h1": "پیش‌نمایش و نگاشت ستون‌ها",
        "import.excel_preview_p": "ستون‌های فایل اکسل را به فیلدهای سامانه نگاشت کنید و اعتبارسنجی را بررسی نمایید.",
        "import.excel_result_title": "نتیجه ورود اطلاعات",
        "import.excel_result_h1": "نتایج شرکت با موفقیت وارد شد",
        "import.excel_result_p": "داده‌های خام ثبت شدند و نتیجه رسمی ماهانه شرکت از آن‌ها محاسبه شد.",
        "import.apply_result_title": "تصمیم درباره نتیجه ماه",
        "import.alt_upload_h1": "ورود گزارش روزانه ALT",
        "import.alt_upload_p": "فایل پذیرش‌های تکمیل‌شده (تحویل‌شده) شرکت را بارگذاری کنید تا صف تماس رضایت‌سنجی به‌روزرسانی شود.",
        "import.alt_file_label": "فایل اکسل ALT (xlsx)",
        "import.alt_upload_hint": "شماره پذیرش، شناسه یکتای هر ردیف است؛ ردیف‌هایی که قبلاً وارد شده‌اند به‌عنوان تکراری نادیده گرفته می‌شوند و هرگز دوباره وارد نمی‌شوند.",
        "import.alt_preview_title": "پیش‌نمایش ورود ALT",
        "import.alt_preview_h1": "پیش‌نمایش و نگاشت ستون‌ها — گزارش ALT",
        "import.alt_preview_p": "ستون‌های فایل را به فیلدهای سامانه نگاشت کنید و اعتبارسنجی را بررسی نمایید.",
        "import.alt_result_title": "نتیجه ورود ALT",
        "import.alt_result_h1": "ورود گزارش ALT با موفقیت انجام شد",
        "import.kpi_upload_h1": "ورود KPI فصلی شرکت",
        "import.kpi_upload_p": "فایل اکسل KPI فصلی نمایندگی (منتشرشده توسط شرکت) را بارگذاری کنید تا اعتبارسنجی و پیش‌نمایش نمایش داده شود.",
        "import.kpi_file_label": "فایل اکسل KPI فصلی (xlsx)",
        "import.kpi_upload_button": "بارگذاری و اعتبارسنجی",
        "import.kpi_upload_hint": "این ورود اطلاعات کاملاً مجزا از ورود اطلاعات مشتریان و گزارش ALT است و هیچ رکورد مشتری یا نظرسنجی ایجاد نمی‌کند. مقادیر KPI دقیقاً همان‌طور که در فایل شرکت آمده‌اند ذخیره می‌شوند، بدون هیچ تبدیل مقیاس.",
        "import.kpi_sample_title": "امتحان با داده نمونه",
        "import.kpi_sample_hint": "تازه‌کار هستید؟ فایل نمونه مصنوعی زیر را دانلود کنید، سپس آن را با فرم زیر بارگذاری نمایید تا کل فرایند را ببینید: اعتبارسنجی، پیش‌نمایش و تأیید صریح پیش از ذخیره‌سازی.",
        "import.kpi_sample_download": "دانلود نمونه فایل اکسل KPI",
        "import.kpi_preview_title": "پیش‌نمایش ورود KPI فصلی",
        "import.kpi_preview_h1": "پیش‌نمایش و اعتبارسنجی KPI فصلی",
        "import.kpi_preview_p": "نتیجه اعتبارسنجی فایل را بررسی کنید. تا زمانی که «تأیید و ثبت اطلاعات» را نزنید، هیچ داده‌ای در سامانه ذخیره نمی‌شود.",
        "import.kpi_result_title": "نتیجه ورود KPI فصلی",
        "import.kpi_result_h1": "ورود KPI فصلی شرکت با موفقیت ثبت شد",
        "import.kpi_result_p": "اطلاعات دقیقاً مطابق فایل بارگذاری‌شده در جدول KPI فصلی ذخیره شد.",

        "error.not_found_survey": "نظرسنجی یافت نشد",
        "error.not_found_action": "اقدام اصلاحی یافت نشد",
        "error.forbidden_admin": "دسترسی محدود به مدیر سیستم است",
    },
}


def pick(lang: str, fa: str, en: str) -> str:
    """Shared presentation-only language branch for one-off generated
    sentences (corrective_actions.py / cross_source_analysis.py) that don't
    fit the static UI dictionary above — never used to decide any
    evidence/threshold/business-rule logic, only which sentence is returned."""
    return en if resolve_language(lang) == "en" else fa


def t(key: str, lang: str = DEFAULT_LANGUAGE, **kwargs) -> str:
    """Looks up `key` in the resolved language, falling back to English, then
    to the raw key itself — a missing translation must never crash a page."""
    lang = resolve_language(lang)
    text = UI.get(lang, {}).get(key)
    if text is None:
        text = UI[DEFAULT_LANGUAGE].get(key, key)
    if kwargs:
        try:
            return text.format(**kwargs)
        except (KeyError, IndexError):
            return text
    return text


# ---------------------------------------------------------------------------
# Enumerated business-rule display labels. Each map is keyed by the EXACT
# Persian string that is actually stored in the database and compared in
# business logic (question_bank.py / actions_router.py) — these dicts are
# used only to choose what to render; nothing here is ever written back to
# the database or used in a comparison.
# ---------------------------------------------------------------------------
REASON_LABELS_EN = {
    "پذیرش": "Admission Process",
    "تأخیر در تعمیر": "Repair Delay",
    "کیفیت خدمات": "Service Quality",
    "تأمین قطعه": "Parts Supply",
    "هزینه": "Cost",
    "امکانات رفاهی": "Facilities",
    "توضیحات ناکافی": "Insufficient Explanation",
    "رفتار پرسنل": "Staff Behavior",
    "پیگیری پس از ترخیص": "Post-Delivery Follow-up",
    "دسترسی": "Accessibility",
    "سختی فرآیند": "Process Difficulty",
    "سایر": "Other",
}

CORRECTIVE_ACTION_STATUS_LABELS_EN = {
    "در حال بررسی": "Under Review",
    "در حال اجرا": "In Progress",
    "تکمیل شده": "Completed",
    "لغو شده": "Cancelled",
}

FOLLOWUP_RESULT_LABELS_EN = {
    "حل شد": "Resolved",
    "تا حدی حل شد": "Partially Resolved",
    "حل نشد": "Not Resolved",
    "مشتری پاسخ نداد": "Customer Did Not Respond",
    "نیازمند اقدام بیشتر": "Needs Further Action",
}

CONTACT_STATUS_LABELS_EN = {
    "در انتظار تماس": "Pending Contact",
    "تماس انجام شد": "Call Completed",
    "مشتری راضی": "Customer Satisfied",
    "مشتری ناراضی": "Customer Dissatisfied",
    "نیازمند پیگیری": "Needs Follow-up",
    "عدم پاسخ": "No Answer",
}

ACTION_TYPE_LABELS_EN = {
    "تماس مدیر": "Manager Call",
    "تماس مسئول مربوطه": "Relevant Supervisor Call",
    "بررسی خودرو": "Vehicle Inspection",
    "تأمین قطعه": "Parts Supply",
    "اصلاح فرآیند": "Process Correction",
    "اصلاح هزینه": "Cost Correction",
    "آموزش پرسنل": "Staff Training",
    "توضیح مجدد به مشتری": "Re-explanation to Customer",
    "پیگیری مجدد": "Follow-up Again",
    "ارجاع به واحد مربوطه": "Referral to Relevant Department",
    "سایر": "Other",
}

GENDER_LABELS_EN = {"مرد": "Male", "زن": "Female", "نامشخص": "Unknown"}

EDUCATION_LABELS_EN = {
    "زیر دیپلم": "Below Diploma",
    "دیپلم": "Diploma",
    "کاردانی": "Associate Degree",
    "کارشناسی": "Bachelor's Degree",
    "کارشناسی ارشد و بالاتر": "Master's Degree or Higher",
    "نامشخص": "Unknown",
}

QUARTER_LABELS_EN = {
    "سه ماهه اول": "Q1",
    "سه ماهه دوم": "Q2",
    "سه ماهه سوم": "Q3",
    "سه ماهه چهارم": "Q4",
}

# Keyed by the EXACT Persian strings stored in question_bank.REASON_OWNER_MAP
# (and by the module's own "مدیریت نمایندگی" fallback default) — display-only,
# like every other map in this section. REASON_OWNER_MAP itself is never
# translated or modified; callers must keep looking it up by the canonical
# (always-Persian) reason key and pass the raw value returned from it through
# owner_label() only at the point of display.
OWNER_LABELS_EN = {
    "واحد پذیرش": "Admission Department",
    "واحد فنی / برنامه‌ریزی تعمیرگاه": "Technical / Service Scheduling Department",
    "واحد فنی": "Technical Department",
    "واحد قطعات (انبار)": "Parts Department (Warehouse)",
    "واحد مالی / صندوق": "Finance / Cashier Department",
    "واحد خدمات مشتریان": "Customer Services Department",
    "واحد پذیرش / مشاور خدمات": "Admission Department / Service Advisor",
    "مدیریت منابع انسانی / سرپرست تعمیرگاه": "HR Management / Workshop Supervisor",
    "واحد ارتباط با مشتری (CRM)": "Customer Relations Department (CRM)",
    "مدیریت نمایندگی": "Dealership Management",
    "مدیریت فرآیندها": "Process Management Department",
}

# Keyed by the exact Persian description string baked into each
# analytics.CORRELATION_PAIRS tuple — display-only, same pattern as above.
# analytics.py's CORRELATION_PAIRS is never translated/modified.
CORRELATION_DESCRIPTION_LABELS_EN = {
    "تأخیر در تعمیر → رضایت کلی": "Repair Delay → Overall Satisfaction",
    "تأمین قطعه → رضایت از زمان تعمیر": "Parts Supply → Repair-Time Satisfaction",
    "رفتار پرسنل → تمایل به معرفی": "Staff Behavior → Willingness to Recommend",
    "سهولت فرآیند → رضایت کلی": "Process Ease → Overall Satisfaction",
}


def _label(mapping: dict, value: str | None, lang: str) -> str | None:
    if value is None:
        return None
    if resolve_language(lang) == "en":
        return mapping.get(value, value)
    return value


def reason_label(value: str | None, lang: str = DEFAULT_LANGUAGE) -> str | None:
    return _label(REASON_LABELS_EN, value, lang)


def status_label(value: str | None, lang: str = DEFAULT_LANGUAGE) -> str | None:
    return _label(CORRECTIVE_ACTION_STATUS_LABELS_EN, value, lang)


def followup_result_label(value: str | None, lang: str = DEFAULT_LANGUAGE) -> str | None:
    return _label(FOLLOWUP_RESULT_LABELS_EN, value, lang)


def contact_status_label(value: str | None, lang: str = DEFAULT_LANGUAGE) -> str | None:
    return _label(CONTACT_STATUS_LABELS_EN, value, lang)


def action_type_label(value: str | None, lang: str = DEFAULT_LANGUAGE) -> str | None:
    return _label(ACTION_TYPE_LABELS_EN, value, lang)


def gender_label(value: str | None, lang: str = DEFAULT_LANGUAGE) -> str | None:
    return _label(GENDER_LABELS_EN, value, lang)


def education_label(value: str | None, lang: str = DEFAULT_LANGUAGE) -> str | None:
    return _label(EDUCATION_LABELS_EN, value, lang)


def quarter_label(value: str | None, lang: str = DEFAULT_LANGUAGE) -> str | None:
    return _label(QUARTER_LABELS_EN, value, lang)


def owner_label(value: str | None, lang: str = DEFAULT_LANGUAGE) -> str | None:
    """Display-only translation of a canonical owner value (e.g. from
    question_bank.REASON_OWNER_MAP or a persisted CorrectiveAction.owner).
    Never changes what gets looked up or stored — see OWNER_LABELS_EN."""
    return _label(OWNER_LABELS_EN, value, lang)


def correlation_description_label(value: str | None, lang: str = DEFAULT_LANGUAGE) -> str | None:
    return _label(CORRELATION_DESCRIPTION_LABELS_EN, value, lang)


def yes_no(value: bool | None, lang: str = DEFAULT_LANGUAGE) -> str:
    if value is None:
        return "-"
    if value:
        return "Yes" if resolve_language(lang) == "en" else "بله"
    return "No" if resolve_language(lang) == "en" else "خیر"


# ---------------------------------------------------------------------------
# Official question bank — display text only. OFFICIAL_QUESTIONS itself
# (code, order, qtype, conditional_on, include_in_csi) is never touched here.
# ---------------------------------------------------------------------------
QUESTION_TEXT_EN = {
    "Q1": "Overall, how satisfied are you with the after-sales service provided by the dealership on your visit on ......?",
    "Q2": "What was the reason for your visit to the dealership on this date?",
    "Q3": "How satisfied are you with the vehicle admission process (time and manner of admission) at the dealership?",
    "Q4": "How satisfied are you with the repair time matching the time announced at admission?",
    "Q5": "When was your vehicle delivered to you on this visit?",
    "Q6": "How satisfied are you with the quality of service provided (e.g. repairs and servicing) matching what was requested at admission?",
    "Q7": "Did your vehicle repair require consumable or non-consumable parts?",
    "Q8": "How satisfied are you with the dealership's actions and follow-up regarding parts supply?",
    "Q9": "Did you pay any cost for the service provided on this visit?",
    "Q9b": "Type of cost paid:",
    "Q10": "How satisfied are you with the cost paid (parts and labor) relative to the service performed?",
    "Q11": "How satisfied are you with the facilities provided at the dealership?",
    "Q12": "How satisfied are you with the explanations given about the work performed on your vehicle?",
    "Q13": "How satisfied are you with the behavior and conduct of the repair shop staff?",
    "Q14": "How satisfied are you with the dealership's follow-up (via call, SMS, app, etc.) regarding service quality after delivery?",
    "Q15": "How satisfied are you with the ease of access to this company's dealerships?",
    "Q16": "Given the service this dealership has provided you so far, how likely are you to recommend this dealership to others?",
    "Q17": "How easy was the process of receiving after-sales service for you?",
    "Q18": "Comments and suggestions:",
}

QUESTION_SHORT_LABEL_EN = {
    "Q1": "Overall Satisfaction",
    "Q2": "Reason for Visit",
    "Q3": "Admission Process",
    "Q4": "Repair Time",
    "Q5": "Delivery Time",
    "Q6": "Service Quality",
    "Q7": "Parts Needed",
    "Q8": "Parts Supply",
    "Q9": "Cost Paid",
    "Q9b": "Cost Type",
    "Q10": "Satisfaction with Cost",
    "Q11": "Facilities",
    "Q12": "Explanation Quality",
    "Q13": "Staff Behavior",
    "Q14": "Post-Delivery Follow-up",
    "Q15": "Ease of Access",
    "Q16": "Likelihood to Recommend",
    "Q17": "Process Ease",
    "Q18": "Comments and Suggestions",
}

QUESTION_INTERPRETATION_EN = {
    "Q1": "0 = least satisfied, 10 = fully satisfied",
    "Q2": "Did you visit the dealership on ... for servicing, a technical issue, bodywork/painting, or something else?",
    "Q3": "How long it took for the vehicle to be admitted, issues logged, and the vehicle taken from the customer.",
    "Q4": "Speed of the work relative to its volume, and whether the vehicle was delivered per the time announced at admission.",
    "Q6": "This question measures the quality of the work performed; only consider parts quality if the customer explicitly mentions it.",
    "Q8": "Only calculate/analyze for customers who genuinely needed parts.",
    "Q10": "Only calculate/analyze for customers who paid a cost.",
    "Q12": "Did the dealership explain the work performed and/or replaced parts?",
}

QUESTION_OPTION_LABELS_EN = {
    "سرویس دوره‌ای": "Scheduled Maintenance",
    "ایراد فنی": "Technical Issue",
    "صافکاری و نقاشی": "Bodywork & Painting",
    "سایر": "Other",
    "قطعه": "Parts",
    "اجرت": "Labor",
    "قطعه و اجرت": "Parts & Labor",
}


def question_text(code: str, lang: str = DEFAULT_LANGUAGE) -> str:
    q = qb.QUESTION_BY_CODE.get(code)
    base = q.text if q else code
    if resolve_language(lang) == "en":
        return QUESTION_TEXT_EN.get(code, base)
    return base


def question_short_label(code: str, lang: str = DEFAULT_LANGUAGE) -> str:
    q = qb.QUESTION_BY_CODE.get(code)
    base = q.short_label if q else code
    if resolve_language(lang) == "en":
        return QUESTION_SHORT_LABEL_EN.get(code, base)
    return base


def question_interpretation(code: str, lang: str = DEFAULT_LANGUAGE) -> str | None:
    q = qb.QUESTION_BY_CODE.get(code)
    base = q.interpretation if q else None
    if base is None:
        return None
    if resolve_language(lang) == "en":
        return QUESTION_INTERPRETATION_EN.get(code, base)
    return base


def question_option_label(value: str | None, lang: str = DEFAULT_LANGUAGE) -> str | None:
    return _label(QUESTION_OPTION_LABELS_EN, value, lang)


# ---------------------------------------------------------------------------
# Quarterly KPI category labels — keyed by the already-English category_key
# (quarterly_kpi_importer.CATEGORY_KEYS), so unlike the maps above no
# fallback-to-Persian-key logic is needed: this is purely an additional
# display table, never a stored/compared value.
# ---------------------------------------------------------------------------
KPI_CATEGORY_LABELS_EN = {
    "admission_process": "Admission Process",
    "repair_duration": "Repair Duration",
    "parts_on_time_supply": "On-Time Parts Supply",
    "service_quality": "Service Quality",
    "cost_paid": "Cost Paid",
    "dealership_followup": "Post-Delivery Follow-up",
    "facilities": "Facilities",
    "repair_explanation": "Repair Explanation",
    "dealership_behavior": "Dealership Staff Behavior",
    "time_spent": "Time Spent",
    "responsiveness": "Responsiveness",
    "cost_and_service_quality": "Cost & Service Quality",
    "efficiency": "Efficiency",
}


def kpi_category_label(category_key: str, lang: str = DEFAULT_LANGUAGE) -> str:
    from .quarterly_kpi_importer import CATEGORY_KEY_LABELS
    if resolve_language(lang) == "en":
        return KPI_CATEGORY_LABELS_EN.get(category_key, CATEGORY_KEY_LABELS.get(category_key, category_key))
    return CATEGORY_KEY_LABELS.get(category_key, category_key)


# ---------------------------------------------------------------------------
# Month/quarter display helpers. These only decide what text is SHOWN for an
# already-resolved Gregorian "YYYY-MM" string or a 1-12 Jalali month number —
# the actual Jalali <-> Gregorian conversion/anchoring logic in app/jalali.py
# is never called differently or modified here.
# ---------------------------------------------------------------------------
_GREGORIAN_MONTH_NAMES_EN = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]


def display_year_month_label(year_month: str | None, lang: str = DEFAULT_LANGUAGE) -> str | None:
    """'2026-08' -> 'August 2026' (en) or the existing 'مرداد ۱۴۰۵' (fa,
    unchanged — still produced by jalali.gregorian_year_month_to_jalali_label)."""
    if not year_month:
        return None
    if resolve_language(lang) == "en":
        year, month = (int(x) for x in year_month.split("-"))
        return f"{_GREGORIAN_MONTH_NAMES_EN[month - 1]} {year}"
    from . import jalali
    return jalali.gregorian_year_month_to_jalali_label(year_month)


def jalali_month_name(month_number: int, lang: str = DEFAULT_LANGUAGE, jalali_year: int | None = None) -> str:
    """Display label only for a Jalali month SELECT option (1-12) — the
    value submitted/stored is always the plain month number, unaffected by
    language; only the option's visible text changes.

    When `jalali_year` is supplied and `lang` is English, the label is the
    resolved Gregorian month/year (e.g. "November 2025") instead of a bare
    "Jalali Month N (<Persian name>)" placeholder — international users
    should not be expected to read a Jalali month name. This reuses the
    app's existing, already-documented Jalali->Gregorian month resolution
    (jalali.jalali_month_to_gregorian_year_month, the same convention used
    for filtering) and the existing display_year_month_label() formatter —
    no new calendar math, no new month-name table. Persian display, and any
    caller that doesn't pass `jalali_year`, are completely unaffected."""
    from . import jalali
    if resolve_language(lang) == "en" and jalali_year is not None:
        year_month = jalali.jalali_month_to_gregorian_year_month(jalali_year, month_number)
        return display_year_month_label(year_month, lang)
    if resolve_language(lang) == "en":
        return f"Jalali Month {month_number} ({jalali.PERSIAN_MONTH_NAMES[month_number - 1]})"
    return jalali.PERSIAN_MONTH_NAMES[month_number - 1]
