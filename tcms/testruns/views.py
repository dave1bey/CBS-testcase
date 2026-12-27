# -*- coding: utf-8 -*-

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import permission_required
from django.core.exceptions import ObjectDoesNotExist
from django.http import HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.utils.translation import gettext_lazy as _
from django.views.generic import DetailView
from django.views.generic.base import TemplateView, View
from django.views.generic.edit import UpdateView
from guardian.decorators import permission_required as object_permission_required

from tcms.core.contrib.linkreference.forms import LinkReferenceForm
from tcms.core.forms import SimpleCommentForm
from tcms.management.models import Build
from tcms.testcases.models import BugSystem, Category, TestCase, TestCasePlan, TestCaseStatus
from tcms.testplans.models import RegisteredTestType, TestPlan
from tcms.testruns.forms import NewRunForm, SearchRunForm
from tcms.testruns.models import (
    Environment,
    EnvironmentProperty,
    TestExecutionStatus,
    TestRun,
)

User = get_user_model()


def _resolve_default_build_for_plan(test_plan):
    if not test_plan or not test_plan.product_version_id:
        return None
    build = (
        Build.objects.filter(
            version_id=test_plan.product_version_id,
            is_active=True,
        )
        .order_by("-pk")
        .first()
    )
    if build is None:
        build, _ = Build.objects.get_or_create(
            name="unspecified",
            version_id=test_plan.product_version_id,
            defaults={"is_active": True},
        )
    return build


def _run_form_extra_context():
    plans = list(
        TestPlan.objects.filter(is_active=True)
        .select_related("product", "product_version", "author")
        .order_by("-pk")
    )
    plan_options = []
    for p in plans:
        default_build = (
            Build.objects.filter(version_id=p.product_version_id, is_active=True)
            .order_by("-pk")
            .first()
        )
        plan_options.append(
            {
                "id": p.pk,
                "plan_code": p.plan_code or f"TP-{p.pk}",
                "name": p.name,
                "test_type": p.test_type or "functional",
                "department": p.department or "retail_banking",
                "product_id": p.product_id,
                "default_build_id": default_build.pk if default_build else "",
                "default_build_name": default_build.name if default_build else "Auto-create",
                "author_email": p.author.email if p.author_id else "",
            }
        )
    return {
        "next_run_code": TestRun.generate_next_run_code(),
        "available_plans": plan_options,
        "registered_test_types": RegisteredTestType.get_dropdown_pairs(),
        "functional_phases": TestRun.FUNCTIONAL_PHASE_CHOICES,
        "technical_phases": TestRun.TECHNICAL_PHASE_CHOICES,
        "execution_phases": TestRun.EXECUTION_PHASE_CHOICES,
        "active_users": User.objects.filter(is_active=True).order_by("username"),
    }


