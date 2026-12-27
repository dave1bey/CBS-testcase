# -*- coding: utf-8 -*-
import json
import re

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required, permission_required
from django.db.models import Count, Q
from django.http import HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext_lazy as _
from django.views.generic import DetailView
from django.views.generic.base import TemplateView, View
from django.views.generic.edit import CreateView, UpdateView
from guardian.decorators import permission_required as object_permission_required

from tcms.management.models import Classification, Product, Tag
from tcms.signals import NEW_TEST_CASE_SIGNAL
from tcms.testcases.forms import (
    CaseNotifyFormSet,
    CloneCaseForm,
    SearchCaseForm,
    TestCaseForm,
)
from tcms.testcases.models import (
    Category,
    RegisteredApplication,
    Template,
    TestCase,
)
from tcms.testplans.models import RegisteredTestType, TestPlan
from tcms.utils import save_referer_redirect


def _sync_case_remark_tags(test_case):
    remark_txt = str(getattr(test_case, "notes", "") or "").strip()
    if not remark_txt:
        return
    for part in re.split(r"[,|]+", remark_txt):
        tag_name = part.strip()[:255]
        if tag_name:
            tag_obj, _ = Tag.objects.get_or_create(name=tag_name)
            test_case.add_tag(tag_obj)


def _raw_plan_identifier(request):
    return (
        request.POST.get("test_plan_id")
        or request.POST.get("from_plan")
        or request.GET.get("test_plan_id")
        or request.GET.get("from_plan")
        or ""
    ).strip()


def _resolve_plan_by_identifier(raw):
    text = str(raw or "").strip()
    if not text:
        return None
    by_code = (
        TestPlan.objects.select_related("product", "product_version")
        .filter(plan_code__iexact=text)
        .first()
    )
    if by_code:
        return by_code
    cleaned = re.sub(r"^tp[-:\s]*", "", text, flags=re.IGNORECASE).split(":", 1)[0].strip()
    if cleaned.isdigit():
        return (
            TestPlan.objects.select_related("product", "product_version")
            .filter(pk=int(cleaned))
            .first()
        )
    return None


def plan_from_request_or_none(request):  # pylint: disable=missing-permission-required
    """Get TestPlan from REQUEST via numeric/TP-prefixed/plan_code ID or dropdown selection."""
    return _resolve_plan_by_identifier(_raw_plan_identifier(request))


def _infer_department_from_plan(plan):
    """Infer a CBE department from TestPlan.department, linked plan cases, or plan/product name."""
    if not plan:
        return None
    plan_dept = getattr(plan, "department", None)
    if plan_dept in TestCase.DEPARTMENT_CODE_PREFIX and plan_dept != "retail_banking":
        return plan_dept
    top_dept = (
        plan.cases.exclude(department="")
        .values("department")
        .annotate(total=Count("pk"))
        .order_by("-total")
        .first()
    )
    if top_dept and top_dept["department"] in TestCase.DEPARTMENT_CODE_PREFIX:
        return top_dept["department"]

    haystack = f"{plan.name} {plan.product.name if plan.product_id else ''}".lower()
    if any(tok in haystack for tok in ("international", "ibd", "swift", "trade finance", "remittance", "forex", "fx")):
        return "international_banking"
    if any(tok in haystack for tok in ("credit", "loan", "lending", "collateral")):
        return "credit"
    if any(tok in haystack for tok in ("treasury", "finance", "gl", "ledger", "accounting")):
        return "finance_treasury"
    if any(tok in haystack for tok in ("retail", "branch", "mobile", "birr", "t24", "atm", "pos")):
        return "retail_banking"
    if plan_dept in TestCase.DEPARTMENT_CODE_PREFIX:
        return plan_dept
    return None


