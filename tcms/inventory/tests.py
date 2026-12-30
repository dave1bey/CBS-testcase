from io import BytesIO

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase as DjangoTestCase
from django.urls import reverse
from openpyxl import Workbook, load_workbook

from tcms.inventory.models import InventoryAuditLog
from tcms.management.models import Classification, Priority, Product
from tcms.testcases.models import (
    Category,
    RegisteredApplication,
    TestCase,
    TestCaseStatus,
)

User = get_user_model()


class TestInventoryFeatures(DjangoTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_superuser(
            username="inv_tester",
            email="inv_tester@cbe.local",
            password="StrongPassword123!",
        )
        cls.classification, _ = Classification.objects.get_or_create(
            name="CBE Banking Systems"
        )
        cls.product, _ = Product.objects.get_or_create(
            name="CBE Mobile Banking",
            defaults={"classification": cls.classification},
        )
        cls.category, _ = Category.objects.get_or_create(
            product=cls.product,
            name="Fund Transfer",
        )
        cls.priority, _ = Priority.objects.get_or_create(value="P1")
        cls.case_status, _ = TestCaseStatus.objects.get_or_create(
            name="CONFIRMED", defaults={"is_confirmed": True}
        )

    def setUp(self):
        self.client.force_login(self.user)

    def test_all_inventory_views_render(self):
        for name in [
            "inventory-explorer",
            "inventory-import-export",
            "inventory-workflow",
            "inventory-analytics",
            "inventory-catalog",
            "inventory-traceability",
            "inventory-releases",
            "inventory-execute",
            "inventory-audit",
            "inventory-gaps",
        ]:
            resp = self.client.get(reverse(name))
            self.assertEqual(resp.status_code, 200, f"{name} did not return 200")
        csv_resp = self.client.get(f"{reverse('inventory-traceability')}?export=csv")
        self.assertEqual(csv_resp.status_code, 200)
        self.assertIn("text/csv", csv_resp["Content-Type"])

    def test_catalog_seed_and_create(self):
        resp = self.client.post(
            reverse("inventory-catalog"),
            {"catalog_action": "seed_cbe_catalog"},
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(Product.objects.filter(name="Retail Banking").exists())
        self.assertTrue(Product.objects.filter(name="Finance and Treasury").exists())
        self.assertTrue(Product.objects.filter(name="Credit").exists())
        self.assertTrue(Product.objects.filter(name="International Banking").exists())

    def test_csv_and_xlsx_import_export_and_workflow(self):
        csv_content = (
            "case_code,summary,product,category,banking_module,channel,risk_level,is_regulatory,priority,status,approval_status,is_automated,requirement,text\n"
            "CBE-MB-101,Transfer between CBE accounts,CBE Mobile Banking,Fund Transfer,Mobile Banking (CBE Birr),mobile,critical,Yes,P1,CONFIRMED,in_review,No,REQ-101,Step 1 -> Pass\n"
        ).encode("utf-8")
        upload = SimpleUploadedFile("cases.csv", csv_content, content_type="text/csv")

        resp = self.client.post(
            reverse("inventory-import-export"),
            {"import_file": upload},
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)

        tc = TestCase.objects.get(case_code="CBE-MB-101")
        self.assertEqual(tc.channel, "mobile")
        self.assertEqual(tc.risk_level, "critical")
        self.assertTrue(tc.is_regulatory)
        self.assertEqual(tc.approval_status, "in_review")

        # Approve via workflow view
        wf_resp = self.client.post(
            reverse("inventory-workflow"),
            {"case_id": tc.pk, "new_status": "approved", "notes": "Reviewed by QA Lead"},
            follow=True,
        )
        self.assertEqual(wf_resp.status_code, 200)
        tc.refresh_from_db()
        self.assertEqual(tc.approval_status, "approved")
        self.assertEqual(tc.approved_by, self.user)
        self.assertTrue(
            InventoryAuditLog.objects.filter(
                case=tc, action="approval_changed", to_status="approved"
            ).exists()
        )

        # Export Excel and verify workbook content
        xlsx_resp = self.client.get(reverse("inventory-export") + "?format=xlsx")
        self.assertEqual(xlsx_resp.status_code, 200)
        wb = load_workbook(BytesIO(xlsx_resp.content))
        ws = wb.active
        self.assertEqual(ws.cell(row=2, column=1).value, "CBE-MB-101")
        self.assertEqual(ws.cell(row=2, column=11).value, "Approved")

        # Verify TestCase detail view renders CBE section and modern sidebar shell
        detail_resp = self.client.get(reverse("testcases-get", args=[tc.pk]))
        self.assertEqual(detail_resp.status_code, 200)
        self.assertContains(detail_resp, "CBE-MB-101")
        self.assertContains(detail_resp, "CBE Inventory & Approval Workflow")
        self.assertContains(detail_resp, 'id="cts-sidebar"')
        self.assertContains(detail_resp, 'class="cts-topbar"')

        # Verify Dashboard and Analytics render CBE SVG donut, bar, and trend graphs
        dash_resp = self.client.get(reverse("core-views-index"))
        self.assertEqual(dash_resp.status_code, 200)
        self.assertContains(dash_resp, "cts-vbar-chart")
        self.assertContains(dash_resp, "cts-donut-svg")

        analytics_resp = self.client.get(reverse("inventory-analytics"))
        self.assertEqual(analytics_resp.status_code, 200)
        self.assertContains(analytics_resp, "cts-vbar-chart")
        self.assertContains(analytics_resp, "cts-donut-svg")
        self.assertContains(analytics_resp, "cts-trend-svg")
        self.assertContains(analytics_resp, "cts-hbar-list")

    def test_excel_template_roundtrip_and_preview_mapping(self):
        # 1. Download official Excel template and verify dropdowns + reference sheet
        tpl_resp = self.client.get(reverse("inventory-template") + "?format=xlsx")
        self.assertEqual(tpl_resp.status_code, 200)
        tpl_wb = load_workbook(BytesIO(tpl_resp.content))
        self.assertIn("Test Cases", tpl_wb.sheetnames)
        self.assertIn("Dropdown Reference", tpl_wb.sheetnames)
        self.assertGreaterEqual(len(tpl_wb["Test Cases"].data_validations.dataValidation), 9)

        # 2. Import the downloaded Excel template directly and confirm all fields populate
        tpl_upload = SimpleUploadedFile(
            "cbs_template.xlsx",
            tpl_resp.content,
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        imp_resp = self.client.post(
            reverse("inventory-import-export"),
            {"import_file": tpl_upload, "import_mode": "direct"},
            follow=True,
        )
        self.assertEqual(imp_resp.status_code, 200)

        tc1 = TestCase.objects.get(case_code="CBE-CBS-001")
        self.assertEqual(tc1.department, "retail_banking")
        self.assertEqual(tc1.channel, "core")
        self.assertEqual(tc1.risk_level, "critical")
        self.assertTrue(tc1.is_regulatory)
        self.assertEqual(tc1.approval_status, "in_review")
        self.assertEqual(tc1.requirement, "REQ-CBS-101")
        self.assertIn("Ledger debit/credit posted atomically", tc1.text)
        self.assertIn("NBE clearing compliance", tc1.notes)

        tc2 = TestCase.objects.get(case_code="CBE-MB-002")
        self.assertTrue(tc2.is_automated)
        self.assertEqual(tc2.script, "tests/mobile/test_p2p_transfer.py")
        self.assertEqual(tc2.arguments, "--env=uat")

        # 3. Preview & custom column mapping flow with arbitrary Excel/CSV headers
        custom_csv = (
            "TC Reference,Scenario Title,Action Steps,Expected Outcome,Module Domain,Department\n"
            "CBE-CUST-777,Verify SWIFT outward MT103 settlement,1. Enter BIC 2. Submit,MT103 queued for settlement,Remittance & SWIFT,International Banking\n"
        ).encode("utf-8")
        custom_upload = SimpleUploadedFile("custom.csv", custom_csv, content_type="text/csv")
        prev_resp = self.client.post(
            reverse("inventory-import-export"),
            {"import_file": custom_upload, "import_mode": "preview"},
        )
        self.assertEqual(prev_resp.status_code, 200)
        self.assertContains(prev_resp, "Verify Column Mapping Before Importing")

        conf_resp = self.client.post(
            reverse("inventory-import-export"),
            {
                "import_mode": "confirm_mapping",
                "map_col_0": "case_code",
                "map_col_1": "summary",
                "map_col_2": "steps",
                "map_col_3": "expected_result",
                "map_col_4": "banking_module",
                "map_col_5": "department",
            },
            follow=True,
        )
        self.assertEqual(conf_resp.status_code, 200)
        cust = TestCase.objects.get(case_code="CBE-CUST-777")
        self.assertEqual(cust.summary, "Verify SWIFT outward MT103 settlement")
        self.assertEqual(cust.department, "international_banking")
        self.assertEqual(cust.banking_module, "Remittance & SWIFT")
        self.assertIn("**Steps:**\n1. Enter BIC 2. Submit", cust.text)
        self.assertIn("**Expected Result:**\nMT103 queued for settlement", cust.text)

    def test_cbe_t24_format_import_template_and_export(self):
        # 1. CBE T24 10-column template downloads with 2-row merged Test Result header
        tpl_resp = self.client.get(
            reverse("inventory-template") + "?format=xlsx&style=cbe_t24"
        )
        self.assertEqual(tpl_resp.status_code, 200)
        tpl_wb = load_workbook(BytesIO(tpl_resp.content))
        ws = tpl_wb["Test Cases"]
        self.assertEqual(ws["A1"].value, "Test Case No.")
        self.assertEqual(ws["B1"].value, "KIWI ID")
        self.assertEqual(ws["C1"].value, "ROLE")
        self.assertEqual(ws["D1"].value, "Short Discription")
        self.assertEqual(ws["E1"].value, "T24 Main Bank Test cases/script")
        self.assertEqual(ws["F1"].value, "Severity Level")
        self.assertEqual(ws["G1"].value, "Test Result")
        self.assertEqual(ws["G2"].value, "Pass")
        self.assertEqual(ws["H2"].value, "Fail")
        self.assertEqual(ws["I2"].value, "Deffer")
        self.assertEqual(ws["J2"].value, "Remark")

        # 2. Import exact CBE T24 Main Bank Excel structure (spacer row + section banners + sub-rows + repeat headers)
        wb = Workbook()
        sheet = wb.active
        sheet.title = "Sheet1"
        sheet.append([
            "Test Case No.",
            "KIWI ID",
            "ROLE",
            "Short Discription ",
            " T24 Main Bank Test cases/script ",
            "Severity Level  ",
            "                     Test Result ",
            None,
            None,
            None,
        ])
        sheet.append([None] * 10)
        sheet.append([None, None, None, None, None, None, "Pass", "Fail", "Deffer", "Remark"])
        sheet.append(["CUSTOMER"] + [None] * 9)
        sheet.append([
            "CBE041",
            "TC-41",
            "BR.MGR",
            "Create Customer",
            "Verify individual customer creation creates 10-digit CIF",
            "S1 (Critical)",
            "X",
            "",
            "",
            "Verified in T24 UAT",
        ])
        sheet.append([
            None,
            None,
            "Inputter",
            None,
            "Verify system rejects invalid national ID on customer onboarding",
            "S4 (low)",
            "",
            "X",
            "",
            "Validation error logged",
        ])
        sheet.append(["Test Case No.", "KIWI ID", "ROLE", "Short Discription", "T24 Main Bank Test cases/script", "Severity Level", "Test Result", None, None, None])
        sheet.append(["RTGS"] + [None] * 9)
        sheet.append([
            "CBE201",
            "TC-201",
            "Officer",
            "RTGS Outward",
            "Verify RTGS outward settlement message generation",
            "S2 (High)",
            "",
            "",
            "Deferred",
            "Pending NBE switch window",
        ])
        buf = BytesIO()
        wb.save(buf)
        buf.seek(0)

        upload = SimpleUploadedFile(
            "CBE_MAIN_BANK_TEST_CASE_v2.xlsx",
            buf.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        imp_resp = self.client.post(
            reverse("inventory-import-export"),
            {"import_file": upload, "import_mode": "direct"},
            follow=True,
        )
        self.assertEqual(imp_resp.status_code, 200)

        tc41 = TestCase.objects.get(case_code="CBE041")
        self.assertEqual(tc41.kiwi_id, "TC-41")
        self.assertEqual(tc41.role, "BR.MGR")
        self.assertEqual(tc41.category.name, "CUSTOMER")
        self.assertEqual(tc41.banking_module, "CUSTOMER")
        self.assertEqual(tc41.risk_level, "critical")
        self.assertEqual(tc41.test_result, "pass")
        self.assertEqual(tc41.notes, "Verified in T24 UAT")

        tc41_sub = TestCase.objects.get(case_code="CBE041.1")
        self.assertEqual(tc41_sub.summary, "Create Customer")
        self.assertEqual(tc41_sub.role, "Inputter")
        self.assertEqual(tc41_sub.category.name, "CUSTOMER")
        self.assertEqual(tc41_sub.risk_level, "low")
        self.assertEqual(tc41_sub.test_result, "fail")
        self.assertEqual(tc41_sub.notes, "Validation error logged")

        tc201 = TestCase.objects.get(case_code="CBE201")
        self.assertEqual(tc201.category.name, "RTGS")
        self.assertEqual(tc201.risk_level, "high")
        self.assertEqual(tc201.test_result, "deferred")

        # 3. Export in CBE T24 10-column layout
        exp_resp = self.client.get(
            reverse("inventory-export") + "?format=xlsx&style=cbe_t24"
        )
        self.assertEqual(exp_resp.status_code, 200)
        exp_wb = load_workbook(BytesIO(exp_resp.content))
        exp_ws = exp_wb["Test Cases"]
        self.assertEqual(exp_ws["G1"].value, "Test Result")
        self.assertEqual(exp_ws["I2"].value, "Deffer")
        exported_vals = [
            cell.value for row in exp_ws.iter_rows(min_row=3) for cell in row if cell.value
        ]
        self.assertIn("CBE041", exported_vals)
        self.assertIn("CUSTOMER", exported_vals)
        self.assertIn("Pass", exported_vals)

        # 4. Web Test Case entry (/cases/new/) shows Test Plan, 4 Depts + prefixes, ROLE, Short Description, T24 Script, Severity Level
        new_get = self.client.get(reverse("testcases-new"))
        self.assertEqual(new_get.status_code, 200)
        for label in (
            "Project ID",
            "Project Name",
            "Department",
            "Retail Banking",
            "Finance and Treasury",
            "Credit",
            "International Banking",
            "CBE-RBB-001+",
            "CBE-FIN-001+",
            "CBE-CR-001+",
            "CBE-IBD-001+",
            "ROLE",
            "Short Description",
            "T24 Main Bank Test cases/script",
            "Severity Level",
            "S1 (Critical)",
            "S2 (High)",
            "S3 (Medium)",
            "S4 (Low)",
        ):
            self.assertContains(new_get, label)
        for excluded in (
            "Setup duration",
            "Default tester",
            "KIWI ID",
            "Test Result",
            "Remark / Notes",
        ):
            self.assertNotContains(new_get, excluded)

        from tcms.testplans.models import PlanType, TestPlan

        plan_type, _ = PlanType.objects.get_or_create(name="System Integration")
        tp1 = TestPlan.objects.create(
            name="CBE Finance & Treasury UAT Plan",
            text="Scope",
            product=self.product,
            product_version=self.product.version.first() or self.product.version.create(value="v1"),
            type=plan_type,
            author=self.user,
            is_active=True,
        )
        tp2 = TestPlan.objects.create(
            name="CBE Credit Core Plan",
            text="Scope",
            product=self.product,
            product_version=tp1.product_version,
            type=plan_type,
            author=self.user,
            is_active=True,
        )

        # Verify /cases/next-code/ fetches plan info and exact available department IDs
        api_ft = self.client.get(
            reverse("testcases-next-code") + f"?plan_id={tp1.pk}&auto_dept=1"
        )
        self.assertEqual(api_ft.status_code, 200)
        self.assertEqual(api_ft.json()["department"], "finance_treasury")
        self.assertEqual(api_ft.json()["next_case_code"], "CBE-FIN-001")
        self.assertEqual(api_ft.json()["plan"]["code"], f"TP-{tp1.pk}")

        for dept_key, expected_id in (
            ("retail_banking", "CBE-RBB-001"),
            ("international_banking", "CBE-IBD-001"),
            ("credit", "CBE-CR-001"),
            ("finance_treasury", "CBE-FIN-001"),
        ):
            r_dept = self.client.get(
                reverse("testcases-next-code") + f"?department={dept_key}"
            )
            self.assertEqual(r_dept.status_code, 200)
            self.assertEqual(r_dept.json()["next_case_code"], expected_id)

        notify_prefix = new_get.context["notify_formset"].prefix
        # Submitting /cases/new/ without a Test Plan is rejected (Test Plan is mandatory)
        no_plan_resp = self.client.post(
            reverse("testcases-new"),
            {
                "author": self.user.pk,
                "department": "finance_treasury",
                "role": "Treasury Inputter",
                "summary": "Should Not Save Without Plan",
                "text": "Missing test plan must fail validation.",
                "risk_level": "high",
                f"{notify_prefix}-TOTAL_FORMS": "0",
                f"{notify_prefix}-INITIAL_FORMS": "0",
                f"{notify_prefix}-MIN_NUM_FORMS": "0",
                f"{notify_prefix}-MAX_NUM_FORMS": "1000",
            },
            follow=True,
        )
        self.assertEqual(no_plan_resp.status_code, 200)
        self.assertContains(no_plan_resp, "Project Name is required")
        self.assertFalse(TestCase.objects.filter(summary="Should Not Save Without Plan").exists())

        new_resp = self.client.post(
            reverse("testcases-new"),
            {
                "author": self.user.pk,
                "from_plan": str(tp1.pk),
                "department": "finance_treasury",
                "test_type": "technical",
                "application_name": "CBE Treasury Core",
                "case_code": "CBE-FIN-001",
                "role": "Treasury Inputter",
                "summary": "Verify FX Settlement Posting",
                "text": "Verify treasury settlement posting workflow in T24.",
                "risk_level": "high",
                f"{notify_prefix}-TOTAL_FORMS": "0",
                f"{notify_prefix}-INITIAL_FORMS": "0",
                f"{notify_prefix}-MIN_NUM_FORMS": "0",
                f"{notify_prefix}-MAX_NUM_FORMS": "1000",
            },
            follow=True,
        )
        self.assertEqual(new_resp.status_code, 200)
        tc_ft1 = TestCase.objects.get(summary="Verify FX Settlement Posting")
        self.assertEqual(tc_ft1.case_code, "CBE-FIN-001")
        self.assertEqual(tc_ft1.department, "finance_treasury")
        self.assertEqual(tc_ft1.test_type, "technical")
        self.assertEqual(tc_ft1.category.product.name, "CBE Treasury Core")
        self.assertEqual(tc_ft1.role, "Treasury Inputter")
        self.assertEqual(tc_ft1.risk_level, "high")
        self.assertTrue(tp1.cases.filter(pk=tc_ft1.pk).exists())
        self.assertContains(new_resp, "CBE-FIN-001")
        self.assertContains(new_resp, "Technical")
        self.assertContains(new_resp, "Finance and Treasury")
        self.assertContains(new_resp, "CBE Treasury Core")

        # Mismatched department ID submitted on create (e.g. CBE-RBB-001 sent for Credit) is rejected and corrected to CBE-CR-001
        mismatch_resp = self.client.post(
            reverse("testcases-new"),
            {
                "author": self.user.pk,
                "from_plan": str(tp2.pk),
                "department": "credit",
                "case_code": "CBE-RBB-001",
                "role": "Credit Analyst",
                "summary": "Verify Credit Guarantee Strict Prefix",
                "text": "Enforce strict CBE-CR ID.",
                "risk_level": "critical",
                f"{notify_prefix}-TOTAL_FORMS": "0",
                f"{notify_prefix}-INITIAL_FORMS": "0",
                f"{notify_prefix}-MIN_NUM_FORMS": "0",
                f"{notify_prefix}-MAX_NUM_FORMS": "1000",
            },
            follow=True,
        )
        self.assertEqual(mismatch_resp.status_code, 200)
        tc_cr1 = TestCase.objects.get(summary="Verify Credit Guarantee Strict Prefix")
        self.assertEqual(tc_cr1.case_code, "CBE-CR-001")

        # Duplicate / stale submitted ID automatically advances to next free CBE-FIN-002
        dup_resp = self.client.post(
            reverse("testcases-new"),
            {
                "author": self.user.pk,
                "from_plan": str(tp1.pk),
                "department": "finance_treasury",
                "case_code": "CBE-FIN-001",
                "role": "Treasury Authorizer",
                "summary": "Verify FX Authorization",
                "text": "Authorize FX entry.",
                "risk_level": "critical",
                f"{notify_prefix}-TOTAL_FORMS": "0",
                f"{notify_prefix}-INITIAL_FORMS": "0",
                f"{notify_prefix}-MIN_NUM_FORMS": "0",
                f"{notify_prefix}-MAX_NUM_FORMS": "1000",
            },
            follow=True,
        )
        self.assertEqual(dup_resp.status_code, 200)
        tc_ft2 = TestCase.objects.get(summary="Verify FX Authorization")
        self.assertEqual(tc_ft2.case_code, "CBE-FIN-002")

        # Editing department of CBE-FIN-002 -> international_banking automatically moves ID to CBE-IBD-001
        edit_ft_get = self.client.get(reverse("testcases-edit", args=[tc_ft2.pk]))
        edit_ft_prefix = edit_ft_get.context["notify_formset"].prefix
        self.client.post(
            reverse("testcases-edit", args=[tc_ft2.pk]),
            {
                "author": self.user.pk,
                "from_plan": str(tp1.pk),
                "department": "international_banking",
                "case_code": "CBE-FIN-002",
                "role": "IB Officer",
                "summary": "Verify FX Authorization",
                "text": "Moved to IBD.",
                "risk_level": "critical",
                f"{edit_ft_prefix}-TOTAL_FORMS": "0",
                f"{edit_ft_prefix}-INITIAL_FORMS": "0",
                f"{edit_ft_prefix}-MIN_NUM_FORMS": "0",
                f"{edit_ft_prefix}-MAX_NUM_FORMS": "1000",
            },
            follow=True,
        )
        tc_ft2.refresh_from_db()
        self.assertEqual(tc_ft2.case_code, "CBE-IBD-001")

        # System-wide TestCase.objects.create without case_code (or mismatched prefix) allocates next valid dept ID
        ib_case = TestCase.objects.create(
            summary="Verify SWIFT MT103 Inward",
            category=self.category,
            priority=self.priority,
            case_status=self.case_status,
            author=self.user,
            department="international_banking",
            case_code="CBE-RBB-099",
            role="IB Officer",
        )
        self.assertEqual(ib_case.case_code, "CBE-IBD-002")

        # 6. Verify TestPlan IDs are auto-generated as CBE-TP-01+ with no CBE Department on TestPlan form/detail
        self.assertEqual(tp1.plan_code, "CBE-TP-01")
        self.assertEqual(tp2.plan_code, "CBE-TP-02")
        plan_new_get = self.client.get(reverse("plans-new"))
        self.assertEqual(plan_new_get.status_code, 200)
        self.assertContains(plan_new_get, "CBE-TP-03")
        for removed in (
            "TP-RBB-001+",
            "TP-FT-001+",
            "TP-CR-001+",
            "TP-IBD-001+",
            "CBE Department",
            "id_department",
            "Parent Plan ID",
            "Reference link",
            "id_reference_link",
            "input-select-parent",
            "id_product",
            "id_version",
            "id_type",
            "Plan Type",
        ):
            self.assertNotContains(plan_new_get, removed)

        r_plan_code = self.client.get(reverse("plans-next-code"))
        self.assertEqual(r_plan_code.status_code, 200)
        self.assertEqual(r_plan_code.json()["prefix"], "CBE-TP")
        self.assertEqual(r_plan_code.json()["next_plan_code"], "CBE-TP-03")

        tp_notify_prefix = plan_new_get.context["notify_formset"].prefix
        plan_post = self.client.post(
            reverse("plans-new"),
            {
                "author": self.user.pk,
                "plan_code": "TP-RBB-099",
                "name": "CBE International Banking UAT Plan",
                "is_active": "on",
                "text": "International trade and remittance scope.",
                f"{tp_notify_prefix}-TOTAL_FORMS": "1",
                f"{tp_notify_prefix}-INITIAL_FORMS": "0",
                f"{tp_notify_prefix}-MIN_NUM_FORMS": "0",
                f"{tp_notify_prefix}-MAX_NUM_FORMS": "1",
            },
            follow=True,
        )
        self.assertEqual(plan_post.status_code, 200)
        tp_ibd = TestPlan.objects.get(name="CBE International Banking UAT Plan")
        self.assertEqual(tp_ibd.department, "")
        self.assertEqual(tp_ibd.plan_code, "CBE-TP-03")
        self.assertContains(plan_post, "CBE-TP-03")
        self.assertNotContains(plan_post, "CBE Department")
        self.assertNotContains(plan_post, "Plan Type")
        self.assertContains(plan_post, "cbe-detail-hero")

        plan_edit_get = self.client.get(reverse("plan-edit", args=[tp_ibd.pk]))
        self.assertEqual(plan_edit_get.status_code, 200)
        self.assertContains(plan_edit_get, "CBE-TP-03")
        self.assertNotContains(plan_edit_get, "Plan Type")

        r_plan_code_2 = self.client.get(reverse("plans-next-code"))
        self.assertEqual(r_plan_code_2.json()["next_plan_code"], "CBE-TP-04")

        # Selecting CBE-TP-03 in TestCase /cases/next-code/ infers international_banking -> CBE-IBD-003
        tc_from_tp = self.client.get(
            reverse("testcases-next-code") + f"?plan_id={tp_ibd.plan_code}&auto_dept=1"
        )
        self.assertEqual(tc_from_tp.status_code, 200)
        self.assertEqual(tc_from_tp.json()["department"], "international_banking")
        self.assertEqual(tc_from_tp.json()["next_case_code"], "CBE-IBD-003")

        # Search TestPlans page renders CBE hero + filter card
        plan_search = self.client.get(reverse("plans-search"))
        self.assertEqual(plan_search.status_code, 200)
        self.assertContains(plan_search, "Project Names Directory & Search")

        # 7. Verify CBE Official PDF Export (?format=pdf), bulk export_pdf, and Excel CBE Official Summary tab
        pdf_resp = self.client.get(reverse("inventory-export") + "?format=pdf")
        self.assertEqual(pdf_resp.status_code, 200)
        self.assertEqual(pdf_resp["Content-Type"], "application/pdf")
        self.assertTrue(pdf_resp.content.startswith(b"%PDF-"))

        bulk_pdf_resp = self.client.post(
            reverse("inventory-explorer"),
            {"case_ids": [str(tc_ft1.pk), str(tc_cr1.pk)], "bulk_action": "export_pdf"},
        )
        self.assertEqual(bulk_pdf_resp.status_code, 200)
        self.assertEqual(bulk_pdf_resp["Content-Type"], "application/pdf")
        self.assertTrue(bulk_pdf_resp.content.startswith(b"%PDF-"))

        full_xlsx = self.client.get(reverse("inventory-export") + "?format=xlsx")
        self.assertEqual(full_xlsx.status_code, 200)
        full_wb = load_workbook(BytesIO(full_xlsx.content))
        self.assertIn("CBE Official Summary", full_wb.sheetnames)
        self.assertGreaterEqual(len(full_wb["CBE Official Summary"]._images), 1)

        # 8. Verify TestPlan detail & directory CBE PDF and Excel exports (with embedded CBE logo)
        plan_pdf = self.client.get(reverse("plan-export", args=[tp_ibd.pk]) + "?format=pdf")
        self.assertEqual(plan_pdf.status_code, 200)
        self.assertEqual(plan_pdf["Content-Type"], "application/pdf")
        self.assertTrue(plan_pdf.content.startswith(b"%PDF-"))

        plan_xlsx = self.client.get(reverse("plan-export", args=[tp_ibd.pk]) + "?format=xlsx")
        self.assertEqual(plan_xlsx.status_code, 200)
        plan_wb = load_workbook(BytesIO(plan_xlsx.content))
        self.assertIn("CBE Official Summary", plan_wb.sheetnames)
        self.assertGreaterEqual(len(plan_wb["CBE Official Summary"]._images), 1)

        plans_dir_pdf = self.client.get(reverse("plans-export") + "?format=pdf")
        self.assertEqual(plans_dir_pdf.status_code, 200)
        self.assertEqual(plans_dir_pdf["Content-Type"], "application/pdf")
        self.assertTrue(plans_dir_pdf.content.startswith(b"%PDF-"))

        plans_dir_xlsx = self.client.get(reverse("plans-export") + "?format=xlsx")
        self.assertEqual(plans_dir_xlsx.status_code, 200)
        plans_dir_wb = load_workbook(BytesIO(plans_dir_xlsx.content))
        self.assertIn("Project Names", plans_dir_wb.sheetnames)
        self.assertIn("CBE Official Summary", plans_dir_wb.sheetnames)
        self.assertGreaterEqual(len(plans_dir_wb["CBE Official Summary"]._images), 1)

        # 9. Verify /cases/new/ removes Applications Directory Table & seed data, uses clean dropdown + plus add, and /cases/search/
        new_case_before = self.client.get(reverse("testcases-new"))
        self.assertEqual(new_case_before.status_code, 200)
        self.assertNotContains(new_case_before, "Applications Directory Table")
        self.assertNotContains(new_case_before, '<option value="CBE Mobile Banking"')
        self.assertContains(new_case_before, '<option value="CBE Treasury Core"')
        self.assertNotContains(new_case_before, "cbe-new-app-table")
        for txt in (
            "id_application_name",
            "cbe-add-app-toggle",
            "cbe-new-app-creator",
            "cbe-new-app-input",
            "cbe-save-app-btn",
            "id_test_type",
            "cbe-add-testtype-toggle",
            "cbe-new-testtype-creator",
            "cbe-save-testtype-btn",
            "__add_new__",
            '<button type="button" class="cbe-role-chip" data-role="BR.MGR">',
        ):
            self.assertContains(new_case_before, txt)

        reg_resp = self.client.post(
            reverse("testcases-register-app"),
            {"name": "CBE Registered Digital Portal"},
        )
        self.assertEqual(reg_resp.status_code, 200)
        self.assertTrue(reg_resp.json()["ok"])
        self.assertTrue(reg_resp.json()["created"])
        self.assertTrue(Product.objects.filter(name="CBE Registered Digital Portal").exists())

        new_case_after = self.client.get(reverse("testcases-new"))
        self.assertEqual(new_case_after.status_code, 200)
        self.assertContains(new_case_after, '<option value="CBE Registered Digital Portal"')

        search_resp = self.client.get(reverse("testcases-search"))
        self.assertEqual(search_resp.status_code, 200)
        self.assertNotContains(search_resp, "cbe-search-app-table")
        self.assertNotContains(search_resp, "Applications Table")
        for col_hdr in (
            "Summary & Short Description",
            "Priority & Severity",
            "Division",
            "<th>Test Type</th>",
            "id_test_type_filter",
            "Application Name",
            "ID (Case No.)",
            "Severity Level",
            "Entered By (User / Author)",
            "cbe-author-suggestions",
            "<th>Entered By</th>",
        ):
            self.assertContains(search_resp, col_hdr)

        from tcms.rpc.api.testcase import filter as rpc_testcase_filter

        filtered_rows = rpc_testcase_filter({"case_code__iexact": "CBE-FIN-001"})
        self.assertEqual(len(filtered_rows), 1)
        self.assertEqual(filtered_rows[0]["department"], "finance_treasury")
        self.assertEqual(filtered_rows[0]["test_type"], "technical")
        self.assertEqual(filtered_rows[0]["risk_level"], "high")
        self.assertEqual(filtered_rows[0]["category__product__name"], "CBE Treasury Core")

        author_rows = rpc_testcase_filter(
            {"author__username__icontains": self.user.username[1:4]}
        )
        self.assertGreaterEqual(len(author_rows), 1)
        self.assertEqual(author_rows[0]["author__username"], self.user.username)

        inv_author_resp = self.client.get(
            reverse("inventory-explorer") + f"?author={self.user.pk}"
        )
        self.assertEqual(inv_author_resp.status_code, 200)
        self.assertGreaterEqual(inv_author_resp.context["total_filtered"], 1)

        # 5. Edit TestCase by typing Test Plan ID (e.g. TP-<id>), updating ROLE/department while preserving imported fields
        tc41.refresh_from_db()
        edit_get = self.client.get(reverse("testcases-edit", args=[tc41.pk]))
        self.assertEqual(edit_get.status_code, 200)
        edit_notify_prefix = edit_get.context["notify_formset"].prefix
        edit_resp = self.client.post(
            reverse("testcases-edit", args=[tc41.pk]),
            {
                "author": self.user.pk,
                "test_plan_id": f"TP-{tp2.pk}",
                "department": "credit",
                "role": "Credit Officer",
                "summary": "Create Customer Updated",
                "text": "Updated T24 customer creation script.",
                "risk_level": "critical",
                f"{edit_notify_prefix}-TOTAL_FORMS": "0",
                f"{edit_notify_prefix}-INITIAL_FORMS": "0",
                f"{edit_notify_prefix}-MIN_NUM_FORMS": "0",
                f"{edit_notify_prefix}-MAX_NUM_FORMS": "1000",
            },
            follow=True,
        )
        self.assertEqual(edit_resp.status_code, 200)
        tc41.refresh_from_db()
        self.assertEqual(tc41.department, "credit")
        self.assertEqual(tc41.risk_level, "critical")
        self.assertEqual(tc41.case_code, "CBE041")
        self.assertEqual(tc41.kiwi_id, "TC-41")
        self.assertEqual(tc41.role, "Credit Officer")
        self.assertEqual(tc41.test_result, "pass")
        self.assertTrue(tp2.cases.filter(pk=tc41.pk).exists())

    def test_director_user_read_only_routing_and_executive_reports(self):
        from django.contrib.auth import get_user_model
        from django.core.management import call_command
        from tcms.testplans.models import TestPlan

        call_command("setup_director_user")

        director = get_user_model().objects.get(username="director")
        self.assertFalse(director.is_staff)
        self.assertFalse(director.is_superuser)
        self.assertTrue(director.groups.filter(name="Director").exists())
        self.assertTrue(director.has_perm("testcases.view_testcase"))
        self.assertTrue(director.has_perm("testplans.view_testplan"))
        self.assertFalse(director.has_perm("testcases.add_testcase"))
        self.assertFalse(director.has_perm("testcases.change_testcase"))
        self.assertFalse(director.has_perm("testcases.delete_testcase"))
        self.assertFalse(director.has_perm("testplans.add_testplan"))

        # Standard non-director admin user renders normal dashboard and can view Director Report
        dash_admin = self.client.get(reverse("core-views-index"))
        self.assertEqual(dash_admin.status_code, 200)

        # Log in as read-only CBE Director
        self.client.logout()
        self.assertTrue(self.client.login(username="director", password="Director@123"))

        # Home '/' redirects directly to the Director Executive Report
        root_resp = self.client.get(reverse("core-views-index"))
        self.assertEqual(root_resp.status_code, 302)
        self.assertEqual(root_resp.url, reverse("director-report"))

        report_resp = self.client.get(reverse("director-report"))
        self.assertEqual(report_resp.status_code, 200)
        for text in (
            "Director Executive Quality & Readiness Report",
            "Director Executive Portal",
            "Test Result Outcome Mix",
            "CBE Department Share",
            "Approval Sign-Off Pipeline",
            "TestRun Execution Outcomes",
            "Severity / Risk Breakdown",
            "14-Day Test Case Authoring Velocity",
            "Top T24 Banking Roles Coverage",
            "CBE Department Readiness Health Matrix",
            "Active Project Names Readiness",
            "OFFICIAL CBE EXECUTIVE SIGN-OFF",
            "cts-exec-kpi-grid",
            "cts-spotlight-grid",
            "cbe_logo.png",
        ):
            self.assertContains(report_resp, text)
        self.assertNotContains(report_resp, "Regulatory &amp; NBE Mix")
        self.assertNotContains(report_resp, "Regulatory & NBE Mix")
        self.assertNotContains(report_resp, "Automation vs Manual Coverage")

        # Navbar strictly hides create & admin actions for Director
        for hidden_nav in (
            "Quick Create",
            "System Admin",
            "Catalog Manager",
            "Execution Workbench",
        ):
            self.assertNotContains(report_resp, hidden_nav)

        # Scope filtering & ordered graph hierarchy (1: Total/UAT/SIT -> 2: Department -> 3: Application Table)
        self.assertContains(report_resp, "cbe-director-uat-sit")
        self.assertContains(report_resp, "cbe-uat-wave-panel")
        self.assertContains(report_resp, "cbe-uat-rings-grid")
        self.assertContains(report_resp, "cbe-director-plan-uat-sit")
        self.assertContains(report_resp, "cbe-director-department")
        self.assertContains(report_resp, "cbe-dept-radar")
        self.assertContains(report_resp, "cbe-director-app-table")
        self.assertContains(report_resp, "cbe-outcome-waffle")
        self.assertContains(report_resp, "cbe-severity-funnel")
        self.assertContains(report_resp, "UAT 1")
        self.assertContains(report_resp, "UAT 2")
        self.assertContains(report_resp, "UAT 3")
        self.assertContains(report_resp, "SIT (All)")
        self.assertContains(report_resp, "Idle (Not Tested)")
        html_body = report_resp.content.decode("utf-8")
        section1_html = html_body[
            html_body.index('id="cbe-director-uat-sit"') : html_body.index('id="cbe-director-plan-uat-sit"')
        ]
        self.assertNotIn("cbe-grouped-bars-grid", section1_html)
        self.assertLess(
            html_body.index('id="cbe-director-uat-sit"'),
            html_body.index('id="cbe-director-department"'),
        )
        self.assertLess(
            html_body.index('id="cbe-director-department"'),
            html_body.index('id="cbe-director-app-table"'),
        )
        # Ensure UAT/SIT showcase graph appears BEFORE the KPI scorecard grid on the page
        self.assertLess(
            html_body.index('id="cbe-director-uat-sit"'),
            html_body.index('cts-exec-kpi-grid'),
        )

        filtered_resp = self.client.get(
            reverse("director-report") + "?department=finance_treasury"
        )
        self.assertEqual(filtered_resp.status_code, 200)

        # Read-only Executive PDF (with KPIs, vector graphs, matrices, and sign-off) & CBE exports succeed for Director
        exec_pdf = self.client.get(reverse("director-report-pdf"))
        self.assertEqual(exec_pdf.status_code, 200)
        self.assertEqual(exec_pdf["Content-Type"], "application/pdf")
        self.assertTrue(exec_pdf.content.startswith(b"%PDF-"))
        self.assertGreaterEqual(exec_pdf.content.count(b"/Type /Page"), 5)  # Pages catalog + >=4 rendered pages
        self.assertGreater(len(exec_pdf.content), 20000)

        exec_pdf_filtered = self.client.get(
            reverse("director-report-pdf") + "?department=finance_treasury"
        )
        self.assertEqual(exec_pdf_filtered.status_code, 200)
        self.assertEqual(exec_pdf_filtered["Content-Type"], "application/pdf")
        self.assertTrue(exec_pdf_filtered.content.startswith(b"%PDF-"))

        cases_pdf = self.client.get(reverse("inventory-export") + "?format=pdf")
        self.assertEqual(cases_pdf.status_code, 200)
        self.assertEqual(cases_pdf["Content-Type"], "application/pdf")

        plans_pdf = self.client.get(reverse("plans-export") + "?format=pdf")
        self.assertEqual(plans_pdf.status_code, 200)
        self.assertEqual(plans_pdf["Content-Type"], "application/pdf")

        # Write / create views remain blocked (Django @permission_required redirects 302 or returns 403)
        tc_before = TestCase.objects.count()
        tp_before = TestPlan.objects.count()
        self.assertIn(self.client.get(reverse("testcases-new")).status_code, (302, 403))
        self.assertIn(self.client.get(reverse("plans-new")).status_code, (302, 403))
        self.assertIn(
            self.client.post(reverse("testcases-new"), {"summary": "Blocked"}).status_code,
            (302, 403),
        )
        self.assertEqual(TestCase.objects.count(), tc_before)
        self.assertEqual(TestPlan.objects.count(), tp_before)

    def test_testplan_search_strict_six_filters_finish_date_and_attachments(self):
        from datetime import date
        from attachments.models import Attachment
        from django.contrib.contenttypes.models import ContentType
        from django.core.files.uploadedfile import SimpleUploadedFile
        from tcms.management.models import Version
        from tcms.rpc.api.testplan import filter as rpc_testplan_filter
        from tcms.testplans.models import PlanType, TestPlan

        ptype = PlanType.objects.create(name="Executive UAT")
        ver, _ = Version.objects.get_or_create(value="v1.0", product=self.product)
        tp_a = TestPlan.objects.create(
            name="Plan Alpha Finish Soon",
            department="retail_banking",
            plan_code="TP-RBB-101",
            target_finish_date=date(2026, 12, 20),
            author=self.user,
            product=self.product,
            product_version=ver,
            type=ptype,
        )
        tp_b = TestPlan.objects.create(
            name="Plan Beta Later Finish",
            department="credit",
            plan_code="TP-CR-102",
            target_finish_date=date(2027, 1, 15),
            author=self.user,
            product=self.product,
            product_version=ver,
            type=ptype,
        )
        tc1 = TestCase.objects.create(
            summary="Case 1 for Alpha",
            category=self.category,
            priority=self.priority,
            case_status=self.case_status,
            author=self.user,
            department="retail_banking",
        )
        tc2 = TestCase.objects.create(
            summary="Case 2 for Alpha",
            category=self.category,
            priority=self.priority,
            case_status=self.case_status,
            author=self.user,
            department="retail_banking",
        )
        tp_a.add_case(tc1)
        tp_a.add_case(tc2)

        Attachment.objects.create(
            content_type=ContentType.objects.get_for_model(TestPlan),
            object_id=str(tp_a.pk),
            creator=self.user,
            attachment_file=SimpleUploadedFile("uat_signoff.txt", b"signed"),
        )

        # /plan/search/ renders ONLY the 6 requested filters
        search_resp = self.client.get(reverse("plans-search"))
        self.assertEqual(search_resp.status_code, 200)
        for present in (
            "id_plan_code",
            "id_name",
            "id_author",
            "id_min_cases",
            "id_max_cases",
            "id_finish_after",
            "id_finish_before",
            "id_has_attachments",
            "Amount of Test Cases",
            "Supposed Finish Date",
            "Attached Files",
        ):
            self.assertContains(search_resp, present)
        for removed in ("id_version", "id_type", "id_default_tester", "id_active"):
            self.assertNotContains(search_resp, removed)

        # Create TestPlan via UI with target_finish_date & extensible Test Type (Functional / Technical + Plus Add)
        new_plan_resp = self.client.get(reverse("plans-new"))
        self.assertEqual(new_plan_resp.status_code, 200)
        self.assertContains(new_plan_resp, "id_target_finish_date")
        self.assertContains(new_plan_resp, "id_test_type")
        self.assertContains(new_plan_resp, '<option value="functional"')
        self.assertContains(new_plan_resp, '<option value="technical"')
        for ui_id in (
            "cbe-add-testtype-toggle",
            "cbe-new-testtype-creator",
            "cbe-new-testtype-input",
            "cbe-save-testtype-btn",
            "__add_new__",
        ):
            self.assertContains(new_plan_resp, ui_id)
        self.assertContains(search_resp, "<th>Test Type</th>")

        reg_tt = self.client.post(
            reverse("plans-register-test-type"),
            {"name": "Security Audit"},
        )
        self.assertEqual(reg_tt.status_code, 200)
        self.assertTrue(reg_tt.json()["ok"])
        self.assertTrue(reg_tt.json()["created"])
        new_plan_after_tt = self.client.get(reverse("plans-new"))
        self.assertContains(new_plan_after_tt, '<option value="Security Audit"')

        notify_prefix = new_plan_resp.context["notify_formset"].prefix
        created_plan_resp = self.client.post(
            reverse("plans-new"),
            {
                "name": "CBE Technical Integration Plan",
                "test_type": "technical",
                "target_finish_date": "2027-02-15",
                "is_active": "on",
                f"{notify_prefix}-TOTAL_FORMS": "1",
                f"{notify_prefix}-INITIAL_FORMS": "0",
                f"{notify_prefix}-MIN_NUM_FORMS": "0",
                f"{notify_prefix}-MAX_NUM_FORMS": "1000",
            },
            follow=True,
        )
        self.assertEqual(created_plan_resp.status_code, 200)
        tp_tech = TestPlan.objects.get(name="CBE Technical Integration Plan")
        self.assertEqual(tp_tech.test_type, "technical")
        self.assertEqual(tp_tech.plan_code, "CBE-TP-03")
        self.assertContains(created_plan_resp, "Technical")

        # RPC filters: Plan ID, Name, Author, Amount of Test Cases, Finish Date, Attached
        self.assertEqual(tp_a.plan_code, "CBE-TP-01")
        self.assertEqual(tp_b.plan_code, "CBE-TP-02")
        by_id = rpc_testplan_filter({"plan_id_search": tp_tech.plan_code})
        self.assertEqual([r["id"] for r in by_id], [tp_tech.pk])
        self.assertEqual(by_id[0]["test_type"], "technical")

        by_cases = rpc_testplan_filter({"case_count__gte": 2})
        self.assertEqual([r["id"] for r in by_cases], [tp_a.pk])

        by_zero_cases = rpc_testplan_filter({"case_count__lte": 0})
        self.assertEqual(set(r["id"] for r in by_zero_cases), {tp_b.pk, tp_tech.pk})

        by_finish = rpc_testplan_filter({"target_finish_date__lte": "2026-12-31"})
        self.assertEqual([r["id"] for r in by_finish], [tp_a.pk])

        by_attached = rpc_testplan_filter({"has_attachments": "yes"})
        self.assertEqual([r["id"] for r in by_attached], [tp_a.pk])
        self.assertEqual(by_attached[0]["attachment_count"], 1)
        self.assertEqual(by_attached[0]["case_count"], 2)

        by_unattached = rpc_testplan_filter({"has_attachments": "no"})
        self.assertEqual(set(r["id"] for r in by_unattached), {tp_b.pk, tp_tech.pk})

    def test_cbe_inventory_excel_import_requires_dept_plan_and_auto_assigns_id(self):
        from tcms.management.models import Version
        from tcms.testplans.models import PlanType, TestPlan

        plan_type, _ = PlanType.objects.get_or_create(name="Function")
        version, _ = Version.objects.get_or_create(
            value="unspecified", product=self.product
        )
        tp_cr = TestPlan.objects.create(
            name="Credit Automation Batch Plan",
            text="Credit test plan",
            product=self.product,
            product_version=version,
            type=plan_type,
            author=self.user,
            department="credit",
        )

        # 1. Import page renders Type 1 CBE Case Inventory Import with required Dept & Test Plan
        page_resp = self.client.get(reverse("inventory-import-export"))
        self.assertEqual(page_resp.status_code, 200)
        self.assertContains(page_resp, "cbe-inventory-import")
        self.assertContains(page_resp, "Import Excel Type 1: CBE Test Case Inventory")

        # 2. Download CBE Inventory Excel Template (6 columns incl Special Tag (Remark), no manual Test Case ID)
        tpl_resp = self.client.get(
            reverse("inventory-template") + "?format=xlsx&style=cbe_inventory"
        )
        self.assertEqual(tpl_resp.status_code, 200)
        wb_tpl = load_workbook(BytesIO(tpl_resp.content))
        ws_tpl = wb_tpl["CBE Inventory Cases"]
        self.assertEqual(
            [ws_tpl.cell(row=1, column=i).value for i in range(1, 7)],
            [
                "Short Description",
                "T24 Bank Test /Script",
                "Severity",
                "Application Table",
                "ROLE",
                "Special Tag (Remark)",
            ],
        )

        # Also verify Import Test Case button & modal exist on /cases/new/ and /cases/search/
        create_page = self.client.get(reverse("testcases-new"))
        self.assertEqual(create_page.status_code, 200)
        self.assertContains(create_page, "cbe-open-import-btn")
        self.assertContains(create_page, "Import Test Case")
        self.assertContains(create_page, "cbeImportTestCaseModal")
        self.assertContains(create_page, "id_import_dept")
        self.assertContains(create_page, "id_import_plan")
        self.assertContains(create_page, "id_import_remark")
        self.assertContains(create_page, "id_import_default_tester")
        self.assertContains(create_page, "id_default_tester")
        self.assertContains(create_page, "id_notes")

        search_page = self.client.get(reverse("testcases-search"))
        self.assertEqual(search_page.status_code, 200)
        self.assertContains(search_page, "cbe-open-import-btn")
        self.assertContains(search_page, "cbeImportTestCaseModal")
        self.assertContains(search_page, "cbe-bulk-tester-form")
        self.assertContains(search_page, "id_bulk_default_tester")

        # Build custom Excel workbook matching the 5 requested columns
        wb = Workbook()
        ws = wb.active
        ws.append([
            "Short Description",
            "T24 Bank Test /Script",
            "Severity",
            "Application Table",
            "ROLE",
        ])
        ws.append([
            "Verify Corporate Loan Disbursement",
            "1. Open AA Loan screen\n2. Enter amount and disburse\n3. Verify GL credit entry",
            "S1 (Critical)",
            "CBE Loan Origination",
            "Credit Officer",
        ])
        ws.append([
            "Verify Collateral Valuation Approval",
            "1. Attach collateral record\n2. Authorizer signs off",
            "S2 (High)",
            "CBE Collateral Suite",
            "Authorizer",
        ])
        buf = BytesIO()
        wb.save(buf)
        raw_xlsx = buf.getvalue()

        # 3. Missing Department is rejected before importing
        no_dept_resp = self.client.post(
            reverse("inventory-import-export"),
            {
                "import_type": "cbe_inventory",
                "import_mode": "direct",
                "default_plan": str(tp_cr.pk),
                "import_file": SimpleUploadedFile(
                    "credit_cases.xlsx",
                    raw_xlsx,
                    content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                ),
            },
            follow=True,
        )
        self.assertEqual(no_dept_resp.status_code, 200)
        self.assertContains(no_dept_resp, "Please select a CBE Department first")
        self.assertFalse(TestCase.objects.filter(summary="Verify Corporate Loan Disbursement").exists())

        # 4. Missing Test Plan is rejected before importing
        no_plan_resp = self.client.post(
            reverse("inventory-import-export"),
            {
                "import_type": "cbe_inventory",
                "import_mode": "direct",
                "default_department": "credit",
                "import_file": SimpleUploadedFile(
                    "credit_cases.xlsx",
                    raw_xlsx,
                    content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                ),
            },
            follow=True,
        )
        self.assertEqual(no_plan_resp.status_code, 200)
        self.assertContains(no_plan_resp, "Please select a Project Name first")
        self.assertFalse(TestCase.objects.filter(summary="Verify Corporate Loan Disbursement").exists())

        # 5. Valid Dept + Test Plan + Special Tag from /cases/new/ imports CBE-CR-001 & CBE-CR-002, redirects back to /cases/new/, links to TestPlan, and filters by Remark
        ok_resp = self.client.post(
            reverse("inventory-import-export"),
            {
                "import_type": "cbe_inventory",
                "import_mode": "direct",
                "next": reverse("testcases-new"),
                "default_department": "credit",
                "default_plan": str(tp_cr.pk),
                "default_remark": "UAT-Credit-Dec2026",
                "import_file": SimpleUploadedFile(
                    "credit_cases.xlsx",
                    raw_xlsx,
                    content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                ),
            },
            follow=True,
        )
        self.assertEqual(ok_resp.status_code, 200)
        self.assertEqual(ok_resp.redirect_chain[-1][0], reverse("testcases-new"))
        self.assertContains(ok_resp, "CBE-CR-001")
        self.assertContains(ok_resp, "CBE-CR-002")
        self.assertContains(ok_resp, "UAT-Credit-Dec2026")
        self.assertContains(ok_resp, "Filter in Search")

        tc1 = TestCase.objects.get(summary="Verify Corporate Loan Disbursement")
        tc2 = TestCase.objects.get(summary="Verify Collateral Valuation Approval")
        self.assertEqual(tc1.case_code, "CBE-CR-001")
        self.assertEqual(tc2.case_code, "CBE-CR-002")
        self.assertEqual(tc1.department, "credit")
        self.assertEqual(tc1.risk_level, "critical")
        self.assertEqual(tc2.risk_level, "high")
        self.assertEqual(tc1.role, "Credit Officer")
        self.assertEqual(tc2.role, "Authorizer")
        self.assertEqual(tc1.notes, "UAT-Credit-Dec2026")
        self.assertTrue(tc1.tag.filter(name="UAT-Credit-Dec2026").exists())
        self.assertEqual(tc1.category.product.name, "CBE Loan Origination")
        self.assertEqual(tc2.category.product.name, "CBE Collateral Suite")
        self.assertIn("Verify GL credit entry", tc1.text)
        self.assertTrue(tp_cr.cases.filter(pk=tc1.pk).exists())
        self.assertTrue(tp_cr.cases.filter(pk=tc2.pk).exists())
        self.assertTrue(RegisteredApplication.objects.filter(name="CBE Loan Origination").exists())
        self.assertTrue(RegisteredApplication.objects.filter(name="CBE Collateral Suite").exists())

        # Verify Import/Export tab is removed from CBE Inventory & QA, Department column renders on /inventory/, and Remark filtering works
        self.assertContains(ok_resp, "View in Test Case Inventory")
        inv_remark = self.client.get(reverse("inventory-explorer") + "?remark=UAT-Credit-Dec2026")
        self.assertEqual(inv_remark.status_code, 200)
        self.assertNotContains(inv_remark, "<span>Import / Export</span>")
        self.assertNotContains(inv_remark, "Import / Export\n")
        self.assertContains(inv_remark, "<th>Department</th>")
        self.assertContains(inv_remark, "CBE-CR-001")
        self.assertContains(inv_remark, "CBE-CR-002")
        self.assertContains(inv_remark, "Credit")
        search_remark_page = self.client.get(reverse("testcases-search") + "?remark=UAT-Credit-Dec2026")
        self.assertEqual(search_remark_page.status_code, 200)
        self.assertContains(search_remark_page, 'id="id_remark"')
        self.assertContains(search_remark_page, "UAT-Credit-Dec2026")

        from tcms.rpc.api.testcase import filter as rpc_testcase_filter

        remark_rows = rpc_testcase_filter({"notes__icontains": "UAT-Credit-Dec2026"})
        self.assertEqual(sorted(r["case_code"] for r in remark_rows), ["CBE-CR-001", "CBE-CR-002"])

        # Attach Responsible / Default Tester AFTER Excel import via Search & Inventory Explorer
        resp_user = User.objects.create_user(
            username="resp_qa",
            email="resp_qa@cbe.local",
            password="StrongPassword123!",
        )
        assign_search_resp = self.client.post(
            reverse("testcases-bulk-assign-tester"),
            {
                "case_ids": [str(tc1.pk), str(tc2.pk)],
                "default_tester_id": str(resp_user.pk),
            },
            follow=True,
        )
        self.assertEqual(assign_search_resp.status_code, 200)
        self.assertContains(assign_search_resp, "resp_qa")
        tc1.refresh_from_db()
        tc2.refresh_from_db()
        self.assertEqual(tc1.default_tester_id, resp_user.pk)
        self.assertEqual(tc2.default_tester_id, resp_user.pk)

        clear_search_resp = self.client.post(
            reverse("testcases-bulk-assign-tester"),
            {
                "case_ids": [str(tc1.pk)],
                "default_tester_id": "__clear__",
            },
            follow=True,
        )
        self.assertEqual(clear_search_resp.status_code, 200)
        tc1.refresh_from_db()
        self.assertIsNone(tc1.default_tester_id)

        assign_inv_resp = self.client.post(
            reverse("inventory-explorer"),
            {
                "case_ids": [str(tc1.pk)],
                "bulk_action": f"tester:{resp_user.pk}",
            },
            follow=True,
        )
        self.assertEqual(assign_inv_resp.status_code, 200)
        tc1.refresh_from_db()
        self.assertEqual(tc1.default_tester_id, resp_user.pk)
        self.assertContains(self.client.get(reverse("testcases-get", args=[tc1.pk])), "resp_qa")

        # 6. Preview & Confirm Mapping flow preserves Dept + Test Plan and allocates next free ID CBE-CR-003
        wb2 = Workbook()
        ws2 = wb2.active
        ws2.append(["Short Description", "T24 Bank Test /Script", "Severity", "Application Table", "ROLE"])
        ws2.append(["Verify Guarantee Fee Calculation", "1. Create LG record 2. Check commission", "S3 (Medium)", "CBE Guarantee Portal", "IB Officer"])
        buf2 = BytesIO()
        wb2.save(buf2)
        prev_resp = self.client.post(
            reverse("inventory-import-export"),
            {
                "import_type": "cbe_inventory",
                "import_mode": "preview",
                "default_department": "credit",
                "default_plan": str(tp_cr.pk),
                "import_file": SimpleUploadedFile(
                    "credit_preview.xlsx",
                    buf2.getvalue(),
                    content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                ),
            },
        )
        self.assertEqual(prev_resp.status_code, 200)
        self.assertContains(prev_resp, "Verify Column Mapping Before Importing")

        conf_resp = self.client.post(
            reverse("inventory-import-export"),
            {
                "import_mode": "confirm_mapping",
                "map_col_0": "summary",
                "map_col_1": "text",
                "map_col_2": "risk_level",
                "map_col_3": "product",
                "map_col_4": "role",
            },
            follow=True,
        )
        self.assertEqual(conf_resp.status_code, 200)
        tc3 = TestCase.objects.get(summary="Verify Guarantee Fee Calculation")
        self.assertEqual(tc3.case_code, "CBE-CR-003")
        self.assertEqual(tc3.department, "credit")
        self.assertTrue(tp_cr.cases.filter(pk=tc3.pk).exists())
        self.assertTrue(RegisteredApplication.objects.filter(name="CBE Guarantee Portal").exists())

        # 7. Delete / Remove Test Cases attached in Excel + UI bulk & detail delete buttons
        self.assertContains(create_page, "cbe-clear-excel-btn")
        self.assertContains(create_page, "cbe-delete-excel-btn")
        self.assertContains(search_page, "cbe-bulk-delete-form")
        self.assertContains(inv_remark, 'value="delete_selected"')

        detail_resp = self.client.get(reverse("testcases-get", args=[tc3.pk]))
        self.assertEqual(detail_resp.status_code, 200)
        self.assertContains(detail_resp, "cbe-delete-case-btn")

        # Missing file rejected cleanly on delete_from_excel
        no_file_del = self.client.post(
            reverse("inventory-import-export"),
            {"import_mode": "delete_from_excel", "next": reverse("testcases-search")},
            follow=True,
        )
        self.assertEqual(no_file_del.status_code, 200)
        self.assertContains(no_file_del, "Please attach an .xlsx or .csv file")

        # Delete cases attached in the uploaded 5-column Excel file (matched by Short Description + Dept + Plan + Remark)
        del_excel_resp = self.client.post(
            reverse("inventory-import-export"),
            {
                "import_mode": "delete_from_excel",
                "next": reverse("testcases-search"),
                "default_department": "credit",
                "default_plan": str(tp_cr.pk),
                "default_remark": "UAT-Credit-Dec2026",
                "import_file": SimpleUploadedFile(
                    "credit_cases.xlsx",
                    raw_xlsx,
                    content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                ),
            },
            follow=True,
        )
        self.assertEqual(del_excel_resp.status_code, 200)
        self.assertEqual(del_excel_resp.redirect_chain[-1][0], reverse("testcases-search"))
        self.assertContains(del_excel_resp, "Removed 2 test case(s) attached in Excel")
        self.assertFalse(TestCase.objects.filter(case_code="CBE-CR-001").exists())
        self.assertFalse(TestCase.objects.filter(case_code="CBE-CR-002").exists())
        self.assertTrue(TestCase.objects.filter(pk=tc3.pk).exists())

        # Also test deleting by Test Case No. column in Excel, bulk delete on Inventory & Search, and single detail delete
        extra_a = TestCase.objects.create(
            summary="Temp Excel Code Delete",
            category=tc3.category,
            priority=self.priority,
            case_status=self.case_status,
            author=self.user,
            department="credit",
        )
        extra_b = TestCase.objects.create(
            summary="Temp Inventory Delete",
            category=tc3.category,
            priority=self.priority,
            case_status=self.case_status,
            author=self.user,
            department="credit",
        )
        extra_c = TestCase.objects.create(
            summary="Temp Search Delete",
            category=tc3.category,
            priority=self.priority,
            case_status=self.case_status,
            author=self.user,
            department="credit",
        )
        wb_del = Workbook()
        ws_del = wb_del.active
        ws_del.append(["Test Case No.", "Short Description"])
        ws_del.append([extra_a.case_code, extra_a.summary])
        buf_del = BytesIO()
        wb_del.save(buf_del)
        del_by_code = self.client.post(
            reverse("inventory-import-export"),
            {
                "import_mode": "delete_from_excel",
                "import_file": SimpleUploadedFile(
                    "delete_by_code.xlsx",
                    buf_del.getvalue(),
                    content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                ),
            },
            follow=True,
        )
        self.assertEqual(del_by_code.status_code, 200)
        self.assertFalse(TestCase.objects.filter(pk=extra_a.pk).exists())

        # Bulk delete on Inventory Explorer
        inv_del = self.client.post(
            reverse("inventory-explorer"),
            {"case_ids": [str(extra_b.pk)], "bulk_action": "delete_selected"},
            follow=True,
        )
        self.assertEqual(inv_del.status_code, 200)
        self.assertFalse(TestCase.objects.filter(pk=extra_b.pk).exists())

        # Bulk delete on Search Cases
        search_del = self.client.post(
            reverse("testcases-bulk-delete"),
            {"case_ids": [str(extra_c.pk)]},
            follow=True,
        )
        self.assertEqual(search_del.status_code, 200)
        self.assertFalse(TestCase.objects.filter(pk=extra_c.pk).exists())

        # Single Case delete on Detail Page
        single_del = self.client.post(
            reverse("testcases-delete", args=[tc3.pk]),
            follow=True,
        )
        self.assertEqual(single_del.status_code, 200)
        self.assertFalse(TestCase.objects.filter(pk=tc3.pk).exists())

    def test_testrun_codes_phases_excel_import_approval_and_search(self):
        from tcms.management.models import Build, Version
        from tcms.rpc.api import testrun as testrun_rpc
        from tcms.testplans.models import PlanType, TestPlan
        from tcms.testruns.models import TestExecution, TestExecutionStatus, TestRun

        TestExecutionStatus.objects.get_or_create(
            name="PASSED", defaults={"weight": 20, "icon": "fa fa-check", "color": "#2f9e44"}
        )
        TestExecutionStatus.objects.get_or_create(
            name="FAILED", defaults={"weight": -30, "icon": "fa fa-times", "color": "#e03131"}
        )
        TestExecutionStatus.objects.get_or_create(
            name="IDLE", defaults={"weight": 0, "icon": "fa fa-clock-o", "color": "#868e96"}
        )
        TestExecutionStatus.objects.get_or_create(
            name="BLOCKED", defaults={"weight": -20, "icon": "fa fa-ban", "color": "#f08c00"}
        )

        approver = User.objects.create_user(
            username="director_qa",
            email="director_qa@cbe.local",
            password="StrongPassword123!",
        )
        tester_user = User.objects.create_user(
            username="uat_tester_1",
            email="uat_tester_1@cbe.local",
            password="StrongPassword123!",
        )
        plan_type, _ = PlanType.objects.get_or_create(name="Acceptance")
        version, _ = Version.objects.get_or_create(
            value="v2.0", product=self.product
        )
        build, _ = Build.objects.get_or_create(
            name="RC-2.0", version=version, defaults={"is_active": True}
        )

        func_plan = TestPlan.objects.create(
            name="Retail UAT Functional Plan",
            text="Functional plan",
            product=self.product,
            product_version=version,
            type=plan_type,
            author=self.user,
            department="retail_banking",
            test_type="functional",
        )
        tech_plan = TestPlan.objects.create(
            name="Switch SIT Technical Plan",
            text="Technical plan",
            product=self.product,
            product_version=version,
            type=plan_type,
            author=self.user,
            department="international_banking",
            test_type="technical",
        )

        # Next run code preview + CBE Run Excel template download
        next_code_resp = self.client.get(reverse("testruns-next-code"))
        self.assertEqual(next_code_resp.status_code, 200)
        self.assertEqual(next_code_resp.json()["run_code"], "CBE-TR-001")

        tpl_resp = self.client.get(
            reverse("inventory-template") + "?format=xlsx&style=cbe_run"
        )
        self.assertEqual(tpl_resp.status_code, 200)
        wb_tpl = load_workbook(BytesIO(tpl_resp.content))
        self.assertIn("CBE Test Run Executions", wb_tpl.sheetnames)
        tpl_headers = [cell.value for cell in wb_tpl["CBE Test Run Executions"][1]]
        self.assertNotIn("Test Case Code", tpl_headers)
        self.assertEqual(tpl_headers[0], "Short Description *")

        # Create Functional UAT 2 run with attached Run Excel
        wb_run = Workbook()
        ws_run = wb_run.active
        ws_run.append(
            [
                "Short Description",
                "T24 Bank Test / Script",
                "Category",
                "Department",
                "Application Table",
                "ROLE",
                "Tester",
                "Test Result",
                "Execution Comment",
            ]
        )
        ws_run.append(
            [
                "UAT Teller Deposit Posting",
                "1. Open teller screen\n2. Post ETB 500",
                "Payments & Switch",
                "Retail Banking",
                "Core Banking (T24)",
                "Branch Teller",
                "uat_tester_1",
                "Pass",
                "Posted cleanly in UAT 2",
            ]
        )
        ws_run.append(
            [
                "UAT Teller Reversal Check",
                "1. Reverse receipt\n2. Check GL balance",
                "Payments & Switch",
                "Retail Banking",
                "Core Banking (T24)",
                "Branch Teller",
                "uat_tester_1",
                "Fail",
                "GL mismatch during reversal",
            ]
        )
        buf_run = BytesIO()
        wb_run.save(buf_run)

        create_func_resp = self.client.post(
            reverse("testruns-new"),
            {
                "run_code": "MANUAL-999",
                "summary": "Retail UAT Cycle 2",
                "manager": self.user.username,
                "default_tester": tester_user.username,
                "approved_by": approver.username,
                "plan": func_plan.pk,
                "build": build.pk,
                "test_type": "functional",
                "execution_phase": "UAT 2",
                "run_excel_file": SimpleUploadedFile(
                    "uat2_run.xlsx",
                    buf_run.getvalue(),
                    content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                ),
            },
            follow=True,
        )
        self.assertEqual(create_func_resp.status_code, 200)
        uat_run = TestRun.objects.get(summary="Retail UAT Cycle 2")
        self.assertEqual(uat_run.run_code, "CBE-TR-001")
        self.assertEqual(uat_run.test_type, "functional")
        self.assertEqual(uat_run.execution_phase, "UAT 2")
        self.assertEqual(uat_run.approved_by, approver)
        self.assertIsNotNone(uat_run.approved_at)
        self.assertEqual(TestExecution.objects.filter(run=uat_run).count(), 2)
        self.assertContains(create_func_resp, "CBE-TR-001")
        self.assertContains(create_func_resp, "UAT 2")
        self.assertContains(create_func_resp, "director_qa")

        # Create Technical SIT 3 run without pre-choosing build (auto-resolves from plan)
        create_tech_resp = self.client.post(
            reverse("testruns-new"),
            {
                "summary": "Integration SIT Cycle 3",
                "manager": self.user.username,
                "default_tester": self.user.username,
                "plan": tech_plan.pk,
                "test_type": "technical",
                "execution_phase": "SIT 3",
            },
            follow=True,
        )
        self.assertEqual(create_tech_resp.status_code, 200)
        sit_run = TestRun.objects.get(summary="Integration SIT Cycle 3")
        self.assertEqual(sit_run.run_code, "CBE-TR-002")
        self.assertEqual(sit_run.test_type, "technical")
        self.assertEqual(sit_run.execution_phase, "SIT 3")
        self.assertIsNone(sit_run.approved_by)

        # Approve technical SIT run from detail page
        approve_resp = self.client.post(
            reverse("testruns-approve", args=[sit_run.pk]),
            follow=True,
        )
        self.assertEqual(approve_resp.status_code, 200)
        sit_run.refresh_from_db()
        self.assertEqual(sit_run.approved_by, self.user)

        # Search RPC filters by Test Run ID, Tester, UAT/SIT, Test Plan, Categories, Approved Person
        by_id = testrun_rpc.filter({"run_id_search": "CBE-TR-001"})
        self.assertEqual([r["id"] for r in by_id], [uat_run.pk])

        by_tester = testrun_rpc.filter({"tester_search": "uat_tester_1"})
        self.assertEqual([r["id"] for r in by_tester], [uat_run.pk])

        by_uat = testrun_rpc.filter({"execution_phase_filter": "UAT 2"})
        self.assertEqual([r["id"] for r in by_uat], [uat_run.pk])

        by_sit = testrun_rpc.filter({"execution_phase_filter": "SIT 3"})
        self.assertEqual([r["id"] for r in by_sit], [sit_run.pk])

        by_plan = testrun_rpc.filter({"plan_search": func_plan.plan_code})
        self.assertEqual([r["id"] for r in by_plan], [uat_run.pk])

        by_cat = testrun_rpc.filter({"category_name": "Payments & Switch"})
        self.assertEqual([r["id"] for r in by_cat], [uat_run.pk])

        by_approver = testrun_rpc.filter({"approved_person_search": "director_qa"})
        self.assertEqual([r["id"] for r in by_approver], [uat_run.pk])

        search_page = self.client.get(reverse("testruns-search"))
        self.assertEqual(search_page.status_code, 200)
        self.assertContains(search_page, "id_run_code")
        self.assertContains(search_page, "id_execution_phase")
        self.assertContains(search_page, "id_approved_by")
        self.assertContains(search_page, "id_category")

    def test_run_to_execution_pass_idle_fail_and_debug_bug_registration(self):
        from tcms.bugs.models import Bug, Severity
        from tcms.management.models import Build, Version
        from tcms.testcases.models import TestCasePlan
        from tcms.testplans.models import PlanType, TestPlan
        from tcms.testruns.models import TestExecution, TestExecutionStatus, TestRun

        st_pass, _ = TestExecutionStatus.objects.get_or_create(
            name="PASSED", defaults={"weight": 20, "icon": "fa fa-check", "color": "#2f9e44"}
        )
        st_fail, _ = TestExecutionStatus.objects.get_or_create(
            name="FAILED", defaults={"weight": -30, "icon": "fa fa-times", "color": "#e03131"}
        )
        st_idle, _ = TestExecutionStatus.objects.get_or_create(
            name="IDLE", defaults={"weight": 0, "icon": "fa fa-clock-o", "color": "#868e96"}
        )
        sev_high, _ = Severity.objects.get_or_create(
            name="High", defaults={"weight": 20, "icon": "fa fa-bug", "color": "#e03131"}
        )

        plan_type, _ = PlanType.objects.get_or_create(name="Acceptance")
        version, _ = Version.objects.get_or_create(value="v3.0", product=self.product)
        build, _ = Build.objects.get_or_create(
            name="RC-3.0", version=version, defaults={"is_active": True}
        )
        plan = TestPlan.objects.create(
            name="UAT Workbench Plan",
            text="End to end UAT plan",
            product=self.product,
            product_version=version,
            type=plan_type,
            author=self.user,
            department="retail_banking",
            test_type="functional",
        )
        plan_case = TestCase.objects.create(
            summary="Verify Plan Case Synced to Execution",
            category=self.category,
            priority=self.priority,
            case_status=self.case_status,
            author=self.user,
            department="retail_banking",
        )
        TestCasePlan.objects.create(plan=plan, case=plan_case, sortkey=10)

        # Create TestRun and jump directly to Test Execution via next_action='execute'
        create_resp = self.client.post(
            reverse("testruns-new"),
            {
                "summary": "UAT Execution Direct Flow",
                "manager": self.user.username,
                "default_tester": self.user.username,
                "plan": plan.pk,
                "build": build.pk,
                "test_type": "functional",
                "execution_phase": "UAT 1",
                "next_action": "execute",
            },
        )
        run = TestRun.objects.get(summary="UAT Execution Direct Flow")
        self.assertRedirects(
            create_resp,
            f"{reverse('inventory-execute')}?run_id={run.pk}",
            fetch_redirect_response=False,
        )

        # Sync confirmed plan cases into execution from Execution Workbench
        sync_resp = self.client.post(
            reverse("inventory-execute"),
            {"run_id": run.pk, "action": "sync_plan"},
            follow=True,
        )
        self.assertEqual(sync_resp.status_code, 200)
        self.assertEqual(TestExecution.objects.filter(run=run).count(), 1)

        # Import extra Excel case directly inside Execution Workbench
        wb = Workbook()
        ws = wb.active
        ws.append(["Short Description", "T24 Bank Test / Script", "Department", "Test Result"])
        ws.append(["Excel UAT Execution Row", "1. Step", "Retail Banking", "Pending"])
        buf = BytesIO()
        wb.save(buf)
        imp_resp = self.client.post(
            reverse("inventory-execute"),
            {
                "run_id": run.pk,
                "action": "import_excel",
                "run_excel_file": SimpleUploadedFile(
                    "exec_upload.xlsx",
                    buf.getvalue(),
                    content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                ),
            },
            follow=True,
        )
        self.assertEqual(imp_resp.status_code, 200)
        self.assertEqual(TestExecution.objects.filter(run=run).count(), 2)

        exec_1 = TestExecution.objects.get(run=run, case=plan_case)
        exec_2 = TestExecution.objects.filter(run=run).exclude(pk=exec_1.pk).first()

        # 1. Mark exec_1 PASSED
        pass_resp = self.client.post(
            reverse("inventory-execute"),
            {"run_id": run.pk, "execution_id": exec_1.pk, "status_id": st_pass.pk},
            follow=True,
        )
        self.assertEqual(pass_resp.status_code, 200)
        exec_1.refresh_from_db()
        plan_case.refresh_from_db()
        self.assertEqual(exec_1.status, st_pass)
        self.assertEqual(plan_case.test_result, "pass")

        # 2. Mark exec_1 back to IDLE
        idle_resp = self.client.post(
            reverse("inventory-execute"),
            {"run_id": run.pk, "execution_id": exec_1.pk, "status_id": st_idle.pk},
            follow=True,
        )
        self.assertEqual(idle_resp.status_code, 200)
        exec_1.refresh_from_db()
        plan_case.refresh_from_db()
        self.assertEqual(exec_1.status, st_idle)
        self.assertIsNone(exec_1.stop_date)
        self.assertEqual(plan_case.test_result, "pending")

        # 3. Mark exec_2 FAILED -> redirects straight to Debug (/bugs/new/?execution=...)
        fail_resp = self.client.post(
            reverse("inventory-execute"),
            {"run_id": run.pk, "execution_id": exec_2.pk, "status_id": st_fail.pk},
        )
        expected_bug_url = f"{reverse('bugs-new')}?execution={exec_2.pk}&run_id={run.pk}"
        self.assertRedirects(fail_resp, expected_bug_url, fetch_redirect_response=False)

        # GET Debug registration page pre-filled from failed execution
        bug_get = self.client.get(expected_bug_url)
        self.assertEqual(bug_get.status_code, 200)
        self.assertContains(bug_get, run.run_code)
        self.assertContains(bug_get, exec_2.case.summary)

        # POST Debug registration -> links bug to execution and redirects back to Execution Workbench
        bug_post = self.client.post(
            reverse("bugs-new"),
            {
                "summary": f"[{run.run_code}] Failed ledger posting",
                "reporter": self.user.pk,
                "assignee": self.user.username,
                "product": self.product.pk,
                "version": version.pk,
                "build": build.pk,
                "severity": sev_high.pk,
                "text": "Actual result: error on UAT posting.",
                "execution_id": str(exec_2.pk),
                "next_exec_run_id": str(run.pk),
            },
            follow=True,
        )
        self.assertEqual(bug_post.redirect_chain[-1][0], f"{reverse('inventory-execute')}?run_id={run.pk}")
        bug_obj = Bug.objects.get(summary=f"[{run.run_code}] Failed ledger posting")
        self.assertIn(exec_2, bug_obj.executions.all())
        self.assertContains(bug_post, f"BUG-{bug_obj.pk}")
        self.assertTrue(
            InventoryAuditLog.objects.filter(
                case=exec_2.case, action="bug_registered", to_status=f"BUG-{bug_obj.pk}"
            ).exists()
        )

        # Notification bar shows unfinished assigned tests (exec_1 still IDLE) for this user
        self.assertContains(bug_post, "cbe-pending-bell-btn")
        self.assertContains(bug_post, plan_case.summary)
        self.assertGreaterEqual(bug_post.context["CBE_PENDING_TESTS"]["count"], 1)

        # Completing exec_1 clears it from remaining assigned tests notifications
        done_resp = self.client.post(
            reverse("inventory-execute"),
            {"run_id": run.pk, "execution_id": exec_1.pk, "status_id": st_pass.pk},
            follow=True,
        )
        self.assertEqual(done_resp.status_code, 200)
        self.assertEqual(done_resp.context["CBE_PENDING_TESTS"]["exec_count"], 0)

    def test_admin_per_user_tab_access_control_and_admin_ui(self):
        from django.contrib.auth import get_user_model
        from django.contrib.auth.models import Permission
        from tcms.inventory.models import InventoryAuditLog, UserTabAccess

        User = get_user_model()
        qa_user = User.objects.create_user(
            username="tab_restricted_qa",
            email="qa_tabs@cbe.com.et",
            password="password",
        )
        # Grant broad model permissions so only UserTabAccess controls which tabs are usable
        qa_perms = Permission.objects.filter(
            content_type__app_label__in=["testplans", "testcases", "testruns", "bugs"]
        )
        qa_user.user_permissions.add(*qa_perms)

        # Non-admin user cannot access the admin tab-access configuration view
        self.client.force_login(qa_user)
        unauth_resp = self.client.get(reverse("admin-tab-access"))
        self.assertIn(unauth_resp.status_code, (302, 403))

        # Switch to superuser administrator (self.user is superuser in InventoryTestCase)
        self.client.force_login(self.user)
        admin_index = self.client.get(reverse("admin:index"))
        self.assertEqual(admin_index.status_code, 200)
        self.assertContains(admin_index, "User Tab Access")
        self.assertContains(admin_index, "admin.css?v=cts15")

        admin_users_page = self.client.get(reverse("admin:auth_user_changelist"))
        self.assertEqual(admin_users_page.status_code, 200)

        tab_mgr_get = self.client.get(f"{reverse('admin-tab-access')}?user={qa_user.pk}")
        self.assertEqual(tab_mgr_get.status_code, 200)
        self.assertContains(tab_mgr_get, "User Role, Department & Tab Access Control")
        self.assertContains(tab_mgr_get, qa_user.username)
        self.assertContains(tab_mgr_get, "admin_tabs.js")
        self.assertNotContains(tab_mgr_get, "AnonymousUser")

        # 1. Administrator restricts qa_user strictly to Test Plans & Test Cases
        save_resp = self.client.post(
            reverse("admin-tab-access"),
            {
                "target_user_id": str(qa_user.pk),
                "action": "save",
                "access_mode": "restricted",
                "allowed_tabs": ["test_plans", "test_cases"],
                "notes": "UAT1 Test Plans & Cases author only",
            },
            follow=True,
        )
        self.assertEqual(save_resp.status_code, 200)
        rule = UserTabAccess.objects.get(user=qa_user)
        self.assertTrue(rule.is_restricted)
        self.assertEqual(rule.allowed_tabs, ["test_plans", "test_cases"])
        self.assertEqual(rule.updated_by, self.user)
        self.assertTrue(
            InventoryAuditLog.objects.filter(
                action="tab_access_updated", actor=self.user, to_status="2 tabs"
            ).exists()
        )

        # Log in as qa_user and verify sidebar, Quick Create, and URL redirects
        self.client.force_login(qa_user)
        plans_resp = self.client.get(reverse("plans-search"))
        self.assertEqual(plans_resp.status_code, 200)
        plans_html = plans_resp.content.decode("utf-8")
        self.assertIn(reverse("plans-search"), plans_html)
        self.assertIn(reverse("testcases-search"), plans_html)
        self.assertIn("New Project Name", plans_html)
        self.assertIn("New Test Case", plans_html)
        self.assertNotIn(reverse("testruns-search"), plans_html)
        self.assertNotIn(reverse("inventory-execute"), plans_html)
        self.assertNotIn(f'href="{reverse("admin:index")}"', plans_html)
        self.assertNotIn("System Admin", plans_html)
        self.assertNotIn("New Test Run", plans_html)

        # Also verify the full-page CBE Login UI renders crisply when logged out
        self.client.logout()
        login_resp = self.client.get(reverse("tcms-login"))
        self.assertEqual(login_resp.status_code, 200)
        self.assertContains(login_resp, "cbe-login-page")
        self.assertContains(login_resp, "cts-login-fullpage")
        self.assertContains(login_resp, "cts-login-showcase")
        self.assertContains(login_resp, "cts-login-vault")
        self.assertContains(login_resp, "cts-toggle-password")
        self.assertContains(login_resp, "login_ui.js")
        self.assertContains(login_resp, "patternfly_override.css?v=cts38")
        self.assertContains(login_resp, reverse("user-manual-download"))
        manual_resp = self.client.get(reverse("user-manual-download"))
        self.assertEqual(manual_resp.status_code, 200)
        self.assertEqual(manual_resp["Content-Type"], "application/pdf")
        self.assertIn("CBE_CBS_End_to_End_User_Manual.pdf", manual_resp["Content-Disposition"])
        manual_bytes = b"".join(manual_resp.streaming_content)
        self.assertTrue(manual_bytes.startswith(b"%PDF-"))
        self.client.force_login(qa_user)

        cases_resp = self.client.get(reverse("testcases-search"))
        self.assertEqual(cases_resp.status_code, 200)

        # Disallowed tab routes redirect cleanly to first allowed tab (/plan/search/)
        for blocked_url in (
            reverse("core-views-index"),
            reverse("testruns-search"),
            reverse("inventory-execute"),
            reverse("bugs-search"),
            reverse("inventory-explorer"),
        ):
            blocked_resp = self.client.get(blocked_url)
            self.assertRedirects(
                blocked_resp,
                reverse("plans-search"),
                fetch_redirect_response=False,
            )

        # 2. Admin applies Tester & Execution preset -> unlocks runs & workbench
        self.client.force_login(self.user)
        preset_resp = self.client.post(
            reverse("admin-tab-access"),
            {
                "target_user_id": str(qa_user.pk),
                "action": "apply_preset",
                "preset_key": "tester_core",
            },
            follow=True,
        )
        self.assertEqual(preset_resp.status_code, 200)

        self.client.force_login(qa_user)
        self.assertEqual(self.client.get(reverse("testruns-search")).status_code, 200)
        self.assertEqual(self.client.get(reverse("inventory-execute")).status_code, 200)
        # Director report remains blocked under tester_core preset
        self.assertRedirects(
            self.client.get(reverse("director-report")),
            reverse("core-views-index"),
            fetch_redirect_response=False,
        )

        # 3. Admin resets qa_user back to full default access
        self.client.force_login(self.user)
        reset_resp = self.client.post(
            reverse("admin-tab-access"),
            {
                "target_user_id": str(qa_user.pk),
                "action": "reset",
            },
            follow=True,
        )
        self.assertEqual(reset_resp.status_code, 200)
        rule.refresh_from_db()
        self.assertFalse(rule.is_restricted)

        self.client.force_login(qa_user)
        self.assertEqual(self.client.get(reverse("core-views-index")).status_code, 200)
        self.assertEqual(self.client.get(reverse("director-report")).status_code, 200)

    def test_strict_five_role_rbac_department_scope_maker_checker_and_unassigned_lockout(self):
        import json
        from django.contrib.auth import get_user_model
        from tcms.inventory.rbac import assign_user_cbe_role, sync_cbe_role_groups
        from tcms.testplans.models import PlanType, TestPlan
        from tcms.testruns.models import TestExecution, TestExecutionStatus, TestRun
        from tcms.management.models import Build, Version

        sync_cbe_role_groups()
        UserModel = get_user_model()
        plan_type, _ = PlanType.objects.get_or_create(name="Functional")
        version, _ = Version.objects.get_or_create(product=self.product, value="1.0")
        build, _ = Build.objects.get_or_create(version=version, name="B1")
        exec_idle, _ = TestExecutionStatus.objects.get_or_create(name="IDLE", defaults={"weight": 0, "icon": "", "color": ""})
        exec_pass, _ = TestExecutionStatus.objects.get_or_create(name="PASSED", defaults={"weight": 100, "icon": "", "color": ""})

        # Create users across all 5 roles + 1 Unassigned account
        unassigned_u = UserModel.objects.create_user(username="rbac_unassigned", email="u@cbe.et", password="pw")
        tester_u = UserModel.objects.create_user(username="rbac_tester", email="t@cbe.et", password="pw")
        approver_u = UserModel.objects.create_user(username="rbac_approver", email="a@cbe.et", password="pw")
        lead_u = UserModel.objects.create_user(username="rbac_lead", email="l@cbe.et", password="pw")
        admin_u = UserModel.objects.create_user(username="rbac_admin", email="ad@cbe.et", password="pw")
        director_u = UserModel.objects.create_user(username="rbac_director", email="d@cbe.et", password="pw")

        # Assign roles via Admin Governance UI (/inventory/admin-tabs/)
        self.client.force_login(self.user)
        for usr, role in (
            (tester_u, "Tester"),
            (approver_u, "Approver"),
            (lead_u, "QA Lead"),
            (admin_u, "Administrator"),
            (director_u, "Director"),
        ):
            r = self.client.post(
                reverse("admin-tab-access"),
                {
                    "target_user_id": str(usr.pk),
                    "action": "assign_role",
                    "role_key": role,
                    "assigned_department": "",
                },
                follow=True,
            )
            self.assertEqual(r.status_code, 200)

        # Create seed Project, Cases (one by QA Lead, one by Approver), Run & Execution
        tp = TestPlan.objects.create(
            name="RBAC Core Project",
            product=self.product,
            product_version=version,
            type=plan_type,
            author=lead_u,
            is_active=True,
        )
        rbb_case = TestCase.objects.create(
            summary="Retail Transfer Verification",
            category=self.category,
            priority=self.priority,
            case_status=self.case_status,
            author=lead_u,
            department="retail_banking",
            case_code="CBE-RBB-701",
            approval_status="in_review",
        )
        cr_case = TestCase.objects.create(
            summary="Credit Disbursement Check",
            category=self.category,
            priority=self.priority,
            case_status=self.case_status,
            author=approver_u,
            department="credit",
            case_code="CBE-CR-701",
            approval_status="in_review",
        )
        tp.add_case(rbb_case)
        tp.add_case(cr_case)
        tr = TestRun.objects.create(
            summary="RBAC UAT 1 Run",
            plan=tp,
            build=build,
            manager=lead_u,
            default_tester=tester_u,
            execution_phase="UAT 1",
        )
        te = tr.create_execution(case=rbb_case, assignee=tester_u)[0]

        # 1. Unassigned user is strictly locked out (web 403 + JSON-RPC 403)
        self.client.force_login(unassigned_u)
        lock_resp = self.client.get(reverse("core-views-index"))
        self.assertEqual(lock_resp.status_code, 403)
        self.assertContains(lock_resp, "Role Assignment Required", status_code=403)
        rpc_lock = self.client.post(
            "/json-rpc/",
            data=json.dumps({"jsonrpc": "2.0", "method": "TestCase.filter", "params": [{}], "id": 1}),
            content_type="application/json",
        )
        self.assertEqual(rpc_lock.status_code, 403)

        # 2. Tester: execute + bugs allowed; create/delete/approve/director/catalog/admin blocked
        self.client.force_login(tester_u)
        self.assertEqual(self.client.get(reverse("inventory-execute")).status_code, 200)
        exec_post = self.client.post(
            reverse("inventory-execute"),
            {"execution_id": te.pk, "status_id": exec_pass.pk, "run_id": tr.pk},
            follow=False,
        )
        self.assertEqual(exec_post.status_code, 302)
        te.refresh_from_db()
        self.assertEqual(te.status_id, exec_pass.pk)

        dash_html = self.client.get(reverse("core-views-index")).content.decode("utf-8")
        self.assertNotIn("Role &amp; Tab Governance", dash_html)
        self.assertNotIn(reverse("plans-new"), dash_html)
        self.assertNotIn(reverse("testcases-new"), dash_html)

        for denied_url in (
            reverse("plans-new"),
            reverse("testcases-new"),
            reverse("testruns-new"),
            reverse("inventory-import-export"),
            reverse("inventory-workflow"),
            reverse("inventory-catalog"),
            reverse("director-report"),
            reverse("admin-tab-access"),
        ):
            res = self.client.get(denied_url)
            self.assertIn(res.status_code, (302, 403), f"Tester accessed {denied_url} ({res.status_code})")

        # Tester JSON-RPC TestPlan.create / TestCase.remove blocked
        rpc_denied = self.client.post(
            "/json-rpc/",
            data=json.dumps({"jsonrpc": "2.0", "method": "TestPlan.create", "params": [{"name": "Hack", "product": self.product.pk, "product_version": version.pk, "type": plan_type.pk}], "id": 2}),
            content_type="application/json",
        )
        self.assertIn("error", rpc_denied.json())

        # 3. Approver: maker-checker prevents self-approval of cr_case, allows peer approval of rbb_case; blocks create/execute/catalog
        self.client.force_login(approver_u)
        self.assertEqual(self.client.get(reverse("inventory-workflow")).status_code, 200)
        self.assertEqual(self.client.get(reverse("director-report")).status_code, 200)
        self_app = self.client.post(
            reverse("inventory-workflow"),
            {"case_id": cr_case.pk, "new_status": "approved", "notes": "Self"},
            follow=True,
        )
        cr_case.refresh_from_db()
        self.assertEqual(cr_case.approval_status, "in_review")
        self.assertContains(self_app, "Maker-Checker policy")

        peer_app = self.client.post(
            reverse("inventory-workflow"),
            {"case_id": rbb_case.pk, "new_status": "approved", "notes": "Peer OK"},
            follow=True,
        )
        self.assertEqual(peer_app.status_code, 200)
        rbb_case.refresh_from_db()
        self.assertEqual(rbb_case.approval_status, "approved")

        self.assertIn(self.client.get(reverse("testcases-new")).status_code, (302, 403))
        self.assertIn(self.client.get(reverse("inventory-execute")).status_code, (302, 403))

        # 4. Director: read-only Director Report & Analytics only
        self.client.force_login(director_u)
        self.assertEqual(self.client.get(reverse("director-report")).status_code, 200)
        self.assertEqual(self.client.get(reverse("inventory-analytics")).status_code, 200)
        for blocked_dir in (
            reverse("inventory-workflow"),
            reverse("inventory-execute"),
            reverse("testcases-new"),
            reverse("plans-new"),
            reverse("bugs-search"),
            reverse("admin-tab-access"),
        ):
            self.assertIn(self.client.get(blocked_dir).status_code, (302, 403))

        # 5. QA Lead: can manage Projects/Cases/Catalog/Import, blocked from Admin Role Governance & Maker-Checker on own case
        self.client.force_login(lead_u)
        self.assertEqual(self.client.get(reverse("plans-new")).status_code, 200)
        self.assertEqual(self.client.get(reverse("testcases-new")).status_code, 200)
        self.assertEqual(self.client.get(reverse("inventory-catalog")).status_code, 200)
        self.assertIn(self.client.get(reverse("admin-tab-access")).status_code, (302, 403))

        # 6. Non-superuser Administrator can open /inventory/admin-tabs/
        self.client.force_login(admin_u)
        self.assertEqual(self.client.get(reverse("admin-tab-access")).status_code, 200)

        # 7. Department Isolation: scope Approver strictly to retail_banking -> credit case returns 403
        assign_user_cbe_role(approver_u, "Approver", department="retail_banking")
        self.client.force_login(approver_u)
        self.assertEqual(self.client.get(reverse("testcases-get", args=[rbb_case.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse("testcases-get", args=[cr_case.pk])).status_code, 403)
        exp_html = self.client.get(reverse("inventory-explorer")).content.decode("utf-8")
        self.assertIn("CBE-RBB-701", exp_html)
        self.assertNotIn("CBE-CR-701", exp_html)