@method_decorator(permission_required("testruns.add_testrun"), name="dispatch")
class NewTestRunView(View):
    """Display new test run page."""

    template_name = "testruns/mutable.html"
    http_method_names = ["post", "get"]

    def get(self, request, form_initial=None, is_cloning=False):
        plan_id = request.GET.get("p")

        # note: ordered by pk for test_show_create_new_run_page()
        test_cases = (
            TestCase.objects.filter(pk__in=request.GET.getlist("c"))
            .select_related("author", "case_status", "category", "priority")
            .order_by("pk")
        )

        test_plan = TestPlan.objects.filter(pk=plan_id).first()
        plan_type = getattr(test_plan, "test_type", None) or "functional"
        default_phase = TestRun.normalize_execution_phase("", plan_type)
        if not form_initial:
            form_initial = {
                "run_code": TestRun.generate_next_run_code(),
                "summary": f"Test run for {test_plan.name}" if test_plan else "",
                "manager": test_plan.author.email if test_plan else request.user.email,
                "default_tester": request.user.email,
                "notes": "",
                "plan": plan_id,
                "test_type": plan_type,
                "execution_phase": default_phase,
            }
        else:
            form_initial = dict(form_initial)
            form_initial.setdefault("run_code", TestRun.generate_next_run_code())
            form_initial.setdefault("test_type", plan_type)
            form_initial.setdefault(
                "execution_phase",
                TestRun.normalize_execution_phase("", form_initial["test_type"]),
            )

        form = NewRunForm(initial=form_initial, request=request)
        form.populate(plan_id)

        context_data = {
            **_run_form_extra_context(),
            "plan_id": plan_id,  # used for UI conditionals
            "test_cases": test_cases,
            "form": form,
            "disabled_cases": get_disabled_test_cases_count(test_cases),
            "is_cloning": is_cloning,
        }
        return render(request, self.template_name, context_data)

    def post(self, request):
        post_data = request.POST.copy()
        plan_val = post_data.get("plan")
        test_plan = TestPlan.objects.filter(pk=plan_val).first() if plan_val and str(plan_val).isdigit() else None
        if test_plan and not post_data.get("build"):
            default_build = _resolve_default_build_for_plan(test_plan)
            if default_build:
                post_data["build"] = str(default_build.pk)
        if test_plan and not (post_data.get("test_type") or "").strip():
            post_data["test_type"] = test_plan.test_type or "functional"
        if not (post_data.get("summary") or "").strip() and (
            request.FILES.get("run_excel_file") or test_plan
        ):
            phase_lbl = TestRun.normalize_execution_phase(
                post_data.get("execution_phase"),
                post_data.get("test_type") or "functional",
            )
            post_data["summary"] = (
                f"{phase_lbl} - {test_plan.name}"
                if test_plan
                else f"CBE {phase_lbl} Test Run"
            )

        form = NewRunForm(data=post_data, request=request)
        form.populate(post_data.get("plan"))

        if form.is_valid():
            test_run = form.save()

            # copy all of the selected properties into the test run
            for prop in EnvironmentProperty.objects.filter(
                environment__in=form.cleaned_data["environment"]
            ):
                test_run.property_set.create(name=prop.name, value=prop.value)

            loop = 1

            for case in form.cleaned_data["case"]:
                try:
                    tcp = TestCasePlan.objects.get(
                        plan=form.cleaned_data["plan"], case=case
                    )
                    sortkey = tcp.sortkey
                except ObjectDoesNotExist:
                    sortkey = loop * 10

                test_run.create_execution(
                    case=case,
                    assignee=form.cleaned_data["default_tester"],
                    sortkey=sortkey,
                    matrix_type=form.cleaned_data["matrix_type"],
                )
                loop += 1

            excel_file = request.FILES.get("run_excel_file")
            if excel_file:
                from tcms.inventory.utils import import_executions_for_run_from_file

                created_execs, updated_execs, import_errors = (
                    import_executions_for_run_from_file(
                        excel_file, test_run, request.user
                    )
                )
                messages.success(
                    request,
                    _(
                        f"Imported {created_execs} new and {updated_execs} updated execution(s) from Excel into {test_run.run_code}."
                    ),
                )
                for err in import_errors[:3]:
                    messages.warning(request, err)

            if request.POST.get("next_action") == "execute":
                return HttpResponseRedirect(
                    f"{reverse('inventory-execute')}?run_id={test_run.pk}"
                )

            return HttpResponseRedirect(
                reverse(
                    "testruns-get",
                    args=[
                        test_run.pk,
                    ],
                )
            )

        test_cases = (
            TestCase.objects.filter(pk__in=post_data.getlist("case"))
            .select_related("author", "case_status", "category", "priority")
            .order_by("pk")
        )

        context_data = {
            **_run_form_extra_context(),
            "plan_id": post_data.get("plan"),
            "test_cases": test_cases,
            "form": form,
            "disabled_cases": get_disabled_test_cases_count(test_cases),
        }

        return render(request, self.template_name, context_data)


@method_decorator(permission_required("testruns.add_testrun"), name="dispatch")
class NewFromPlan(NewTestRunView):
    """
    Handles the permalink /runs/from-plan/123/
    """

    # note: post is handled directly by NewTestRunView
    # b/c <form action> points to testruns-new URL
    http_method_names = ["get"]

    def get(self, request, plan_id):  # pylint: disable=arguments-differ
        test_plan = get_object_or_404(TestPlan, pk=plan_id)

        request.GET._mutable = True  # pylint: disable=protected-access
        request.GET["p"] = test_plan.pk

        # if cases aren't selected, e.g. user entered the URL directly in the browser
        # then preselect all confirmed test cases
        if not request.GET.getlist("c"):
            request.GET.setlist(
                "c",
                test_plan.cases.filter(case_status__is_confirmed=True).values_list(
                    "pk", flat=True
                ),
            )

        return super().get(request)