@method_decorator(permission_required("testcases.view_testcase"), name="dispatch")
class NextCaseCodeView(View):
    """Return Project Name metadata + next unused CBE department case ID."""

    def get(self, request):
        from tcms.inventory.models import get_user_department_scope

        plan_raw = (request.GET.get("plan_id") or "").strip()
        plan = _resolve_plan_by_identifier(plan_raw)

        dept_scope = get_user_department_scope(request.user, request=request)
        requested_dept = (request.GET.get("department") or "").strip()
        auto_dept = request.GET.get("auto_dept") == "1"
        inferred = _infer_department_from_plan(plan) if (plan and auto_dept) else None
        if dept_scope and dept_scope in TestCase.DEPARTMENT_CODE_PREFIX:
            department = dept_scope
        else:
            department = (
                inferred
                if inferred in TestCase.DEPARTMENT_CODE_PREFIX
                else (
                    requested_dept
                    if requested_dept in TestCase.DEPARTMENT_CODE_PREFIX
                    else "retail_banking"
                )
            )
        dept_labels = dict(TestCase.DEPARTMENT_CHOICES)
        next_code = TestCase.generate_next_case_code(department)
        prefix = TestCase.DEPARTMENT_CODE_PREFIX[department]

        return JsonResponse(
            {
                "department": department,
                "department_label": str(dept_labels.get(department, department)),
                "prefix": prefix,
                "next_case_code": next_code,
                "plan_found": bool(plan),
                "plan": (
                    {
                        "id": plan.pk,
                        "code": f"TP-{plan.pk}",
                        "name": plan.name,
                        "product": plan.product.name if plan.product_id else "",
                        "version": plan.product_version.value if plan.product_version_id else "",
                        "case_count": plan.cases.count(),
                    }
                    if plan
                    else None
                ),
            }
        )


@method_decorator(permission_required("testcases.add_testcase"), name="dispatch")
class RegisterApplicationView(View):
    """Register a custom CBE Application (Product) immediately so all users can reuse it."""

    def post(self, request):
        raw_name = ""
        if request.content_type and "application/json" in request.content_type:
            try:
                payload = json.loads(request.body.decode("utf-8") or "{}")
                raw_name = payload.get("name") or ""
            except (ValueError, UnicodeDecodeError):
                raw_name = ""
        else:
            raw_name = request.POST.get("name") or ""

        app_name = re.sub(r"\s+", " ", str(raw_name)).strip()[:255]
        if not app_name:
            return JsonResponse({"ok": False, "error": "Application name is required."}, status=400)

        classification, _ = Classification.objects.get_or_create(name="CBE Banking Systems")
        existing = Product.objects.select_related("classification").filter(name__iexact=app_name).first()
        if existing:
            product = existing
        else:
            product = Product.objects.create(name=app_name, classification=classification)

        Category.objects.get_or_create(product=product, name="--default--")
        existing_reg = RegisteredApplication.objects.filter(name__iexact=product.name).first()
        if existing_reg:
            reg_app = existing_reg
            created = False
        else:
            reg_app = RegisteredApplication.objects.create(
                name=product.name,
                created_by=request.user if request.user.is_authenticated else None,
            )
            created = True
        return JsonResponse(
            {
                "ok": True,
                "created": created,
                "id": product.pk,
                "name": reg_app.name,
                "classification": product.classification.name if product.classification_id else classification.name,
            }
        )


