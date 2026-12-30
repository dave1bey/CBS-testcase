import csv
from pathlib import Path
from urllib.parse import quote

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required, permission_required, user_passes_test
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import FileResponse, Http404, HttpResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.utils.html import escape
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext_lazy as _
from django.views import View

from tcms.bugs.models import Bug
from tcms.inventory.charts import build_inventory_chart_context
from tcms.inventory.models import (
    PORTAL_TAB_KEYS,
    PORTAL_TAB_MAP,
    PORTAL_TABS,
    TAB_ACCESS_PRESETS,
    InventoryAuditLog,
    UserTabAccess,
    get_request_tab_state,
    get_user_action_caps,
    get_user_department_scope,
    is_director_role_user,
    is_tab_admin_user,
)
from tcms.inventory.rbac import (
    CBE_ROLE_DEFINITIONS,
    CBE_ROLE_KEYS,
    assign_user_cbe_role,
    detect_user_role_key,
    normalize_role_key,
)
from tcms.inventory.utils import (
    COLUMN_GUIDE,
    IMPORTABLE_FIELDS,
    VALID_APPROVALS,
    VALID_CHANNELS,
    VALID_DEPARTMENTS,
    VALID_RISKS,
    VALID_TEST_RESULTS,
    build_cbe_inventory_template_response,
    build_cbe_t24_template_response,
    build_cbe_testrun_template_response,
    build_import_template_response,
    delete_cases_from_excel,
    export_cases_cbe_t24_xlsx_response,
    export_cases_csv_response,
    export_cases_pdf_response,
    export_cases_xlsx_response,
    export_director_report_pdf_response,
    filter_inventory_cases,
    import_cases_from_file,
    import_executions_for_run_from_file,
    inspect_uploaded_file,
    transition_case_approval,
)
from tcms.management.models import Build, Classification, Priority, Product, Version
from tcms.testcases.models import Category, TestCase, TestCaseStatus
from tcms.testplans.models import RegisteredTestType, TestPlan
from tcms.testruns.models import Environment, TestExecution, TestExecutionStatus, TestRun


def _filter_context():
    modules = (
        TestCase.objects.exclude(banking_module="")
        .values_list("banking_module", flat=True)
        .distinct()
        .order_by("banking_module")
    )
    return {
        "products": Product.objects.all(),
        "priorities": Priority.objects.filter(is_active=True),
        "case_statuses": TestCaseStatus.objects.all(),
        "channel_choices": TestCase.CHANNEL_CHOICES,
        "department_choices": TestCase.DEPARTMENT_CHOICES,
        "risk_choices": TestCase.RISK_LEVEL_CHOICES,
        "test_result_choices": TestCase.TEST_RESULT_CHOICES,
        "approval_choices": TestCase.APPROVAL_STATUS_CHOICES,
        "banking_modules": sorted(set(modules) | set(TestCase.BANKING_MODULE_SUGGESTIONS)),
        "authors": get_user_model().objects.filter(is_active=True).order_by("username"),
        "registered_test_types": RegisteredTestType.get_dropdown_pairs(),
        "remark_values": list(
            TestCase.objects.exclude(notes="")
            .values_list("notes", flat=True)
            .distinct()
            .order_by("notes")[:100]
        ),
    }


def _scope_cases_by_dept(request, qs):
    """Restrict TestCase queryset to user's assigned CBE department when scoped."""
    dept = get_user_department_scope(request.user, request=request)
    if dept and dept in VALID_DEPARTMENTS:
        return qs.filter(department=dept)
    return qs


@method_decorator(permission_required("testcases.view_testcase"), name="dispatch")
class InventoryExplorerView(View):
    template_name = "inventory/explorer.html"

    def get(self, request):
        qs = _scope_cases_by_dept(request, filter_inventory_cases(request.GET))
        paginator = Paginator(qs, 25)
        page_obj = paginator.get_page(request.GET.get("page"))

        context = {
            **_filter_context(),
            "page_obj": page_obj,
            "total_filtered": qs.count(),
            "approved_filtered": qs.filter(approval_status="approved").count(),
            "regulatory_filtered": qs.filter(is_regulatory=True).count(),
            "critical_filtered": qs.filter(risk_level="critical").count(),
            "filters": request.GET,
            "query_string": request.GET.urlencode(),
        }
        return render(request, self.template_name, context)

    def post(self, request):
        selected_ids = request.POST.getlist("case_ids")
        action = (request.POST.get("bulk_action") or "").strip()
        caps = get_user_action_caps(request.user, request=request)
        dept_scope = get_user_department_scope(request.user, request=request)

        if action.startswith("export_"):
            if not caps.get("can_export_reports"):
                raise PermissionDenied("Your role is not permitted to export reports.")
        elif action == "delete_selected":
            if not (caps.get("can_delete_cases") and request.user.has_perm("testcases.delete_testcase")):
                messages.error(request, _("Access denied: only Administrator or QA Lead can delete test cases."))
                return HttpResponseRedirect(reverse("inventory-explorer"))
        elif action.startswith("approval:"):
            if not caps.get("can_approve_cases"):
                messages.error(request, _("Access denied: your role cannot approve or change approval status."))
                return HttpResponseRedirect(reverse("inventory-explorer"))
        elif not caps.get("can_bulk_modify_cases"):
            messages.error(request, _("Access denied: your role cannot bulk-modify test cases."))
            return HttpResponseRedirect(reverse("inventory-explorer"))

        if not selected_ids:
            messages.warning(request, _("Select at least one test case for bulk action."))
            return HttpResponseRedirect(reverse("inventory-explorer"))

        cases = TestCase.objects.filter(pk__in=selected_ids)
        if dept_scope and dept_scope in VALID_DEPARTMENTS:
            cases = cases.filter(department=dept_scope)
        if action == "delete_selected":
            codes = [code or f"TC-{pk}" for pk, code in cases.values_list("pk", "case_code")]
            deleted_cnt = len(codes)
            if deleted_cnt:
                cases.delete()
                InventoryAuditLog.objects.create(
                    action="bulk_delete",
                    notes=f"Deleted {deleted_cnt} test case(s) from Inventory Explorer: {', '.join(codes[:10])}",
                    actor=request.user,
                )
                preview = ", ".join(codes[:5])
                if deleted_cnt > 5:
                    preview += f" (+{deleted_cnt - 5} more)"
                messages.success(
                    request,
                    _(f"Deleted {deleted_cnt} test case(s): {preview}."),
                )
            return HttpResponseRedirect(reverse("inventory-explorer"))
        if action.startswith("approval:"):
            target_status = action.split(":", 1)[1]
            if target_status in VALID_APPROVALS:
                notes = (request.POST.get("bulk_notes") or "").strip()
                count = 0
                skipped_self = 0
                for tc in cases:
                    if (
                        target_status in ("approved", "rejected")
                        and tc.author_id == request.user.pk
                        and not caps.get("can_self_approve")
                    ):
                        skipped_self += 1
                        continue
                    transition_case_approval(tc, target_status, request.user, notes=notes)
                    count += 1
                if count:
                    messages.success(
                        request,
                        _(f"Updated approval status to '{target_status}' for {count} test case(s)."),
                    )
                if skipped_self:
                    messages.warning(
                        request,
                        _(
                            f"Maker-Checker policy: skipped {skipped_self} test case(s) authored by you."
                        ),
                    )
        elif action.startswith("risk:"):
            target_risk = action.split(":", 1)[1]
            if target_risk in VALID_RISKS:
                count = cases.update(risk_level=target_risk)
                InventoryAuditLog.objects.create(
                    action="bulk_risk_update",
                    to_status=target_risk,
                    notes=f"Updated risk level for {count} case(s).",
                    actor=request.user,
                )
                messages.success(
                    request,
                    _(f"Updated risk level to '{target_risk}' for {count} test case(s)."),
                )
        elif action.startswith("channel:"):
            target_channel = action.split(":", 1)[1]
            if target_channel in VALID_CHANNELS:
                count = cases.update(channel=target_channel)
                InventoryAuditLog.objects.create(
                    action="bulk_channel_update",
                    to_status=target_channel,
                    notes=f"Updated channel for {count} case(s).",
                    actor=request.user,
                )
                messages.success(
                    request,
                    _(f"Updated channel for {count} test case(s)."),
                )
        elif action.startswith("department:"):
            target_dept = action.split(":", 1)[1]
            if target_dept in VALID_DEPARTMENTS:
                count = 0
                for tc in cases:
                    tc.department = target_dept
                    tc.save()
                    count += 1
                InventoryAuditLog.objects.create(
                    action="bulk_department_update",
                    to_status=target_dept,
                    notes=f"Updated CBE department for {count} case(s).",
                    actor=request.user,
                )
                messages.success(
                    request,
                    _(f"Updated department for {count} test case(s)."),
                )
        elif action.startswith("result:"):
            target_result = action.split(":", 1)[1]
            if target_result in VALID_TEST_RESULTS:
                count = cases.update(test_result=target_result)
                InventoryAuditLog.objects.create(
                    action="bulk_result_update",
                    to_status=target_result,
                    notes=f"Updated test result to '{target_result}' for {count} case(s).",
                    actor=request.user,
                )
                messages.success(
                    request,
                    _(f"Updated test result for {count} test case(s)."),
                )
        elif action.startswith("tester:"):
            tester_val = action.split(":", 1)[1].strip()
            UserModel = get_user_model()
            target_tester = (
                UserModel.objects.filter(pk=int(tester_val), is_active=True).first()
                if tester_val.isdigit()
                else None
            )
            count = cases.update(default_tester=target_tester)
            tester_label = target_tester.username if target_tester else "unassigned"
            InventoryAuditLog.objects.create(
                action="bulk_tester_update",
                to_status=tester_label,
                notes=f"Assigned Responsible / Default Tester '{tester_label}' to {count} test case(s).",
                actor=request.user,
            )
            messages.success(
                request,
                _(f"Assigned Responsible / Default Tester '{tester_label}' for {count} test case(s)."),
            )
        elif action == "export_cbe_t24":
            return export_cases_cbe_t24_xlsx_response(cases, filename="cbe_t24_selected.xlsx")
        elif action == "export_pdf":
            return export_cases_pdf_response(cases, filename="cbe_cbs_modernization_selected.pdf")
        elif action == "export_xlsx":
            return export_cases_xlsx_response(cases, filename="cbs_modernization_selected.xlsx")
        elif action == "export_csv":
            return export_cases_csv_response(cases, filename="cbs_modernization_selected.csv")
        else:
            messages.warning(request, _("Choose a valid bulk action."))

        return HttpResponseRedirect(reverse("inventory-explorer"))