@method_decorator(permission_required("testruns.view_testrun"), name="dispatch")
class SearchTestRunView(TemplateView):
    template_name = "testruns/search.html"

    def get_context_data(self, **kwargs):
        form = SearchRunForm(self.request.GET)
        form.populate(product_id=self.request.GET.get("product", -1))

        return {
            "form": form,
            "available_plans": TestPlan.objects.filter(is_active=True)
            .select_related("product")
            .order_by("-pk"),
            "registered_test_types": RegisteredTestType.get_dropdown_pairs(),
            "execution_phases": TestRun.EXECUTION_PHASE_CHOICES,
            "categories": Category.objects.select_related("product")
            .exclude(name="--default--")
            .order_by("name"),
            "department_choices": TestCase.DEPARTMENT_CHOICES,
            "active_users": User.objects.filter(is_active=True).order_by("username"),
        }


@method_decorator(
    object_permission_required(
        "testruns.view_testrun", (TestRun, "pk", "pk"), accept_global_perms=True
    ),
    name="dispatch",
)
class GetTestRunView(DetailView):
    template_name = "testruns/get.html"
    http_method_names = ["get"]
    model = TestRun

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["execution_statuses"] = TestExecutionStatus.objects.order_by(
            "-weight", "name"
        )
        context["confirmed_statuses"] = TestCaseStatus.objects.filter(is_confirmed=True)
        context["link_form"] = LinkReferenceForm()
        context["bug_trackers"] = BugSystem.objects.all()
        context["comment_form"] = SimpleCommentForm()
        from tcms.inventory.models import get_user_action_caps

        caps = get_user_action_caps(self.request.user, request=self.request)
        obj_menu = []
        if caps.get("can_manage_runs"):
            obj_menu.append((_("Edit"), reverse("testruns-edit", args=[self.object.pk])))
            obj_menu.append((_("Clone"), reverse("testruns-clone", args=[self.object.pk])))
        if caps.get("can_manage_rbac"):
            obj_menu.extend(
                [
                    (
                        _("History"),
                        reverse(
                            "admin:testruns_testrun_history",
                            args=[self.object.pk],
                        ),
                    ),
                    ("-", "-"),
                    (
                        _("Object permissions"),
                        reverse(
                            "admin:testruns_testrun_permissions",
                            args=[self.object.pk],
                        ),
                    ),
                    ("-", "-"),
                    (
                        _("Delete"),
                        reverse(
                            "admin:testruns_testrun_delete",
                            args=[self.object.pk],
                        ),
                    ),
                ]
            )
        context["OBJECT_MENU_ITEMS"] = [("...", obj_menu)] if obj_menu else []

        return context


@method_decorator(
    object_permission_required(
        "testruns.change_testrun", (TestRun, "pk", "pk"), accept_global_perms=True
    ),
    name="dispatch",
)
class EditTestRunView(UpdateView):
    model = TestRun
    template_name = "testruns/mutable.html"
    form_class = NewRunForm

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        form.populate(self.object.plan_id)

        return form

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["request"] = self.request
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(_run_form_extra_context())
        context["plan_id"] = self.object.plan
        return context

    def get_initial(self):
        return {
            "run_code": self.object.run_code or TestRun.generate_next_run_code(),
            "test_type": self.object.test_type or "functional",
            "execution_phase": self.object.execution_phase or "UAT 1",
            "manager": self.object.manager,
            "default_tester": self.object.default_tester,
            "approved_by": self.object.approved_by,
        }

    def form_valid(self, form):
        response = super().form_valid(form)
        excel_file = self.request.FILES.get("run_excel_file")
        if excel_file:
            from tcms.inventory.utils import import_executions_for_run_from_file

            created_execs, updated_execs, import_errors = (
                import_executions_for_run_from_file(
                    excel_file, self.object, self.request.user
                )
            )
            messages.success(
                self.request,
                _(
                    f"Imported {created_execs} new and {updated_execs} updated execution(s) from Excel into {self.object.run_code}."
                ),
            )
            for err in import_errors[:3]:
                messages.warning(self.request, err)
        if self.request.POST.get("next_action") == "execute":
            return HttpResponseRedirect(
                f"{reverse('inventory-execute')}?run_id={self.object.pk}"
            )
        return response


@method_decorator(permission_required("testruns.view_testrun"), name="dispatch")
class NextRunCodeView(View):
    def get(self, request):
        return JsonResponse({"run_code": TestRun.generate_next_run_code()})


