import csv
import io
import os
import re
from pathlib import Path

from django.contrib.auth import get_user_model
from django.db.models import Q
from django.http import HttpResponse
from django.utils import timezone
from openpyxl import Workbook, load_workbook
from openpyxl.drawing.image import Image as XLImage
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from PIL import Image, ImageDraw, ImageFont

from tcms.inventory.models import InventoryAuditLog
from tcms.management.models import Classification, Priority, Product, Tag
from tcms.testcases.models import (
    Category,
    RegisteredApplication,
    TestCase,
    TestCaseStatus,
)
from tcms.testplans.models import RegisteredTestType, TestPlan

User = get_user_model()

# Shared canonical columns across Template, Export, and Import (order preserved for column 1 & 11 compatibility)
TEMPLATE_COLUMNS = [
    ("case_code", "Test Case Code"),
    ("summary", "Summary *"),
    ("product", "Product"),
    ("category", "Category"),
    ("banking_module", "Banking Module"),
    ("channel", "Channel"),
    ("risk_level", "Risk Level"),
    ("is_regulatory", "Regulatory"),
    ("priority", "Priority"),
    ("case_status", "Case Status"),
    ("approval_status", "Approval Status"),
    ("is_automated", "Automated"),
    ("requirement", "Requirement"),
    ("text", "Steps / Expected Result"),
    ("notes", "Notes"),
    ("department", "Department"),
    ("test_plan", "Project Name"),
    ("default_tester", "Default Tester"),
    ("extra_link", "Reference Link"),
    ("script", "Script"),
    ("arguments", "Arguments"),
    ("kiwi_id", "KIWI ID"),
    ("role", "ROLE"),
    ("test_result", "Test Result"),
    ("test_type", "Test Type"),
]

EXPORT_COLUMNS = [
    ("case_code", "Test Case Code"),
    ("summary", "Summary"),
    ("product", "Product"),
    ("category", "Category"),
    ("banking_module", "Banking Module"),
    ("channel", "Channel"),
    ("risk_level", "Risk Level"),
    ("is_regulatory", "Regulatory"),
    ("priority", "Priority"),
    ("case_status", "Case Status"),
    ("approval_status", "Approval Status"),
    ("is_automated", "Automated"),
    ("requirement", "Requirement"),
    ("text", "Steps / Expected Result"),
    ("notes", "Notes"),
    ("department", "Department"),
    ("test_plan", "Project Name"),
    ("default_tester", "Default Tester"),
    ("extra_link", "Reference Link"),
    ("script", "Script"),
    ("arguments", "Arguments"),
    ("author", "Author"),
    ("approved_by", "Approved By"),
    ("kiwi_id", "KIWI ID"),
    ("role", "ROLE"),
    ("test_result", "Test Result"),
    ("test_type", "Test Type"),
]

CBE_T24_HEADERS = [
    "Test Case No.",
    "KIWI ID",
    "ROLE",
    "Short Discription",
    "T24 Main Bank Test cases/script",
    "Severity Level",
    "Pass",
    "Fail",
    "Deffer",
    "Remark",
]

CBE_INVENTORY_HEADERS = [
    "Short Description",
    "T24 Bank Test /Script",
    "Severity",
    "Application Table",
    "ROLE",
    "Special Tag (Remark)",
]

IMPORTABLE_FIELDS = [
    ("", "-- Ignore Column --"),
    ("case_code", "Test Case No. / Code (case_code)"),
    ("kiwi_id", "KIWI ID (kiwi_id)"),
    ("role", "ROLE (role)"),
    ("summary", "Short Description / Summary * (summary)"),
    ("product", "Product / System (product)"),
    ("category", "Section / Category (category)"),
    ("banking_module", "Banking Module (banking_module)"),
    ("channel", "Delivery Channel (channel)"),
    ("risk_level", "Severity / Risk Level (risk_level)"),
    ("test_result", "Test Result (test_result)"),
    ("result_pass", "Test Result: Pass Flag"),
    ("result_fail", "Test Result: Fail Flag"),
    ("result_deferred", "Test Result: Deffer Flag"),
    ("is_regulatory", "Regulatory / NBE Flag (is_regulatory)"),
    ("priority", "Priority (priority)"),
    ("case_status", "Case Status (case_status)"),
    ("approval_status", "Approval Status (approval_status)"),
    ("is_automated", "Automated Flag (is_automated)"),
    ("requirement", "Requirement / Control (requirement)"),
    ("text", "T24 Main Bank Test cases/script (text)"),
    ("preconditions", "Preconditions (merged into text)"),
    ("steps", "Test Steps (merged into text)"),
    ("expected_result", "Expected Result (merged into text)"),
    ("notes", "Remark / Notes (notes)"),
    ("department", "CBE Department (department)"),
    ("test_type", "Test Type (Functional / Technical / Custom)"),
    ("test_plan", "Linked Project Name (test_plan)"),
    ("default_tester", "Default Tester Username (default_tester)"),
    ("extra_link", "Reference Link URL (extra_link)"),
    ("script", "Automation Script (script)"),
    ("arguments", "Script Arguments (arguments)"),
]

HEADER_ALIASES = {
    "case_code": "case_code",
    "test_case_code": "case_code",
    "test_case_no": "case_code",
    "test_case_number": "case_code",
    "tc_code": "case_code",
    "tc_id": "case_code",
    "code": "case_code",
    "kiwi_id": "kiwi_id",
    "kiwi": "kiwi_id",
    "role": "role",
    "user_role": "role",
    "actor_role": "role",
    "summary": "summary",
    "short_description": "summary",
    "short_discription": "summary",
    "title": "summary",
    "test_case": "summary",
    "test_case_title": "summary",
    "test_scenario": "summary",
    "scenario": "summary",
    "product": "product",
    "system": "product",
    "application": "product",
    "application_table": "product",
    "appilction_table": "product",
    "application_name": "product",
    "app_name": "product",
    "banking_system": "product",
    "category": "category",
    "section": "category",
    "feature": "category",
    "sub_module": "category",
    "submodule": "category",
    "banking_module": "banking_module",
    "module": "banking_module",
    "cbe_module": "banking_module",
    "domain": "banking_module",
    "channel": "channel",
    "delivery_channel": "channel",
    "risk_level": "risk_level",
    "risk": "risk_level",
    "severity_level": "risk_level",
    "severity": "risk_level",
    "test_result": "test_result",
    "result": "test_result",
    "pass": "result_pass",
    "fail": "result_fail",
    "deffer": "result_deferred",
    "defer": "result_deferred",
    "deferred": "result_deferred",
    "is_regulatory": "is_regulatory",
    "regulatory": "is_regulatory",
    "nbe_regulatory": "is_regulatory",
    "regulatory_nbe": "is_regulatory",
    "compliance": "is_regulatory",
    "priority": "priority",
    "case_status": "case_status",
    "status": "case_status",
    "approval_status": "approval_status",
    "approval": "approval_status",
    "is_automated": "is_automated",
    "automated": "is_automated",
    "automation": "is_automated",
    "requirement": "requirement",
    "requirements": "requirement",
    "req": "requirement",
    "req_id": "requirement",
    "text": "text",
    "t24_main_bank_test_cases_script": "text",
    "t24_main_bank_test_case_script": "text",
    "t24_bank_test_script": "text",
    "t24_bank_test_cases_script": "text",
    "t24_bank_test": "text",
    "bank_test_script": "text",
    "test_script": "text",
    "main_bank_test_cases_script": "text",
    "test_cases_script": "text",
    "steps_expected_result": "text",
    "steps_and_expected_result": "text",
    "test_steps_expected_result": "text",
    "description": "text",
    "preconditions": "preconditions",
    "precondition": "preconditions",
    "prerequisite": "preconditions",
    "steps": "steps",
    "test_steps": "steps",
    "action_steps": "steps",
    "actions": "steps",
    "procedure": "steps",
    "expected_result": "expected_result",
    "expected_results": "expected_result",
    "expected_outcome": "expected_result",
    "expected": "expected_result",
    "notes": "notes",
    "note": "notes",
    "remark": "notes",
    "remarks": "notes",
    "special_tag_remark": "notes",
    "special_tag": "notes",
    "remark_tag": "notes",
    "batch_tag": "notes",
    "tag": "notes",
    "tags": "notes",
    "department": "department",
    "dept": "department",
    "cbe_department": "department",
    "business_unit": "department",
    "test_type": "test_type",
    "case_type": "test_type",
    "test_plan": "test_plan",
    "plan": "test_plan",
    "plan_name": "test_plan",
    "project": "test_plan",
    "project_name": "test_plan",
    "project_id": "test_plan",
    "default_tester": "default_tester",
    "default_tester_user": "default_tester",
    "responsible": "default_tester",
    "responsible_tester": "default_tester",
    "tester": "default_tester",
    "assignee": "default_tester",
    "extra_link": "extra_link",
    "reference_link": "extra_link",
    "ref_link": "extra_link",
    "link": "extra_link",
    "url": "extra_link",
    "script": "script",
    "automation_script": "script",
    "arguments": "arguments",
    "script_arguments": "arguments",
    "args": "arguments",
    "execution_comment": "notes",
    "comment": "notes",
    "comments": "notes",
    "execution_status": "test_result",
    "run_status": "test_result",
    "result": "test_result",
}

COLUMN_GUIDE = [
    ("Test Case Code", "case_code", "Optional", "Unique CBE test ID (e.g. CBE-CBS-001). Matching code in same Product updates existing case."),
    ("Summary *", "summary", "Required", "Short descriptive title of the test scenario (max 255 chars)."),
    ("Product", "product", "Dropdown", "Target CBE system (e.g. Core Banking (T24), CBE Mobile Banking). New names auto-created."),
    ("Category", "category", "Text", "Feature or functional category under Product (auto-created if new)."),
    ("Banking Module", "banking_module", "Dropdown", "CBE business domain (e.g. Payments & Remittance, Mobile Banking (CBE Birr))."),
    ("Channel", "channel", "Dropdown", "All / Cross-Channel, Core Banking (T24), Mobile Banking / CBE Birr, Internet Banking, ATM / POS, Branch Teller, API / Switch / Integration."),
    ("Risk Level", "risk_level", "Dropdown", "Critical, High, Medium, or Low."),
    ("Regulatory", "is_regulatory", "Dropdown", "Yes or No (indicates NBE / compliance directive requirement)."),
    ("Priority", "priority", "Dropdown", "P1, P2, P3, or P4 (matched against active Priorities)."),
    ("Case Status", "case_status", "Dropdown", "CONFIRMED, PROPOSED, DISABLED, or NEED_UPDATE."),
    ("Approval Status", "approval_status", "Dropdown", "Draft, In Review, Approved, Rejected, or Deprecated."),
    ("Automated", "is_automated", "Dropdown", "Yes or No."),
    ("Requirement", "requirement", "Text", "Requirement / NBE control / CBS spec ID (e.g. REQ-CBS-104)."),
    ("Steps / Expected Result", "text", "Markdown", "Test preconditions, execution steps, and expected ledger outcome. (Separate Preconditions / Test Steps / Expected Result columns also accepted.)"),
    ("Notes", "notes", "Text", "Additional reviewer or environment notes."),
    ("Department", "department", "Dropdown", "Retail Banking, Finance and Treasury, Credit, or International Banking."),
    ("Project Name", "test_plan", "Dropdown / Text", "Optional CBE-TP-01 / TP-<id> or exact Project Name to auto-link the test case."),
    ("Default Tester", "default_tester", "Text", "Username of assigned QA tester (e.g. dawit)."),
    ("Reference Link", "extra_link", "URL", "Optional URL to specification, Jira ticket, or design document."),
    ("Script", "script", "Text", "Optional automated test script path or identifier."),
    ("Arguments", "arguments", "Text", "Optional parameters for automated script execution."),
    ("KIWI ID", "kiwi_id", "Text", "Optional Kiwi TCMS ID (supports CBE T24 sheet layout)."),
    ("ROLE", "role", "Text", "T24 user role(s) such as BR.MGR, Inputter, Authorizer, MBB, MBO."),
    ("Test Result", "test_result", "Dropdown", "Pending, Pass, Fail, or Deferred (also auto-maps Pass / Fail / Deffer subcolumns)."),
]

VALID_DEPARTMENTS = {k for k, _ in TestCase.DEPARTMENT_CHOICES}
VALID_CHANNELS = {k for k, _ in TestCase.CHANNEL_CHOICES}
VALID_RISKS = {k for k, _ in TestCase.RISK_LEVEL_CHOICES}
VALID_TEST_RESULTS = {k for k, _ in TestCase.TEST_RESULT_CHOICES}
VALID_APPROVALS = {k for k, _ in TestCase.APPROVAL_STATUS_CHOICES}

DEPARTMENT_LABEL_TO_KEY = {str(v).lower(): k for k, v in TestCase.DEPARTMENT_CHOICES}
DEPARTMENT_LABEL_TO_KEY.update({
    "retail": "retail_banking",
    "retail business banking": "retail_banking",
    "finance": "finance_treasury",
    "treasury": "finance_treasury",
    "finance & treasury": "finance_treasury",
    "finace and tressury": "finance_treasury",
    "credit": "credit",
    "loan": "credit",
    "international": "international_banking",
    "ib": "international_banking",
})
CHANNEL_LABEL_TO_KEY = {str(v).lower(): k for k, v in TestCase.CHANNEL_CHOICES}
RISK_LABEL_TO_KEY = {str(v).lower(): k for k, v in TestCase.RISK_LEVEL_CHOICES}
RISK_LABEL_TO_KEY.update({
    "critical": "critical",
    "s1": "critical",
    "s1 (critical)": "critical",
    "high": "high",
    "s2": "high",
    "s2 (high)": "high",
    "medium": "medium",
    "s3": "medium",
    "s3 (medium)": "medium",
    "low": "low",
    "s4": "low",
    "s4 (low)": "low",
})
TEST_RESULT_LABEL_TO_KEY = {str(v).lower(): k for k, v in TestCase.TEST_RESULT_CHOICES}
TEST_RESULT_LABEL_TO_KEY.update({
    "pass": "pass",
    "passed": "pass",
    "fail": "fail",
    "failed": "fail",
    "deffer": "deferred",
    "defer": "deferred",
    "deferred": "deferred",
    "pending": "pending",
})
APPROVAL_LABEL_TO_KEY = {str(v).lower(): k for k, v in TestCase.APPROVAL_STATUS_CHOICES}


def normalize_header(raw_header):
    """Normalize spreadsheet column header text into a canonical lookup key."""
    cleaned = re.sub(r"[^a-z0-9]+", "_", str(raw_header or "").strip().lower()).strip("_")
    return HEADER_ALIASES.get(cleaned, cleaned)


def filter_inventory_cases(params):
    """Apply shared CBE inventory filters across explorer, export, and analytics."""
    qs = TestCase.objects.select_related(
        "category",
        "category__product",
        "priority",
        "case_status",
        "author",
        "approved_by",
        "default_tester",
    ).order_by("-pk")

    query = (params.get("q") or "").strip()
    if query:
        qs = qs.filter(
            Q(summary__icontains=query)
            | Q(case_code__icontains=query)
            | Q(kiwi_id__icontains=query)
            | Q(role__icontains=query)
            | Q(banking_module__icontains=query)
            | Q(requirement__icontains=query)
            | Q(text__icontains=query)
            | Q(notes__icontains=query)
        )

    remark_val = (params.get("remark") or params.get("notes") or "").strip()
    if remark_val:
        qs = qs.filter(notes__icontains=remark_val)

    product_id = (params.get("product") or "").strip()
    if product_id.isdigit():
        qs = qs.filter(category__product_id=int(product_id))

    plan_id = (params.get("plan") or "").strip()
    if plan_id.isdigit():
        qs = qs.filter(plan__pk=int(plan_id)).distinct()

    banking_module = (params.get("banking_module") or "").strip()
    if banking_module:
        qs = qs.filter(banking_module__iexact=banking_module)

    department = (params.get("department") or "").strip()
    if department in VALID_DEPARTMENTS:
        qs = qs.filter(department=department)

    channel = (params.get("channel") or "").strip()
    if channel in VALID_CHANNELS:
        qs = qs.filter(channel=channel)

    risk_level = (params.get("risk_level") or "").strip()
    if risk_level in VALID_RISKS:
        qs = qs.filter(risk_level=risk_level)

    approval_status = (params.get("approval_status") or "").strip()
    if approval_status in VALID_APPROVALS:
        qs = qs.filter(approval_status=approval_status)

    is_regulatory = (params.get("is_regulatory") or "").strip().lower()
    if is_regulatory in {"yes", "true", "1"}:
        qs = qs.filter(is_regulatory=True)
    elif is_regulatory in {"no", "false", "0"}:
        qs = qs.filter(is_regulatory=False)

    is_automated = (params.get("is_automated") or "").strip().lower()
    if is_automated in {"yes", "true", "1"}:
        qs = qs.filter(is_automated=True)
    elif is_automated in {"no", "false", "0"}:
        qs = qs.filter(is_automated=False)

    priority_id = (params.get("priority") or "").strip()
    if priority_id.isdigit():
        qs = qs.filter(priority_id=int(priority_id))

    case_status_id = (params.get("case_status") or "").strip()
    if case_status_id.isdigit():
        qs = qs.filter(case_status_id=int(case_status_id))

    tresult = (params.get("test_result") or "").strip()
    if tresult in VALID_TEST_RESULTS:
        qs = qs.filter(test_result=tresult)

    test_type_val = (params.get("test_type") or "").strip()
    if test_type_val:
        qs = qs.filter(test_type__iexact=test_type_val)

    author_val = (params.get("author") or "").strip()
    if author_val.isdigit():
        qs = qs.filter(author_id=int(author_val))
    elif author_val:
        qs = qs.filter(
            Q(author__username__icontains=author_val)
            | Q(author__first_name__icontains=author_val)
            | Q(author__last_name__icontains=author_val)
        )

    return qs


def transition_case_approval(test_case, new_status, actor, notes=""):
    """Transition a TestCase approval status and write an InventoryAuditLog row."""
    if new_status not in VALID_APPROVALS:
        raise ValueError(f"Unsupported approval status: {new_status}")

    old_status = test_case.approval_status
    test_case.approval_status = new_status
    if notes:
        test_case.approval_notes = notes
    if new_status == "approved":
        test_case.approved_by = actor
        test_case.approved_at = timezone.now()
    elif new_status in {"draft", "in_review", "rejected"}:
        test_case.approved_by = None
        test_case.approved_at = None
    test_case.save()

    InventoryAuditLog.objects.create(
        case=test_case,
        action="approval_changed",
        from_status=old_status,
        to_status=new_status,
        notes=notes,
        actor=actor,
    )


