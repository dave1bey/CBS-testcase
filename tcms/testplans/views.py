# -*- coding: utf-8 -*-
import json

from django.contrib.auth.decorators import login_required, permission_required
from django.http import HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.utils.translation import gettext_lazy as _
from django.views.generic import DetailView
from django.views.generic.base import TemplateView, View
from django.views.generic.edit import CreateView, UpdateView
from guardian.decorators import permission_required as object_permission_required

from tcms.core.forms import SimpleCommentForm
from tcms.management.models import Priority
from tcms.testcases.models import TestCaseStatus
from tcms.testplans.forms import (
    ClonePlanForm,
    NewPlanForm,
    PlanNotifyFormSet,
    SearchPlanForm,
)
from tcms.testplans.models import RegisteredTestType, TestPlan
from tcms.testruns.models import TestRun


@method_decorator(permission_required("testplans.view_testplan"), name="dispatch")
class NextPlanCodeView(View):
    """Return next unused sequential TestPlan ID (CBE-TP-01, CBE-TP-02, ...)."""

    def get(self, request):
        return JsonResponse(
            {
                "prefix": TestPlan.PLAN_CODE_PREFIX,
                "next_plan_code": TestPlan.generate_next_plan_code(),
            }
        )


@method_decorator(permission_required("testplans.add_testplan"), name="dispatch")
class RegisterTestTypeView(View):
    """Register a custom Test Type into RegisteredTestType so all users see it in dropdowns."""

    http_method_names = ["post"]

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

        name = str(raw_name).strip()[:100]
        if not name or name == "__add_new__":
            return JsonResponse({"ok": False, "error": "Test Type name is required."}, status=400)

        lower = name.lower()
        if lower == "functional":
            return JsonResponse({"ok": True, "created": False, "value": "functional", "name": "Functional"})
        if lower == "technical":
            return JsonResponse({"ok": True, "created": False, "value": "technical", "name": "Technical"})

        existing = RegisteredTestType.objects.filter(name__iexact=name).first()
        if existing:
            reg = existing
            created = False
        else:
            reg = RegisteredTestType.objects.create(
                name=name,
                created_by=request.user if request.user.is_authenticated else None,
            )
            created = True
        return JsonResponse(
            {
                "ok": True,
                "created": created,
                "value": reg.name,
                "name": reg.name,
            }
        )


@method_decorator(
    object_permission_required(
        "testplans.view_testplan", (TestPlan, "pk", "pk"), accept_global_perms=True
    ),
    name="dispatch",
)
class TestPlanExportView(View):
    """Export a single TestPlan and its linked cases as CBE-branded PDF or Excel."""

    def get(self, request, pk):
        from django.core.exceptions import PermissionDenied
        from tcms.inventory.models import get_user_action_caps
        from tcms.inventory.utils import (
            export_cases_cbe_t24_xlsx_response,
            export_cases_pdf_response,
            export_cases_xlsx_response,
        )

        if not get_user_action_caps(request.user, request=request).get("can_export_reports"):
            raise PermissionDenied("Your role is not permitted to export reports.")

        plan = get_object_or_404(
            TestPlan.objects.select_related("product", "product_version", "type", "author"),
            pk=pk,
        )
        qs = plan.cases.select_related(
            "category", "category__product", "priority", "case_status", "author", "approved_by", "default_tester"
        ).order_by("pk")
        fmt = (request.GET.get("format") or "pdf").lower()
        style = (request.GET.get("style") or "").lower()
        code_slug = (plan.plan_code or f"TP-{plan.pk}").replace(" ", "_")
        if fmt == "pdf":
            return export_cases_pdf_response(
                qs, filename=f"CBE_{code_slug}_Report.pdf", plan=plan
            )
        if style == "cbe_t24":
            return export_cases_cbe_t24_xlsx_response(
                qs, filename=f"CBE_{code_slug}_T24.xlsx", plan=plan
            )
        return export_cases_xlsx_response(
            qs, filename=f"CBE_{code_slug}_Export.xlsx", plan=plan
        )