@method_decorator(permission_required("testcases.view_testcase"), name="dispatch")
class InventoryExportDownloadView(View):
    def get(self, request):
        caps = get_user_action_caps(request.user, request=request)
        if not caps.get("can_export_reports"):
            raise PermissionDenied("Your role is not permitted to export reports.")
        qs = _scope_cases_by_dept(request, filter_inventory_cases(request.GET))
        fmt = (request.GET.get("format") or "xlsx").lower()
        style = (request.GET.get("style") or "").lower()
        if fmt == "pdf":
            return export_cases_pdf_response(qs)
        if fmt == "csv":
            return export_cases_csv_response(qs)
        if style == "cbe_t24":
            return export_cases_cbe_t24_xlsx_response(qs)
        return export_cases_xlsx_response(qs)


@method_decorator(login_required, name="dispatch")
class InventoryTemplateDownloadView(View):
    def get(self, request):
        caps = get_user_action_caps(request.user, request=request)
        fmt = (request.GET.get("format") or "xlsx").lower()
        style = (request.GET.get("style") or "").lower()
        if style == "cbe_run":
            if not (caps.get("can_manage_runs") or caps.get("can_execute_tests")):
                raise PermissionDenied("Your role cannot download Test Run execution templates.")
            return build_cbe_testrun_template_response(fmt)
        if not caps.get("can_import_cases"):
            raise PermissionDenied("Only QA Lead or Administrator can download inventory import templates.")
        if style == "cbe_inventory":
            return build_cbe_inventory_template_response(fmt)
        if style == "cbe_t24":
            return build_cbe_t24_template_response(fmt)
        return build_import_template_response(fmt)


@method_decorator(permission_required("testcases.view_testcase"), name="dispatch")
class InventoryImportExportView(View):
    template_name = "inventory/import_export.html"

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            caps = get_user_action_caps(request.user, request=request)
            if not caps.get("can_import_cases"):
                raise PermissionDenied("Only QA Lead or Administrator can import Test Cases.")
        return super().dispatch(request, *args, **kwargs)

    def _base_context(self):
        return {
            **_filter_context(),
            "test_plans": TestPlan.objects.filter(is_active=True).select_related("product").order_by("-pk")[:100],
            "total_cases": TestCase.objects.count(),
            "recent_imports": InventoryAuditLog.objects.filter(action="bulk_import").select_related("actor")[:10],
            "column_guide": COLUMN_GUIDE,
            "importable_fields": IMPORTABLE_FIELDS,
        }

    def get(self, request):
        return render(request, self.template_name, self._base_context())

    def post(self, request):
        next_candidate = (request.POST.get("next") or request.GET.get("next") or "").strip()
        if next_candidate and url_has_allowed_host_and_scheme(
            next_candidate, allowed_hosts={request.get_host()}
        ):
            return_url = next_candidate
        else:
            return_url = reverse("inventory-import-export")

        import_mode = (request.POST.get("import_mode") or "direct").strip()
        import_type = (request.POST.get("import_type") or "standard").strip()

        if import_mode == "delete_from_excel":
            if not request.user.has_perm("testcases.delete_testcase"):
                messages.error(request, _("You do not have permission to delete test cases."))
                return HttpResponseRedirect(return_url)
            uploaded = request.FILES.get("import_file")
            if not uploaded:
                messages.error(request, _("Please attach an .xlsx or .csv file containing the test cases to delete."))
                return HttpResponseRedirect(return_url)
            deleted_cnt, deleted_codes, warnings = delete_cases_from_excel(
                uploaded,
                actor=request.user,
                default_department=(request.POST.get("default_department") or "").strip() or None,
                default_plan_id=request.POST.get("default_plan") or None,
                default_remark=(request.POST.get("default_remark") or "").strip(),
            )
            if deleted_cnt:
                code_preview = ", ".join(deleted_codes[:5])
                if deleted_cnt > 5:
                    code_preview += f" (+{deleted_cnt - 5} more)"
                messages.success(
                    request,
                    _(f"Removed {deleted_cnt} test case(s) attached in Excel: {code_preview}."),
                )
            else:
                messages.warning(
                    request,
                    _("No matching test cases were found in the uploaded Excel file."),
                )
            for warn in warnings[:10]:
                messages.warning(request, warn)
            if len(warnings) > 10:
                messages.warning(request, _(f"...and {len(warnings) - 10} more row warning(s)."))
            return HttpResponseRedirect(return_url)

        if not request.user.has_perm("testcases.add_testcase"):
            messages.error(request, _("You do not have permission to import test cases."))
            return HttpResponseRedirect(return_url)

        if import_mode == "cancel_preview":
            request.session.pop("cbs_import_preview", None)
            return HttpResponseRedirect(return_url)

        def _validate_cbe_inventory_prereqs(dept_val, plan_val):
            dept_scope = get_user_department_scope(request.user, request=request)
            if dept_scope and dept_val and dept_val != dept_scope:
                messages.error(
                    request,
                    _("Access denied: your account can only import into your assigned CBE Department."),
                )
                return False
            if dept_val not in VALID_DEPARTMENTS:
                messages.error(
                    request,
                    _("Please select a CBE Department first before importing into the Test Case Inventory."),
                )
                return False
            plan_ok = bool(plan_val and str(plan_val).isdigit() and TestPlan.objects.filter(pk=int(plan_val)).exists())
            if not plan_ok:
                messages.error(
                    request,
                    _("Please select a Project Name first before importing into the Test Case Inventory."),
                )
                return False
            return True

        def _emit_import_success(created_cnt, updated_cnt, codes_list, remark_txt, dept_val=""):
            code_preview = ", ".join(codes_list[:5])
            if len(codes_list) > 5:
                code_preview += f" (+{len(codes_list) - 5} more)"
            extra = f" System IDs assigned: {escape(code_preview)}." if codes_list else ""
            dept_html = ""
            if dept_val in VALID_DEPARTMENTS:
                dept_label = dict(TestCase.DEPARTMENT_CHOICES).get(dept_val, dept_val)
                inv_link = f"{reverse('inventory-explorer')}?department={quote(dept_val)}"
                dept_html = (
                    f' Department: <strong>{escape(str(dept_label))}</strong> '
                    f'(<a href="{escape(inv_link)}">View in Test Case Inventory</a>).'
                )
            remark_html = ""
            if remark_txt:
                search_link = f"{reverse('testcases-search')}?remark={quote(remark_txt)}"
                remark_html = (
                    f' Special Tag (Remark): <strong>{escape(remark_txt)}</strong> '
                    f'(<a href="{escape(search_link)}">Filter in Search</a>).'
                )
            messages.success(
                request,
                f"Import complete: {created_cnt} test case(s) created, {updated_cnt} updated.{extra}{dept_html}{remark_html}",
            )

        if import_mode == "confirm_mapping":
            payload = request.session.pop("cbs_import_preview", None)
            if not payload:
                messages.error(request, _("Import preview session expired. Please upload the spreadsheet again."))
                return HttpResponseRedirect(return_url)

            effective_type = (request.POST.get("import_type") or payload.get("import_type") or "standard").strip()
            default_department = (
                request.POST.get("default_department") or payload.get("default_department") or ""
            ).strip()
            default_remark = (
                request.POST.get("default_remark") or payload.get("default_remark") or ""
            ).strip()
            default_test_type = (
                request.POST.get("default_test_type") or payload.get("default_test_type") or ""
            ).strip()
            default_tester_id = request.POST.get("default_tester_id") or payload.get("default_tester_id")
            default_plan_id = request.POST.get("default_plan") or payload.get("default_plan_id")

            if effective_type == "cbe_inventory" and not _validate_cbe_inventory_prereqs(
                default_department, default_plan_id
            ):
                return HttpResponseRedirect(return_url)

            raw_headers = payload.get("raw_headers", [])
            column_map = {}
            for idx, hdr in enumerate(raw_headers):
                chosen = (request.POST.get(f"map_col_{idx}") or "").strip()
                if chosen:
                    column_map[hdr] = chosen

            assigned_codes = []
            created, updated, errors = import_cases_from_file(
                None,
                actor=request.user,
                default_product_id=request.POST.get("default_product") or payload.get("default_product_id"),
                default_plan_id=default_plan_id,
                column_map=column_map,
                preparsed_records=payload.get("records", []),
                source_name=payload.get("filename"),
                default_department=default_department or None,
                default_remark=default_remark,
                default_test_type=default_test_type or None,
                default_tester_id=default_tester_id or None,
                force_system_case_code=(effective_type == "cbe_inventory"),
                force_department=(effective_type == "cbe_inventory"),
                force_plan=(effective_type == "cbe_inventory"),
                assigned_codes_out=assigned_codes,
            )
            if created or updated:
                _emit_import_success(
                    created,
                    updated,
                    assigned_codes,
                    default_remark,
                    dept_val=default_department if effective_type == "cbe_inventory" else "",
                )
            for err in errors[:10]:
                messages.warning(request, err)
            if len(errors) > 10:
                messages.warning(request, _(f"...and {len(errors) - 10} more row warning(s)."))
            return HttpResponseRedirect(payload.get("next") or return_url)

        default_product_id = request.POST.get("default_product") or None
        default_plan_id = request.POST.get("default_plan") or None
        default_department = (request.POST.get("default_department") or "").strip()
        default_remark = (request.POST.get("default_remark") or "").strip()
        default_test_type = (request.POST.get("default_test_type") or "").strip()
        default_tester_id = request.POST.get("default_tester_id") or None

        if import_type == "cbe_inventory" and not _validate_cbe_inventory_prereqs(
            default_department, default_plan_id
        ):
            return HttpResponseRedirect(return_url)

        uploaded = request.FILES.get("import_file")
        if not uploaded:
            messages.error(request, _("Please select a .xlsx or .csv file to import."))
            return HttpResponseRedirect(return_url)

        if import_mode == "preview":
            raw_headers, column_infos, records = inspect_uploaded_file(uploaded)
            if not records:
                messages.error(request, _("The uploaded spreadsheet contains no data rows."))
                return HttpResponseRedirect(return_url)

            # Session stores up to 2000 rows cleanly for confirmation
            request.session["cbs_import_preview"] = {
                "filename": uploaded.name,
                "import_type": import_type,
                "raw_headers": raw_headers,
                "records": records[:2000],
                "default_product_id": default_product_id,
                "default_plan_id": default_plan_id,
                "default_department": default_department,
                "default_remark": default_remark,
                "default_test_type": default_test_type,
                "default_tester_id": default_tester_id,
                "next": return_url,
            }
            preview_rows = []
            for rec in records[:5]:
                preview_rows.append([rec.get(h, "")[:70] for h in raw_headers])

            context = {
                **self._base_context(),
                "preview_active": True,
                "preview_filename": uploaded.name,
                "preview_import_type": import_type,
                "preview_row_count": len(records),
                "preview_headers": raw_headers,
                "preview_columns": column_infos,
                "preview_rows": preview_rows,
                "selected_default_product": default_product_id or "",
                "selected_default_plan": default_plan_id or "",
                "selected_default_department": default_department,
                "selected_default_remark": default_remark,
            }
            return render(request, self.template_name, context)

        assigned_codes = []
        created, updated, errors = import_cases_from_file(
            uploaded,
            actor=request.user,
            default_product_id=default_product_id,
            default_plan_id=default_plan_id,
            default_department=default_department or None,
            default_remark=default_remark,
            default_test_type=default_test_type or None,
            default_tester_id=default_tester_id or None,
            force_system_case_code=(import_type == "cbe_inventory"),
            force_department=(import_type == "cbe_inventory"),
            force_plan=(import_type == "cbe_inventory"),
            assigned_codes_out=assigned_codes,
        )

        if created or updated:
            _emit_import_success(
                created,
                updated,
                assigned_codes if import_type == "cbe_inventory" else [],
                default_remark,
                dept_val=default_department if import_type == "cbe_inventory" else "",
            )
        for err in errors[:10]:
            messages.warning(request, err)
        if len(errors) > 10:
            messages.warning(request, _(f"...and {len(errors) - 10} more row warning(s)."))

        return HttpResponseRedirect(return_url)