@method_decorator(permission_required("testcases.add_testcase"), name="dispatch")
class NewCaseView(CreateView):
    model = TestCase
    form_class = TestCaseForm
    template_name = "testcases/mutable.html"

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        # clear fields which are set dynamically via JavaScript
        form.populate(self.request.POST.get("product", -1))
        return form

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["request"] = self.request
        kwargs["initial"].update(  # pylint: disable=objects-update-used
            {
                "author": self.request.user,
            }
        )

        test_plan = plan_from_request_or_none(self.request)
        if test_plan:
            kwargs["initial"]["product"] = test_plan.product_id
            inferred = _infer_department_from_plan(test_plan)
            if inferred:
                kwargs["initial"]["department"] = inferred

        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        plan = plan_from_request_or_none(self.request)
        initial_dept = (
            self.request.POST.get("department")
            or _infer_department_from_plan(plan)
            or "retail_banking"
        )
        context["test_plan"] = plan
        context["available_plans"] = (
            TestPlan.objects.filter(is_active=True)
            .select_related("product", "product_version")
            .order_by("-pk")[:200]
        )
        context["entered_plan_id"] = _raw_plan_identifier(self.request)
        context["initial_department"] = initial_dept
        context["next_case_code"] = TestCase.generate_next_case_code(initial_dept)
        context["notify_formset"] = kwargs.get("notify_formset") or CaseNotifyFormSet()
        context["templates"] = Template.objects.all()
        context["module_suggestions"] = TestCase.BANKING_MODULE_SUGGESTIONS
        context["product_names"] = list(Product.objects.order_by("name").values_list("name", flat=True))
        context["registered_applications"] = list(
            RegisteredApplication.objects.order_by("name").values_list("name", flat=True)
        )
        context["registered_test_types"] = RegisteredTestType.get_dropdown_pairs()
        context["department_choices"] = TestCase.DEPARTMENT_CHOICES
        context["active_users"] = get_user_model().objects.filter(is_active=True).order_by("username")
        return context

    def form_valid(self, form):
        raw_plan = _raw_plan_identifier(self.request)
        test_plan = plan_from_request_or_none(self.request)
        if not test_plan:
            err_msg = (
                _(f"Project Name '{raw_plan}' was not found. Enter a valid Project ID or choose from the dropdown.")
                if raw_plan
                else _("Project Name is required. Please enter a Project ID or select a Project Name from the dropdown.")
            )
            form.add_error(None, err_msg)
            messages.error(self.request, err_msg)
            return self.render_to_response(self.get_context_data(form=form))

        notify_formset = CaseNotifyFormSet(self.request.POST)
        if notify_formset.is_valid():
            from tcms.inventory.models import get_user_department_scope

            test_case = form.save(commit=False)
            dept_scope = get_user_department_scope(self.request.user, request=self.request)
            if dept_scope and test_case.department != dept_scope:
                test_case.department = dept_scope
                test_case.case_code = TestCase.generate_next_case_code(dept_scope)
            if (
                test_plan
                and not self.request.POST.get("product")
                and not (self.request.POST.get("application_name") or "").strip()
            ):
                test_case.category = (
                    Category.objects.filter(product=test_plan.product).order_by("pk").first()
                    or Category.objects.get_or_create(
                        product=test_plan.product, name="--default--"
                    )[0]
                )
            test_case.save()
            _sync_case_remark_tags(test_case)
            if test_plan:
                test_plan.add_case(test_case)

            notify_formset.instance = test_case
            notify_formset.save()

            NEW_TEST_CASE_SIGNAL.send(sender=test_case.__class__, instance=test_case)

            return HttpResponseRedirect(reverse("testcases-get", args=[test_case.pk]))

        # taken from FormMixin.form_invalid()
        return self.render_to_response(
            self.get_context_data(notify_formset=notify_formset)
        )


@method_decorator(permission_required("testcases.view_testcase"), name="dispatch")
class TestCaseSearchView(TemplateView):
    """
    Shows the search form which uses JSON RPC to fetch the results
    """

    template_name = "testcases/search.html"

    def get_context_data(self, **kwargs):
        form = SearchCaseForm(self.request.GET)
        if self.request.GET.get("product"):
            form.populate(product_id=self.request.GET["product"])
        else:
            form.populate()

        return {
            "form": form,
            "department_choices": TestCase.DEPARTMENT_CHOICES,
            "available_plans": TestPlan.objects.filter(is_active=True).order_by("-pk")[:200],
            "registered_test_types": RegisteredTestType.get_dropdown_pairs(),
            "active_users": get_user_model().objects.filter(is_active=True).order_by("username"),
            "risk_choices": TestCase.RISK_LEVEL_CHOICES,
            "author_users": get_user_model().objects.filter(is_active=True).order_by("username"),
            "remark_suggestions": list(
                TestCase.objects.exclude(notes="")
                .values_list("notes", flat=True)
                .distinct()
                .order_by("notes")[:100]
            ),
            "initial_remark": self.request.GET.get("remark", "").strip(),
        }