@method_decorator(permission_required("testruns.view_testrun"), name="dispatch")
class ApproveTestRunView(View):
    http_method_names = ["post"]

    def post(self, request, pk):
        from django.core.exceptions import PermissionDenied
        from tcms.inventory.models import get_user_action_caps

        caps = get_user_action_caps(request.user, request=request)
        if not caps.get("can_approve_cases"):
            raise PermissionDenied("Your role is not authorized to approve test runs.")

        test_run = get_object_or_404(TestRun, pk=pk)
        if test_run.manager_id == request.user.pk and not caps.get("can_self_approve"):
            messages.error(
                request,
                _("Maker-Checker policy: you cannot approve a Test Run that you manage."),
            )
            return HttpResponseRedirect(reverse("testruns-get", args=[test_run.pk]))

        approver_val = (request.POST.get("approved_by") or "").strip()
        approver = None
        if approver_val.isdigit():
            approver = User.objects.filter(pk=int(approver_val), is_active=True).first()
        elif approver_val:
            approver = User.objects.filter(
                username__iexact=approver_val, is_active=True
            ).first()
        test_run.approved_by = approver or request.user
        test_run.approved_at = timezone.now()
        test_run.save()
        messages.success(
            request,
            _(
                f"{test_run.run_code or f'TR-{test_run.pk}'} approved by {test_run.approved_by.username}."
            ),
        )
        return HttpResponseRedirect(reverse("testruns-get", args=[test_run.pk]))


@method_decorator(permission_required("testruns.change_testexecution"), name="dispatch")
class ImportTestRunExcelView(View):
    http_method_names = ["post"]

    def post(self, request, pk):
        from django.core.exceptions import PermissionDenied
        from tcms.inventory.models import get_user_action_caps

        caps = get_user_action_caps(request.user, request=request)
        if not caps.get("can_manage_runs"):
            raise PermissionDenied("Only QA Lead or Administrator can import Run Excel suites.")

        test_run = get_object_or_404(TestRun, pk=pk)
        excel_file = request.FILES.get("run_excel_file")
        if not excel_file:
            messages.error(request, _("Please attach an Excel or CSV file to import."))
        else:
            from tcms.inventory.utils import import_executions_for_run_from_file

            created_execs, updated_execs, import_errors = (
                import_executions_for_run_from_file(
                    excel_file, test_run, request.user
                )
            )
            messages.success(
                request,
                _(
                    f"Imported {created_execs} new and {updated_execs} updated execution(s) into {test_run.run_code}."
                ),
            )
            for err in import_errors[:3]:
                messages.warning(request, err)
        return HttpResponseRedirect(reverse("testruns-get", args=[test_run.pk]))


@method_decorator(permission_required("testruns.add_testrun"), name="dispatch")
class CloneTestRunView(NewTestRunView):
    # note: post is handled directly by NewTestRunView
    # b/c <form action> points to testruns-new URL
    http_method_names = ["get"]

    def get(self, request, pk):  # pylint: disable=arguments-differ
        test_run = get_object_or_404(TestRun, pk=pk)

        request.GET._mutable = True  # pylint: disable=protected-access
        request.GET["p"] = test_run.plan_id
        request.GET.setlist(
            "c", test_run.executions.all().values_list("case", flat=True)
        )

        form_initial = {
            "summary": _("Clone of ") + test_run.summary,
            "notes": test_run.notes,
            "manager": test_run.manager,
            "build": test_run.build_id,
            "default_tester": test_run.default_tester,
            "plan": test_run.plan_id,
            "planned_start": test_run.planned_start,
            "planned_stop": test_run.planned_stop,
        }

        return super().get(request, form_initial=form_initial, is_cloning=True)


def get_disabled_test_cases_count(test_cases):
    return test_cases.filter(case_status__is_confirmed=False).count()


@method_decorator(
    object_permission_required(
        "testruns.view_environment", (Environment, "pk", "pk"), accept_global_perms=True
    ),
    name="dispatch",
)
class GetEnvironment(DetailView):
    template_name = "testruns/environment.html"
    http_method_names = ["get"]
    model = Environment

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["OBJECT_MENU_ITEMS"] = [
            (
                "...",
                [
                    (
                        _("Edit"),
                        reverse(
                            "admin:testruns_environment_change",
                            args=[self.object.pk],
                        ),
                    ),
                    ("-", "-"),
                    (
                        _("Object permissions"),
                        reverse(
                            "admin:testruns_environment_permissions",
                            args=[self.object.pk],
                        ),
                    ),
                    ("-", "-"),
                    (
                        _("Delete"),
                        reverse(
                            "admin:testruns_environment_delete",
                            args=[self.object.pk],
                        ),
                    ),
                ],
            )
        ]

        return context