@method_decorator(permission_required("testcases.view_testcase"), name="dispatch")
class InventoryWorkflowView(View):
    template_name = "inventory/workflow.html"

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            caps = get_user_action_caps(request.user, request=request)
            if not caps.get("can_approve_cases"):
                raise PermissionDenied("Only Approver, QA Lead, or Administrator can access Approval Queue.")
        return super().dispatch(request, *args, **kwargs)

    def get(self, request):
        active_tab = (request.GET.get("status") or "in_review").strip()
        base_qs = _scope_cases_by_dept(
            request,
            TestCase.objects.select_related(
                "category", "category__product", "priority", "author", "approved_by"
            ).order_by("-pk"),
        )

        counts = {
            "all": base_qs.count(),
            "draft": base_qs.filter(approval_status="draft").count(),
            "in_review": base_qs.filter(approval_status="in_review").count(),
            "approved": base_qs.filter(approval_status="approved").count(),
            "rejected": base_qs.filter(approval_status="rejected").count(),
            "deprecated": base_qs.filter(approval_status="deprecated").count(),
        }

        if active_tab in VALID_APPROVALS:
            cases = base_qs.filter(approval_status=active_tab)[:60]
        else:
            active_tab = "all"
            cases = base_qs[:60]

        audit_logs = InventoryAuditLog.objects.select_related("case", "actor")[:40]
        return render(
            request,
            self.template_name,
            {
                "active_tab": active_tab,
                "counts": counts,
                "cases": cases,
                "audit_logs": audit_logs,
                "approval_choices": TestCase.APPROVAL_STATUS_CHOICES,
            },
        )

    def post(self, request):
        caps = get_user_action_caps(request.user, request=request)
        if not caps.get("can_approve_cases"):
            messages.error(request, _("Access denied: only Approver, QA Lead, or Administrator can change approval status."))
            return HttpResponseRedirect(reverse("inventory-workflow"))

        case_id = request.POST.get("case_id")
        new_status = (request.POST.get("new_status") or "").strip()
        notes = (request.POST.get("notes") or "").strip()

        tc = get_object_or_404(TestCase, pk=case_id)
        dept_scope = get_user_department_scope(request.user, request=request)
        if dept_scope and tc.department != dept_scope:
            raise PermissionDenied("This test case belongs to a different CBE Department.")

        if (
            new_status in ("approved", "rejected")
            and tc.author_id == request.user.pk
            and not caps.get("can_self_approve")
        ):
            messages.error(
                request,
                _("Maker-Checker policy: you cannot approve or reject a test case you authored."),
            )
            return HttpResponseRedirect(reverse("inventory-workflow") + f"?status={tc.approval_status}")

        if new_status in VALID_APPROVALS:
            transition_case_approval(tc, new_status, request.user, notes=notes)
            messages.success(
                request,
                _(f"TC-{tc.pk} moved to '{tc.get_approval_status_display()}'."),
            )

        next_url = request.POST.get("next")
        if next_url and next_url.startswith("/"):
            return HttpResponseRedirect(next_url)
        return HttpResponseRedirect(reverse("inventory-workflow") + f"?status={new_status}")


@method_decorator(permission_required("testcases.view_testcase"), name="dispatch")
class InventoryAnalyticsView(View):
    template_name = "inventory/analytics.html"

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            caps = get_user_action_caps(request.user, request=request)
            if not caps.get("can_view_director_report"):
                raise PermissionDenied("Analytics & Sign-Off is restricted to Director, Approver, QA Lead, or Administrator.")
        return super().dispatch(request, *args, **kwargs)

    def get(self, request):
        cases_qs = _scope_cases_by_dept(request, filter_inventory_cases(request.GET))
        chart_ctx = build_inventory_chart_context(cases_qs)

        context = {
            **_filter_context(),
            **chart_ctx,
            "filters": request.GET,
            "query_string": request.GET.urlencode(),
            "generated_at": timezone.now(),
        }
        return render(request, self.template_name, context)


@method_decorator(permission_required("testcases.view_testcase"), name="dispatch")
class DirectorReportView(View):
    """Read-only executive dashboard & comprehensive graphical report for the CBE Director."""

    template_name = "inventory/director_report.html"

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            caps = get_user_action_caps(request.user, request=request)
            if not caps.get("can_view_director_report"):
                raise PermissionDenied("Director Executive Report is restricted to Director, Approver, QA Lead, or Administrator.")
        return super().dispatch(request, *args, **kwargs)

    def get(self, request):
        cases_qs = _scope_cases_by_dept(request, filter_inventory_cases(request.GET))
        chart_ctx = build_inventory_chart_context(cases_qs)

        context = {
            **_filter_context(),
            **chart_ctx,
            "test_plans": TestPlan.objects.select_related("product").order_by("-pk")[:100],
            "filters": request.GET,
            "query_string": request.GET.urlencode(),
            "generated_at": timezone.now(),
        }
        return render(request, self.template_name, context)