@method_decorator(permission_required("testplans.view_testplan"), name="dispatch")
class TestPlanListExportView(View):
    """Export the TestPlans directory as CBE-branded PDF or Excel."""

    def get(self, request):
        from django.core.exceptions import PermissionDenied
        from tcms.inventory.models import get_user_action_caps
        from tcms.inventory.utils import export_plans_pdf_response, export_plans_xlsx_response

        if not get_user_action_caps(request.user, request=request).get("can_export_reports"):
            raise PermissionDenied("Your role is not permitted to export reports.")

        qs = TestPlan.objects.all()
        fmt = (request.GET.get("format") or "pdf").lower()
        if fmt == "xlsx":
            return export_plans_xlsx_response(qs, filename="CBE_Projects_Directory.xlsx")
        return export_plans_pdf_response(qs, filename="CBE_Projects_Directory.pdf")


@method_decorator(permission_required("testplans.add_testplan"), name="dispatch")
class NewTestPlanView(CreateView):
    model = TestPlan
    form_class = NewPlanForm
    template_name = "testplans/mutable.html"

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        # clear fields which are set dynamically via JavaScript
        form.populate(self.request.POST.get("product", -1))
        return form

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["initial"]["author"] = self.request.user
        kwargs["request"] = self.request
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["next_plan_code"] = TestPlan.generate_next_plan_code()
        context["notify_formset"] = kwargs.get("notify_formset") or PlanNotifyFormSet()
        context["registered_test_types"] = RegisteredTestType.get_dropdown_pairs()
        return context

    def form_valid(self, form):
        notify_formset = PlanNotifyFormSet(self.request.POST)
        if notify_formset.is_valid():
            test_plan = form.save()
            notify_formset.instance = test_plan
            notify_formset.save()

            return HttpResponseRedirect(test_plan.get_absolute_url())

        # taken from FormMixin.form_invalid()
        return self.render_to_response(
            self.get_context_data(notify_formset=notify_formset)
        )


@method_decorator(
    object_permission_required(
        "testplans.change_testplan", (TestPlan, "pk", "pk"), accept_global_perms=True
    ),
    name="dispatch",
)
class Edit(UpdateView):
    model = TestPlan
    form_class = NewPlanForm
    template_name = "testplans/mutable.html"

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        if self.request.POST.get("product"):
            form.populate(product_id=self.request.POST["product"])
        else:
            form.populate(product_id=self.object.product_id)
        return form

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["request"] = self.request
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["next_plan_code"] = (
            self.object.plan_code
            or TestPlan.generate_next_plan_code(exclude_pk=self.object.pk)
        )
        context["notify_formset"] = kwargs.get("notify_formset") or PlanNotifyFormSet(
            instance=self.object
        )
        context["registered_test_types"] = RegisteredTestType.get_dropdown_pairs()
        return context

    def form_valid(self, form):
        notify_formset = PlanNotifyFormSet(self.request.POST, instance=self.object)
        if notify_formset.is_valid():
            notify_formset.save()
            return super().form_valid(form)

        # taken from FormMixin.form_invalid()
        context_data = self.get_context_data(form=form, notify_formset=notify_formset)
        return self.render_to_response(context_data)

    def form_invalid(self, form):
        notify_formset = PlanNotifyFormSet(self.request.POST, instance=self.object)
        context_data = self.get_context_data(form=form, notify_formset=notify_formset)
        return self.render_to_response(context_data)


@method_decorator(permission_required("testplans.view_testplan"), name="dispatch")
class SearchTestPlanView(TemplateView):
    template_name = "testplans/search.html"

    def get_context_data(self, **kwargs):
        from django.contrib.auth import get_user_model

        form = SearchPlanForm(self.request.GET)
        form.populate(product_id=self.request.GET.get("product"))

        context_data = {
            "form": form,
            "author_users": get_user_model().objects.filter(is_active=True).order_by("username"),
        }

        return context_data