def _case_row_values(tc):
    code = tc.case_code or f"CBE-TC-{tc.pk}"
    plans = list(tc.plan.all()) if hasattr(tc, "plan") else []
    plan_label = f"TP-{plans[0].pk}: {plans[0].name}" if plans else ""
    return [
        code,
        tc.summary,
        tc.category.product.name if tc.category_id else "",
        tc.category.name if tc.category_id else "",
        tc.banking_module,
        tc.get_channel_display(),
        tc.get_risk_level_display(),
        "Yes" if tc.is_regulatory else "No",
        tc.priority.value if tc.priority_id else "",
        tc.case_status.name if tc.case_status_id else "",
        tc.get_approval_status_display(),
        "Yes" if tc.is_automated else "No",
        tc.requirement or "",
        tc.text or "",
        tc.notes or "",
        tc.get_department_display(),
        plan_label,
        tc.default_tester.username if tc.default_tester_id else "",
        tc.extra_link or "",
        tc.script or "",
        tc.arguments or "",
        tc.author.username if tc.author_id else "",
        tc.approved_by.username if tc.approved_by_id else "",
        tc.kiwi_id or "",
        tc.role or "",
        tc.get_test_result_display() if tc.test_result else "Pending",
        tc.get_test_type_display(),
    ]


def export_cases_csv_response(queryset, filename="cbs_modernization_test_cases.csv"):
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response.write("\ufeff")
    writer = csv.writer(response)
    writer.writerow([label for _, label in EXPORT_COLUMNS])
    for tc in queryset.prefetch_related("plan"):
        writer.writerow(_case_row_values(tc))
    return response