@method_decorator(permission_required("testcases.view_testcase"), name="dispatch")
class DirectorReportPdfExportView(View):
    """Export the Director Executive Report with all KPIs, vector graphs, tables, and sign-off to CBE PDF."""

    def get(self, request):
        caps = get_user_action_caps(request.user, request=request)
        if not caps.get("can_view_director_report") or not caps.get("can_export_reports"):
            raise PermissionDenied("Executive report export is not permitted for your role.")
        cases_qs = _scope_cases_by_dept(request, filter_inventory_cases(request.GET))
        return export_director_report_pdf_response(cases_qs, filters=request.GET)


@method_decorator(login_required, name="dispatch")
class InventoryCatalogView(View):
    template_name = "inventory/catalog.html"

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            caps = get_user_action_caps(request.user, request=request)
            if not caps.get("can_manage_catalog"):
                raise PermissionDenied("Catalog Manager is restricted to QA Lead and Administrator.")
        return super().dispatch(request, *args, **kwargs)

    def get(self, request):
        context = {
            "classifications": Classification.objects.all(),
            "products": Product.objects.select_related("classification")
            .prefetch_related("category", "version", "version__build")
            .all(),
            "versions": Version.objects.select_related("product").all(),
        }
        return render(request, self.template_name, context)

    def post(self, request):
        action = (request.POST.get("catalog_action") or "").strip()

        if action == "create_classification":
            if not request.user.has_perm("management.add_classification"):
                messages.error(request, _("Permission denied."))
                return HttpResponseRedirect(reverse("inventory-catalog"))
            name = (request.POST.get("name") or "").strip()
            if name:
                Classification.objects.get_or_create(name=name[:64])
                messages.success(request, _(f"Classification '{name}' saved."))
        elif action == "create_product":
            if not request.user.has_perm("management.add_product"):
                messages.error(request, _("Permission denied."))
                return HttpResponseRedirect(reverse("inventory-catalog"))
            name = (request.POST.get("name") or "").strip()
            classification_id = request.POST.get("classification")
            description = (request.POST.get("description") or "").strip()
            classification = Classification.objects.filter(pk=classification_id).first()
            if not classification:
                classification, _created = Classification.objects.get_or_create(
                    name="CBE Banking Systems"
                )
            if name:
                Product.objects.get_or_create(
                    name=name[:255],
                    defaults={
                        "classification": classification,
                        "description": description,
                    },
                )
                messages.success(request, _(f"Product '{name}' saved."))
        elif action == "create_category":
            if not request.user.has_perm("testcases.add_category"):
                messages.error(request, _("Permission denied."))
                return HttpResponseRedirect(reverse("inventory-catalog"))
            product = get_object_or_404(Product, pk=request.POST.get("product"))
            name = (request.POST.get("name") or "").strip()
            description = (request.POST.get("description") or "").strip()
            if name:
                Category.objects.get_or_create(
                    product=product,
                    name=name[:255],
                    defaults={"description": description},
                )
                messages.success(request, _(f"Category '{name}' added under {product.name}."))
        elif action == "create_version":
            if not request.user.has_perm("management.add_version"):
                messages.error(request, _("Permission denied."))
                return HttpResponseRedirect(reverse("inventory-catalog"))
            product = get_object_or_404(Product, pk=request.POST.get("product"))
            value = (request.POST.get("value") or "").strip()
            if value:
                Version.objects.get_or_create(product=product, value=value[:192])
                messages.success(request, _(f"Version '{value}' added under {product.name}."))
        elif action == "create_build":
            if not request.user.has_perm("management.add_build"):
                messages.error(request, _("Permission denied."))
                return HttpResponseRedirect(reverse("inventory-catalog"))
            version = get_object_or_404(Version, pk=request.POST.get("version"))
            name = (request.POST.get("name") or "").strip()
            if name:
                Build.objects.get_or_create(version=version, name=name[:255])
                messages.success(
                    request,
                    _(f"Build '{name}' added under {version.product.name} {version.value}."),
                )
        elif action == "seed_cbe_catalog":
            if not request.user.has_perm("management.add_product"):
                messages.error(request, _("Permission denied."))
                return HttpResponseRedirect(reverse("inventory-catalog"))
            cls, _created = Classification.objects.get_or_create(name="CBE Banking Systems")
            starter = {
                "Retail Banking": [
                    "Account Opening & KYC",
                    "Deposits & Withdrawals",
                    "CBE Birr & Agent Banking",
                    "Branch Operations",
                ],
                "Finance and Treasury": [
                    "General Ledger & Reconciliation",
                    "Liquidity & Cash Management",
                    "FX & Money Market",
                    "Financial Reporting",
                ],
                "Credit": [
                    "Loan Origination & Appraisal",
                    "Collateral & Guarantee",
                    "Repayment & Restructuring",
                    "NPL & Credit Scoring",
                ],
                "International Banking": [
                    "Trade Finance & LC",
                    "SWIFT & RTGS Remittance",
                    "Foreign Currency Accounts",
                    "NBE FX Compliance",
                ],
                "Core Banking (T24)": [
                    "End-of-Day Batch",
                    "Interest & Charges",
                ],
                "CBE Mobile Banking": [
                    "Fund Transfer",
                    "Authentication & PIN",
                ],
            }
            for prod_name, cats in starter.items():
                prod, _created = Product.objects.get_or_create(
                    name=prod_name,
                    defaults={
                        "classification": cls,
                        "description": f"Commercial Bank of Ethiopia - {prod_name}",
                    },
                )
                for cat_name in cats:
                    Category.objects.get_or_create(product=prod, name=cat_name)
                ver, _created = Version.objects.get_or_create(product=prod, value="v1.0")
                Build.objects.get_or_create(version=ver, name="Release-1.0")
            InventoryAuditLog.objects.create(
                action="catalog_seeded",
                notes="Seeded CBE Banking Systems starter catalog (products, categories, versions, builds).",
                actor=request.user,
            )
            messages.success(
                request,
                _("Seeded CBE Banking Systems starter catalog successfully."),
            )

        return HttpResponseRedirect(reverse("inventory-catalog"))


@method_decorator(permission_required("testcases.view_testcase"), name="dispatch")
class InventoryTraceabilityView(View):
    """Requirement & Regulatory Traceability Matrix (RTM) for CBE test cases."""

    template_name = "inventory/traceability.html"

    def _build_rows(self, qs):
        rows = []
        for tc in qs.prefetch_related("plan", "executions__status", "executions__bugs"):
            executions = sorted(tc.executions.all(), key=lambda ex: ex.pk, reverse=True)
            latest_exec = executions[0] if executions else None
            open_bugs = sum(
                sum(1 for b in ex.bugs.all() if b.status) for ex in executions
            )
            plans = list(tc.plan.all())
            rows.append(
                {
                    "case": tc,
                    "plans": plans,
                    "latest_exec": latest_exec,
                    "exec_count": len(executions),
                    "open_bugs": open_bugs,
                }
            )
        return rows

    def get(self, request):
        qs = _scope_cases_by_dept(
            request,
            TestCase.objects.select_related(
                "category__product", "case_status", "priority", "author"
            )
            .all()
            .order_by("-pk"),
        )
        q = (request.GET.get("q") or "").strip()
        product_id = (request.GET.get("product") or "").strip()
        banking_module = (request.GET.get("banking_module") or "").strip()
        regulatory_only = (request.GET.get("regulatory") or "").strip() == "1"

        if q:
            qs = qs.filter(
                Q(requirement__icontains=q)
                | Q(case_code__icontains=q)
                | Q(summary__icontains=q)
            )
        if product_id.isdigit():
            qs = qs.filter(category__product_id=int(product_id))
        if banking_module:
            qs = qs.filter(banking_module=banking_module)
        if regulatory_only:
            qs = qs.filter(is_regulatory=True)

        if request.GET.get("export") == "csv":
            response = HttpResponse(content_type="text/csv; charset=utf-8")
            response["Content-Disposition"] = (
                'attachment; filename="cbe_traceability_matrix.csv"'
            )
            writer = csv.writer(response)
            writer.writerow(
                [
                    "Case ID",
                    "Case Code",
                    "Requirement / Control",
                    "Summary",
                    "Product",
                    "Module",
                    "Channel",
                    "Regulatory",
                    "Approval",
                    "Plans",
                    "Latest Execution Status",
                    "Open Defects",
                ]
            )
            for row in self._build_rows(qs):
                tc = row["case"]
                writer.writerow(
                    [
                        f"TC-{tc.pk}",
                        tc.case_code or f"TC-{tc.pk}",
                        tc.requirement or "",
                        tc.summary,
                        tc.category.product.name,
                        tc.banking_module or "",
                        tc.get_channel_display(),
                        "Yes" if tc.is_regulatory else "No",
                        tc.get_approval_status_display(),
                        ", ".join(f"TP-{p.pk}: {p.name}" for p in row["plans"]),
                        row["latest_exec"].status.name if row["latest_exec"] else "Not Executed",
                        row["open_bugs"],
                    ]
                )
            return response

        total_count = qs.count()
        req_mapped_count = qs.exclude(requirement="").count()
        plan_linked_count = qs.filter(plan__isnull=False).distinct().count()
        executed_count = qs.filter(executions__isnull=False).distinct().count()

        paginator = Paginator(qs, 25)
        page_obj = paginator.get_page(request.GET.get("page"))
        rows = self._build_rows(page_obj.object_list)

        context = {
            **_filter_context(),
            "active_inv": "traceability",
            "page_obj": page_obj,
            "rows": rows,
            "total_count": total_count,
            "req_mapped_count": req_mapped_count,
            "plan_linked_count": plan_linked_count,
            "executed_count": executed_count,
            "req_pct": round((req_mapped_count / total_count) * 100, 1) if total_count else 0,
            "plan_pct": round((plan_linked_count / total_count) * 100, 1) if total_count else 0,
            "exec_pct": round((executed_count / total_count) * 100, 1) if total_count else 0,
            "filters": request.GET,
            "query_string": request.GET.urlencode(),
        }
        return render(request, self.template_name, context)