@method_decorator(
    object_permission_required(
        "testplans.view_testplan", (TestPlan, "pk", "pk"), accept_global_perms=True
    ),
    name="dispatch",
)
class TestPlanGetView(DetailView):
    template_name = "testplans/get.html"
    http_method_names = ["get"]
    model = TestPlan

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["statuses"] = TestCaseStatus.objects.all()
        context["priorities"] = Priority.objects.filter(is_active=True)
        context["comment_form"] = SimpleCommentForm()
        context["test_runs"] = TestRun.objects.filter(
            plan_id=self.object.pk, stop_date__isnull=True
        ).order_by("-id")[:5]
        context["OBJECT_MENU_ITEMS"] = [
            (
                "...",
                [
                    (_("Edit"), reverse("plan-edit", args=[self.object.pk])),
                    (_("Clone"), reverse("plans-clone", args=[self.object.pk])),
                    (
                        _("Deep clone"),
                        reverse("plans-clone", args=[self.object.pk]) + "?tree=1",
                    ),
                    (
                        _("History"),
                        reverse(
                            "admin:testplans_testplan_history",
                            args=[self.object.pk],
                        ),
                    ),
                    ("-", "-"),
                    (
                        _("Object permissions"),
                        reverse(
                            "admin:testplans_testplan_permissions",
                            args=[self.object.pk],
                        ),
                    ),
                    ("-", "-"),
                    (
                        _("Delete"),
                        reverse(
                            "admin:testplans_testplan_delete",
                            args=[self.object.pk],
                        ),
                    ),
                ],
            )
        ]

        return context


@method_decorator(permission_required("testplans.add_testplan"), name="dispatch")
class Clone(TemplateView):
    """
    Renders the clone page. The TestPlan from the URL and the additional
    ones listed via the ``?p=`` query string arguments are cloned together,
    one form per TestPlan. The actual cloning is performed by the
    ``TestPlan.clone()`` RPC method, called from the browser, so that the
    page knows the IDs of the newly created TestPlans!
    See tcms/rpc/api/testplan.py

    When the ``?tree=1`` query string argument is present the whole sub-tree
    rooted at the TestPlan from the URL is rendered instead, in depth first
    order. The browser then clones every row and re-parents the newly created
    TestPlans so that the cloned tree mimics the source tree!
    """

    template_name = "testplans/clone.html"

    http_method_names = ["get"]

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        is_tree = self.request.GET.get("tree") in ("1", "true", "on", "yes")
        context["is_tree"] = is_tree

        objects = self.get_clone_objects(is_tree)

        rows = []
        path = []
        for index, plan in enumerate(objects):
            if is_tree:
                self.augment_with_tree_prefix(plan, path, objects, index)

            rows.append((plan, self.make_clone_form(plan)))

        context["rows"] = rows
        return context

    def get_clone_objects(self, is_tree):
        if is_tree:
            # when ?tree=1 is given clone the whole sub-tree rooted at the
            # TestPlan from the URL instead, in depth first order, so that
            # every row appears after its parent
            tree_root = TestPlan.objects.with_tree_fields().get(pk=self.kwargs["pk"])
            return list(tree_root.descendants(include_self=True))

        # the TestPlan from the URL plus the additional ones specified via
        # the ?p= query string arguments. Duplicates are not a problem and
        # invalid values are ignored b/c they can never be cloned!
        pks = [self.kwargs["pk"]]
        for plan_id in self.request.GET.getlist("p"):
            try:
                pks.append(int(plan_id))
            except ValueError:
                continue

        return list(TestPlan.objects.filter(pk__in=pks).order_by("pk"))

    @staticmethod
    def augment_with_tree_prefix(plan, path, objects, index):
        plan.is_last_child = True
        for sibling in objects[index + 1 :]:
            if sibling.tree_depth < plan.tree_depth:
                break
            if sibling.tree_depth == plan.tree_depth:
                plan.is_last_child = False
                break

        # objects[0] is the root of the sub-tree being cloned
        depth = plan.tree_depth - objects[0].tree_depth
        del path[depth:]

        plan.tree_prefix = ""
        for level in range(1, depth):
            if path[level].is_last_child:
                plan.tree_prefix += "\u00a0\u00a0\u00a0"
            else:
                plan.tree_prefix += "│\u00a0\u00a0"
        if depth:
            plan.tree_prefix += "└─\u00a0" if plan.is_last_child else "├─\u00a0"

        path.append(plan)

    @staticmethod
    def make_clone_form(plan):
        form = ClonePlanForm(
            initial={
                "name": plan.make_cloned_name(),
                "product": plan.product,
                "version": plan.product_version,
            }
        )
        form.populate(product_pk=plan.product_id, parent_pk=plan.pk)
        return form