@method_decorator(
    object_permission_required(
        "testcases.view_testcase", (TestCase, "pk", "pk"), accept_global_perms=True
    ),
    name="dispatch",
)
class TestCaseGetView(DetailView):
    model = TestCase
    template_name = "testcases/get.html"
    http_method_names = ["get"]

    def get_object(self, queryset=None):
        from django.core.exceptions import PermissionDenied
        from tcms.inventory.models import get_user_department_scope

        obj = super().get_object(queryset=queryset)
        dept_scope = get_user_department_scope(self.request.user, request=self.request)
        if dept_scope and obj.department != dept_scope:
            raise PermissionDenied("Your account is restricted to a different CBE Department.")
        return obj

    def get_context_data(self, **kwargs):
        from tcms.inventory.models import get_user_action_caps

        context = super().get_context_data(**kwargs)
        context["executions"] = self.object.executions.select_related(
            "run", "tested_by", "assignee", "case", "status"
        ).order_by("run__plan", "run")
        caps = get_user_action_caps(self.request.user, request=self.request)
        obj_menu = []
        if caps.get("can_edit_cases"):
            obj_menu.append((_("Edit"), reverse("testcases-edit", args=[self.object.pk])))
        if caps.get("can_create_cases"):
            obj_menu.append((_("Clone"), reverse("testcases-clone") + f"?c={self.object.pk}"))
        if caps.get("can_manage_rbac"):
            obj_menu.extend(
                [
                    (
                        _("History"),
                        reverse(
                            "admin:testcases_testcase_history",
                            args=[self.object.pk],
                        ),
                    ),
                    ("-", "-"),
                    (
                        _("Object permissions"),
                        reverse(
                            "admin:testcases_testcase_permissions",
                            args=[self.object.pk],
                        ),
                    ),
                    ("-", "-"),
                    (
                        _("Delete"),
                        reverse(
                            "admin:testcases_testcase_delete",
                            args=[self.object.pk],
                        ),
                    ),
                ]
            )
        context["OBJECT_MENU_ITEMS"] = [("...", obj_menu)] if obj_menu else []

        context["department_choices"] = TestCase.DEPARTMENT_CHOICES
        return context