@method_decorator(permission_required("testruns.view_testrun"), name="dispatch")
class InventoryReleasesView(View):
    """Release Gate & Test Environment Readiness scorecard per Build."""

    template_name = "inventory/releases.html"

    def get(self, request):
        builds = (
            Build.objects.select_related("version__product")
            .all()
            .order_by("version__product__name", "-pk")
        )
        cards = []
        go_count = 0
        caution_count = 0
        hold_count = 0

        for build in builds:
            product = build.version.product
            prod_cases = TestCase.objects.filter(category__product=product)
            total_cases = prod_cases.count()
            approved_cases = prod_cases.filter(approval_status="approved").count()
            approved_pct = round((approved_cases / total_cases) * 100, 1) if total_cases else 0.0

            runs = TestRun.objects.filter(build=build)
            execs = TestExecution.objects.filter(build=build).select_related("status", "case")
            total_execs = execs.count()
            passed_execs = execs.filter(status__weight__gt=0).count()
            failed_execs = execs.filter(status__weight__lt=0).count()
            pass_pct = round((passed_execs / total_execs) * 100, 1) if total_execs else 0.0
            open_bugs = Bug.objects.filter(build=build, status=True).count()

            if failed_execs > 0 or open_bugs > 0:
                gate_key = "hold"
                gate_label = _("HOLD — Failures / Open Defects")
                hold_count += 1
            elif total_execs > 0 and approved_pct >= 60.0:
                gate_key = "go"
                gate_label = _("GO — Ready for Release")
                go_count += 1
            else:
                gate_key = "caution"
                gate_label = _("CAUTION — Review / Execution Pending")
                caution_count += 1

            cards.append(
                {
                    "build": build,
                    "product": product,
                    "version": build.version,
                    "total_cases": total_cases,
                    "approved_cases": approved_cases,
                    "approved_pct": approved_pct,
                    "runs_count": runs.count(),
                    "total_execs": total_execs,
                    "passed_execs": passed_execs,
                    "failed_execs": failed_execs,
                    "pass_pct": pass_pct,
                    "open_bugs": open_bugs,
                    "gate_key": gate_key,
                    "gate_label": gate_label,
                }
            )

        environments = Environment.objects.all().order_by("name")
        context = {
            "active_inv": "releases",
            "cards": cards,
            "environments": environments,
            "go_count": go_count,
            "caution_count": caution_count,
            "hold_count": hold_count,
            "total_builds": len(cards),
        }
        return render(request, self.template_name, context)

    def post(self, request):
        caps = get_user_action_caps(request.user, request=request)
        if not (
            (caps.get("can_manage_catalog") or caps.get("can_manage_runs"))
            and request.user.has_perm("testruns.add_environment")
        ):
            messages.error(request, _("Permission denied."))
            return HttpResponseRedirect(reverse("inventory-releases"))
        name = (request.POST.get("env_name") or "").strip()
        description = (request.POST.get("env_description") or "").strip()
        if not name:
            messages.error(request, _("Environment name is required."))
            return HttpResponseRedirect(reverse("inventory-releases"))
        Environment.objects.get_or_create(name=name, defaults={"description": description})
        InventoryAuditLog.objects.create(
            action="environment_saved",
            to_status=name,
            notes=f"Added/verified test environment '{name}'.",
            actor=request.user,
        )
        messages.success(request, _(f"Saved environment '{name}'."))
        return HttpResponseRedirect(reverse("inventory-releases"))


@method_decorator(permission_required("testruns.view_testexecution"), name="dispatch")
class InventoryExecuteView(View):
    """Fast CBE QA Test Execution Workbench with one-click status updates."""

    template_name = "inventory/execute.html"

    def get(self, request):
        dept_scope = get_user_department_scope(request.user, request=request)
        runs = (
            TestRun.objects.select_related("build__version__product", "plan", "manager")
            .all()
            .order_by("-pk")
        )
        if dept_scope and dept_scope in VALID_DEPARTMENTS:
            runs = runs.filter(
                Q(plan__cases__department=dept_scope) | Q(executions__case__department=dept_scope)
            ).distinct()
        run_id = (request.GET.get("run_id") or "").strip()
        selected_run = None
        if run_id.isdigit():
            selected_run = runs.filter(pk=int(run_id)).first()
        if selected_run is None:
            selected_run = runs.first()

        executions = []
        status_counts = {"passed": 0, "failed": 0, "pending": 0, "total": 0}
        missing_plan_cases_count = 0
        if selected_run:
            exec_qs = (
                TestExecution.objects.filter(run=selected_run)
                .select_related("case", "case__priority", "status", "tested_by", "assignee")
                .prefetch_related("bugs")
                .order_by("sortkey", "pk")
            )
            if dept_scope and dept_scope in VALID_DEPARTMENTS:
                exec_qs = exec_qs.filter(case__department=dept_scope)
            executions = list(exec_qs)
            exec_case_ids = {ex.case_id for ex in executions}
            if selected_run.plan_id:
                missing_plan_cases_count = (
                    selected_run.plan.cases.filter(case_status__is_confirmed=True)
                    .exclude(pk__in=exec_case_ids)
                    .count()
                )
            status_counts["total"] = len(executions)
            for ex in executions:
                if ex.status.weight > 0:
                    status_counts["passed"] += 1
                elif ex.status.weight < 0:
                    status_counts["failed"] += 1
                else:
                    status_counts["pending"] += 1

        total = status_counts["total"]
        pass_pct = round((status_counts["passed"] / total) * 100, 1) if total else 0
        fail_pct = round((status_counts["failed"] / total) * 100, 1) if total else 0

        # Prioritize Passed, Failed, Idle order so tester sees main 3 buttons first
        all_statuses = list(TestExecutionStatus.objects.all())
        order_rank = {"PASSED": 1, "FAILED": 2, "IDLE": 3, "BLOCKED": 4, "ERROR": 5, "WAIVED": 6, "PAUSED": 7, "RUNNING": 8}
        all_statuses.sort(key=lambda s: (order_rank.get(s.name.upper(), 50), s.pk))

        context = {
            "active_inv": "execute",
            "runs": runs[:40],
            "selected_run": selected_run,
            "executions": executions,
            "statuses": all_statuses,
            "status_counts": status_counts,
            "pass_pct": pass_pct,
            "fail_pct": fail_pct,
            "missing_plan_cases_count": missing_plan_cases_count,
        }
        return render(request, self.template_name, context)

    def post(self, request):
        caps = get_user_action_caps(request.user, request=request)
        if not (caps.get("can_execute_tests") and request.user.has_perm("testruns.change_testexecution")):
            messages.error(request, _("Access denied: your role cannot execute tests."))
            return HttpResponseRedirect(reverse("inventory-execute"))

        run_id = request.POST.get("run_id")
        action = (request.POST.get("action") or "").strip()

        if action == "import_excel" and run_id:
            if not caps.get("can_manage_runs"):
                messages.error(request, _("Only QA Lead or Administrator can import Run Excel suites."))
                return HttpResponseRedirect(f"{reverse('inventory-execute')}?run_id={run_id}")
            selected_run = get_object_or_404(TestRun, pk=run_id)
            excel_file = request.FILES.get("run_excel_file")
            if not excel_file:
                messages.error(request, _("Please attach an Excel or CSV file to import."))
            else:
                created_execs, updated_execs, import_errors = (
                    import_executions_for_run_from_file(
                        excel_file, selected_run, request.user
                    )
                )
                messages.success(
                    request,
                    _(
                        f"Imported {created_execs} new and {updated_execs} updated execution(s) into {selected_run.run_code or f'TR-{selected_run.pk}'}."
                    ),
                )
                for err in import_errors[:3]:
                    messages.warning(request, err)
            return HttpResponseRedirect(f"{reverse('inventory-execute')}?run_id={selected_run.pk}")

        if action == "sync_plan" and run_id:
            if not caps.get("can_manage_runs"):
                messages.error(request, _("Only QA Lead or Administrator can sync Project Name cases into runs."))
                return HttpResponseRedirect(f"{reverse('inventory-execute')}?run_id={run_id}")
            selected_run = get_object_or_404(TestRun, pk=run_id)
            if selected_run.plan_id:
                existing_case_ids = set(
                    TestExecution.objects.filter(run=selected_run).values_list("case_id", flat=True)
                )
                missing_cases = list(
                    selected_run.plan.cases.filter(case_status__is_confirmed=True)
                    .exclude(pk__in=existing_case_ids)
                    .order_by("pk")
                )
                next_sort = (
                    TestExecution.objects.filter(run=selected_run)
                    .order_by("-sortkey")
                    .values_list("sortkey", flat=True)
                    .first()
                    or 0
                )
                added = 0
                for tc in missing_cases:
                    next_sort += 10
                    selected_run.create_execution(
                        case=tc,
                        assignee=selected_run.default_tester or tc.default_tester,
                        sortkey=next_sort,
                    )
                    added += 1
                messages.success(
                    request,
                    _(f"Added {added} missing Test Case(s) from Project Name to {selected_run.run_code or f'TR-{selected_run.pk}' }."),
                )
            return HttpResponseRedirect(f"{reverse('inventory-execute')}?run_id={selected_run.pk}")

        exec_id = request.POST.get("execution_id")
        status_id = request.POST.get("status_id")
        execution = get_object_or_404(TestExecution, pk=exec_id)
        dept_scope = get_user_department_scope(request.user, request=request)
        if dept_scope and execution.case.department != dept_scope:
            raise PermissionDenied("This test execution belongs to a different CBE Department.")
        new_status = get_object_or_404(TestExecutionStatus, pk=status_id)

        old_name = execution.status.name
        now = timezone.now()
        execution.status = new_status
        execution.tested_by = request.user
        if not execution.start_date:
            execution.start_date = now
        if new_status.weight != 0:
            execution.stop_date = now
        else:
            execution.stop_date = None
        execution.save()

        # Sync TestCase.test_result alongside execution
        st_lower = new_status.name.lower()
        if new_status.weight > 0 or "pass" in st_lower:
            new_case_res = "pass"
        elif "block" in st_lower or "defer" in st_lower:
            new_case_res = "deferred"
        elif new_status.weight < 0 or "fail" in st_lower or "err" in st_lower:
            new_case_res = "fail"
        else:
            new_case_res = "pending"
        if execution.case.test_result != new_case_res:
            execution.case.test_result = new_case_res
            execution.case.save(update_fields=["test_result"])

        InventoryAuditLog.objects.create(
            case=execution.case,
            action="execution_status_changed",
            from_status=old_name,
            to_status=new_status.name,
            notes=f"{execution.run.run_code or f'TR-{execution.run_id}'} execution #{execution.pk} marked {new_status.name}.",
            actor=request.user,
        )

        # If Failed -> require registering defect in Debug tracker
        if (new_status.weight < 0 or "fail" in st_lower) and "block" not in st_lower:
            messages.warning(
                request,
                _(
                    f"{execution.case.case_code or f'TC-{execution.case_id}'} marked '{new_status.name}'. Please register the failure in Debug."
                ),
            )
            return HttpResponseRedirect(
                f"{reverse('bugs-new')}?execution={execution.pk}&run_id={execution.run_id}"
            )

        messages.success(
            request,
            _(f"{execution.case.case_code or f'TC-{execution.case_id}'} marked '{new_status.name}'."),
        )
        target = reverse("inventory-execute")
        if run_id:
            target = f"{target}?run_id={run_id}"
        return HttpResponseRedirect(target)