def export_cases_xlsx_response(
    queryset,
    filename="cbs_modernization_test_cases.xlsx",
    plan=None,
):
    wb = Workbook()
    ws = wb.active
    ws.title = "Test Cases"

    header_fill = PatternFill(start_color="531459", end_color="531459", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True, size=11)
    gold_border = Border(bottom=Side(style="medium", color="C59B27"))

    headers = [label for _, label in EXPORT_COLUMNS]
    ws.append(headers)
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.border = gold_border
        cell.alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[1].height = 28

    for tc in queryset.prefetch_related("plan"):
        ws.append(_case_row_values(tc))

    for col in ws.columns:
        col_letter = col[0].column_letter
        max_len = max((len(str(c.value or "")) for c in col), default=12)
        ws.column_dimensions[col_letter].width = min(max(max_len + 3, 14), 48)

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{max(ws.max_row, 1)}"

    title_str = (
        f"Project {plan.plan_code or f'TP-{plan.pk}'}: {plan.name}"
        if plan
        else "CBS Modernization Full Inventory Export"
    )
    _attach_cbe_cover_sheet(wb, title_str, list(queryset), plan=plan)

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)

    response = HttpResponse(
        buf.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


def _resolve_cbe_logo_path():
    static_dir = Path(__file__).resolve().parent.parent / "static" / "images"
    for candidate in ("cbe_logo_export.png", "cbe_logo.png"):
        path = static_dir / candidate
        if path.exists():
            return str(path)
    return None


def _attach_cbe_cover_sheet(wb, report_title, cases_list, plan=None):
    """Add an executive CBE Official Summary tab with the CBE logo and department/result breakdown."""
    cover = wb.create_sheet("CBE Official Summary")
    cover.views.sheetView[0].showGridLines = False

    purple_fill = PatternFill(start_color="531459", end_color="531459", fill_type="solid")
    soft_fill = PatternFill(start_color="FAF6FD", end_color="FAF6FD", fill_type="solid")
    gold_border = Border(bottom=Side(style="thick", color="C59B27"))

    for col_idx in range(1, 8):
        for r_idx in range(1, 5):
            c = cover.cell(row=r_idx, column=col_idx)
            c.fill = purple_fill
            if r_idx == 4:
                c.border = gold_border

    logo_path = _resolve_cbe_logo_path()
    if logo_path:
        try:
            xl_img = XLImage(logo_path)
            xl_img.width = 76
            xl_img.height = 74
            cover.add_image(xl_img, "A1")
        except OSError:
            pass

    cover.merge_cells("B1:G1")
    cover.merge_cells("B2:G2")
    cover.merge_cells("B3:G3")
    cover["B1"] = "የኢትዮጵያ ንግድ ባንክ • COMMERCIAL BANK OF ETHIOPIA"
    cover["B1"].font = Font(color="F3D27A", bold=True, size=12)
    cover["B2"] = report_title
    cover["B2"].font = Font(color="FFFFFF", bold=True, size=16)
    cover["B3"] = (
        f"Project ID: {plan.plan_code or f'TP-{plan.pk}'} | Product: {plan.product.name if plan.product_id else '-'} | Exported: {timezone.now().strftime('%Y-%m-%d %H:%M UTC')}"
        if plan
        else f"CBS Modernization Test Case QA Report | Exported: {timezone.now().strftime('%Y-%m-%d %H:%M UTC')}"
    )
    cover["B3"].font = Font(color="EBD9F2", size=10)
    for row_num in (1, 2, 3):
        cover.row_dimensions[row_num].height = 22
    cover.row_dimensions[4].height = 10

    cover.column_dimensions["A"].width = 16
    cover.column_dimensions["B"].width = 28
    cover.column_dimensions["C"].width = 18
    cover.column_dimensions["D"].width = 26
    cover.column_dimensions["E"].width = 18
    cover.column_dimensions["F"].width = 20
    cover.column_dimensions["G"].width = 20

    # Department breakdown table
    cover["B6"] = "CBE Department"
    cover["C6"] = "Test Cases"
    cover["D6"] = "Test Result"
    cover["E6"] = "Count"
    for col_letter in ("B", "C", "D", "E"):
        cell = cover[f"{col_letter}6"]
        cell.fill = purple_fill
        cell.font = Font(color="FFFFFF", bold=True, size=11)
        cell.border = gold_border

    dept_rows = [
        (str(label), sum(1 for tc in cases_list if tc.department == key))
        for key, label in TestCase.DEPARTMENT_CHOICES
    ]
    res_rows = [
        (str(label), sum(1 for tc in cases_list if (tc.test_result or "pending") == key))
        for key, label in TestCase.TEST_RESULT_CHOICES
    ]
    for idx in range(4):
        r = 7 + idx
        d_lbl, d_cnt = dept_rows[idx]
        r_lbl, r_cnt = res_rows[idx]
        cover[f"B{r}"] = d_lbl
        cover[f"C{r}"] = d_cnt
        cover[f"D{r}"] = r_lbl
        cover[f"E{r}"] = r_cnt
        for col_letter in ("B", "C", "D", "E"):
            cover[f"{col_letter}{r}"].fill = soft_fill

    cover["B12"] = "Total Exported Cases"
    cover["B12"].font = Font(bold=True, color="531459")
    cover["C12"] = len(cases_list)
    cover["C12"].font = Font(bold=True, size=12, color="531459")

    cover["B14"] = "QA Sign-Off & Review"
    cover["B14"].font = Font(bold=True, color="531459", size=12)
    cover["B15"] = "Prepared By:"
    cover["D15"] = "Reviewed By (QA Lead):"
    cover["F15"] = "Approved By (CBE Sign-Off):"


def _load_pdf_fonts():
    font_dir = Path("C:/Windows/Fonts")
    reg_candidates = [font_dir / "ebrima.ttf", font_dir / "segoeui.ttf", font_dir / "arial.ttf"]
    bold_candidates = [font_dir / "ebrimabd.ttf", font_dir / "segoeuib.ttf", font_dir / "arialbd.ttf"]
    reg_path = next((str(p) for p in reg_candidates if p.exists()), None)
    bold_path = next((str(p) for p in bold_candidates if p.exists()), reg_path)
    if not reg_path:
        default_f = ImageFont.load_default()
        return {
            "eyebrow": default_f,
            "title": default_f,
            "meta": default_f,
            "th": default_f,
            "cell": default_f,
            "cell_bold": default_f,
            "kpi_val": default_f,
            "kpi_lbl": default_f,
        }
    return {
        "eyebrow": ImageFont.truetype(bold_path, 19),
        "title": ImageFont.truetype(bold_path, 30),
        "meta": ImageFont.truetype(reg_path, 17),
        "th": ImageFont.truetype(bold_path, 17),
        "cell": ImageFont.truetype(reg_path, 15),
        "cell_bold": ImageFont.truetype(bold_path, 15),
        "kpi_val": ImageFont.truetype(bold_path, 26),
        "kpi_lbl": ImageFont.truetype(bold_path, 14),
    }


def _wrap_pdf_text(draw, text, font, max_width, max_lines=3):
    raw = re.sub(r"\s+", " ", str(text or "").strip())
    if not raw:
        return ["-"]
    words = raw.split(" ")
    lines = []
    cur = ""
    for word in words:
        trial = f"{cur} {word}".strip()
        if draw.textlength(trial, font=font) <= max_width:
            cur = trial
        else:
            if cur:
                lines.append(cur)
                cur = word
            else:
                lines.append(word[: max(8, int(max_width // 9))])
                cur = ""
            if len(lines) >= max_lines:
                break
    if cur and len(lines) < max_lines:
        lines.append(cur)
    if len(lines) == max_lines and len(" ".join(lines)) < len(raw):
        lines[-1] = lines[-1][: max(3, len(lines[-1]) - 3)] + "..."
    return lines or ["-"]


def export_cases_pdf_response(queryset, filename="cbe_cbs_modernization_report.pdf", plan=None):
    """Generate a custom CBE-branded multi-page PDF with official CBE logo, Amharic/English header, and purple/gold layout."""
    cases = list(queryset.select_related("category", "category__product", "priority", "case_status"))
    fonts = _load_pdf_fonts()
    page_w, page_h = 1754, 1240  # Landscape A4 @ 150 DPI
    margin_x = 54
    header_h = 128
    footer_y = page_h - 58
    timestamp = timezone.now().strftime("%Y-%m-%d %H:%M UTC")

    logo_img = None
    logo_path = _resolve_cbe_logo_path()
    if logo_path:
        try:
            logo_img = Image.open(logo_path).convert("RGBA")
            logo_img.thumbnail((96, 96), Image.Resampling.LANCZOS)
        except OSError:
            logo_img = None

    cols = [
        ("Test Case No.", 160),
        ("Department", 215),
        ("ROLE", 215),
        ("Short Description", 560),
        ("Severity Level", 170),
        ("Test Result", 145),
        ("Approval", 181),
    ]

    report_title = (
        f"Project {plan.plan_code or f'TP-{plan.pk}'}: {plan.name}"
        if plan
        else "CBS Modernization Test Case — Official QA Report"
    )
    meta_txt = (
        f"Product: {plan.product.name if plan.product_id else '-'} | Cases: {len(cases)} | {timestamp}"
        if plan
        else f"Total Cases: {len(cases)}   |   Exported: {timestamp}"
    )

    def new_page():
        page = Image.new("RGB", (page_w, page_h), "#FFFFFF")
        draw = ImageDraw.Draw(page)
        # Dark CBE Purple header & Gold stripe
        draw.rectangle([0, 0, page_w, header_h], fill="#531459")
        draw.rectangle([0, header_h, page_w, header_h + 6], fill="#C59B27")
        if logo_img is not None:
            badge_x, badge_y = margin_x, 16
            draw.ellipse([badge_x - 3, badge_y - 3, badge_x + 99, badge_y + 99], fill="#FFFFFF")
            page.paste(logo_img, (badge_x, badge_y), logo_img)
        text_x = margin_x + (118 if logo_img is not None else 0)
        draw.text((text_x, 22), "የኢትዮጵያ ንግድ ባንክ  |  COMMERCIAL BANK OF ETHIOPIA", fill="#F3D27A", font=fonts["eyebrow"])
        draw.text((text_x, 54), report_title[:62], fill="#FFFFFF", font=fonts["title"])
        meta_w = draw.textlength(meta_txt, font=fonts["meta"])
        draw.text((page_w - margin_x - meta_w, 56), meta_txt, fill="#F3D27A", font=fonts["meta"])
        return page, draw

    def draw_table_header(draw, y):
        x = margin_x
        row_h = 44
        draw.rectangle([margin_x, y, page_w - margin_x, y + row_h], fill="#531459")
        draw.rectangle([margin_x, y + row_h, page_w - margin_x, y + row_h + 3], fill="#C59B27")
        for title, w in cols:
            draw.text((x + 10, y + 12), title, fill="#FFFFFF", font=fonts["th"])
            x += w
        return y + row_h + 3

    pages_and_draws = []
    page, draw = new_page()
    y = header_h + 26

    # KPI Summary cards on Page 1
    kpis = [
        ("TOTAL CASES", str(len(cases)), "#531459"),
        ("PASS", str(sum(1 for c in cases if (c.test_result or "pending") == "pass")), "#166534"),
        ("FAIL", str(sum(1 for c in cases if c.test_result == "fail")), "#991b1b"),
        ("DEFERRED", str(sum(1 for c in cases if c.test_result == "deferred")), "#92400e"),
        ("PENDING", str(sum(1 for c in cases if (c.test_result or "pending") == "pending")), "#4b5563"),
        ("S1 CRITICAL", str(sum(1 for c in cases if c.risk_level == "critical")), "#531459"),
    ]
    gap = 14
    card_w = int((page_w - 2 * margin_x - gap * (len(kpis) - 1)) / len(kpis))
    for idx, (lbl, val, accent) in enumerate(kpis):
        cx = margin_x + idx * (card_w + gap)
        draw.rounded_rectangle([cx, y, cx + card_w, y + 76], radius=10, fill="#FAF6FD", outline="#DCCAE6", width=2)
        draw.rectangle([cx, y, cx + card_w, y + 5], fill=accent)
        draw.text((cx + 14, y + 14), lbl, fill="#6B2B72", font=fonts["kpi_lbl"])
        draw.text((cx + 14, y + 36), val, fill=accent, font=fonts["kpi_val"])
    y += 96

    y = draw_table_header(draw, y)

    if not cases:
        draw.rectangle([margin_x, y, page_w - margin_x, y + 60], fill="#FAF6FD", outline="#E6D8ED")
        draw.text((margin_x + 20, y + 20), "No test cases matched the selected export filters.", fill="#531459", font=fonts["meta"])
        pages_and_draws.append((page, draw))
    else:
        result_colors = {
            "pass": "#166534",
            "fail": "#991b1b",
            "deferred": "#92400e",
            "pending": "#4b5563",
        }
        sev_colors = {
            "critical": "#991b1b",
            "high": "#9a3412",
            "medium": "#854d0e",
            "low": "#166534",
        }
        for idx, tc in enumerate(cases):
            row_values = [
                tc.case_code or f"TC-{tc.pk}",
                tc.get_department_display(),
                tc.role or "-",
                tc.summary or "-",
                tc.get_risk_level_display(),
                tc.get_test_result_display() if tc.test_result else "Pending",
                tc.get_approval_status_display(),
            ]
            wrapped = [
                _wrap_pdf_text(draw, row_values[c_i], fonts["cell"], cols[c_i][1] - 20, max_lines=3 if c_i == 3 else 2)
                for c_i in range(len(cols))
            ]
            max_lines = max(len(w) for w in wrapped)
            row_h = max(36, 16 + max_lines * 20)
            if y + row_h > footer_y - 16:
                pages_and_draws.append((page, draw))
                page, draw = new_page()
                y = draw_table_header(draw, header_h + 24)

            row_bg = "#FAF6FD" if idx % 2 == 1 else "#FFFFFF"
            draw.rectangle([margin_x, y, page_w - margin_x, y + row_h], fill=row_bg, outline="#E8DAF0")
            x = margin_x
            for c_i, (_t, w) in enumerate(cols):
                fill_col = "#240528"
                font_used = fonts["cell"]
                if c_i == 0:
                    fill_col = "#531459"
                    font_used = fonts["cell_bold"]
                elif c_i == 4:
                    fill_col = sev_colors.get(tc.risk_level, "#240528")
                    font_used = fonts["cell_bold"]
                elif c_i == 5:
                    fill_col = result_colors.get(tc.test_result or "pending", "#4b5563")
                    font_used = fonts["cell_bold"]
                for line_idx, line_txt in enumerate(wrapped[c_i]):
                    draw.text((x + 10, y + 9 + line_idx * 20), line_txt, fill=fill_col, font=font_used)
                x += w
            y += row_h
        pages_and_draws.append((page, draw))

    total_pages = len(pages_and_draws)
    for page_num, (pg, drw) in enumerate(pages_and_draws, start=1):
        drw.line([margin_x, footer_y - 8, page_w - margin_x, footer_y - 8], fill="#C59B27", width=2)
        drw.text((margin_x, footer_y + 4), "Commercial Bank of Ethiopia • CBS Modernization Quality Assurance", fill="#531459", font=fonts["kpi_lbl"])
        pg_lbl = f"Page {page_num} of {total_pages}"
        pg_w = drw.textlength(pg_lbl, font=fonts["kpi_lbl"])
        drw.text((page_w - margin_x - pg_w, footer_y + 4), pg_lbl, fill="#531459", font=fonts["kpi_lbl"])

    pdf_buf = io.BytesIO()
    rendered_pages = [pg for pg, _ in pages_and_draws]
    rendered_pages[0].save(
        pdf_buf,
        format="PDF",
        save_all=True,
        append_images=rendered_pages[1:],
        resolution=150.0,
    )
    pdf_buf.seek(0)
    response = HttpResponse(pdf_buf.getvalue(), content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


def _load_cbe_pdf_logo(size=(96, 96)):
    logo_path = _resolve_cbe_logo_path()
    if not logo_path:
        return None
    try:
        logo_img = Image.open(logo_path).convert("RGBA")
        logo_img.thumbnail(size, Image.Resampling.LANCZOS)
        return logo_img
    except OSError:
        return None


def _create_cbe_pdf_page(title, meta_txt, fonts, logo_img, page_w=1754, page_h=1240, margin_x=54, header_h=128):
    page = Image.new("RGB", (page_w, page_h), "#FFFFFF")
    draw = ImageDraw.Draw(page)
    draw.rectangle([0, 0, page_w, header_h], fill="#531459")
    draw.rectangle([0, header_h, page_w, header_h + 6], fill="#C59B27")
    if logo_img is not None:
        draw.ellipse([margin_x - 3, 13, margin_x + 99, 115], fill="#FFFFFF")
        page.paste(logo_img, (margin_x, 16), logo_img)
    text_x = margin_x + (118 if logo_img is not None else 0)
    draw.text((text_x, 22), "የኢትዮጵያ ንግድ ባንክ  |  COMMERCIAL BANK OF ETHIOPIA", fill="#F3D27A", font=fonts["eyebrow"])
    draw.text((text_x, 54), title[:68], fill="#FFFFFF", font=fonts["title"])
    meta_w = draw.textlength(meta_txt, font=fonts["meta"])
    draw.text((page_w - margin_x - meta_w, 56), meta_txt, fill="#F3D27A", font=fonts["meta"])
    return page, draw


def _finalize_cbe_pdf_pages(
    pages_and_draws,
    fonts,
    filename,
    footer_text="Commercial Bank of Ethiopia • CBS Modernization Executive Quality Report",
    page_w=1754,
    page_h=1240,
    margin_x=54,
):
    footer_y = page_h - 58
    total_pages = len(pages_and_draws)
    for page_num, (pg, drw) in enumerate(pages_and_draws, start=1):
        drw.line([margin_x, footer_y - 8, page_w - margin_x, footer_y - 8], fill="#C59B27", width=2)
        drw.text((margin_x, footer_y + 4), footer_text, fill="#531459", font=fonts["kpi_lbl"])
        pg_lbl = f"Page {page_num} of {total_pages}"
        pg_w = drw.textlength(pg_lbl, font=fonts["kpi_lbl"])
        drw.text((page_w - margin_x - pg_w, footer_y + 4), pg_lbl, fill="#531459", font=fonts["kpi_lbl"])

    pdf_buf = io.BytesIO()
    rendered_pages = [pg for pg, _ in pages_and_draws]
    rendered_pages[0].save(
        pdf_buf,
        format="PDF",
        save_all=True,
        append_images=rendered_pages[1:],
        resolution=150.0,
    )
    pdf_buf.seek(0)
    response = HttpResponse(pdf_buf.getvalue(), content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


def _pdf_draw_card_frame(draw, box, title, fonts, right_pill=None):
    x1, y1, x2, y2 = box
    draw.rounded_rectangle([x1 + 3, y1 + 4, x2 + 3, y2 + 4], radius=12, fill="#ECE2F2")
    draw.rounded_rectangle([x1, y1, x2, y2], radius=12, fill="#FFFFFF", outline="#D8C2E6", width=2)
    draw.rounded_rectangle([x1, y1, x2, y1 + 44], radius=12, fill="#2B0731")
    draw.rectangle([x1, y1 + 30, x2, y1 + 44], fill="#2B0731")
    draw.rectangle([x1, y1 + 42, x2, y1 + 45], fill="#C59B27")
    draw.rectangle([x1 + 12, y1 + 12, x1 + 17, y1 + 32], fill="#F6D56F")
    max_title_w = (x2 - x1) - (140 if right_pill is not None else 40)
    safe_title = _wrap_pdf_text(draw, str(title), fonts["th"], max(120, max_title_w), max_lines=1)[0]
    draw.text((x1 + 25, y1 + 11), safe_title, fill="#FFFFFF", font=fonts["th"])
    if right_pill is not None:
        pill_txt = str(right_pill)
        pw = int(draw.textlength(pill_txt, font=fonts["kpi_lbl"])) + 20
        px1 = x2 - pw - 12
        draw.rounded_rectangle([px1, y1 + 9, x2 - 12, y1 + 34], radius=12, fill="#531459", outline="#F6D56F", width=1)
        draw.text((px1 + 10, y1 + 13), pill_txt, fill="#FFF3C4", font=fonts["kpi_lbl"])
    return (x1 + 18, y1 + 56, x2 - 18, y2 - 14)


def _pdf_compact_num(val):
    val = int(val or 0)
    if val >= 10000:
        return f"{val / 1000:.1f}k"
    return str(val)


def _pdf_draw_donut_card(draw, box, title, chart_data, fonts, center_label="TOTAL"):
    total = int(chart_data.get("total") or 0)
    ix1, iy1, ix2, iy2 = _pdf_draw_card_frame(draw, box, title, fonts, right_pill=total)
    items = chart_data.get("items") or []
    if not total or not items:
        draw.text((ix1 + 10, (iy1 + iy2) // 2 - 10), "No recorded data for selected scope.", fill="#6B7280", font=fonts["meta"])
        return

    avail_h = iy2 - iy1
    r_out = min(90, max(50, (avail_h - 16) // 2))
    r_in = int(r_out * 0.56)
    cx = ix1 + r_out + 10
    cy = iy1 + avail_h // 2

    cur_angle = -90.0
    for it in items:
        cnt = int(it.get("count") or 0)
        if cnt <= 0:
            continue
        color = it.get("color") or "#531459"
        span = (cnt / total) * 360.0
        if span >= 359.8:
            draw.ellipse([cx - r_out, cy - r_out, cx + r_out, cy + r_out], fill=color)
        else:
            draw.pieslice([cx - r_out, cy - r_out, cx + r_out, cy + r_out], start=cur_angle, end=cur_angle + span, fill=color, outline="#FFFFFF", width=2)
        cur_angle += span

    draw.ellipse([cx - r_in, cy - r_in, cx + r_in, cy + r_in], fill="#FCF9FE", outline="#EEE4F6", width=2)
    tot_str = str(total)
    tw = draw.textlength(tot_str, font=fonts["kpi_val"])
    draw.text((cx - tw / 2, cy - 22), tot_str, fill="#240528", font=fonts["kpi_val"])
    lbl_str = center_label.upper()[:12]
    lw = draw.textlength(lbl_str, font=fonts["kpi_lbl"])
    draw.text((cx - lw / 2, cy + 8), lbl_str, fill="#665578", font=fonts["kpi_lbl"])

    leg_x = cx + r_out + 20
    leg_w = max(90, ix2 - leg_x)
    shown_items = items[:6]
    row_h = min(36, max(24, avail_h // max(len(shown_items), 1)))
    ly = iy1 + max(4, (avail_h - row_h * len(shown_items)) // 2)
    for it in shown_items:
        color = it.get("color") or "#531459"
        draw.rounded_rectangle([leg_x, ly, leg_x + leg_w, ly + row_h - 6], radius=6, fill="#FAF6FD", outline="#EADCF0")
        draw.rectangle([leg_x, ly + 2, leg_x + 4, ly + row_h - 8], fill=color)
        draw.ellipse([leg_x + 10, ly + 8, leg_x + 20, ly + 18], fill=color)
        val_txt = f"{it.get('count', 0)} ({it.get('pct', 0)}%)"
        vw = int(draw.textlength(val_txt, font=fonts["kpi_lbl"]))
        lbl_max_w = max(48, leg_w - vw - 42)
        lbl = _wrap_pdf_text(draw, it.get("label") or "-", fonts["kpi_lbl"], lbl_max_w, max_lines=1)[0]
        draw.text((leg_x + 25, ly + 6), lbl, fill="#240528", font=fonts["kpi_lbl"])
        draw.text((leg_x + leg_w - vw - 8, ly + 6), val_txt, fill="#531459", font=fonts["kpi_lbl"])
        ly += row_h


def _pdf_draw_vbar_card(draw, box, title, items, fonts):
    ix1, iy1, ix2, iy2 = _pdf_draw_card_frame(draw, box, title, fonts, right_pill=sum(int(i.get("count") or 0) for i in items))
    items = (items or [])[:7]
    if not items:
        draw.text((ix1 + 10, (iy1 + iy2) // 2 - 10), "No recorded items for selected scope.", fill="#6B7280", font=fonts["meta"])
        return

    chart_top = iy1 + 30
    chart_bottom = iy2 - 42
    chart_h = max(60, chart_bottom - chart_top)
    draw.rounded_rectangle([ix1, iy1 + 4, ix2, chart_bottom + 2], radius=8, fill="#FCF9FE", outline="#EEE4F6")
    for frac in (0.25, 0.5, 0.75, 1.0):
        gy = int(chart_bottom - chart_h * frac)
        draw.line([ix1 + 4, gy, ix2 - 4, gy], fill="#EFE6F4", width=1)
    draw.line([ix1, chart_bottom, ix2, chart_bottom], fill="#D8C3E3", width=2)

    n = len(items)
    slot_w = (ix2 - ix1) / max(n, 1)
    bar_w = min(54, max(22, int(slot_w * 0.54)))
    max_cnt = max([int(i.get("count") or 0) for i in items] + [1])

    for idx, it in enumerate(items):
        cnt = int(it.get("count") or 0)
        color = it.get("color") or "#531459"
        bx_center = int(ix1 + slot_w * (idx + 0.5))
        bx1 = bx_center - bar_w // 2
        bx2 = bx1 + bar_w
        fill_h = max(4 if cnt > 0 else 0, int((cnt / max_cnt) * (chart_h - 10)))
        by1 = chart_bottom - fill_h
        if fill_h > 0:
            draw.rounded_rectangle([bx1, by1, bx2, chart_bottom], radius=6, fill=color)
        cnt_txt = str(cnt)
        cw = draw.textlength(cnt_txt, font=fonts["kpi_lbl"])
        pill_x1 = int(bx_center - cw / 2 - 6)
        pill_x2 = int(bx_center + cw / 2 + 6)
        pill_y1 = max(iy1 + 6, by1 - 24)
        draw.rounded_rectangle([pill_x1, pill_y1, pill_x2, pill_y1 + 19], radius=8, fill="#FFFFFF", outline="#DFCFEB")
        draw.text((bx_center - cw / 2, pill_y1 + 2), cnt_txt, fill="#240528", font=fonts["kpi_lbl"])

        lbl_lines = _wrap_pdf_text(draw, it.get("label") or "-", fonts["kpi_lbl"], max(45, int(slot_w - 6)), max_lines=2)
        for li, ltxt in enumerate(lbl_lines):
            lw = draw.textlength(ltxt, font=fonts["kpi_lbl"])
            draw.text((bx_center - lw / 2, chart_bottom + 6 + li * 16), ltxt, fill="#531459", font=fonts["kpi_lbl"])


def _pdf_draw_hbar_card(draw, box, title, items, fonts):
    ix1, iy1, ix2, iy2 = _pdf_draw_card_frame(draw, box, title, fonts, right_pill=len(items or []))
    items = (items or [])[:5]
    if not items:
        draw.text((ix1 + 10, (iy1 + iy2) // 2 - 10), "No recorded items for selected scope.", fill="#6B7280", font=fonts["meta"])
        return

    avail_h = iy2 - iy1
    row_h = min(46, max(32, avail_h // max(len(items), 1)))
    max_cnt = max([int(i.get("count") or 0) for i in items] + [1])
    total_w = ix2 - ix1
    ry = iy1 + 4
    for it in items:
        cnt = int(it.get("count") or 0)
        pct = it.get("pct", 0)
        color = it.get("color") or "#531459"
        draw.rounded_rectangle([ix1, ry, ix2, ry + row_h - 6], radius=8, fill="#FAF6FD", outline="#EADCF0")
        stat_txt = f"{cnt} ({pct}%)"
        sw = int(draw.textlength(stat_txt, font=fonts["kpi_lbl"]))
        lbl = _wrap_pdf_text(draw, it.get("label") or "-", fonts["kpi_lbl"], max(90, total_w - sw - 36), max_lines=1)[0]
        draw.ellipse([ix1 + 9, ry + 7, ix1 + 17, ry + 15], fill=color)
        draw.text((ix1 + 22, ry + 4), lbl, fill="#240528", font=fonts["kpi_lbl"])
        draw.text((ix2 - sw - 10, ry + 4), stat_txt, fill="#531459", font=fonts["kpi_lbl"])

        bar_x1, bar_x2 = ix1 + 10, ix2 - 10
        bar_w_full = bar_x2 - bar_x1
        bar_y1 = ry + 22
        bar_y2 = ry + min(31, row_h - 11)
        draw.rounded_rectangle([bar_x1, bar_y1, bar_x2, bar_y2], radius=4, fill="#EFE3F5")
        fill_w = max(6 if cnt > 0 else 0, int((cnt / max_cnt) * bar_w_full))
        if fill_w > 0:
            draw.rounded_rectangle([bar_x1, bar_y1, bar_x1 + fill_w, bar_y2], radius=4, fill=color)
        ry += row_h


def _pdf_draw_trend_card(draw, box, title, trend_chart, fonts):
    pts = (trend_chart or {}).get("points") or []
    total_added = sum(int(p.get("count") or 0) for p in pts)
    ix1, iy1, ix2, iy2 = _pdf_draw_card_frame(draw, box, title, fonts, right_pill=f"{total_added} added")
    if not pts:
        draw.text((ix1 + 10, (iy1 + iy2) // 2 - 10), "No 14-day trend activity.", fill="#6B7280", font=fonts["meta"])
        return

    px1, px2 = ix1 + 24, ix2 - 24
    py1, py2 = iy1 + 26, iy2 - 42
    draw.rounded_rectangle([ix1, iy1 + 4, ix2, py2 + 4], radius=8, fill="#FCF9FE", outline="#EEE4F6")
    max_cnt = max([int(p.get("count") or 0) for p in pts] + [1])
    for frac in (0.0, 0.33, 0.66, 1.0):
        gy = int(py2 - (py2 - py1) * frac)
        draw.line([px1, gy, px2, gy], fill="#EFE6F4" if frac > 0 else "#D6C0E2", width=1 if frac > 0 else 2)

    coords = []
    n = len(pts)
    for idx, pt in enumerate(pts):
        cnt = int(pt.get("count") or 0)
        x = px1 if n == 1 else int(px1 + ((px2 - px1) * idx) / (n - 1))
        y = int(py2 - ((cnt / max_cnt) * (py2 - py1)))
        coords.append((x, y, cnt, pt.get("label") or ""))

    if len(coords) >= 2:
        poly = [(coords[0][0], py2)] + [(x, y) for x, y, _, _ in coords] + [(coords[-1][0], py2)]
        draw.polygon(poly, fill="#F3EAF8")
        draw.line([(x, y) for x, y, _, _ in coords], fill="#C59B27", width=6)
        draw.line([(x, y) for x, y, _, _ in coords], fill="#531459", width=3)

    step = 1 if n <= 10 or (px2 - px1) > 760 else 2
    for idx, (x, y, cnt, lbl) in enumerate(coords):
        dot_col = "#C59B27" if cnt > 0 else "#DFCFEB"
        r_dot = 6 if cnt > 0 else 4
        draw.ellipse([x - r_dot, y - r_dot, x + r_dot, y + r_dot], fill=dot_col, outline="#FFFFFF", width=2)
        if cnt > 0:
            ct = str(cnt)
            cw = draw.textlength(ct, font=fonts["kpi_lbl"])
            py_lbl = max(iy1 + 6, y - 22)
            draw.rounded_rectangle([x - cw / 2 - 5, py_lbl - 1, x + cw / 2 + 5, py_lbl + 16], radius=6, fill="#FFFFFF", outline="#E2CFE9")
            draw.text((x - cw / 2, py_lbl), ct, fill="#240528", font=fonts["kpi_lbl"])
        if idx % step == 0 or idx == n - 1:
            lw = draw.textlength(lbl, font=fonts["kpi_lbl"])
            draw.text((x - lw / 2, py2 + 10), lbl, fill="#531459", font=fonts["kpi_lbl"])


def _pdf_draw_multi_wave_card(draw, box, title, uat_sit_rows, wave_data, fonts):
    ix1, iy1, ix2, iy2 = _pdf_draw_card_frame(draw, box, title, fonts, right_pill="WAVE TRAJECTORY")
    pts = (wave_data or {}).get("points") or []
    rows = list(uat_sit_rows or [])
    if not pts and not rows:
        draw.text((ix1 + 10, (iy1 + iy2) // 2 - 10), "No UAT / SIT wave data available.", fill="#6B7280", font=fonts["meta"])
        return

    leg_x = ix1 + 6
    leg_y = iy1 + 4
    for lbl, col in (("Passed", "#16A34A"), ("Failed", "#E11D48"), ("Idle (Not Tested)", "#D97706")):
        draw.rectangle([leg_x, leg_y + 3, leg_x + 12, leg_y + 15], fill=col)
        draw.text((leg_x + 17, leg_y), lbl, fill="#240528", font=fonts["kpi_lbl"])
        leg_x += int(draw.textlength(lbl, font=fonts["kpi_lbl"])) + 36

    px1, px2 = ix1 + 48, ix2 - 48
    py1, py2 = iy1 + 38, iy2 - 74
    draw.rounded_rectangle([ix1, py1 - 8, ix2, py2 + 6], radius=10, fill="#FCF9FE", outline="#EEE4F6")
    for frac in (0.0, 0.33, 0.66, 1.0):
        gy = int(py2 - (py2 - py1) * frac)
        draw.line([px1 - 12, gy, px2 + 12, gy], fill="#EDE3F4" if frac > 0 else "#D6C0E2", width=1 if frac > 0 else 2)

    max_v = max(
        [max(int(p.get("passed") or 0), int(p.get("failed") or 0), int(p.get("idle") or 0)) for p in pts]
        + [1]
    )
    n = len(pts)
    p_coords, f_coords, i_coords = [], [], []
    x_list = []
    for idx, pt in enumerate(pts):
        x = px1 if n == 1 else int(px1 + ((px2 - px1) * idx) / (n - 1))
        pv = int(pt.get("passed") or 0)
        fv = int(pt.get("failed") or 0)
        iv = int(pt.get("idle") or 0)
        py_p = int(py2 - ((pv / max_v) * (py2 - py1)))
        py_f = int(py2 - ((fv / max_v) * (py2 - py1)))
        py_i = int(py2 - ((iv / max_v) * (py2 - py1)))
        p_coords.append((x, py_p))
        f_coords.append((x, py_f))
        i_coords.append((x, py_i))
        x_list.append((x, pt.get("short_label") or pt.get("label") or "-", pv, fv, iv))

    if len(p_coords) >= 2:
        draw.polygon([(p_coords[0][0], py2)] + p_coords + [(p_coords[-1][0], py2)], fill="#ECFDF5")
        draw.line(i_coords, fill="#D97706", width=3)
        draw.line(f_coords, fill="#E11D48", width=3)
        draw.line(p_coords, fill="#16A34A", width=4)

    for idx, (x, lbl, pv, fv, iv) in enumerate(x_list):
        draw.line([x, py1, x, py2], fill="#F1E8F6", width=1)
        for (_, cy), col in ((i_coords[idx], "#D97706"), (f_coords[idx], "#E11D48"), (p_coords[idx], "#16A34A")):
            draw.ellipse([x - 5, cy - 5, x + 5, cy + 5], fill=col, outline="#FFFFFF", width=2)
        lw = draw.textlength(lbl, font=fonts["cell_bold"])
        draw.text((x - lw / 2, py2 + 12), lbl, fill="#3B0B40", font=fonts["cell_bold"])
        sub = f"P:{_pdf_compact_num(pv)}  F:{_pdf_compact_num(fv)}  I:{_pdf_compact_num(iv)}"
        sw = draw.textlength(sub, font=fonts["kpi_lbl"])
        draw.text((x - sw / 2, py2 + 34), sub, fill="#531459", font=fonts["kpi_lbl"])


def _pdf_draw_radar_card(draw, box, title, radar_data, fonts):
    ix1, iy1, ix2, iy2 = _pdf_draw_card_frame(draw, box, title, fonts, right_pill="RADAR")
    axes = (radar_data or {}).get("axes") or []
    if not axes:
        draw.text((ix1 + 10, (iy1 + iy2) // 2 - 10), "No radar data recorded.", fill="#6B7280", font=fonts["meta"])
        return

    src_cx = float(radar_data.get("cx", 160))
    src_cy = float(radar_data.get("cy", 145))
    dst_cx = (ix1 + ix2) / 2
    dst_cy = iy1 + (iy2 - iy1 - 28) / 2
    scale = min((ix2 - ix1) / 360.0, (iy2 - iy1 - 40) / 290.0)

    def map_pt(sx, sy):
        return (dst_cx + (sx - src_cx) * scale, dst_cy + (sy - src_cy) * scale)

    def parse_poly(poly_str):
        pts = []
        for token in (poly_str or "").split():
            if "," in token:
                px_s, py_s = token.split(",", 1)
                pts.append(map_pt(float(px_s), float(py_s)))
        return pts

    for gp in radar_data.get("grid_polys") or []:
        pts = parse_poly(gp)
        if len(pts) >= 3:
            draw.polygon(pts, outline="#DFCFEB", fill=None)

    for ax in axes:
        x2, y2 = map_pt(float(ax["x2"]), float(ax["y2"]))
        draw.line([(dst_cx, dst_cy), (x2, y2)], fill="#D8C2E6", width=1)
        lx, ly = map_pt(float(ax["lx"]), float(ax["ly"]))
        lbl = f"{ax['label'][:12]} ({ax['total']})"
        lw = draw.textlength(lbl, font=fonts["kpi_lbl"])
        anchor = ax.get("anchor", "middle")
        tx = lx - lw if anchor == "end" else (lx if anchor == "start" else lx - lw / 2)
        draw.text((max(ix1 + 2, min(ix2 - lw - 2, tx)), ly - 7), lbl, fill="#3B0B40", font=fonts["kpi_lbl"])

    for key, fill_col, out_col in (
        ("total_poly", "#FEF3C7", "#D97706"),
        ("pass_poly", "#DCFCE7", "#16A34A"),
        ("fail_poly", "#FFE4E6", "#E11D48"),
    ):
        pts = parse_poly(radar_data.get(key))
        if len(pts) >= 3:
            draw.polygon(pts, fill=None, outline=out_col)
            draw.line(pts + [pts[0]], fill=out_col, width=3)

    lx = ix1 + 10
    ly = iy2 - 20
    for lbl, col in (("Total", "#D97706"), ("Passed", "#16A34A"), ("Failed", "#E11D48")):
        draw.rectangle([lx, ly + 2, lx + 11, ly + 13], fill=col)
        draw.text((lx + 15, ly), lbl, fill="#240528", font=fonts["kpi_lbl"])
        lx += int(draw.textlength(lbl, font=fonts["kpi_lbl"])) + 28


def _pdf_draw_waffle_card(draw, box, title, cells, chart_ctx, fonts):
    pass_pct = chart_ctx.get("test_result_pass_pct", 0)
    ix1, iy1, ix2, iy2 = _pdf_draw_card_frame(draw, box, title, fonts, right_pill=f"{pass_pct}% Pass")
    cells = list(cells or [])
    if not cells:
        draw.text((ix1 + 10, (iy1 + iy2) // 2 - 10), "No readiness data.", fill="#6B7280", font=fonts["meta"])
        return

    grid_size = min(ix2 - ix1 - 24, iy2 - iy1 - 42)
    cell_gap = 4
    cell_sz = max(10, (grid_size - cell_gap * 9) // 10)
    actual_w = cell_sz * 10 + cell_gap * 9
    gx0 = ix1 + ((ix2 - ix1) - actual_w) // 2
    gy0 = iy1 + 8
    col_map = {"is-pass": "#16A34A", "is-fail": "#E11D48", "is-idle": "#F59E0B"}
    for idx, cls_name in enumerate(cells[:100]):
        r_idx, c_idx = divmod(idx, 10)
        cx1 = gx0 + c_idx * (cell_sz + cell_gap)
        cy1 = gy0 + r_idx * (cell_sz + cell_gap)
        draw.rounded_rectangle([cx1, cy1, cx1 + cell_sz, cy1 + cell_sz], radius=3, fill=col_map.get(cls_name, "#E5D6EE"))

    ly = gy0 + actual_w + 14
    lx = ix1 + 8
    idle_n = int(chart_ctx.get("test_result_pending_cases", 0)) + int(chart_ctx.get("test_result_deferred_cases", 0))
    for lbl, col in (
        (f"{chart_ctx.get('test_result_pass_cases', 0)} Pass", "#16A34A"),
        (f"{chart_ctx.get('test_result_fail_cases', 0)} Fail", "#E11D48"),
        (f"{idle_n} Idle", "#F59E0B"),
    ):
        draw.rectangle([lx, ly + 2, lx + 11, ly + 13], fill=col)
        draw.text((lx + 15, ly), lbl, fill="#240528", font=fonts["kpi_lbl"])
        lx += int(draw.textlength(lbl, font=fonts["kpi_lbl"])) + 26


def _pdf_draw_funnel_card(draw, box, title, tiers, total_cases, fonts):
    ix1, iy1, ix2, iy2 = _pdf_draw_card_frame(draw, box, title, fonts, right_pill=f"{total_cases} Total")
    tiers = list(tiers or [])
    if not tiers:
        draw.text((ix1 + 10, (iy1 + iy2) // 2 - 10), "No severity data.", fill="#6B7280", font=fonts["meta"])
        return
    avail_h = iy2 - iy1 - 12
    tier_h = min(56, max(36, avail_h // max(len(tiers), 1)))
    gap = 10
    total_stack_h = len(tiers) * tier_h + max(0, len(tiers) - 1) * gap
    ty = iy1 + max(6, (iy2 - iy1 - total_stack_h) // 2)
    full_w = ix2 - ix1
    cx = (ix1 + ix2) // 2
    for t in tiers:
        w = max(180, int(full_w * float(t.get("width_pct", 50)) / 100.0))
        tx1, tx2 = cx - w // 2, cx + w // 2
        accent = t.get("color") or "#531459"
        draw.rounded_rectangle([tx1, ty, tx2, ty + tier_h], radius=10, fill="#2B0731", outline=accent, width=2)
        draw.rectangle([tx1 + 2, ty + 4, tx1 + 8, ty + tier_h - 4], fill=accent)
        draw.text((tx1 + 18, ty + (tier_h - 18) // 2), str(t.get("label") or "-"), fill="#FFFFFF", font=fonts["cell_bold"])
        stat_s = f"{t.get('count', 0)} ({t.get('pct', 0)}%)"
        sw = draw.textlength(stat_s, font=fonts["cell_bold"])
        draw.text((tx2 - sw - 16, ty + (tier_h - 18) // 2), stat_s, fill="#F6D56F", font=fonts["cell_bold"])
        ty += tier_h + gap


def _pdf_draw_grouped_bar_card(draw, box, title, rows, fonts, max_groups=8):
    rows = list(rows or [])[:max_groups]
    ix1, iy1, ix2, iy2 = _pdf_draw_card_frame(
        draw,
        box,
        title,
        fonts,
        right_pill="PASS / FAIL / IDLE",
    )
    if not rows:
        draw.text((ix1 + 10, (iy1 + iy2) // 2 - 10), "No data in selected scope.", fill="#6B7280", font=fonts["meta"])
        return

    leg_x = ix1 + 6
    leg_y = iy1 + 4
    for lbl, col in (("Passed", "#16A34A"), ("Failed", "#E11D48"), ("Idle", "#D97706")):
        draw.rectangle([leg_x, leg_y + 3, leg_x + 12, leg_y + 15], fill=col)
        draw.text((leg_x + 17, leg_y), lbl, fill="#240528", font=fonts["kpi_lbl"])
        leg_x += int(draw.textlength(lbl, font=fonts["kpi_lbl"])) + 36

    chart_top = iy1 + 38
    chart_bot = iy2 - 58
    chart_h = max(chart_bot - chart_top, 40)
    draw.rounded_rectangle([ix1, chart_top - 6, ix2, chart_bot + 2], radius=8, fill="#FCF9FE", outline="#EEE4F6")
    draw.line([ix1, chart_bot, ix2, chart_bot], fill="#D8C2E4", width=2)

    max_val = max(
        [
            max(int(r.get("passed") or r.get("pass_count") or 0), int(r.get("failed") or r.get("fail_count") or 0), int(r.get("idle") or r.get("idle_count") or 0))
            for r in rows
        ]
        + [1]
    )
    n = len(rows)
    group_w = (ix2 - ix1) / max(n, 1)
    bar_w = max(10, min(24, int(group_w * 0.22)))
    bar_gap = max(5, min(10, int(group_w * 0.06)))

    for idx, r in enumerate(rows):
        p_val = int(r.get("passed") if "passed" in r else r.get("pass_count") or 0)
        f_val = int(r.get("failed") if "failed" in r else r.get("fail_count") or 0)
        i_val = int(r.get("idle") if "idle" in r else r.get("idle_count") or 0)
        cx = int(ix1 + idx * group_w + group_w / 2)
        total_bw = bar_w * 3 + bar_gap * 2
        bx = cx - total_bw // 2
        for val, col in ((p_val, "#16A34A"), (f_val, "#E11D48"), (i_val, "#D97706")):
            bh = max(3 if val > 0 else 0, int((val / max_val) * (chart_h - 8)))
            if bh > 0:
                draw.rounded_rectangle([bx, chart_bot - bh, bx + bar_w, chart_bot], radius=4, fill=col)
            vs = _pdf_compact_num(val)
            vw = draw.textlength(vs, font=fonts["kpi_lbl"])
            if vw > bar_w + bar_gap - 2 and len(str(val)) > 3:
                vs = f"{val / 1000:.1f}k"
                vw = draw.textlength(vs, font=fonts["kpi_lbl"])
            draw.text((bx + bar_w / 2 - vw / 2, max(iy1 + 22, chart_bot - bh - 16)), vs, fill="#240528", font=fonts["kpi_lbl"])
            bx += bar_w + bar_gap

        lbl = _wrap_pdf_text(draw, str(r.get("label") or "-"), fonts["kpi_lbl"], int(group_w - 8), max_lines=2)
        ly = chart_bot + 6
        for ln in lbl:
            lw = draw.textlength(ln, font=fonts["kpi_lbl"])
            draw.text((cx - lw / 2, ly), ln, fill="#3B0B40", font=fonts["kpi_lbl"])
            ly += 15
        pfi_txt = f"{p_val}/{f_val}/{i_val}"
        pw_txt = draw.textlength(pfi_txt, font=fonts["kpi_lbl"])
        if pw_txt <= group_w - 4:
            draw.text((cx - pw_txt / 2, ly), pfi_txt, fill="#665578", font=fonts["kpi_lbl"])


def _pdf_draw_signoff_block(draw, x1, y1, x2, fonts, generated_at_str):
    block_h = 228
    draw.rounded_rectangle([x1, y1, x2, y1 + block_h], radius=14, fill="#FAF6FD", outline="#C59B27", width=3)
    draw.rectangle([x1, y1, x2, y1 + 42], fill="#531459")
    draw.rectangle([x1, y1 + 42, x2, y1 + 46], fill="#C59B27")
    draw.text(
        (x1 + 18, y1 + 11),
        "OFFICIAL CBE EXECUTIVE SIGN-OFF & RELEASE AUTHORIZATION",
        fill="#F3D27A",
        font=fonts["th"],
    )
    att = f"Attestation Date: {generated_at_str}"
    aw = draw.textlength(att, font=fonts["kpi_lbl"])
    draw.text((x2 - aw - 18, y1 + 13), att, fill="#FFFFFF", font=fonts["kpi_lbl"])

    roles = [
        ("1. PREPARED BY (QA LEAD)", "Name / Role:  ____________________________"),
        ("2. REVIEWED BY (CBE DIRECTOR)", "Name / Role:  CBE Director"),
        ("3. EXECUTIVE ENDORSEMENT (CBS MODERNIZATION)", "Name / Role:  ____________________________"),
    ]
    col_gap = 24
    col_w = int((x2 - x1 - 36 - col_gap * 2) / 3)
    cy1 = y1 + 60
    for idx, (r_title, r_sub) in enumerate(roles):
        cx1 = x1 + 18 + idx * (col_w + col_gap)
        cx2 = cx1 + col_w
        draw.rounded_rectangle([cx1 + 2, cy1 + 3, cx2 + 2, cy1 + 151], radius=10, fill="#ECE2F2")
        draw.rounded_rectangle([cx1, cy1, cx2, cy1 + 148], radius=10, fill="#FFFFFF", outline="#D8C2E6", width=2)
        draw.rectangle([cx1, cy1, cx2, cy1 + 5], fill="#531459" if idx != 1 else "#C59B27")
        draw.text((cx1 + 14, cy1 + 14), r_title, fill="#531459", font=fonts["kpi_lbl"])
        draw.text((cx1 + 14, cy1 + 38), r_sub, fill="#240528", font=fonts["cell"])
        draw.text((cx1 + 14, cy1 + 78), "Signature:", fill="#6B7280", font=fonts["kpi_lbl"])
        draw.line([cx1 + 92, cy1 + 94, cx2 - 16, cy1 + 94], fill="#531459", width=2)
        draw.text((cx1 + 14, cy1 + 114), "Date:  _____________________   Seal:", fill="#6B7280", font=fonts["kpi_lbl"])
        if idx == 1:
            sx, sy = cx2 - 42, cy1 + 114
            draw.ellipse([sx - 24, sy - 24, sx + 24, sy + 24], fill="#FAF5FC", outline="#C59B27", width=2)
            draw.ellipse([sx - 18, sy - 18, sx + 18, sy + 18], outline="#531459", width=1)
            sw = draw.textlength("CBE", font=fonts["kpi_lbl"])
            draw.text((sx - sw / 2, sy - 7), "CBE", fill="#531459", font=fonts["kpi_lbl"])


def export_director_report_pdf_response(cases_qs, filters=None, filename="cbe_director_executive_report.pdf"):
    """Generate a multi-page CBE Executive Quality & Readiness PDF synchronized with the Director Report page."""
    from tcms.inventory.charts import build_inventory_chart_context
    from tcms.management.models import Product
    from tcms.testcases.models import TestCase
    from tcms.testplans.models import RegisteredTestType, TestPlan

    chart_ctx = build_inventory_chart_context(cases_qs)
    fonts = _load_pdf_fonts()
    logo_img = _load_cbe_pdf_logo()
    page_w, page_h = 1754, 1240
    margin_x = 54
    header_h = 128
    footer_y = page_h - 58
    timestamp = timezone.now().strftime("%Y-%m-%d %H:%M UTC")

    filters = filters or {}
    scope_parts = []
    dept_val = (filters.get("department") or "").strip()
    if dept_val:
        scope_parts.append(f"Dept: {dict(TestCase.DEPARTMENT_CHOICES).get(dept_val, dept_val)}")
    prod_val = (filters.get("product") or "").strip()
    if prod_val.isdigit():
        prod_name = Product.objects.filter(pk=int(prod_val)).values_list("name", flat=True).first()
        if prod_name:
            scope_parts.append(f"App: {prod_name}")
    plan_val = (filters.get("plan") or "").strip()
    if plan_val.isdigit():
        tp_obj = TestPlan.objects.filter(pk=int(plan_val)).values_list("plan_code", "name").first()
        if tp_obj:
            scope_parts.append(f"Project: {tp_obj[0] or plan_val}")
    res_val = (filters.get("test_result") or "").strip()
    if res_val:
        scope_parts.append(f"Result: {res_val.title()}")
    app_val = (filters.get("approval_status") or "").strip()
    if app_val:
        scope_parts.append(f"Approval: {app_val}")
    auth_val = (filters.get("author") or "").strip()
    if auth_val:
        scope_parts.append(f"Entered By: {auth_val}")
    scope_label = "  |  ".join(scope_parts) if scope_parts else "Scope: All CBE Departments, Applications & Projects"

    meta_txt = f"Cases: {chart_ctx['total_cases']}   |   Projects: {chart_ctx['total_plans']}   |   {timestamp}"
    report_title = "Director Executive Quality & Readiness Report"

    def new_page():
        return _create_cbe_pdf_page(report_title, meta_txt, fonts, logo_img, page_w, page_h, margin_x, header_h)

    pages_and_draws = []
    content_w = page_w - 2 * margin_x

    # ------------------------------------------------------------------
    # PAGE 1: Executive Scope, 8 KPI Scorecards, UAT/SIT Wave Curve & Outcome Donut
    # ------------------------------------------------------------------
    page, draw = new_page()
    y = header_h + 18
    draw.rounded_rectangle([margin_x, y, page_w - margin_x, y + 40], radius=8, fill="#240528", outline="#C59B27", width=2)
    safe_scope = _wrap_pdf_text(draw, f"READ-ONLY EXECUTIVE REPORT  •  {scope_label}", fonts["kpi_lbl"], content_w - 32, max_lines=1)[0]
    draw.text((margin_x + 16, y + 11), safe_scope, fill="#F6D56F", font=fonts["kpi_lbl"])
    y += 54

    kpi_rows = [
        [
            ("TOTAL TEST CASES", str(chart_ctx["total_cases"]), "Portfolio Scope", "#531459"),
            ("CASE PASS RATE", f"{chart_ctx['test_result_pass_pct']}%", f"{chart_ctx['test_result_pass_cases']} Passed", "#15803D"),
            ("EXECUTION PASS RATE", f"{chart_ctx['pass_rate']}%", f"{chart_ctx['total_execs']} Executions", "#531459"),
            ("QA APPROVAL READINESS", f"{chart_ctx['approved_pct']}%", f"{chart_ctx['approved_cases']} Approved", "#A16207"),
        ],
        [
            ("PROJECT NAMES", str(chart_ctx["total_plans"]), f"{chart_ctx['total_runs']} Test Runs", "#3B0B40"),
            ("REGULATORY / NBE", f"{chart_ctx['regulatory_pct']}%", f"{chart_ctx['regulatory_cases']} Cases", "#A16207"),
            ("CRITICAL & HIGH (S1/S2)", str(chart_ctx["critical_high_cases"]), "High-Risk Focus", "#991B1B"),
            ("OPEN DEFECTS / BUGS", str(chart_ctx["open_defects_count"]), f"{chart_ctx['total_defects_count']} Total Logged", "#B45309"),
        ],
    ]
    kgap = 16
    kw = int((content_w - kgap * 3) / 4)
    for row_kpis in kpi_rows:
        for idx, (lbl, val, sub, accent) in enumerate(row_kpis):
            cx = margin_x + idx * (kw + kgap)
            draw.rounded_rectangle([cx, y, cx + kw, y + 86], radius=10, fill="#FAF6FD", outline="#DFCFEB", width=2)
            draw.rectangle([cx, y, cx + kw, y + 5], fill=accent)
            draw.text((cx + 14, y + 12), lbl, fill="#6B2B72", font=fonts["kpi_lbl"])
            draw.text((cx + 14, y + 34), val, fill=accent, font=fonts["kpi_val"])
            sw = draw.textlength(sub, font=fonts["kpi_lbl"])
            draw.text((cx + kw - sw - 14, y + 48), sub, fill="#6B7280", font=fonts["kpi_lbl"])
        y += 100

    y += 8
    dgap = 22
    dw = int((content_w - dgap * 2) / 3)
    d_bot = footer_y - 24
    _pdf_draw_multi_wave_card(
        draw,
        (margin_x, y, margin_x + dw * 2 + dgap, d_bot),
        "1. Total Cases & UAT 1 / UAT 2 / UAT 3 / SIT — Passed, Failed & Idle",
        chart_ctx["uat_sit_breakdown"],
        chart_ctx["uat_sit_wave"],
        fonts,
    )
    _pdf_draw_donut_card(draw, (margin_x + (dw + dgap) * 2, y, page_w - margin_x, d_bot), "Test Result Outcome Mix", chart_ctx["test_result_donut"], fonts, center_label="CASES")
    pages_and_draws.append((page, draw))

    # ------------------------------------------------------------------
    # PAGE 2: Project Name UAT/SIT Breakdown & Executive Posture Donuts
    # ------------------------------------------------------------------
    page, draw = new_page()
    y1 = header_h + 22
    y_mid = y1 + 430
    half_w = int((content_w - 22) / 2)
    _pdf_draw_grouped_bar_card(
        draw,
        (margin_x, y1, margin_x + half_w, y_mid),
        "UAT 1 / UAT 2 / UAT 3 / SIT Cycle Outcomes",
        chart_ctx["uat_sit_breakdown"],
        fonts,
        max_groups=6,
    )
    _pdf_draw_grouped_bar_card(
        draw,
        (margin_x + half_w + 22, y1, page_w - margin_x, y_mid),
        "Project Name Readiness Across UAT 1, UAT 2, UAT 3 & SIT",
        [
            {
                "label": tp["plan_code"],
                "passed": tp.get("cycle_pass", tp.get("pass_count", 0)),
                "failed": tp.get("cycle_fail", tp.get("fail_count", 0)),
                "idle": tp.get("cycle_idle", 0),
            }
            for tp in chart_ctx["top_plans_readiness"]
        ],
        fonts,
        max_groups=6,
    )

    y2 = y_mid + 22
    y_bot = footer_y - 24
    _pdf_draw_donut_card(draw, (margin_x, y2, margin_x + dw, y_bot), "Approval Sign-Off Pipeline", chart_ctx["approval_donut"], fonts, center_label="APPROVAL")
    _pdf_draw_donut_card(draw, (margin_x + dw + dgap, y2, margin_x + dw * 2 + dgap, y_bot), "TestRun Execution Outcomes", chart_ctx["exec_donut"], fonts, center_label="EXECS")
    _pdf_draw_donut_card(draw, (margin_x + (dw + dgap) * 2, y2, page_w - margin_x, y_bot), "Severity / Risk Breakdown", chart_ctx["severity_donut"], fonts, center_label="SEVERITY")
    pages_and_draws.append((page, draw))

    # ------------------------------------------------------------------
    # PAGE 3: Department Multi-Chart (Grouped, Radar, Share) + App Outcomes + Waffle & Funnel
    # ------------------------------------------------------------------
    page, draw = new_page()
    y1 = header_h + 22
    y_mid = y1 + 430
    _pdf_draw_grouped_bar_card(
        draw,
        (margin_x, y1, margin_x + dw, y_mid),
        "Department Passed, Failed & Idle",
        chart_ctx["dept_health_matrix"],
        fonts,
        max_groups=4,
    )
    _pdf_draw_radar_card(
        draw,
        (margin_x + dw + dgap, y1, margin_x + dw * 2 + dgap, y_mid),
        "Department Radar Polygon",
        chart_ctx["dept_radar"],
        fonts,
    )
    _pdf_draw_donut_card(draw, (margin_x + (dw + dgap) * 2, y1, page_w - margin_x, y_mid), "CBE Department Share", chart_ctx["department_donut"], fonts, center_label="DEPTS")

    y2 = y_mid + 22
    y_bot = footer_y - 24
    _pdf_draw_grouped_bar_card(
        draw,
        (margin_x, y2, margin_x + dw, y_bot),
        "Application Table Name Outcomes",
        chart_ctx["app_table_breakdown"],
        fonts,
        max_groups=5,
    )
    _pdf_draw_waffle_card(
        draw,
        (margin_x + dw + dgap, y2, margin_x + dw * 2 + dgap, y_bot),
        "100-Cell Portfolio Readiness Waffle",
        chart_ctx["outcome_waffle"],
        chart_ctx,
        fonts,
    )
    _pdf_draw_funnel_card(
        draw,
        (margin_x + (dw + dgap) * 2, y2, page_w - margin_x, y_bot),
        "Severity Risk Pyramid Funnel (S1-S4)",
        chart_ctx["severity_funnel"],
        chart_ctx["total_cases"],
        fonts,
    )
    pages_and_draws.append((page, draw))

    # ------------------------------------------------------------------
    # PAGE 4: 14-Day Velocity Trend, Distribution Bars & Horizontal Coverage
    # ------------------------------------------------------------------
    page, draw = new_page()
    y = header_h + 22
    b_top_h = 330
    _pdf_draw_trend_card(draw, (margin_x, y, margin_x + dw * 2 + dgap, y + b_top_h), "14-Day Test Case Authoring Velocity", chart_ctx["trend_chart"], fonts)
    _pdf_draw_vbar_card(draw, (margin_x + (dw + dgap) * 2, y, page_w - margin_x, y + b_top_h), "Cases by Application / Product", chart_ctx["product_bars"], fonts)

    y2 = y + b_top_h + 18
    b_mid_h = 310
    _pdf_draw_vbar_card(draw, (margin_x, y2, margin_x + dw, y2 + b_mid_h), "Severity Distribution (S1-S4)", chart_ctx["risk_bars"], fonts)
    _pdf_draw_vbar_card(draw, (margin_x + dw + dgap, y2, margin_x + dw * 2 + dgap, y2 + b_mid_h), "Priority Distribution (P1-P4)", chart_ctx["priority_bars"], fonts)
    _pdf_draw_hbar_card(draw, (margin_x + (dw + dgap) * 2, y2, page_w - margin_x, y2 + b_mid_h), "Test Case Lifecycle Status", chart_ctx["case_status_bars"], fonts)

    y3 = y2 + b_mid_h + 18
    _pdf_draw_hbar_card(draw, (margin_x, y3, margin_x + dw, footer_y - 24), "Top Application Table Volume", chart_ctx["module_bars"], fonts)
    _pdf_draw_hbar_card(draw, (margin_x + dw + dgap, y3, margin_x + dw * 2 + dgap, footer_y - 24), "Top T24 Banking Roles Coverage", chart_ctx["role_bars"], fonts)
    _pdf_draw_hbar_card(draw, (margin_x + (dw + dgap) * 2, y3, page_w - margin_x, footer_y - 24), "Channel Coverage Breakdown", chart_ctx["channel_bars"], fonts)
    pages_and_draws.append((page, draw))

    # ------------------------------------------------------------------
    # PAGE 5+: Department Matrix, Active Project Names & Official Sign-Off
    # ------------------------------------------------------------------
    page, draw = new_page()
    y = header_h + 22
    draw.text((margin_x, y), "CBE DEPARTMENT READINESS HEALTH MATRIX", fill="#3B0B40", font=fonts["th"])
    y += 30

    dept_cols = [
        ("CBE Department", 260),
        ("Prefix", 125),
        ("Projects", 95),
        ("Total", 105),
        ("Pass", 105),
        ("Fail", 105),
        ("Deferred", 120),
        ("Pending", 120),
        ("Critical S1", 130),
        ("Approved", 160),
        ("Regulatory", 130),
        ("Pass %", 191),
    ]
    dx = margin_x
    draw.rectangle([margin_x, y, page_w - margin_x, y + 40], fill="#531459")
    draw.rectangle([margin_x, y + 40, page_w - margin_x, y + 43], fill="#C59B27")
    for chdr, cw in dept_cols:
        draw.text((dx + 10, y + 10), chdr, fill="#FFFFFF", font=fonts["th"])
        dx += cw
    y += 43

    for idx, drow in enumerate(chart_ctx["dept_health_matrix"]):
        row_h = 44
        bg = "#FAF6FD" if idx % 2 == 1 else "#FFFFFF"
        draw.rectangle([margin_x, y, page_w - margin_x, y + row_h], fill=bg, outline="#E8DAF0")
        vals = [
            _wrap_pdf_text(draw, drow["label"], fonts["cell_bold"], 240, max_lines=1)[0],
            drow["prefix"],
            str(drow["plan_count"]),
            str(drow["total"]),
            str(drow["pass_count"]),
            str(drow["fail_count"]),
            str(drow["deferred_count"]),
            str(drow["pending_count"]),
            str(drow["critical_count"]),
            f"{drow['approved_count']} ({drow['approved_pct']}%)",
            str(drow["regulatory_count"]),
            f"{drow['pass_pct']}%",
        ]
        dx = margin_x
        for c_i, (_ch, cw) in enumerate(dept_cols):
            col_c = "#531459" if c_i in (0, 1) else ("#15803D" if c_i == 4 else ("#B91C1C" if c_i == 5 else "#240528"))
            if c_i == 11:
                pct_val = float(drow["pass_pct"] or 0.0)
                draw.rounded_rectangle([dx + 10, y + 15, dx + cw - 72, y + 29], radius=4, fill="#EFE4F4")
                fw = int(((cw - 82) * min(max(pct_val, 0.0), 100.0)) / 100.0)
                if fw > 0:
                    draw.rounded_rectangle([dx + 10, y + 15, dx + 10 + fw, y + 29], radius=4, fill="#531459")
                draw.text((dx + cw - 62, y + 12), vals[c_i], fill="#3B0B40", font=fonts["cell_bold"])
            else:
                draw.text((dx + 10, y + 12), vals[c_i], fill=col_c, font=fonts["cell_bold"] if c_i in (0, 1, 3) else fonts["cell"])
            dx += cw
        y += row_h

    y += 26
    draw.text((margin_x, y), "ACTIVE PROJECT NAMES READINESS", fill="#3B0B40", font=fonts["th"])
    y += 30

    plan_cols = [
        ("Project ID", 130),
        ("Department", 190),
        ("Project Name", 380),
        ("Cases", 85),
        ("UAT 1 (P/F/I)", 145),
        ("UAT 2 (P/F/I)", 145),
        ("UAT 3 (P/F/I)", 145),
        ("SIT (P/F/I)", 145),
        ("Readiness %", 281),
    ]

    def draw_plan_hdr(py):
        px = margin_x
        draw.rectangle([margin_x, py, page_w - margin_x, py + 40], fill="#531459")
        draw.rectangle([margin_x, py + 40, page_w - margin_x, py + 43], fill="#C59B27")
        for chdr, cw in plan_cols:
            draw.text((px + 10, py + 10), chdr, fill="#FFFFFF", font=fonts["th"])
            px += cw
        return py + 43

    y = draw_plan_hdr(y)
    plans_list = chart_ctx["top_plans_readiness"]
    if not plans_list:
        draw.rectangle([margin_x, y, page_w - margin_x, y + 46], fill="#FAF6FD", outline="#E8DAF0")
        draw.text((margin_x + 16, y + 13), "No active Project Names match the selected filter scope.", fill="#6B7280", font=fonts["meta"])
        y += 46
    else:
        for idx, tp in enumerate(plans_list):
            row_h = 42
            if y + row_h > footer_y - 26:
                pages_and_draws.append((page, draw))
                page, draw = new_page()
                y = header_h + 24
                y = draw_plan_hdr(y)
            bg = "#FAF6FD" if idx % 2 == 1 else "#FFFFFF"
            draw.rectangle([margin_x, y, page_w - margin_x, y + row_h], fill=bg, outline="#E8DAF0")
            pvals = [
                tp["plan_code"],
                _wrap_pdf_text(draw, tp["department_label"], fonts["cell"], 172, max_lines=1)[0],
                _wrap_pdf_text(draw, tp["name"], fonts["cell_bold"], 360, max_lines=1)[0],
                str(tp["case_count"]),
                f"{tp.get('uat1_pass', 0)}/{tp.get('uat1_fail', 0)}/{tp.get('uat1_idle', 0)}",
                f"{tp.get('uat2_pass', 0)}/{tp.get('uat2_fail', 0)}/{tp.get('uat2_idle', 0)}",
                f"{tp.get('uat3_pass', 0)}/{tp.get('uat3_fail', 0)}/{tp.get('uat3_idle', 0)}",
                f"{tp.get('sit_pass', 0)}/{tp.get('sit_fail', 0)}/{tp.get('sit_idle', 0)}",
                f"{tp['pass_pct']}%",
            ]
            px = margin_x
            for c_i, (_ch, cw) in enumerate(plan_cols):
                col_c = "#531459" if c_i == 0 else "#240528"
                if c_i == 8:
                    pct_val = float(tp["pass_pct"] or 0.0)
                    draw.rounded_rectangle([px + 10, y + 14, px + cw - 72, y + 28], radius=4, fill="#EFE4F4")
                    fw = int(((cw - 82) * min(max(pct_val, 0.0), 100.0)) / 100.0)
                    if fw > 0:
                        draw.rounded_rectangle([px + 10, y + 14, px + 10 + fw, y + 28], radius=4, fill="#C59B27")
                    draw.text((px + cw - 62, y + 11), pvals[c_i], fill="#3B0B40", font=fonts["cell_bold"])
                else:
                    draw.text((px + 10, y + 11), pvals[c_i], fill=col_c, font=fonts["cell_bold"] if c_i in (0, 2) else fonts["cell"])
                px += cw
            y += row_h

    # Ensure Official Executive Sign-Off Block always has 228px cleanly without crowding footer
    signoff_needed = 248
    if y + signoff_needed > footer_y - 16:
        pages_and_draws.append((page, draw))
        page, draw = new_page()
        y = header_h + 36
    else:
        y = max(y + 24, footer_y - signoff_needed - 14)

    _pdf_draw_signoff_block(draw, margin_x, y, page_w - margin_x, fonts, timestamp)
    pages_and_draws.append((page, draw))

    return _finalize_cbe_pdf_pages(
        pages_and_draws,
        fonts,
        filename=filename,
        footer_text="Commercial Bank of Ethiopia • Executive Quality Governance & Sign-Off Report",
        page_w=page_w,
        page_h=page_h,
        margin_x=margin_x,
    )


def export_plans_xlsx_response(plans_qs, filename="cbe_test_plans.xlsx"):
    """Export TestPlans directory to a CBE-branded Excel workbook with official CBE logo cover."""
    plans = list(
        plans_qs.select_related("product", "product_version", "type", "author").order_by("-pk")
    )
    wb = Workbook()
    ws = wb.active
    ws.title = "Project Names"

    purple_fill = PatternFill(start_color="531459", end_color="531459", fill_type="solid")
    soft_fill = PatternFill(start_color="FAF6FD", end_color="FAF6FD", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True, size=11)
    gold_border = Border(bottom=Side(style="medium", color="C59B27"))

    headers = [
        "Project ID",
        "System Ref",
        "Project Name",
        "Test Type",
        "Linked Cases",
        "Supposed Finish Date",
        "Author",
        "Active",
        "Created",
    ]
    ws.append(headers)
    for col_idx in range(1, len(headers) + 1):
        c = ws.cell(row=1, column=col_idx)
        c.fill = purple_fill
        c.font = header_font
        c.border = gold_border
        c.alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[1].height = 28

    for idx, tp in enumerate(plans, start=2):
        ws.append(
            [
                tp.plan_code or f"TP-{tp.pk}",
                f"TP-{tp.pk}",
                tp.name,
                str(tp.get_test_type_display()),
                tp.cases.count(),
                tp.target_finish_date.strftime("%Y-%m-%d") if tp.target_finish_date else "",
                tp.author.username if tp.author_id else "",
                "Active" if tp.is_active else "Disabled",
                tp.create_date.strftime("%Y-%m-%d") if tp.create_date else "",
            ]
        )
        if idx % 2 == 1:
            for col_idx in range(1, len(headers) + 1):
                ws.cell(row=idx, column=col_idx).fill = soft_fill

    for col in ws.columns:
        col_letter = col[0].column_letter
        max_len = max((len(str(c.value or "")) for c in col), default=12)
        ws.column_dimensions[col_letter].width = min(max(max_len + 3, 14), 48)
    ws.freeze_panes = "A2"

    # Second tab with CBE Logo & Department breakdown
    cover = wb.create_sheet("CBE Official Summary")
    cover.views.sheetView[0].showGridLines = False
    for col_idx in range(1, 7):
        for r_idx in range(1, 5):
            c = cover.cell(row=r_idx, column=col_idx)
            c.fill = purple_fill
            if r_idx == 4:
                c.border = Border(bottom=Side(style="thick", color="C59B27"))
    logo_path = _resolve_cbe_logo_path()
    if logo_path:
        try:
            xl_img = XLImage(logo_path)
            xl_img.width = 76
            xl_img.height = 74
            cover.add_image(xl_img, "A1")
        except OSError:
            pass
    cover.merge_cells("B1:F1")
    cover.merge_cells("B2:F2")
    cover.merge_cells("B3:F3")
    cover["B1"] = "የኢትዮጵያ ንግድ ባንክ • COMMERCIAL BANK OF ETHIOPIA"
    cover["B1"].font = Font(color="F3D27A", bold=True, size=12)
    cover["B2"] = "CBS Modernization Projects Directory"
    cover["B2"].font = Font(color="FFFFFF", bold=True, size=16)
    cover["B3"] = f"Total Projects: {len(plans)} | Exported: {timezone.now().strftime('%Y-%m-%d %H:%M UTC')}"
    cover["B3"].font = Font(color="EBD9F2", size=10)
    cover.column_dimensions["A"].width = 16
    cover.column_dimensions["B"].width = 30
    cover.column_dimensions["C"].width = 18

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    response = HttpResponse(
        buf.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


def export_plans_pdf_response(plans_qs, filename="cbe_test_plans_report.pdf"):
    """Export TestPlans directory to a custom CBE-branded PDF with logo and department breakdown."""
    plans = list(
        plans_qs.select_related("product", "product_version", "type", "author").order_by("-pk")
    )
    fonts = _load_pdf_fonts()
    page_w, page_h = 1754, 1240
    margin_x = 54
    header_h = 128
    footer_y = page_h - 58
    timestamp = timezone.now().strftime("%Y-%m-%d %H:%M UTC")

    logo_img = None
    logo_path = _resolve_cbe_logo_path()
    if logo_path:
        try:
            logo_img = Image.open(logo_path).convert("RGBA")
            logo_img.thumbnail((96, 96), Image.Resampling.LANCZOS)
        except OSError:
            logo_img = None

    cols = [
        ("Project ID", 190),
        ("Project Name", 590),
        ("Test Type", 170),
        ("Cases", 120),
        ("Finish Date", 210),
        ("Author", 210),
        ("Status", 156),
    ]

    def new_page():
        page = Image.new("RGB", (page_w, page_h), "#FFFFFF")
        draw = ImageDraw.Draw(page)
        draw.rectangle([0, 0, page_w, header_h], fill="#531459")
        draw.rectangle([0, header_h, page_w, header_h + 6], fill="#C59B27")
        if logo_img is not None:
            draw.ellipse([margin_x - 3, 13, margin_x + 99, 115], fill="#FFFFFF")
            page.paste(logo_img, (margin_x, 16), logo_img)
        text_x = margin_x + (118 if logo_img is not None else 0)
        draw.text((text_x, 22), "የኢትዮጵያ ንግድ ባንክ  |  COMMERCIAL BANK OF ETHIOPIA", fill="#F3D27A", font=fonts["eyebrow"])
        draw.text((text_x, 54), "CBS Modernization Project Names — Official Directory", fill="#FFFFFF", font=fonts["title"])
        meta_txt = f"Total Projects: {len(plans)}   |   Exported: {timestamp}"
        meta_w = draw.textlength(meta_txt, font=fonts["meta"])
        draw.text((page_w - margin_x - meta_w, 56), meta_txt, fill="#F3D27A", font=fonts["meta"])
        return page, draw

    def draw_header(draw, y):
        x = margin_x
        row_h = 44
        draw.rectangle([margin_x, y, page_w - margin_x, y + row_h], fill="#531459")
        draw.rectangle([margin_x, y + row_h, page_w - margin_x, y + row_h + 3], fill="#C59B27")
        for title, w in cols:
            draw.text((x + 10, y + 12), title, fill="#FFFFFF", font=fonts["th"])
            x += w
        return y + row_h + 3

    pages_and_draws = []
    page, draw = new_page()
    y = draw_header(draw, header_h + 28)

    for idx, tp in enumerate(plans):
        row_vals = [
            tp.plan_code or f"TP-{tp.pk}",
            tp.name,
            str(tp.get_test_type_display()),
            str(tp.cases.count()),
            tp.target_finish_date.strftime("%Y-%m-%d") if tp.target_finish_date else "-",
            tp.author.username if tp.author_id else "-",
            "Active" if tp.is_active else "Disabled",
        ]
        wrapped = [
            _wrap_pdf_text(draw, row_vals[c_i], fonts["cell"], cols[c_i][1] - 20, max_lines=2)
            for c_i in range(len(cols))
        ]
        max_lines = max(len(w) for w in wrapped)
        row_h = max(36, 16 + max_lines * 20)
        if y + row_h > footer_y - 16:
            pages_and_draws.append((page, draw))
            page, draw = new_page()
            y = draw_header(draw, header_h + 24)
        row_bg = "#FAF6FD" if idx % 2 == 1 else "#FFFFFF"
        draw.rectangle([margin_x, y, page_w - margin_x, y + row_h], fill=row_bg, outline="#E8DAF0")
        x = margin_x
        for c_i, (_t, w) in enumerate(cols):
            color = "#531459" if c_i == 0 else ("#166534" if c_i == 5 and tp.is_active else "#240528")
            font_used = fonts["cell_bold"] if c_i in (0, 5) else fonts["cell"]
            for line_idx, line_txt in enumerate(wrapped[c_i]):
                draw.text((x + 10, y + 9 + line_idx * 20), line_txt, fill=color, font=font_used)
            x += w
        y += row_h
    pages_and_draws.append((page, draw))

    total_pages = len(pages_and_draws)
    for page_num, (pg, drw) in enumerate(pages_and_draws, start=1):
        drw.line([margin_x, footer_y - 8, page_w - margin_x, footer_y - 8], fill="#C59B27", width=2)
        drw.text((margin_x, footer_y + 4), "Commercial Bank of Ethiopia • CBS Modernization Quality Assurance", fill="#531459", font=fonts["kpi_lbl"])
        pg_lbl = f"Page {page_num} of {total_pages}"
        pg_w = drw.textlength(pg_lbl, font=fonts["kpi_lbl"])
        drw.text((page_w - margin_x - pg_w, footer_y + 4), pg_lbl, fill="#531459", font=fonts["kpi_lbl"])

    pdf_buf = io.BytesIO()
    rendered_pages = [pg for pg, _ in pages_and_draws]
    rendered_pages[0].save(
        pdf_buf,
        format="PDF",
        save_all=True,
        append_images=rendered_pages[1:],
        resolution=150.0,
    )
    pdf_buf.seek(0)
    response = HttpResponse(pdf_buf.getvalue(), content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


def _build_cbe_t24_workbook(rows_spec, include_validation=True):
    """Build a 10-column CBE T24 / CBS Modernization workbook with 2-row merged header."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Test Cases"

    header_fill = PatternFill(start_color="531459", end_color="531459", fill_type="solid")
    sub_fill = PatternFill(start_color="3B0B40", end_color="3B0B40", fill_type="solid")
    section_fill = PatternFill(start_color="F3ECF7", end_color="F3ECF7", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True, size=11)
    section_font = Font(color="531459", bold=True, size=11)
    gold_border = Border(
        top=Side(style="thin", color="C59B27"),
        bottom=Side(style="medium", color="C59B27"),
        left=Side(style="thin", color="7B2C84"),
        right=Side(style="thin", color="7B2C84"),
    )

    row1 = [
        "Test Case No.",
        "KIWI ID",
        "ROLE",
        "Short Discription",
        "T24 Main Bank Test cases/script",
        "Severity Level",
        "Test Result",
        "",
        "",
        "",
    ]
    row2 = ["", "", "", "", "", "", "Pass", "Fail", "Deffer", "Remark"]
    ws.append(row1)
    ws.append(row2)

    for col_idx in range(1, 7):
        ws.merge_cells(start_row=1, start_column=col_idx, end_row=2, end_column=col_idx)
        for r_idx in (1, 2):
            c = ws.cell(row=r_idx, column=col_idx)
            c.fill = header_fill
            c.font = header_font
            c.border = gold_border
            c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    ws.merge_cells(start_row=1, start_column=7, end_row=1, end_column=10)
    for col_idx in range(7, 11):
        c1 = ws.cell(row=1, column=col_idx)
        c1.fill = header_fill
        c1.font = header_font
        c1.border = gold_border
        c1.alignment = Alignment(horizontal="center", vertical="center")
        c2 = ws.cell(row=2, column=col_idx)
        c2.fill = sub_fill
        c2.font = header_font
        c2.border = gold_border
        c2.alignment = Alignment(horizontal="center", vertical="center")

    ws.row_dimensions[1].height = 24
    ws.row_dimensions[2].height = 22

    for kind, values in rows_spec:
        if kind == "section":
            ws.append([values] + [""] * 9)
            r_num = ws.max_row
            ws.row_dimensions[r_num].height = 22
            for col_idx in range(1, 11):
                c = ws.cell(row=r_num, column=col_idx)
                c.fill = section_fill
                c.font = section_font
        else:
            ws.append(values)
            r_num = ws.max_row
            ws.row_dimensions[r_num].height = 42
            for col_idx in range(1, 11):
                c = ws.cell(row=r_num, column=col_idx)
                align_h = "center" if col_idx in (1, 2, 6, 7, 8, 9) else "left"
                c.alignment = Alignment(horizontal=align_h, vertical="top", wrap_text=True)

    widths = [15, 13, 22, 32, 54, 16, 10, 10, 10, 26]
    for col_idx, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(col_idx)].width = width
    ws.freeze_panes = "A3"

    if include_validation:
        dv = DataValidation(
            type="list",
            formula1='"S1 (Critical),S2 (High),S3 (Medium),S4 (Low)"',
            allow_blank=True,
            showDropDown=False,
        )
        ws.add_data_validation(dv)
        dv.add("F3:F1500")
    return wb


def export_cases_cbe_t24_xlsx_response(
    queryset, filename="cbe_t24_main_bank_test_cases.xlsx", plan=None
):
    """Export test cases in the exact 10-column CBE T24 2-row merged header sheet format."""
    rows_spec = []
    last_section = None
    ordered = queryset.select_related("category").order_by("category__name", "pk")
    for tc in ordered:
        sec_label = tc.banking_module or (
            tc.category.name if tc.category_id and tc.category.name != "--default--" else ""
        )
        if sec_label and sec_label != last_section:
            rows_spec.append(("section", sec_label))
            last_section = sec_label
        res = (tc.test_result or "pending").lower()
        rows_spec.append(
            (
                "row",
                [
                    tc.case_code or f"TC-{tc.pk}",
                    tc.kiwi_id or "",
                    tc.role or "",
                    tc.summary,
                    tc.text or "",
                    tc.get_risk_level_display(),
                    "Pass" if res == "pass" else "",
                    "Fail" if res == "fail" else "",
                    "Deffer" if res == "deferred" else "",
                    tc.notes or "",
                ],
            )
        )
    wb = _build_cbe_t24_workbook(rows_spec, include_validation=True)
    title_str = (
        f"Project {plan.plan_code or f'TP-{plan.pk}'}: {plan.name}"
        if plan
        else "CBE T24 Main Bank Test Cases"
    )
    _attach_cbe_cover_sheet(wb, title_str, list(ordered), plan=plan)
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    response = HttpResponse(
        buf.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


def build_cbe_t24_template_response(fmt="xlsx"):
    """Build a downloadable template matching the exact 10-column CBE T24 entry sheet."""
    sample_rows = [
        ("section", "Core Parameter tables"),
        (
            "row",
            [
                "CBE001",
                "TC-1",
                "BR.MGR / MBB / MBO / CSM.SERVICE",
                "Roles & Access",
                "Verify all role records and access permissions defined and migrated in T24",
                "S1 (Critical)",
                "",
                "",
                "",
                "",
            ],
        ),
        ("section", "CUSTOMER"),
        (
            "row",
            [
                "CBE041",
                "TC-2",
                "Inputter / Authorizer",
                "Create Retail Customer",
                "Verify creating an individual retail customer generates a valid 10-digit CIF",
                "S2 (High)",
                "",
                "",
                "",
                "",
            ],
        ),
    ]
    if fmt == "csv":
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = (
            'attachment; filename="cbe_t24_test_case_template.csv"'
        )
        response.write("\ufeff")
        writer = csv.writer(response)
        writer.writerow(["Test Case No.", "KIWI ID", "ROLE", "Short Discription", "T24 Main Bank Test cases/script", "Severity Level", "Test Result", "", "", ""])
        writer.writerow(["", "", "", "", "", "", "Pass", "Fail", "Deffer", "Remark"])
        for kind, values in sample_rows:
            if kind == "section":
                writer.writerow([values] + [""] * 9)
            else:
                writer.writerow(values)
        return response

    wb = _build_cbe_t24_workbook(sample_rows, include_validation=True)
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    response = HttpResponse(
        buf.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = (
        'attachment; filename="cbe_t24_test_case_template.xlsx"'
    )
    return response


def build_cbe_inventory_template_response(fmt="xlsx"):
    """Build downloadable 5-column CBE Case Inventory Excel/CSV template (System Auto-ID on import)."""
    sample_rows = [
        [
            "Verify Teller Cash Deposit Posting",
            "1. Open T24 Teller Deposit screen\n2. Enter account & amount\n3. Commit and verify ledger posting",
            "S1 (Critical)",
            "Core Banking (T24)",
            "Branch Teller",
            "UAT-Batch-01",
        ],
        [
            "Verify Maker-Checker FX Authorization",
            "1. Inputter creates FX settlement\n2. Authorizer reviews & approves record",
            "S2 (High)",
            "CBE FX Settlement Portal",
            "Inputter / Authorizer",
            "FX-Wave-1",
        ],
    ]
    if fmt == "csv":
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = (
            'attachment; filename="cbe_case_inventory_template.csv"'
        )
        response.write("\ufeff")
        writer = csv.writer(response)
        writer.writerow(CBE_INVENTORY_HEADERS)
        for row in sample_rows:
            writer.writerow(row)
        return response

    wb = Workbook()
    ws = wb.active
    ws.title = "CBE Inventory Cases"

    header_fill = PatternFill(start_color="531459", end_color="531459", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    gold_border = Border(
        bottom=Side(style="medium", color="C59B27"),
        top=Side(style="thin", color="531459"),
        left=Side(style="thin", color="7B2C84"),
        right=Side(style="thin", color="7B2C84"),
    )

    ws.append(CBE_INVENTORY_HEADERS)
    ws.row_dimensions[1].height = 30
    for col_idx in range(1, len(CBE_INVENTORY_HEADERS) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.border = gold_border
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    for row in sample_rows:
        ws.append(row)
        r_num = ws.max_row
        ws.row_dimensions[r_num].height = 46
        for col_idx in range(1, len(CBE_INVENTORY_HEADERS) + 1):
            c = ws.cell(row=r_num, column=col_idx)
            align_h = "center" if col_idx == 3 else "left"
            c.alignment = Alignment(horizontal=align_h, vertical="top", wrap_text=True)

    widths = [36, 54, 18, 26, 22, 24]
    for idx, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = width
    ws.freeze_panes = "A2"

    ref_ws = wb.create_sheet("Dropdown Reference")
    severities = [str(label) for _, label in TestCase.RISK_LEVEL_CHOICES]
    registered_apps = list(
        RegisteredApplication.objects.order_by("name").values_list("name", flat=True)
    ) or ["Core Banking (T24)"]
    roles = [
        "BR.MGR",
        "Inputter",
        "Authorizer",
        "MBB",
        "MBO",
        "Credit Officer",
        "IB Officer",
        "Branch Teller",
    ]
    ref_cols = [
        ("Severity", severities),
        ("Application Table", registered_apps),
        ("ROLE", roles),
    ]
    for col_idx, (title, vals) in enumerate(ref_cols, start=1):
        h = ref_ws.cell(row=1, column=col_idx, value=title)
        h.fill = header_fill
        h.font = header_font
        h.border = gold_border
        ref_ws.column_dimensions[get_column_letter(col_idx)].width = 28
        for r_idx, val in enumerate(vals, start=2):
            ref_ws.cell(row=r_idx, column=col_idx, value=val)

    sev_dv = DataValidation(
        type="list",
        formula1=f"='Dropdown Reference'!$A$2:$A${len(severities) + 1}",
        allow_blank=True,
        showDropDown=False,
    )
    ws.add_data_validation(sev_dv)
    sev_dv.add("C2:C1500")

    app_dv = DataValidation(
        type="list",
        formula1=f"='Dropdown Reference'!$B$2:$B${max(len(registered_apps) + 1, 2)}",
        allow_blank=True,
        showDropDown=False,
    )
    app_dv.errorStyle = "warning"
    ws.add_data_validation(app_dv)
    app_dv.add("D2:D1500")

    role_dv = DataValidation(
        type="list",
        formula1=f"='Dropdown Reference'!$C$2:$C${len(roles) + 1}",
        allow_blank=True,
        showDropDown=False,
    )
    role_dv.errorStyle = "warning"
    ws.add_data_validation(role_dv)
    role_dv.add("E2:E1500")

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    response = HttpResponse(
        buf.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = (
        'attachment; filename="cbe_case_inventory_template.xlsx"'
    )
    return response


def build_import_template_response(fmt="xlsx"):
    """Build a dark-CBE-purple Excel/CSV import template with live DataValidation dropdowns."""
    headers = [label for _, label in TEMPLATE_COLUMNS]
    first_product = Product.objects.order_by("pk").values_list("name", flat=True).first() or "Core Banking (T24)"
    first_plan = TestPlan.objects.filter(is_active=True).order_by("-pk").first()
    plan_sample = f"TP-{first_plan.pk}: {first_plan.name}" if first_plan else ""

    sample_rows = [
        [
            "CBE-CBS-001",
            "Verify real-time internal account-to-account transfer ledger posting",
            first_product,
            "Fund Transfer",
            "Core Banking (T24)",
            "Core Banking (T24)",
            "Critical",
            "Yes",
            "P1",
            "CONFIRMED",
            "In Review",
            "No",
            "REQ-CBS-101",
            "**Preconditions:** Active source & destination CBE accounts.\n1. Initiate internal transfer in CBS\n2. Authorize transaction\n**Expected:** Ledger debit/credit posted atomically and audit event logged.",
            "NBE clearing compliance check applies",
            "Retail Banking",
            plan_sample,
            "",
            "",
            "",
            "",
            "TC-1",
            "Inputter / Authorizer",
            "Pending",
            "Functional",
        ],
        [
            "CBE-MB-002",
            "Verify CBE Birr wallet P2P instant transfer with valid PIN",
            "CBE Mobile Banking",
            "CBE Birr Wallet",
            "Mobile Banking (CBE Birr)",
            "Mobile Banking / CBE Birr",
            "High",
            "Yes",
            "P1",
            "CONFIRMED",
            "Draft",
            "Yes",
            "REQ-MB-204",
            "**Preconditions:** Enrolled CBE Birr customer.\n1. Open Mobile App\n2. Enter recipient & amount\n3. Confirm PIN\n**Expected:** Instant wallet transfer & SMS notification.",
            "Daily transaction cap verified",
            "Retail Banking",
            "",
            "",
            "",
            "tests/mobile/test_p2p_transfer.py",
            "--env=uat",
            "TC-2",
            "Customer / Agent",
            "Pass",
            "Functional",
        ],
    ]

    if fmt == "csv":
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = (
            'attachment; filename="cbs_modernization_import_template.csv"'
        )
        response.write("\ufeff")
        writer = csv.writer(response)
        writer.writerow(headers)
        for row in sample_rows:
            writer.writerow(row)
        return response

    wb = Workbook()
    ws = wb.active
    ws.title = "Test Cases"

    header_fill = PatternFill(start_color="531459", end_color="531459", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True, size=11)
    gold_border = Border(bottom=Side(style="medium", color="C59B27"))
    sample_fill = PatternFill(start_color="FAF7FB", end_color="FAF7FB", fill_type="solid")

    ws.append(headers)
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.border = gold_border
        cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
    ws.row_dimensions[1].height = 30

    for row_idx, row in enumerate(sample_rows, start=2):
        ws.append(row)
        ws.row_dimensions[row_idx].height = 54
        for col_idx in range(1, len(headers) + 1):
            c = ws.cell(row=row_idx, column=col_idx)
            c.alignment = Alignment(vertical="top", wrap_text=True)
            if row_idx % 2 == 1:
                c.fill = sample_fill

    col_widths = [18, 42, 24, 22, 26, 26, 16, 14, 12, 16, 18, 13, 18, 52, 28, 24, 28, 18, 26, 24, 18, 14, 24, 14]
    for col_idx, width in enumerate(col_widths, start=1):
        ws.column_dimensions[get_column_letter(col_idx)].width = width
    ws.freeze_panes = "A2"

    # Sheet 2: Dropdown Reference & Column Mapping Guide
    ref_ws = wb.create_sheet("Dropdown Reference")
    products = list(Product.objects.order_by("name").values_list("name", flat=True)) or [
        "Core Banking (T24)",
        "CBE Mobile Banking",
        "Internet Banking",
        "ATM & POS Switch",
    ]
    priorities = list(Priority.objects.filter(is_active=True).order_by("value").values_list("value", flat=True)) or [
        "P1",
        "P2",
        "P3",
        "P4",
    ]
    statuses = list(TestCaseStatus.objects.order_by("name").values_list("name", flat=True)) or [
        "CONFIRMED",
        "PROPOSED",
        "DISABLED",
        "NEED_UPDATE",
    ]
    modules = list(TestCase.BANKING_MODULE_SUGGESTIONS)
    channels = [str(label) for _, label in TestCase.CHANNEL_CHOICES]
    risks = [str(label) for _, label in TestCase.RISK_LEVEL_CHOICES]
    approvals = [str(label) for _, label in TestCase.APPROVAL_STATUS_CHOICES]
    departments = [str(label) for _, label in TestCase.DEPARTMENT_CHOICES]
    test_results = [str(label) for _, label in TestCase.TEST_RESULT_CHOICES]
    yes_no = ["Yes", "No"]
    plans = [
        f"TP-{tp.pk}: {tp.name}"
        for tp in TestPlan.objects.filter(is_active=True).order_by("-pk")[:100]
    ] or [""]

    ref_columns = [
        ("Products", products),
        ("Banking Modules", modules),
        ("Channels", channels),
        ("Risk Levels", risks),
        ("Yes / No", yes_no),
        ("Priorities", priorities),
        ("Case Statuses", statuses),
        ("Approval Statuses", approvals),
        ("Active Projects", plans),
        ("CBE Departments", departments),
        ("Test Results", test_results),
    ]
    for col_idx, (title, values) in enumerate(ref_columns, start=1):
        hcell = ref_ws.cell(row=1, column=col_idx, value=title)
        hcell.fill = header_fill
        hcell.font = header_font
        hcell.border = gold_border
        ref_ws.column_dimensions[get_column_letter(col_idx)].width = 28
        for r_idx, val in enumerate(values, start=2):
            ref_ws.cell(row=r_idx, column=col_idx, value=val)

    # Column Mapping Guide starting below lists in Reference sheet
    guide_start = max(len(vals) for _, vals in ref_columns) + 3
    guide_headers = ["Excel Column Header", "Database Field", "Requirement", "Import Behavior & Allowed Values"]
    for idx, text in enumerate(guide_headers, start=1):
        c = ref_ws.cell(row=guide_start, column=idx, value=text)
        c.fill = header_fill
        c.font = header_font
        c.border = gold_border
    for offset, row_info in enumerate(COLUMN_GUIDE, start=1):
        for c_idx, val in enumerate(row_info, start=1):
            c = ref_ws.cell(row=guide_start + offset, column=c_idx, value=val)
            c.alignment = Alignment(wrap_text=True, vertical="top")

    # Attach Excel DataValidation dropdowns on rows 2..500 of Sheet 1
    validation_specs = [
        ("C", 1, len(products), False),    # Product
        ("E", 2, len(modules), False),     # Banking Module
        ("F", 3, len(channels), True),     # Channel
        ("G", 4, len(risks), True),        # Risk Level
        ("H", 5, len(yes_no), True),       # Regulatory
        ("I", 6, len(priorities), False),  # Priority
        ("J", 7, len(statuses), False),    # Case Status
        ("K", 8, len(approvals), True),    # Approval Status
        ("L", 5, len(yes_no), True),       # Automated
        ("P", 10, len(departments), True), # Department
        ("X", 11, len(test_results), True), # Test Result
    ]
    if plans and plans[0]:
        validation_specs.append(("Q", 9, len(plans), False))  # Test Plan

    for target_col, ref_col_idx, item_count, strict in validation_specs:
        ref_letter = get_column_letter(ref_col_idx)
        end_row = max(item_count + 1, 2)
        formula = f"='Dropdown Reference'!${ref_letter}$2:${ref_letter}${end_row}"
        dv = DataValidation(
            type="list",
            formula1=formula,
            allow_blank=True,
            showDropDown=False,
        )
        dv.errorStyle = "warning" if not strict else "information"
        ws.add_data_validation(dv)
        dv.add(f"{target_col}2:{target_col}500")

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    response = HttpResponse(
        buf.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = (
        'attachment; filename="cbs_modernization_import_template.xlsx"'
    )
    return response


def _parse_bool(val, default=False):
    if isinstance(val, bool):
        return val
    text = str(val or "").strip().lower()
    if text in {"yes", "true", "1", "y"}:
        return True
    if text in {"no", "false", "0", "n"}:
        return False
    return default


def _normalize_choice(raw, valid_keys, label_map, default):
    text = str(raw or "").strip().lower()
    if not text:
        return default
    if text in valid_keys:
        return text
    if text in label_map:
        return label_map[text]
    for key in valid_keys:
        if key in text or text in key:
            return key
    return default


def _normalize_risk_level(raw, default="medium"):
    text = str(raw or "").strip().lower()
    if not text:
        return default
    for token, key in (
        ("critical", "critical"),
        ("high", "high"),
        ("medium", "medium"),
        ("low", "low"),
        ("s1", "critical"),
        ("s2", "high"),
        ("s3", "medium"),
        ("s4", "low"),
    ):
        if token in text:
            return key
    return _normalize_choice(text, VALID_RISKS, RISK_LABEL_TO_KEY, default)


def _is_subheader_row(cells):
    tokens = {normalize_header(c) for c in cells if c}
    result_cols = tokens & {"result_pass", "result_fail", "result_deferred"}
    return len(result_cols) >= 2 and len(tokens) <= 5


def _is_repeat_header_row(cells):
    first = normalize_header(cells[0]) if cells else ""
    rest = {normalize_header(c) for c in cells[1:] if c}
    return first == "case_code" and bool(rest & {"kiwi_id", "role", "summary", "text"})


def _extract_table_from_rows(raw_rows):
    """Parse 1-row or 2-row merged headers, CBE T24 section rows, and sub-cases cleanly."""
    rows = [
        [str(c).strip() if c is not None else "" for c in row]
        for row in raw_rows
    ]
    start_idx = 0
    while start_idx < len(rows) and not any(rows[start_idx]):
        start_idx += 1
    if start_idx >= len(rows):
        return [], []

    header_row = list(rows[start_idx])
    data_start = start_idx + 1

    # Detect multi-row subheader under 'Test Result' (Pass / Fail / Deffer / Remark), even after blank row
    lookahead = data_start
    while lookahead < len(rows) and lookahead <= data_start + 1 and not any(rows[lookahead]):
        lookahead += 1
    if lookahead < len(rows) and _is_subheader_row(rows[lookahead]):
        sub = rows[lookahead]
        width = max(len(header_row), len(sub))
        header_row += [""] * (width - len(header_row))
        sub += [""] * (width - len(sub))
        for idx, sub_val in enumerate(sub):
            if sub_val:
                header_row[idx] = sub_val
        data_start = lookahead + 1

    canonical_check = {normalize_header(h) for h in header_row if h}
    is_t24_layout = (
        ("case_code" in canonical_check and "summary" in canonical_check)
        and bool(canonical_check & {"result_pass", "result_fail", "result_deferred", "role", "kiwi_id"})
    )

    clean_headers = [h for h in header_row if h]
    code_col = next((i for i, h in enumerate(header_row) if normalize_header(h) == "case_code"), -1)
    summary_col = next((i for i, h in enumerate(header_row) if normalize_header(h) == "summary"), -1)
    text_col = next((i for i, h in enumerate(header_row) if normalize_header(h) == "text"), -1)

    records = []
    current_section = ""
    last_case_code = ""
    last_summary = ""
    sub_counter = 0

    for offset, row in enumerate(rows[data_start:], start=data_start + 1):
        if not any(row):
            continue
        padded = row + [""] * max(0, len(header_row) - len(row))
        if _is_repeat_header_row(padded) or _is_subheader_row(padded):
            continue

        # Single-cell section banner row (col 0 populated, remaining columns blank)
        if (
            len(header_row) >= 4
            and padded[0]
            and not any(padded[1:])
            and not re.match(r"^(?:CBE|TC)[-_]?\d+", padded[0], re.IGNORECASE)
        ):
            current_section = padded[0].strip()[:128]
            continue

        item = {
            header_row[i]: padded[i]
            for i in range(len(header_row))
            if header_row[i]
        }

        if is_t24_layout and code_col >= 0:
            raw_code = padded[code_col].strip()
            raw_summary = padded[summary_col].strip() if summary_col >= 0 else ""
            raw_text = padded[text_col].strip() if text_col >= 0 else ""
            if raw_code:
                last_case_code = raw_code
                sub_counter = 0
            elif last_case_code and (raw_summary or raw_text):
                sub_counter += 1
                item[header_row[code_col]] = f"{last_case_code}.{sub_counter}"

            if raw_summary:
                last_summary = raw_summary
            elif summary_col >= 0 and raw_text:
                fallback_summary = last_summary or raw_text.splitlines()[0][:120].strip()
                if fallback_summary:
                    item[header_row[summary_col]] = fallback_summary

        if current_section:
            item["_section"] = current_section
        item["_row_num"] = offset
        records.append(item)

    return clean_headers, records


def _read_raw_table(uploaded_file):
    """Read raw headers and ordered row dicts from uploaded .xlsx or .csv."""
    name = (uploaded_file.name or "").lower()
    if name.endswith(".xlsx") or name.endswith(".xlsm"):
        wb = load_workbook(uploaded_file, read_only=True, data_only=True)
        ws = wb.active
        return _extract_table_from_rows(list(ws.iter_rows(values_only=True)))

    raw_bytes = uploaded_file.read()
    text = raw_bytes.decode("utf-8-sig", errors="replace")
    reader = csv.reader(io.StringIO(text))
    return _extract_table_from_rows(list(reader))


def inspect_uploaded_file(uploaded_file):
    """Inspect spreadsheet headers, auto-mapped target fields, and sample row values."""
    raw_headers, records = _read_raw_table(uploaded_file)
    suggested_mapping = {}
    for hdr in raw_headers:
        canonical = normalize_header(hdr)
        valid_field_keys = {k for k, _ in IMPORTABLE_FIELDS if k}
        suggested_mapping[hdr] = canonical if canonical in valid_field_keys else ""

    column_infos = []
    for idx, hdr in enumerate(raw_headers):
        sample_val = records[0].get(hdr, "") if records else ""
        column_infos.append(
            {
                "index": idx,
                "raw_header": hdr,
                "mapped_field": suggested_mapping[hdr],
                "sample": sample_val[:80],
            }
        )
    return raw_headers, column_infos, records


def _compose_case_text(mapped_row):
    """Build markdown text either from direct `text` column or separate step columns."""
    direct_text = str(mapped_row.get("text") or "").strip()
    if direct_text:
        return direct_text

    parts = []
    preconditions = str(mapped_row.get("preconditions") or "").strip()
    steps = str(mapped_row.get("steps") or "").strip()
    expected = str(mapped_row.get("expected_result") or "").strip()
    if preconditions:
        parts.append(f"**Preconditions:**\n{preconditions}")
    if steps:
        parts.append(f"**Steps:**\n{steps}")
    if expected:
        parts.append(f"**Expected Result:**\n{expected}")
    return "\n\n".join(parts)


def _resolve_test_plan(raw_plan, product):
    """Resolve a TestPlan from `CBE-TP-01: Name`, `TP-12: Name`, `12`, or exact plan name."""
    val = str(raw_plan or "").strip()
    if not val:
        return None
    head = val.split(":", 1)[0].strip()
    if head:
        by_code = TestPlan.objects.filter(plan_code__iexact=head).first()
        if by_code:
            return by_code
    match = re.match(r"^TP-(\d+)(?:\s*:|$)", val, re.IGNORECASE)
    if match:
        return TestPlan.objects.filter(pk=int(match.group(1))).first()
    if val.isdigit():
        return TestPlan.objects.filter(pk=int(val)).first()
    return (
        TestPlan.objects.filter(name__iexact=val, product=product).first()
        or TestPlan.objects.filter(name__iexact=val).first()
    )


def _remap_records(raw_records, column_map=None):
    """Map raw header keys into canonical database field keys."""
    mapped = []
    for raw in raw_records:
        item = {"_row_num": raw.get("_row_num", "?")}
        for key, val in raw.items():
            if key in {"_row_num", "_section"}:
                continue
            target_field = (
                column_map.get(key)
                if column_map is not None
                else normalize_header(key)
            )
            if not target_field:
                continue
            # Keep first non-empty value if multiple columns target the same field
            if not item.get(target_field):
                item[target_field] = val
        section = str(raw.get("_section") or "").strip()
        if section:
            if not item.get("category"):
                item["category"] = section
            if not item.get("banking_module"):
                item["banking_module"] = section
        mapped.append(item)
    return mapped


def import_cases_from_file(
    uploaded_file,
    actor,
    default_product_id=None,
    default_plan_id=None,
    column_map=None,
    preparsed_records=None,
    source_name=None,
    default_department=None,
    default_remark="",
    default_test_type=None,
    default_tester_id=None,
    force_system_case_code=False,
    force_department=False,
    force_plan=False,
    assigned_codes_out=None,
):
    """Import or update test cases from CSV/XLSX and log the batch in InventoryAuditLog."""
    if preparsed_records is not None:
        raw_records = preparsed_records
        file_label = source_name or "uploaded_spreadsheet"
    else:
        _headers, raw_records = _read_raw_table(uploaded_file)
        file_label = getattr(uploaded_file, "name", None) or source_name or "uploaded_spreadsheet"

    rows = _remap_records(raw_records, column_map=column_map)
    if not rows:
        return 0, 0, ["The uploaded file contains no data rows."]

    default_classification, _ = Classification.objects.get_or_create(
        name="CBE Banking Systems"
    )
    default_product = (
        Product.objects.filter(pk=default_product_id).first()
        if default_product_id
        else Product.objects.order_by("pk").first()
    )
    if default_product is None:
        default_product, _ = Product.objects.get_or_create(
            name="CBE Core Inventory",
            defaults={"classification": default_classification},
        )

    default_plan = (
        TestPlan.objects.filter(pk=default_plan_id).first() if default_plan_id else None
    )
    fallback_tester = (
        User.objects.filter(pk=int(default_tester_id)).first()
        if (default_tester_id and str(default_tester_id).isdigit())
        else None
    )
    default_priority = (
        Priority.objects.filter(is_active=True).order_by("pk").first()
        or Priority.objects.order_by("pk").first()
    )
    default_status = (
        TestCaseStatus.objects.filter(is_confirmed=True).first()
        or TestCaseStatus.objects.order_by("pk").first()
    )

    created = 0
    updated = 0
    errors = []

    for row in rows:
        row_num = row.get("_row_num", "?")
        summary = str(row.get("summary") or "").strip()
        if not summary:
            errors.append(f"Row {row_num}: missing required 'Summary' column value.")
            continue

        product_name = str(row.get("product") or "").strip()
        if product_name:
            product, _ = Product.objects.get_or_create(
                name=product_name[:255],
                defaults={"classification": default_classification},
            )
            RegisteredApplication.objects.get_or_create(
                name=product.name[:255],
                defaults={"created_by": actor},
            )
        else:
            product = default_product

        category_name = str(row.get("category") or "--default--").strip() or "--default--"
        category, _ = Category.objects.get_or_create(
            product=product,
            name=category_name[:255],
        )

        priority_val = str(row.get("priority") or "").strip()
        priority = (
            Priority.objects.filter(value__iexact=priority_val).first()
            if priority_val
            else None
        ) or default_priority

        status_val = str(row.get("case_status") or row.get("status") or "").strip()
        case_status = (
            TestCaseStatus.objects.filter(name__iexact=status_val).first()
            if status_val
            else None
        ) or default_status

        kiwi_id = str(row.get("kiwi_id") or "").strip()[:64]
        role = str(row.get("role") or "").strip()[:255]
        dept_fallback = (
            default_department
            if default_department in VALID_DEPARTMENTS
            else "retail_banking"
        )
        if force_department and default_department in VALID_DEPARTMENTS:
            department = default_department
        else:
            department = _normalize_choice(
                row.get("department"), VALID_DEPARTMENTS, DEPARTMENT_LABEL_TO_KEY, dept_fallback
            )
        if force_system_case_code:
            case_code = TestCase.generate_next_case_code(department)
        else:
            case_code = str(row.get("case_code") or "").strip()[:64]
            if not case_code:
                case_code = TestCase.generate_next_case_code(department)
        raw_tt = str(row.get("test_type") or default_test_type or "").strip()
        test_type = (
            RegisteredTestType.normalize_and_register(raw_tt, actor=actor)
            if raw_tt
            else "functional"
        )
        banking_module = str(row.get("banking_module") or "").strip()[:128]
        channel = _normalize_choice(
            row.get("channel"), VALID_CHANNELS, CHANNEL_LABEL_TO_KEY, "all"
        )
        risk_level = _normalize_risk_level(row.get("risk_level"), "medium")

        test_result = _normalize_choice(
            row.get("test_result"), VALID_TEST_RESULTS, TEST_RESULT_LABEL_TO_KEY, "pending"
        )
        neg_tokens = {"no", "false", "0", "n", "-"}
        if str(row.get("result_pass") or "").strip().lower() not in {"", *neg_tokens}:
            test_result = "pass"
        elif str(row.get("result_fail") or "").strip().lower() not in {"", *neg_tokens}:
            test_result = "fail"
        elif str(row.get("result_deferred") or "").strip().lower() not in {"", *neg_tokens}:
            test_result = "deferred"

        approval_status = _normalize_choice(
            row.get("approval_status"), VALID_APPROVALS, APPROVAL_LABEL_TO_KEY, "draft"
        )
        is_regulatory = _parse_bool(row.get("is_regulatory"), False)
        is_automated = _parse_bool(row.get("is_automated"), False)
        requirement = str(row.get("requirement") or "").strip()[:255]
        text = _compose_case_text(row)
        row_notes = str(row.get("notes") or "").strip()
        batch_remark = str(default_remark or "").strip()
        if batch_remark and row_notes and batch_remark.lower() != row_notes.lower():
            notes = f"{batch_remark} | {row_notes}"
        else:
            notes = row_notes or batch_remark
        extra_link = str(row.get("extra_link") or "").strip()[:200]
        script = str(row.get("script") or "").strip()
        arguments = str(row.get("arguments") or "").strip()

        tester_username = str(row.get("default_tester") or "").strip()
        default_tester = (
            User.objects.filter(username__iexact=tester_username).first()
            if tester_username
            else None
        ) or fallback_tester

        existing = None
        if case_code and not force_system_case_code:
            existing = TestCase.objects.filter(
                case_code__iexact=case_code,
                category__product=product,
            ).first()

        if existing:
            existing.summary = summary[:255]
            existing.category = category
            existing.priority = priority
            existing.case_status = case_status
            if kiwi_id:
                existing.kiwi_id = kiwi_id
            if role:
                existing.role = role
            existing.department = department
            if row.get("test_type") or default_test_type:
                existing.test_type = test_type
            existing.banking_module = banking_module
            existing.channel = channel
            existing.risk_level = risk_level
            if test_result != "pending" or row.get("test_result"):
                existing.test_result = test_result
            existing.is_regulatory = is_regulatory
            existing.approval_status = approval_status
            if approval_status == "approved" and not existing.approved_by_id:
                existing.approved_by = actor
                existing.approved_at = timezone.now()
            existing.is_automated = is_automated
            existing.requirement = requirement
            if text:
                existing.text = text
            if notes:
                existing.notes = notes
            if extra_link:
                existing.extra_link = extra_link
            if script:
                existing.script = script
            if arguments:
                existing.arguments = arguments
            if default_tester is not None:
                existing.default_tester = default_tester
            existing.save()
            tc = existing
            updated += 1
        else:
            tc = TestCase.objects.create(
                summary=summary[:255],
                category=category,
                priority=priority,
                case_status=case_status,
                author=actor,
                default_tester=default_tester,
                case_code=case_code,
                kiwi_id=kiwi_id,
                role=role,
                department=department,
                test_type=test_type,
                banking_module=banking_module,
                channel=channel,
                risk_level=risk_level,
                test_result=test_result,
                is_regulatory=is_regulatory,
                approval_status=approval_status,
                approved_by=actor if approval_status == "approved" else None,
                approved_at=timezone.now() if approval_status == "approved" else None,
                is_automated=is_automated,
                requirement=requirement,
                text=text,
                notes=notes,
                extra_link=extra_link or None,
                script=script or None,
                arguments=arguments or None,
            )
            created += 1

        row_plan = _resolve_test_plan(row.get("test_plan"), product)
        target_plan = default_plan if (force_plan and default_plan) else (row_plan or default_plan)
        if target_plan and not target_plan.cases.filter(pk=tc.pk).exists():
            target_plan.add_case(tc)
        if notes:
            for tag_part in re.split(r"[,|]+", notes):
                cleaned_tag = tag_part.strip()[:255]
                if cleaned_tag:
                    tag_obj, _ = Tag.objects.get_or_create(name=cleaned_tag)
                    tc.add_tag(tag_obj)
        if assigned_codes_out is not None:
            assigned_codes_out.append(tc.case_code)

    InventoryAuditLog.objects.create(
        action="bulk_import",
        notes=f"Imported {created} created, {updated} updated from '{file_label}'",
        actor=actor,
    )
    return created, updated, errors


def delete_cases_from_excel(
    uploaded_file,
    actor,
    default_department=None,
    default_plan_id=None,
    default_remark="",
):
    """Find and delete TestCases matching rows attached in an uploaded .xlsx or .csv file."""
    _headers, raw_records = _read_raw_table(uploaded_file)
    file_label = getattr(uploaded_file, "name", None) or "uploaded_spreadsheet"
    rows = _remap_records(raw_records)
    if not rows:
        return 0, [], ["The uploaded file contains no data rows."]

    base_qs = TestCase.objects.all()
    if default_department in VALID_DEPARTMENTS:
        base_qs = base_qs.filter(department=default_department)
    if default_plan_id and str(default_plan_id).isdigit():
        base_qs = base_qs.filter(plan__pk=int(default_plan_id))
    batch_remark = str(default_remark or "").strip()
    if batch_remark:
        base_qs = base_qs.filter(notes__icontains=batch_remark)

    matched_pks = []
    matched_codes = []
    seen_pks = set()
    warnings = []

    for row in rows:
        row_num = row.get("_row_num", "?")
        case_code = str(row.get("case_code") or "").strip()
        kiwi_id = str(row.get("kiwi_id") or "").strip()
        summary = str(row.get("summary") or "").strip()
        role = str(row.get("role") or "").strip()
        row_dept = str(row.get("department") or "").strip()
        row_plan = str(row.get("test_plan") or "").strip()

        if not (case_code or kiwi_id or summary):
            warnings.append(
                f"Row {row_num}: skipped because Test Case Code, KIWI ID, and Short Description are all empty."
            )
            continue

        row_qs = base_qs
        if row_dept and default_department not in VALID_DEPARTMENTS:
            mapped_dept = _normalize_choice(
                row_dept, VALID_DEPARTMENTS, DEPARTMENT_LABEL_TO_KEY, ""
            )
            if mapped_dept in VALID_DEPARTMENTS:
                row_qs = row_qs.filter(department=mapped_dept)
        if row_plan and not (default_plan_id and str(default_plan_id).isdigit()):
            plan_obj = _resolve_test_plan(row_plan, None)
            if plan_obj:
                row_qs = row_qs.filter(plan__pk=plan_obj.pk)

        hits = TestCase.objects.none()
        if case_code:
            hits = row_qs.filter(case_code__iexact=case_code)
        if not hits.exists() and kiwi_id:
            hits = row_qs.filter(kiwi_id__iexact=kiwi_id)
        if not hits.exists() and summary:
            hits = row_qs.filter(summary__iexact=summary[:255])
            if role and hits.filter(role__iexact=role).exists():
                hits = hits.filter(role__iexact=role)

        found_any = False
        for tc_id, code in hits.distinct().values_list("pk", "case_code"):
            found_any = True
            if tc_id not in seen_pks:
                seen_pks.add(tc_id)
                matched_pks.append(tc_id)
                matched_codes.append(code or f"TC-{tc_id}")
        if not found_any:
            label = case_code or kiwi_id or summary[:60]
            warnings.append(f"Row {row_num}: no matching test case found for '{label}'.")

    if matched_pks:
        TestCase.objects.filter(pk__in=matched_pks).delete()
        InventoryAuditLog.objects.create(
            action="bulk_delete",
            notes=f"Deleted {len(matched_pks)} test case(s) from Excel '{file_label}': {', '.join(matched_codes[:10])}",
            actor=actor,
        )

    return len(matched_pks), matched_codes, warnings


CBE_RUN_HEADERS = [
    "Short Description *",
    "T24 Bank Test / Script",
    "Severity",
    "Department",
    "Application Table",
    "ROLE",
    "Tester",
    "Test Result",
    "Execution Comment",
]


def _resolve_execution_status(raw_result):
    from tcms.testruns.models import TestExecutionStatus

    normalized = _normalize_choice(
        raw_result, VALID_TEST_RESULTS, TEST_RESULT_LABEL_TO_KEY, "pending"
    )
    if normalized == "pass":
        status = (
            TestExecutionStatus.objects.filter(name__iexact="PASSED").first()
            or TestExecutionStatus.objects.filter(weight__gt=0)
            .order_by("-weight")
            .first()
        )
    elif normalized == "fail":
        status = (
            TestExecutionStatus.objects.filter(name__iexact="FAILED").first()
            or TestExecutionStatus.objects.filter(weight__lt=0)
            .order_by("weight")
            .first()
        )
    elif normalized == "deferred":
        status = (
            TestExecutionStatus.objects.filter(name__iexact="BLOCKED").first()
            or TestExecutionStatus.objects.filter(name__iexact="PAUSED").first()
            or TestExecutionStatus.objects.filter(name__iexact="WAIVED").first()
            or TestExecutionStatus.objects.filter(weight=0).first()
        )
    else:
        status = (
            TestExecutionStatus.objects.filter(name__iexact="IDLE").first()
            or TestExecutionStatus.objects.filter(weight=0).order_by("pk").first()
        )
    return normalized, status or TestExecutionStatus.objects.first()


def build_cbe_testrun_template_response(fmt="xlsx"):
    """Build downloadable CBE Test Run Excel/CSV template (system auto-generates IDs)."""
    sample_rows = [
        [
            "Verify UAT Teller Cash Deposit Limit Check",
            "1. Open T24 Teller screen\n2. Post deposit within retail threshold\n3. Verify GL posting",
            "S1 (Critical)",
            "Retail Banking",
            "Core Banking (T24)",
            "Branch Teller",
            "",
            "Pass",
            "Verified in UAT core ledger",
        ],
        [
            "Verify Maker-Checker FX Authorization Workflow",
            "1. Inputter creates FX record\n2. Authorizer validates & commits",
            "S2 (High)",
            "International Banking",
            "CBE FX Settlement Portal",
            "Inputter / Authorizer",
            "",
            "Pending",
            "Awaiting SIT FX feed",
        ],
    ]
    if fmt == "csv":
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = (
            'attachment; filename="cbe_test_run_import_template.csv"'
        )
        response.write("\ufeff")
        writer = csv.writer(response)
        writer.writerow(CBE_RUN_HEADERS)
        for row in sample_rows:
            writer.writerow(row)
        return response

    wb = Workbook()
    ws = wb.active
    ws.title = "CBE Test Run Executions"

    header_fill = PatternFill(start_color="531459", end_color="531459", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    gold_border = Border(
        bottom=Side(style="medium", color="C59B27"),
        top=Side(style="thin", color="531459"),
        left=Side(style="thin", color="7B2C84"),
        right=Side(style="thin", color="7B2C84"),
    )

    ws.append(CBE_RUN_HEADERS)
    ws.row_dimensions[1].height = 30
    for col_idx in range(1, len(CBE_RUN_HEADERS) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.border = gold_border
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    for row in sample_rows:
        ws.append(row)
        r_num = ws.max_row
        ws.row_dimensions[r_num].height = 42
        for col_idx in range(1, len(CBE_RUN_HEADERS) + 1):
            c = ws.cell(row=r_num, column=col_idx)
            c.alignment = Alignment(
                horizontal="center" if col_idx in (3, 8) else "left",
                vertical="top",
                wrap_text=True,
            )

    widths = [38, 50, 16, 22, 24, 20, 18, 15, 32]
    for idx, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = width
    ws.freeze_panes = "A2"

    response = HttpResponse(
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    response["Content-Disposition"] = (
        'attachment; filename="cbe_test_run_import_template.xlsx"'
    )
    wb.save(response)
    return response


def import_executions_for_run_from_file(uploaded_file, test_run, actor):
    """Import Test Run execution rows from Excel/CSV into `test_run`.

    Matches existing TestCases by `case_code`, `kiwi_id`, or `summary` within the run's
    plan/product, or creates a new TestCase linked to `test_run.plan`, then creates
    or updates the corresponding `TestExecution` with the imported result and tester.
    """
    from tcms.testcases.models import TestCasePlan
    from tcms.testruns.models import TestExecution

    _headers, raw_records = _read_raw_table(uploaded_file)
    file_label = getattr(uploaded_file, "name", None) or "test_run_upload"
    rows = _remap_records(raw_records)
    if not rows:
        return 0, 0, ["The uploaded Test Run Excel file contains no data rows."]

    plan = test_run.plan
    product = plan.product if plan else Product.objects.order_by("pk").first()
    if not product:
        classification, _ = Classification.objects.get_or_create(name="Core Banking")
        product = Product.objects.create(
            name="Core Banking (T24)", classification=classification
        )

    default_category, _ = Category.objects.get_or_create(
        name="--default--", product=product
    )
    confirmed_status = (
        TestCaseStatus.objects.filter(is_confirmed=True).order_by("pk").first()
        or TestCaseStatus.objects.order_by("pk").first()
    )
    default_priority = (
        Priority.objects.filter(is_active=True).order_by("pk").first()
        or Priority.objects.order_by("pk").first()
    )

    plan_dept = (getattr(plan, "department", "") or "").strip()
    if plan_dept not in VALID_DEPARTMENTS:
        plan_dept = "retail_banking"
    run_type = RegisteredTestType.normalize_and_register(
        getattr(test_run, "test_type", "") or getattr(plan, "test_type", "") or "functional",
        actor=actor,
    )

    created_execs = 0
    updated_execs = 0
    errors = []
    now = timezone.now()
    existing_max_sortkey = (
        TestExecution.objects.filter(run=test_run)
        .order_by("-sortkey")
        .values_list("sortkey", flat=True)
        .first()
        or 0
    )

    for idx, row in enumerate(rows, start=1):
        row_num = row.get("_row_num", idx)
        case_code = str(row.get("case_code") or "").strip()
        kiwi_id = str(row.get("kiwi_id") or "").strip()
        summary = str(row.get("summary") or "").strip()
        if not (case_code or kiwi_id or summary):
            continue

        row_dept = _normalize_choice(
            row.get("department"), VALID_DEPARTMENTS, DEPARTMENT_LABEL_TO_KEY, plan_dept
        )
        raw_tester = str(row.get("default_tester") or "").strip()
        tester_user = (
            User.objects.filter(username__iexact=raw_tester).first()
            if raw_tester
            else None
        )
        exec_tester = tester_user or test_run.default_tester or actor

        # 1. Match existing TestCase
        tc = None
        if case_code:
            tc = (
                TestCase.objects.filter(case_code__iexact=case_code)
                .order_by("-pk")
                .first()
            )
        if tc is None and kiwi_id:
            tc = (
                TestCase.objects.filter(kiwi_id__iexact=kiwi_id)
                .order_by("-pk")
                .first()
            )
        if tc is None and summary:
            plan_qs = TestCase.objects.filter(summary__iexact=summary[:255])
            if plan:
                tc = plan_qs.filter(plan=plan).first() or plan_qs.first()
            else:
                tc = plan_qs.first()

        # 2. Create TestCase if it doesn't exist yet
        if tc is None:
            if not summary:
                summary = case_code or kiwi_id
            raw_cat = str(row.get("category") or "").strip()
            category = default_category
            if raw_cat:
                category, _ = Category.objects.get_or_create(
                    name=raw_cat[:255], product=product
                )
            app_table = str(row.get("banking_module") or "").strip()
            if app_table:
                RegisteredApplication.objects.get_or_create(
                    name=app_table[:255],
                    defaults={"created_by": actor},
                )
            risk_level = _normalize_risk_level(row.get("risk_level"), "medium")
            raw_type = str(row.get("test_type") or "").strip()
            case_type = (
                RegisteredTestType.normalize_and_register(raw_type, actor=actor)
                if raw_type
                else run_type
            )
            composed_text = _compose_case_text(row)
            tc = TestCase.objects.create(
                summary=summary[:255],
                case_status=confirmed_status,
                category=category,
                priority=default_priority,
                author=actor,
                default_tester=exec_tester,
                text=composed_text,
                notes=str(row.get("notes") or "").strip(),
                script=str(row.get("script") or "").strip(),
                arguments=str(row.get("arguments") or "").strip(),
                department=row_dept,
                test_type=case_type,
                banking_module=app_table[:120],
                role=str(row.get("role") or "").strip()[:150],
                kiwi_id=kiwi_id[:64],
                risk_level=risk_level,
                approval_status="approved",
                approved_by=test_run.approved_by,
                case_code=case_code or TestCase.generate_next_case_code(row_dept),
            )

        if plan and not TestCasePlan.objects.filter(plan=plan, case=tc).exists():
            next_plan_sort = (
                TestCasePlan.objects.filter(plan=plan)
                .order_by("-sortkey")
                .values_list("sortkey", flat=True)
                .first()
                or 0
            ) + 10
            TestCasePlan.objects.create(plan=plan, case=tc, sortkey=next_plan_sort)

        norm_result, exec_status = _resolve_execution_status(row.get("test_result"))
        if norm_result and tc.test_result != norm_result:
            tc.test_result = norm_result
            tc.save(update_fields=["test_result"])

        existing_exec = TestExecution.objects.filter(run=test_run, case=tc).first()
        comment_note = str(row.get("notes") or "").strip()
        if existing_exec is None:
            existing_max_sortkey += 10
            created_list = test_run.create_execution(
                case=tc,
                assignee=exec_tester,
                sortkey=existing_max_sortkey,
            )
            for exec_obj in created_list:
                update_fields = []
                if exec_status and exec_obj.status_id != exec_status.pk:
                    exec_obj.status = exec_status
                    update_fields.append("status")
                if exec_status and exec_status.weight != 0:
                    exec_obj.tested_by = exec_tester
                    exec_obj.start_date = now
                    exec_obj.stop_date = now
                    update_fields.extend(["tested_by", "start_date", "stop_date"])
                if update_fields:
                    exec_obj.save(update_fields=update_fields)
            created_execs += len(created_list)
        else:
            existing_exec.status = exec_status
            if exec_tester:
                existing_exec.assignee = exec_tester
            if exec_status and exec_status.weight != 0:
                existing_exec.tested_by = exec_tester
                if not existing_exec.start_date:
                    existing_exec.start_date = now
                existing_exec.stop_date = now
            existing_exec.save()
            updated_execs += 1

        InventoryAuditLog.objects.create(
            case=tc,
            action="execution_status_changed",
            to_status=exec_status.name if exec_status else norm_result,
            notes=(
                f"Excel import '{file_label}' into {test_run.run_code or f'TR-{test_run.pk}'} "
                f"({test_run.execution_phase})"
                + (f": {comment_note}" if comment_note else "")
            ),
            actor=actor,
        )

    return created_execs, updated_execs, errors