@method_decorator(
    object_permission_required(
        "testcases.change_testcase", (TestCase, "pk", "pk"), accept_global_perms=True
    ),
    name="dispatch",
)
class EditTestCaseView(UpdateView):
    model = TestCase
    template_name = "testcases/mutable.html"
    form_class = TestCaseForm

    def form_valid(self, form):
        raw_plan = _raw_plan_identifier(self.request)
        test_plan = plan_from_request_or_none(self.request)
        if not test_plan:
            err_msg = (
                _(f"Project Name '{raw_plan}' was not found. Enter a valid Project ID or choose from the dropdown.")
                if raw_plan
                else _("Project Name is required. Please enter a Project ID or select a Project Name from the dropdown.")
            )
            form.add_error(None, err_msg)
            messages.error(self.request, err_msg)
            return self.render_to_response(self.get_context_data(form=form))

        notify_formset = CaseNotifyFormSet(self.request.POST, instance=self.object)
        if notify_formset.is_valid():
            from django.core.exceptions import PermissionDenied
            from tcms.inventory.models import get_user_department_scope

            dept_scope = get_user_department_scope(self.request.user, request=self.request)
            if dept_scope and self.object.department != dept_scope:
                raise PermissionDenied("Your account is restricted to a different CBE Department.")
            notify_formset.save()
            response = super().form_valid(form)
            if dept_scope and self.object.department != dept_scope:
                self.object.department = dept_scope
                self.object.save()
            _sync_case_remark_tags(self.object)
            if test_plan and not test_plan.cases.filter(pk=self.object.pk).exists():
                test_plan.add_case(self.object)
            return response

        # taken from FormMixin.form_invalid()
        return self.render_to_response(
            self.get_context_data(notify_formset=notify_formset)
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        current_plan = plan_from_request_or_none(self.request) or self.object.plan.first()
        context["test_plan"] = current_plan
        context["available_plans"] = (
            TestPlan.objects.filter(is_active=True)
            .select_related("product")
            .order_by("-pk")[:200]
        )
        context["entered_plan_id"] = (
            _raw_plan_identifier(self.request)
            or (str(current_plan.pk) if current_plan else "")
        )
        context["initial_department"] = self.object.department or "retail_banking"
        context["next_case_code"] = (
            self.object.case_code
            or TestCase.generate_next_case_code(
                self.object.department or "retail_banking", exclude_pk=self.object.pk
            )
        )
        context["notify_formset"] = kwargs.get("notify_formset") or CaseNotifyFormSet(
            instance=self.object
        )
        context["module_suggestions"] = TestCase.BANKING_MODULE_SUGGESTIONS
        context["product_names"] = list(Product.objects.order_by("name").values_list("name", flat=True))
        context["registered_applications"] = list(
            RegisteredApplication.objects.order_by("name").values_list("name", flat=True)
        )
        context["registered_test_types"] = RegisteredTestType.get_dropdown_pairs()
        context["department_choices"] = TestCase.DEPARTMENT_CHOICES
        context["active_users"] = get_user_model().objects.filter(is_active=True).order_by("username")
        return context

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        if self.request.POST.get("product"):
            form.populate(product_id=self.request.POST["product"])
        else:
            form.populate(product_id=self.object.category.product_id)
        return form

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["request"] = self.request
        return kwargs

    def get_initial(self):
        default_tester = None
        if self.object.default_tester_id:
            default_tester = self.object.default_tester.email

        return {
            "product": self.object.category.product_id,
            "default_tester": default_tester,
        }


@method_decorator(permission_required("testcases.add_testcase"), name="dispatch")
class CloneTestCaseView(View):
    """Clone one case or multiple case into other plan or plans"""

    template_name = "testcases/clone.html"
    http_method_names = ["get", "post"]

    def post(self, request):
        if not self._is_request_data_valid(request):
            return save_referer_redirect(request)

        # Do the clone action
        clone_form = CloneCaseForm(request.POST)
        clone_form.populate(case_ids=request.POST.getlist("case"))

        if clone_form.is_valid():
            for tc_src in clone_form.cleaned_data["case"]:
                tc_dest = tc_src.clone(request.user, clone_form.cleaned_data["plan"])

            # Detect the number of items and redirect to correct one
            if len(clone_form.cleaned_data["case"]) == 1:
                return HttpResponseRedirect(
                    reverse(
                        "testcases-edit",
                        args=[
                            tc_dest.pk,
                        ],
                    )
                )

            if len(clone_form.cleaned_data["plan"]) == 1:
                test_plan = clone_form.cleaned_data["plan"][0]
                return HttpResponseRedirect(
                    reverse("test_plan_url", args=[test_plan.pk])
                )

            # Otherwise tell the user the clone action is successful
            messages.add_message(
                request, messages.SUCCESS, _("TestCase cloning was successful")
            )
            return HttpResponseRedirect(reverse("plans-search"))

        # invalid form
        messages.add_message(request, messages.ERROR, clone_form.errors)
        return save_referer_redirect(request)

    def get(self, request):
        if not self._is_request_data_valid(request, "c"):
            return save_referer_redirect(request)

        # account for short param names in URI
        get_params = request.GET.copy()
        get_params.setlist("case", request.GET.getlist("c"))
        del get_params["c"]

        clone_form = CloneCaseForm(get_params)
        clone_form.populate(case_ids=get_params.getlist("case"))

        context = {
            "form": clone_form,
        }
        return render(request, self.template_name, context)

    @staticmethod
    def _is_request_data_valid(request, field_name="case"):
        request_data = getattr(request, request.method)

        if field_name not in request_data:
            messages.add_message(
                request, messages.ERROR, _("At least one TestCase is required")
            )
            return False

        return True


@method_decorator(permission_required("testcases.delete_testcase"), name="dispatch")
class DeleteTestCaseView(View):
    """Delete a single test case and record audit history."""

    http_method_names = ["post"]

    def post(self, request, pk):
        from tcms.inventory.models import InventoryAuditLog

        tc = get_object_or_404(TestCase, pk=pk)
        code = tc.case_code or f"TC-{tc.pk}"
        summary = tc.summary
        tc.delete()
        InventoryAuditLog.objects.create(
            action="bulk_delete",
            notes=f"Deleted test case {code}: {summary[:120]}",
            actor=request.user,
        )
        messages.success(request, _(f"Deleted test case {code}."))
        next_url = (request.POST.get("next") or request.GET.get("next") or "").strip()
        if next_url and url_has_allowed_host_and_scheme(
            next_url, allowed_hosts={request.get_host()}
        ):
            return HttpResponseRedirect(next_url)
        return HttpResponseRedirect(reverse("testcases-search"))


@method_decorator(permission_required("testcases.delete_testcase"), name="dispatch")
class BulkDeleteTestCasesView(View):
    """Delete multiple selected test cases from /cases/search/."""

    http_method_names = ["post"]

    def post(self, request):
        from tcms.inventory.models import InventoryAuditLog

        raw_ids = [val for val in request.POST.getlist("case_ids") if str(val).isdigit()]
        qs = TestCase.objects.filter(pk__in=raw_ids) if raw_ids else TestCase.objects.none()
        codes = [code or f"TC-{pk}" for pk, code in qs.values_list("pk", "case_code")]
        if codes:
            qs.delete()
            InventoryAuditLog.objects.create(
                action="bulk_delete",
                notes=f"Deleted {len(codes)} test case(s) from Test Cases Search: {', '.join(codes[:10])}",
                actor=request.user,
            )
            preview = ", ".join(codes[:5])
            if len(codes) > 5:
                preview += f" (+{len(codes) - 5} more)"
            messages.success(request, _(f"Deleted {len(codes)} test case(s): {preview}."))
        else:
            messages.warning(request, _("Select at least one test case to delete."))
        return HttpResponseRedirect(reverse("testcases-search"))


@method_decorator(permission_required("testcases.change_testcase"), name="dispatch")
class BulkAssignDefaultTesterView(View):
    """Attach or update Responsible / Default Tester in bulk for selected test cases."""

    http_method_names = ["post"]

    def post(self, request):
        from tcms.inventory.models import InventoryAuditLog

        raw_ids = [val for val in request.POST.getlist("case_ids") if str(val).isdigit()]
        qs = TestCase.objects.filter(pk__in=raw_ids) if raw_ids else TestCase.objects.none()
        tester_val = (request.POST.get("default_tester_id") or "").strip()

        if not raw_ids or not qs.exists():
            messages.warning(request, _("Select at least one test case first."))
            return HttpResponseRedirect(reverse("testcases-search"))

        UserModel = get_user_model()
        if tester_val == "__clear__":
            updated_cnt = qs.update(default_tester=None)
            InventoryAuditLog.objects.create(
                action="bulk_tester_update",
                to_status="unassigned",
                notes=f"Cleared Responsible / Default Tester for {updated_cnt} test case(s).",
                actor=request.user,
            )
            messages.success(request, _(f"Cleared Responsible / Default Tester for {updated_cnt} test case(s)."))
            return HttpResponseRedirect(reverse("testcases-search"))

        if not tester_val.isdigit():
            messages.warning(request, _("Select a Responsible / Default Tester user first."))
            return HttpResponseRedirect(reverse("testcases-search"))

        target_user = UserModel.objects.filter(pk=int(tester_val), is_active=True).first()
        if not target_user:
            messages.error(request, _("Selected Responsible / Default Tester user was not found."))
            return HttpResponseRedirect(reverse("testcases-search"))

        updated_cnt = qs.update(default_tester=target_user)
        InventoryAuditLog.objects.create(
            action="bulk_tester_update",
            to_status=target_user.username,
            notes=f"Assigned Responsible / Default Tester '{target_user.username}' to {updated_cnt} test case(s).",
            actor=request.user,
        )
        messages.success(
            request,
            _(f"Assigned Responsible / Default Tester '{target_user.username}' to {updated_cnt} test case(s)."),
        )
        return HttpResponseRedirect(reverse("testcases-search"))