@method_decorator(permission_required("testcases.view_testcase"), name="dispatch")
class InventoryAuditView(View):
    """Searchable governance & NBE compliance audit trail viewer."""

    template_name = "inventory/audit.html"

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            caps = get_user_action_caps(request.user, request=request)
            if not (caps.get("can_view_director_report") or caps.get("can_approve_cases") or caps.get("can_manage_projects")):
                raise PermissionDenied("Audit Log is restricted to Approver, QA Lead, or Administrator.")
        return super().dispatch(request, *args, **kwargs)

    def get(self, request):
        dept_scope = get_user_department_scope(request.user, request=request)
        logs = (
            InventoryAuditLog.objects.select_related("case", "actor")
            .all()
            .order_by("-created_at", "-pk")
        )
        if dept_scope and dept_scope in VALID_DEPARTMENTS:
            logs = logs.filter(Q(case__department=dept_scope) | Q(case__isnull=True))
        q = (request.GET.get("q") or "").strip()
        action = (request.GET.get("action") or "").strip()
        if q:
            logs = logs.filter(
                Q(notes__icontains=q)
                | Q(case__case_code__icontains=q)
                | Q(case__summary__icontains=q)
                | Q(actor__username__icontains=q)
            )
        if action:
            logs = logs.filter(action=action)

        if request.GET.get("export") == "csv":
            response = HttpResponse(content_type="text/csv; charset=utf-8")
            response["Content-Disposition"] = (
                'attachment; filename="cbe_cbs_audit_log.csv"'
            )
            writer = csv.writer(response)
            writer.writerow(
                ["Timestamp", "Action", "Case Code", "Case Summary", "From", "To", "Actor", "Notes"]
            )
            for item in logs[:2000]:
                writer.writerow(
                    [
                        item.created_at.strftime("%Y-%m-%d %H:%M:%S"),
                        item.action,
                        (item.case.case_code or f"TC-{item.case_id}") if item.case else "-",
                        item.case.summary if item.case else "-",
                        item.from_status,
                        item.to_status,
                        item.actor.username if item.actor else "System",
                        item.notes,
                    ]
                )
            return response

        actions = (
            InventoryAuditLog.objects.values_list("action", flat=True)
            .distinct()
            .order_by("action")
        )
        paginator = Paginator(logs, 30)
        page_obj = paginator.get_page(request.GET.get("page"))

        context = {
            "active_inv": "audit",
            "page_obj": page_obj,
            "total_logs": logs.count(),
            "approval_events": InventoryAuditLog.objects.filter(
                action="approval_changed"
            ).count(),
            "exec_events": InventoryAuditLog.objects.filter(
                action="execution_status_changed"
            ).count(),
            "actions": actions,
            "filters": request.GET,
            "query_string": request.GET.urlencode(),
        }
        return render(request, self.template_name, context)


@method_decorator(permission_required("testcases.view_testcase"), name="dispatch")
class InventoryCoverageGapsView(View):
    """Detects automation, requirement mapping, approval, and plan linkage gaps."""

    template_name = "inventory/coverage_gaps.html"

    def get(self, request):
        all_cases = _scope_cases_by_dept(
            request,
            TestCase.objects.select_related(
                "category__product", "priority"
            ).prefetch_related("plan"),
        )

        missing_req = all_cases.filter(requirement="").order_by("-pk")[:30]
        critical_manual = all_cases.filter(
            risk_level__in=["critical", "high"], is_automated=False
        ).order_by("-pk")[:30]
        unlinked_cases = all_cases.filter(plan__isnull=True).distinct().order_by("-pk")[:30]
        unapproved_reg = all_cases.filter(
            is_regulatory=True, approval_status__in=["draft", "rejected"]
        ).order_by("-pk")[:30]

        product_health = []
        for product in Product.objects.all().order_by("name"):
            pqs = TestCase.objects.filter(category__product=product)
            total = pqs.count()
            auto_cnt = pqs.filter(is_automated=True).count()
            req_cnt = pqs.exclude(requirement="").count()
            app_cnt = pqs.filter(approval_status="approved").count()
            product_health.append(
                {
                    "product": product,
                    "total": total,
                    "auto_pct": round((auto_cnt / total) * 100, 1) if total else 0.0,
                    "req_pct": round((req_cnt / total) * 100, 1) if total else 0.0,
                    "app_pct": round((app_cnt / total) * 100, 1) if total else 0.0,
                }
            )

        context = {
            "active_inv": "gaps",
            "missing_req_count": all_cases.filter(requirement="").count(),
            "critical_manual_count": all_cases.filter(
                risk_level__in=["critical", "high"], is_automated=False
            ).count(),
            "unlinked_count": all_cases.filter(plan__isnull=True).distinct().count(),
            "unapproved_reg_count": all_cases.filter(
                is_regulatory=True, approval_status__in=["draft", "rejected"]
            ).count(),
            "missing_req": missing_req,
            "critical_manual": critical_manual,
            "unlinked_cases": unlinked_cases,
            "unapproved_reg": unapproved_reg,
            "product_health": product_health,
        }
        return render(request, self.template_name, context)


