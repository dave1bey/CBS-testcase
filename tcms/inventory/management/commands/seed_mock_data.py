from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.utils import timezone

from tcms.inventory.models import InventoryAuditLog
from tcms.management.models import Build, Classification, Priority, Product, Version
from tcms.testcases.models import Category, TestCase, TestCaseStatus
from tcms.testplans.models import PlanType, TestPlan
from tcms.testruns.models import TestExecution, TestExecutionStatus, TestRun

User = get_user_model()
MOCK_CODE_PREFIX = "CBE-MOCK-"
MOCK_TITLE_PREFIX = "[MOCK] "


class Command(BaseCommand):
    help = "Insert or remove removable CBE mock test case inventory data for graph previews."

    def add_arguments(self, parser):
        parser.add_argument(
            "--clear",
            action="store_true",
            help="Remove all mock data created by this command.",
        )

    def handle(self, *args, **options):
        if options["clear"]:
            self._clear_mock_data()
            return
        self._seed_mock_data()

    def _clear_mock_data(self):
        mock_cases = TestCase.objects.filter(case_code__startswith=MOCK_CODE_PREFIX)
        mock_runs = TestRun.objects.filter(summary__startswith=MOCK_TITLE_PREFIX)
        mock_plans = TestPlan.objects.filter(name__startswith=MOCK_TITLE_PREFIX)

        exec_count = TestExecution.objects.filter(run__in=mock_runs).delete()[0]
        run_count = mock_runs.delete()[0]
        log_count = InventoryAuditLog.objects.filter(case__in=mock_cases).delete()[0]
        case_count = mock_cases.delete()[0]
        plan_count = mock_plans.delete()[0]

        self.stdout.write(
            self.style.SUCCESS(
                f"Cleared mock data: {case_count} cases, {plan_count} plans, "
                f"{run_count} runs, {exec_count} executions, {log_count} audit logs."
            )
        )

    def _seed_mock_data(self):
        if TestCase.objects.filter(case_code__startswith=MOCK_CODE_PREFIX).exists():
            self.stdout.write("Mock data already exists; refreshing nothing.")
            return

        user = (
            User.objects.filter(username="dawit").first()
            or User.objects.filter(is_superuser=True).first()
            or User.objects.first()
        )
        if not user:
            self.stderr.write("No user exists to own mock data.")
            return

        cls, _created = Classification.objects.get_or_create(name="CBE Banking Systems")
        catalog_spec = {
            "Core Banking (T24)": [
                "Account Opening & KYC",
                "Deposits & Withdrawals",
                "Loan Origination",
                "End-of-Day Batch",
            ],
            "CBE Mobile Banking": [
                "Fund Transfer",
                "CBE Birr Wallet",
                "Bill & Utility Payments",
                "Authentication & PIN",
            ],
            "Internet Banking": [
                "Corporate Payroll",
                "SWIFT & RTGS",
                "Beneficiary Management",
            ],
            "ATM & POS Switch": [
                "Card Issuance & PIN",
                "Cash Withdrawal",
                "POS Merchant Settlement",
            ],
        }
        products = {}
        categories = {}
        versions = {}
        builds = {}
        for prod_name, cat_names in catalog_spec.items():
            prod, _created = Product.objects.get_or_create(
                name=prod_name,
                defaults={
                    "classification": cls,
                    "description": f"Commercial Bank of Ethiopia - {prod_name}",
                },
            )
            products[prod_name] = prod
            for c_name in cat_names:
                cat, _created = Category.objects.get_or_create(product=prod, name=c_name)
                categories[(prod_name, c_name)] = cat
            ver, _created = Version.objects.get_or_create(product=prod, value="v1.0")
            bld, _created = Build.objects.get_or_create(version=ver, name="Release-1.0")
            versions[prod_name] = ver
            builds[prod_name] = bld

        plan_type = PlanType.objects.filter(name="Regression").first() or PlanType.objects.first()
        plan_mobile = TestPlan.objects.create(
            name=f"{MOCK_TITLE_PREFIX}CBE Mobile Banking Q4 Regression",
            product=products["CBE Mobile Banking"],
            product_version=versions["CBE Mobile Banking"],
            author=user,
            type=plan_type,
            text="Mock regression inventory plan for CBE Mobile & CBE Birr.",
        )
        plan_core = TestPlan.objects.create(
            name=f"{MOCK_TITLE_PREFIX}Core Banking T24 NBE Compliance",
            product=products["Core Banking (T24)"],
            product_version=versions["Core Banking (T24)"],
            author=user,
            type=plan_type,
            text="Mock compliance inventory plan for Core Banking T24.",
        )
        plan_atm = TestPlan.objects.create(
            name=f"{MOCK_TITLE_PREFIX}ATM & POS Switch Release Validation",
            product=products["ATM & POS Switch"],
            product_version=versions["ATM & POS Switch"],
            author=user,
            type=plan_type,
            text="Mock release validation plan for ATM & POS Switch.",
        )

        p1 = Priority.objects.filter(value="P1").first() or Priority.objects.first()
        p2 = Priority.objects.filter(value="P2").first() or p1
        p3 = Priority.objects.filter(value="P3").first() or p1
        p4 = Priority.objects.filter(value="P4").first() or p1

        confirmed = TestCaseStatus.objects.filter(is_confirmed=True).first() or TestCaseStatus.objects.first()
        proposed = TestCaseStatus.objects.filter(name="PROPOSED").first() or confirmed

        specs = [
            ("001", "Verify CBE Birr wallet P2P instant transfer", "CBE Mobile Banking", "CBE Birr Wallet", "Mobile Banking (CBE Birr)", "mobile", "critical", True, p1, confirmed, "approved", True, 13, plan_mobile),
            ("002", "Validate mobile banking biometric login lockout after 3 failures", "CBE Mobile Banking", "Authentication & PIN", "Mobile Banking (CBE Birr)", "mobile", "critical", True, p1, confirmed, "approved", True, 12, plan_mobile),
            ("003", "Check EthSwitch interbank transfer fee calculation", "CBE Mobile Banking", "Fund Transfer", "Mobile Banking (CBE Birr)", "mobile", "high", True, p1, confirmed, "approved", False, 11, plan_mobile),
            ("004", "Verify utility bill payment receipt SMS & ledger posting", "CBE Mobile Banking", "Bill & Utility Payments", "Mobile Banking (CBE Birr)", "mobile", "medium", False, p2, confirmed, "approved", True, 10, plan_mobile),
            ("005", "Verify QR merchant payment refund reversal flow", "CBE Mobile Banking", "CBE Birr Wallet", "Mobile Banking (CBE Birr)", "mobile", "high", True, p2, confirmed, "in_review", False, 9, plan_mobile),
            ("006", "Validate daily mobile transfer limit enforcement per NBE directive", "CBE Mobile Banking", "Fund Transfer", "Compliance / AML / KYC", "mobile", "critical", True, p1, confirmed, "approved", True, 8, plan_mobile),
            ("007", "Verify OTP expiry and resend throttling on device change", "CBE Mobile Banking", "Authentication & PIN", "Mobile Banking (CBE Birr)", "mobile", "high", False, p2, proposed, "draft", False, 6, plan_mobile),
            ("008", "Verify T24 customer KYC onboarding with national ID validation", "Core Banking (T24)", "Account Opening & KYC", "Compliance / AML / KYC", "core", "critical", True, p1, confirmed, "approved", False, 12, plan_core),
            ("009", "Validate savings account interest accrual during EOD batch", "Core Banking (T24)", "End-of-Day Batch", "Core Banking (T24)", "core", "critical", True, p1, confirmed, "approved", True, 11, plan_core),
            ("010", "Verify teller cash deposit above AML reporting threshold", "Core Banking (T24)", "Deposits & Withdrawals", "Compliance / AML / KYC", "branch", "critical", True, p1, confirmed, "approved", False, 10, plan_core),
            ("011", "Validate loan amortization schedule & penalty calculation", "Core Banking (T24)", "Loan Origination", "Loan & Credit", "core", "high", True, p2, confirmed, "approved", True, 9, plan_core),
            ("012", "Verify teller cash withdrawal dual-authorization workflow", "Core Banking (T24)", "Deposits & Withdrawals", "Branch Operations", "branch", "high", False, p2, confirmed, "in_review", False, 7, plan_core),
            ("013", "Check dormant account reactivation branch supervisor override", "Core Banking (T24)", "Account Opening & KYC", "Branch Operations", "branch", "medium", True, p3, confirmed, "approved", False, 5, plan_core),
            ("014", "Verify T24 general ledger reconciliation batch exception alert", "Core Banking (T24)", "End-of-Day Batch", "Core Banking (T24)", "core", "high", True, p2, proposed, "rejected", False, 4, plan_core),
            ("015", "Verify corporate bulk payroll file upload validation", "Internet Banking", "Corporate Payroll", "Internet Banking", "web", "critical", False, p1, confirmed, "approved", True, 8, plan_core),
            ("016", "Validate SWIFT MT103 international wire message generation", "Internet Banking", "SWIFT & RTGS", "Remittance & SWIFT", "web", "critical", True, p1, confirmed, "approved", False, 7, plan_core),
            ("017", "Verify RTGS high-value settlement cutoff time handling", "Internet Banking", "SWIFT & RTGS", "Remittance & SWIFT", "api", "high", True, p2, confirmed, "in_review", True, 5, plan_core),
            ("018", "Check beneficiary whitelist cooling-off period enforcement", "Internet Banking", "Beneficiary Management", "Internet Banking", "web", "medium", False, p3, confirmed, "approved", False, 3, plan_core),
            ("019", "Verify ATM cash withdrawal ISO-8583 reversal on dispense timeout", "ATM & POS Switch", "Cash Withdrawal", "ATM / POS Switching", "atm_pos", "critical", True, p1, confirmed, "approved", True, 6, plan_atm),
            ("020", "Validate card PIN change & retry counter synchronization", "ATM & POS Switch", "Card Issuance & PIN", "Card Management", "atm_pos", "high", False, p2, confirmed, "approved", True, 4, plan_atm),
            ("021", "Verify POS merchant end-of-day settlement batch file", "ATM & POS Switch", "POS Merchant Settlement", "ATM / POS Switching", "atm_pos", "high", True, p2, confirmed, "in_review", False, 3, plan_atm),
            ("022", "Check legacy magnetic stripe fallback block policy", "ATM & POS Switch", "Card Issuance & PIN", "Card Management", "atm_pos", "medium", True, p3, proposed, "deprecated", False, 2, plan_atm),
            ("023", "Verify API gateway rate limiting for partner remittance webhooks", "Internet Banking", "SWIFT & RTGS", "Enterprise Integration", "api", "high", False, p2, confirmed, "approved", True, 1, plan_core),
            ("024", "Validate branch queue slip generation for low-priority inquiries", "Core Banking (T24)", "Deposits & Withdrawals", "Branch Operations", "branch", "low", False, p4, proposed, "draft", False, 0, plan_core),
        ]

        dept_map = {
            "CBE Mobile Banking": "retail_banking",
            "ATM & POS Switch": "retail_banking",
            "Core Banking (T24)": "retail_banking",
            "Internet Banking": "finance_treasury",
        }
        now = timezone.now()
        created_cases = []
        for idx, row in enumerate(specs):
            (
                num, summary, prod_name, cat_name, mod_name, channel, risk,
                is_reg, prio, status_obj, approval, is_auto, days_ago, plan_obj,
            ) = row
            summary_lower = summary.lower()
            if any(k in summary_lower for k in ("loan", "credit", "collateral")):
                dept = "credit"
            elif any(k in summary_lower for k in ("swift", "rtgs", "remittance", "foreign", "international")):
                dept = "international_banking"
            elif any(k in summary_lower for k in ("ledger", "payroll", "eod", "batch", "interest", "fee")):
                dept = "finance_treasury"
            else:
                dept = dept_map.get(prod_name, "retail_banking")
            tc = TestCase.objects.create(
                case_code=f"{MOCK_CODE_PREFIX}{num}",
                summary=summary,
                category=categories[(prod_name, cat_name)],
                priority=prio,
                case_status=status_obj,
                author=user,
                department=dept,
                banking_module=mod_name,
                channel=channel,
                risk_level=risk,
                is_regulatory=is_reg,
                approval_status=approval,
                approved_by=user if approval == "approved" else None,
                approved_at=(now - timedelta(days=days_ago)) if approval == "approved" else None,
                approval_notes="Mock QA review completed" if approval in {"approved", "rejected"} else "",
                is_automated=is_auto,
                requirement=f"CBE-REQ-{100 + idx}",
                text="1. Execute CBE test scenario\n2. Verify ledger & audit response",
            )
            TestCase.objects.filter(pk=tc.pk).update(create_date=now - timedelta(days=days_ago))
            plan_obj.add_case(tc)
            created_cases.append((tc, prod_name, plan_obj))

            if approval in {"approved", "in_review", "rejected"}:
                InventoryAuditLog.objects.create(
                    case=tc,
                    action="approval_changed",
                    from_status="draft",
                    to_status=approval,
                    notes=f"Mock transition for {tc.case_code}",
                    actor=user,
                )

        # Create 3 Test Runs and Executions for Execution Status Graphs
        exec_statuses = {s.name: s for s in TestExecutionStatus.objects.all()}
        passed = exec_statuses.get("PASSED") or next(iter(exec_statuses.values()))
        failed = exec_statuses.get("FAILED") or passed
        blocked = exec_statuses.get("BLOCKED") or passed
        running = exec_statuses.get("RUNNING") or passed
        idle = exec_statuses.get("IDLE") or passed

        runs_map = {
            plan_mobile.pk: TestRun.objects.create(
                summary=f"{MOCK_TITLE_PREFIX}Mobile Banking Sprint 12 Run",
                plan=plan_mobile,
                build=builds["CBE Mobile Banking"],
                manager=user,
                default_tester=user,
                start_date=now - timedelta(days=3),
            ),
            plan_core.pk: TestRun.objects.create(
                summary=f"{MOCK_TITLE_PREFIX}T24 NBE Regulatory Audit Run",
                plan=plan_core,
                build=builds["Core Banking (T24)"],
                manager=user,
                default_tester=user,
                start_date=now - timedelta(days=2),
            ),
            plan_atm.pk: TestRun.objects.create(
                summary=f"{MOCK_TITLE_PREFIX}ATM & POS Switch Smoke Run",
                plan=plan_atm,
                build=builds["ATM & POS Switch"],
                manager=user,
                default_tester=user,
                start_date=now - timedelta(days=1),
            ),
        }

        status_cycle = [
            passed, passed, passed, passed, passed, failed,
            passed, passed, blocked, running, passed, idle,
            passed, passed, failed, passed, passed, passed,
            passed, blocked, running, idle, passed, passed,
        ]
        for idx, (tc, prod_name, plan_obj) in enumerate(created_cases):
            run_obj = runs_map[plan_obj.pk]
            TestExecution.objects.create(
                run=run_obj,
                case=tc,
                build=builds[prod_name],
                status=status_cycle[idx % len(status_cycle)],
                assignee=user,
                tested_by=user,
                case_text_version=1,
            )

        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded {len(created_cases)} mock CBE test cases, 3 plans, 3 runs, and {len(created_cases)} executions."
            )
        )