@method_decorator(login_required, name="dispatch")
@method_decorator(user_passes_test(is_tab_admin_user), name="dispatch")
class AdminUserTabAccessView(View):
    """Administrator page to manage strict CBE Roles, Department Scope & Tab Access Control."""

    template_name = "inventory/admin_tab_access.html"

    @staticmethod
    def _build_context(request, selected_user):
        User = get_user_model()
        search_q = (request.GET.get("q") or "").strip()
        dept_labels = dict(TestCase.DEPARTMENT_CHOICES)
        users_qs = (
            User.objects.exclude(username="AnonymousUser")
            .select_related("tab_access")
            .prefetch_related("groups", "user_permissions")
            .order_by("-is_superuser", "username")
        )
        all_users_list = list(users_qs)
        if search_q:
            q_lower = search_q.lower()
            filtered_users = [
                u
                for u in all_users_list
                if q_lower in (u.username or "").lower()
                or q_lower in (u.first_name or "").lower()
                or q_lower in (u.last_name or "").lower()
                or q_lower in (u.email or "").lower()
            ]
        else:
            filtered_users = all_users_list

        user_rows = []
        restricted_count = 0
        unassigned_count = 0
        role_counts = {k: 0 for k in CBE_ROLE_KEYS}
        for u in all_users_list:
            access = getattr(u, "tab_access", None)
            u_state = get_request_tab_state(u)
            if u_state["is_restricted"]:
                restricted_count += 1
            if u_state["is_unassigned_locked"]:
                unassigned_count += 1
            elif u_state["role_key"] in role_counts:
                role_counts[u_state["role_key"]] += 1

        for u in filtered_users:
            access = getattr(u, "tab_access", None)
            groups = [g.name for g in u.groups.all()]
            u_state = get_request_tab_state(u)
            if u.is_superuser:
                mode_label = "Superuser"
                mode_badge = "superuser"
            elif u_state["is_unassigned_locked"]:
                mode_label = "Locked (No Role)"
                mode_badge = "unassigned"
            elif u_state["is_restricted"]:
                mode_label = f"{u_state['role_label']} • {len(u_state['allowed_tabs'])} tabs"
                mode_badge = "restricted"
            else:
                mode_label = u_state["role_label"]
                mode_badge = u_state["role_badge"]

            dept_slug = u_state["assigned_department"]
            user_rows.append(
                {
                    "obj": u,
                    "groups": groups,
                    "role_key": u_state["role_key"],
                    "role_label": u_state["role_label"],
                    "dept_slug": dept_slug,
                    "dept_label": dept_labels.get(dept_slug, "") if dept_slug else "",
                    "mode_label": mode_label,
                    "mode_badge": mode_badge,
                    "tab_count": len(u_state["allowed_tabs"]),
                    "is_selected": selected_user is not None and u.pk == selected_user.pk,
                }
            )

        selected_access = None
        selected_state = get_request_tab_state(selected_user) if selected_user else None
        selected_is_restricted = False
        selected_allowed = set()
        selected_role_max_tabs = set(PORTAL_TAB_KEYS)
        selected_role_key = "unassigned"
        selected_role_label = "Unassigned (Locked)"
        selected_dept = ""
        selected_notes = ""
        if selected_user and selected_state:
            selected_access = UserTabAccess.objects.filter(user_id=selected_user.pk).first()
            selected_is_restricted = selected_state["is_restricted"]
            selected_allowed = set(selected_state["allowed_tabs"])
            selected_role_max_tabs = set(selected_state.get("role_max_tabs") or PORTAL_TAB_KEYS)
            selected_role_key = selected_state["role_key"]
            selected_role_label = selected_state["role_label"]
            selected_dept = selected_state["assigned_department"]
            selected_notes = selected_access.notes if selected_access else ""

        group_order = [
            ("Workspace", "Core Dashboards & Executive Analytics"),
            ("CBE Inventory & QA", "CBE Quality Governance & Execution"),
            ("Test Management", "Projects, Cases, Test Runs & Defects"),
            ("Telemetry", "Execution Telemetry & Metrics"),
        ]
        grouped_tabs = []
        for group_key, group_desc in group_order:
            items = []
            for tab in PORTAL_TABS:
                if tab["group"] == group_key:
                    items.append(
                        {
                            **tab,
                            "is_checked": tab["key"] in selected_allowed,
                            "role_permitted": tab["key"] in selected_role_max_tabs,
                        }
                    )
            if items:
                grouped_tabs.append(
                    {
                        "name": group_key,
                        "description": group_desc,
                        "tabs": items,
                    }
                )

        recent_logs = InventoryAuditLog.objects.filter(
            action__in=("tab_access_updated", "role_assigned")
        ).select_related("actor")[:10]

        role_cards = [
            {
                **CBE_ROLE_DEFINITIONS[k],
                "user_count": role_counts.get(k, 0),
                "is_selected": selected_role_key == k,
                "tabs_count": len(CBE_ROLE_DEFINITIONS[k]["allowed_tabs"]),
            }
            for k in CBE_ROLE_KEYS
        ]

        return {
            "active_admin_tabs": True,
            "search_q": search_q,
            "user_rows": user_rows,
            "selected_user": selected_user,
            "selected_access": selected_access,
            "selected_is_restricted": selected_is_restricted,
            "selected_allowed": selected_allowed,
            "selected_role_max_tabs": selected_role_max_tabs,
            "selected_role_key": selected_role_key,
            "selected_role_label": selected_role_label,
            "selected_dept": selected_dept,
            "selected_notes": selected_notes,
            "selected_is_director": (selected_role_key == "Director"),
            "selected_is_unassigned": bool(selected_state and selected_state["is_unassigned_locked"]),
            "role_cards": role_cards,
            "department_choices": TestCase.DEPARTMENT_CHOICES,
            "grouped_tabs": grouped_tabs,
            "presets": [
                {"key": k, "label": v["label"], "count": len(v["tabs"])}
                for k, v in TAB_ACCESS_PRESETS.items()
            ],
            "stats": {
                "total_users": len(all_users_list),
                "restricted_users": restricted_count,
                "unassigned_users": unassigned_count,
                "unrestricted_users": max(0, len(all_users_list) - restricted_count - unassigned_count),
                "total_tabs": len(PORTAL_TABS),
            },
            "recent_logs": recent_logs,
        }

    def get(self, request):
        User = get_user_model()
        target_id = request.GET.get("user")
        selected_user = None
        if target_id and target_id.isdigit():
            selected_user = User.objects.filter(pk=int(target_id)).first()
        if selected_user is None:
            selected_user = (
                User.objects.exclude(username="AnonymousUser")
                .filter(is_superuser=False)
                .order_by("username")
                .first()
                or User.objects.exclude(username="AnonymousUser").order_by("username").first()
            )
        return render(request, self.template_name, self._build_context(request, selected_user))

    def post(self, request):
        User = get_user_model()
        target_id = request.POST.get("target_user_id") or request.GET.get("user")
        selected_user = get_object_or_404(User, pk=target_id)
        action = (request.POST.get("action") or "save").strip()
        notes = (request.POST.get("notes") or "").strip()[:255]

        redirect_url = f"{reverse('admin-tab-access')}?user={selected_user.pk}"
        if selected_user.is_superuser:
            messages.info(
                request,
                _(
                    "Superuser %(user)s always keeps full Administrator access across all modules."
                )
                % {"user": selected_user.username},
            )
            return HttpResponseRedirect(redirect_url)

        existing = UserTabAccess.objects.filter(user_id=selected_user.pk).first()
        prev_role = detect_user_role_key(selected_user, access_row=existing) or "Unassigned"
        prev_desc = (
            f"{prev_role}: {', '.join(existing.allowed_tabs or [])}"
            if existing and existing.is_restricted
            else prev_role
        )

        raw_dept = (request.POST.get("assigned_department") or (existing.assigned_department if existing else "") or "").strip()
        if raw_dept not in VALID_DEPARTMENTS:
            raw_dept = ""

        if action == "assign_role":
            chosen_role = (request.POST.get("role_key") or "").strip()
            norm_role = normalize_role_key(chosen_role)
            if chosen_role in ("", "unassigned"):
                assign_user_cbe_role(
                    selected_user,
                    "",
                    department="",
                    allowed_tabs=[],
                    is_restricted=False,
                    notes=notes or "Access revoked (Unassigned)",
                    actor=request.user,
                )
                InventoryAuditLog.objects.create(
                    action="role_assigned",
                    from_status=prev_role[:32],
                    to_status="Unassigned",
                    notes=f"Revoked CBE role for {selected_user.username}; account locked until role assignment.",
                    actor=request.user,
                )
                messages.warning(
                    request,
                    _("Revoked CBE role for %(user)s. Account is now locked until assigned a role.")
                    % {"user": selected_user.username},
                )
                return HttpResponseRedirect(redirect_url)

            if not norm_role:
                messages.error(request, _("Unknown CBE Role selected."))
                return HttpResponseRedirect(redirect_url)

            assign_user_cbe_role(
                selected_user,
                norm_role,
                department=raw_dept,
                allowed_tabs=[],
                is_restricted=False,
                notes=notes or f"Assigned strict CBE Role: {norm_role}",
                actor=request.user,
            )
            InventoryAuditLog.objects.create(
                action="role_assigned",
                from_status=prev_role[:32],
                to_status=norm_role[:32],
                notes=f"Assigned CBE Role '{norm_role}' (Dept: {raw_dept or 'All'}) to {selected_user.username}.",
                actor=request.user,
            )
            messages.success(
                request,
                _("Assigned strict role '%(role)s' to %(user)s (all Django & tab permissions synced).")
                % {"role": CBE_ROLE_DEFINITIONS[norm_role]["label"], "user": selected_user.username},
            )
            return HttpResponseRedirect(redirect_url)

        if action == "reset":
            current_role = detect_user_role_key(selected_user, access_row=existing)
            if current_role:
                assign_user_cbe_role(
                    selected_user,
                    current_role,
                    department=raw_dept,
                    allowed_tabs=[],
                    is_restricted=False,
                    notes=notes,
                    actor=request.user,
                )
                to_lbl = f"{current_role} Defaults"
                msg_txt = _("Restored default %(role)s tab access for %(user)s.") % {
                    "role": current_role,
                    "user": selected_user.username,
                }
            else:
                UserTabAccess.objects.update_or_create(
                    user=selected_user,
                    defaults={
                        "is_restricted": False,
                        "allowed_tabs": [],
                        "assigned_role": "",
                        "assigned_department": raw_dept,
                        "notes": notes,
                        "updated_by": request.user,
                    },
                )
                to_lbl = "All Tabs"
                msg_txt = _("Restored default access for %(user)s.") % {"user": selected_user.username}

            InventoryAuditLog.objects.create(
                action="tab_access_updated",
                from_status=prev_desc[:32],
                to_status=to_lbl[:32],
                notes=f"Reset tab access for {selected_user.username} to role defaults.",
                actor=request.user,
            )
            messages.success(request, msg_txt)
            return HttpResponseRedirect(redirect_url)

        if action == "apply_preset":
            preset_key = (request.POST.get("preset_key") or "").strip()
            preset = TAB_ACCESS_PRESETS.get(preset_key)
            if not preset:
                messages.error(request, _("Unknown preset selected."))
                return HttpResponseRedirect(redirect_url)
            preset_role_map = {
                "plans_cases": "QA Lead",
                "tester_core": "Tester",
                "qa_lead": "QA Lead",
                "director_view": "Director",
            }
            target_role = detect_user_role_key(selected_user, access_row=existing)
            # Only auto-assign preset role if user has no explicit role yet; otherwise stay strict within user's role or update if not custom
            if not target_role and preset_key in preset_role_map and not selected_user.user_permissions.exists():
                target_role = preset_role_map[preset_key]
            tabs = [k for k in preset["tabs"] if k in PORTAL_TAB_MAP]
            if target_role:
                role_allowed = set(CBE_ROLE_DEFINITIONS[target_role]["allowed_tabs"])
                tabs = [k for k in tabs if k in role_allowed] or list(CBE_ROLE_DEFINITIONS[target_role]["allowed_tabs"])
                assign_user_cbe_role(
                    selected_user,
                    target_role,
                    department=raw_dept,
                    allowed_tabs=tabs,
                    is_restricted=True,
                    notes=notes or preset["label"],
                    actor=request.user,
                )
            else:
                UserTabAccess.objects.update_or_create(
                    user=selected_user,
                    defaults={
                        "is_restricted": True,
                        "allowed_tabs": tabs,
                        "assigned_department": raw_dept,
                        "notes": notes or preset["label"],
                        "updated_by": request.user,
                    },
                )
            InventoryAuditLog.objects.create(
                action="tab_access_updated",
                from_status=prev_desc[:32],
                to_status=f"{len(tabs)} tabs"[:32],
                notes=f"Applied preset '{preset['label']}' for {selected_user.username}: {', '.join(tabs)}",
                actor=request.user,
            )
            messages.success(
                request,
                _("Applied preset '%(preset)s' (%(count)d tabs) to %(user)s.")
                % {
                    "preset": preset["label"],
                    "count": len(tabs),
                    "user": selected_user.username,
                },
            )
            return HttpResponseRedirect(redirect_url)

        # Unified Governance Save: Role + Department + Custom Tab Override
        posted_role_raw = request.POST.get("assigned_role")
        if posted_role_raw is not None:
            if posted_role_raw.strip() in ("", "unassigned"):
                assign_user_cbe_role(
                    selected_user,
                    "",
                    department="",
                    allowed_tabs=[],
                    is_restricted=False,
                    notes=notes or "Unassigned (Locked)",
                    actor=request.user,
                )
                InventoryAuditLog.objects.create(
                    action="role_assigned",
                    from_status=prev_role[:32],
                    to_status="Unassigned",
                    notes=f"Set {selected_user.username} to Unassigned (Locked).",
                    actor=request.user,
                )
                messages.warning(
                    request,
                    _("Set %(user)s to Unassigned. Account access is now locked.")
                    % {"user": selected_user.username},
                )
                return HttpResponseRedirect(redirect_url)
            target_role = normalize_role_key(posted_role_raw)
        else:
            target_role = detect_user_role_key(selected_user, access_row=existing)

        mode = (request.POST.get("access_mode") or "restricted").strip()
        if mode == "all":
            if target_role:
                assign_user_cbe_role(
                    selected_user,
                    target_role,
                    department=raw_dept,
                    allowed_tabs=[],
                    is_restricted=False,
                    notes=notes,
                    actor=request.user,
                )
                status_lbl = f"{target_role} Defaults"
            else:
                UserTabAccess.objects.update_or_create(
                    user=selected_user,
                    defaults={
                        "is_restricted": False,
                        "allowed_tabs": [],
                        "assigned_department": raw_dept,
                        "notes": notes,
                        "updated_by": request.user,
                    },
                )
                status_lbl = "All Tabs"
            InventoryAuditLog.objects.create(
                action="tab_access_updated",
                from_status=prev_desc[:32],
                to_status=status_lbl[:32],
                notes=f"Updated {selected_user.username} ({status_lbl}, Dept: {raw_dept or 'All'}).",
                actor=request.user,
            )
            messages.success(
                request,
                _("Saved role & default tab policy for %(user)s.") % {"user": selected_user.username},
            )
            return HttpResponseRedirect(redirect_url)

        raw_tabs = request.POST.getlist("allowed_tabs")
        if target_role:
            role_allowed = set(CBE_ROLE_DEFINITIONS[target_role]["allowed_tabs"])
            cleaned_tabs = [k for k in PORTAL_TAB_KEYS if k in raw_tabs and k in role_allowed]
        else:
            cleaned_tabs = [k for k in PORTAL_TAB_KEYS if k in raw_tabs]

        if not cleaned_tabs:
            messages.error(
                request,
                _(
                    "Select at least one allowed tab permitted by the user's role, or switch mode to Role Default Tabs."
                ),
            )
            return HttpResponseRedirect(redirect_url)

        if target_role:
            assign_user_cbe_role(
                selected_user,
                target_role,
                department=raw_dept,
                allowed_tabs=cleaned_tabs,
                is_restricted=True,
                notes=notes,
                actor=request.user,
            )
        else:
            UserTabAccess.objects.update_or_create(
                user=selected_user,
                defaults={
                    "is_restricted": True,
                    "allowed_tabs": cleaned_tabs,
                    "assigned_department": raw_dept,
                    "notes": notes,
                    "updated_by": request.user,
                },
            )
        InventoryAuditLog.objects.create(
            action="tab_access_updated",
            from_status=prev_desc[:32],
            to_status=f"{len(cleaned_tabs)} tabs"[:32],
            notes=f"Saved Role '{target_role or 'Custom'}', Dept '{raw_dept or 'All'}', {len(cleaned_tabs)} tab(s) for {selected_user.username}.",
            actor=request.user,
        )
        messages.success(
            request,
            _("Saved %(count)d allowed tab(s) & role policy for %(user)s.")
            % {"count": len(cleaned_tabs), "user": selected_user.username},
        )
        return HttpResponseRedirect(redirect_url)


class UserManualDownloadView(View):
    """Serve the illustrated CBE CBS End-to-End User Manual PDF from Login & Portal."""

    MANUAL_FILENAME = "CBE_CBS_End_to_End_User_Manual.pdf"

    def get(self, request):
        base_dir = Path(getattr(settings, "BASE_DIR", Path(__file__).resolve().parents[2]))
        candidates = (
            base_dir / self.MANUAL_FILENAME,
            base_dir.parent / self.MANUAL_FILENAME,
            Path("/Kiwi") / self.MANUAL_FILENAME,
            Path(__file__).resolve().parents[2] / self.MANUAL_FILENAME,
            Path(__file__).resolve().parents[2] / "tcms" / "static" / "docs" / self.MANUAL_FILENAME,
        )
        manual_path = next((p for p in candidates if p.is_file()), None)
        if manual_path is None:
            raise Http404("User manual PDF is not available.")
        return FileResponse(
            manual_path.open("rb"),
            as_attachment=True,
            filename=self.MANUAL_FILENAME,
            content_type="application/pdf",
        )
