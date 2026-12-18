# Copyright (c) 2019-2026 Alexander Todorov <atodorov@MrSenko.com>

# Licensed under the GPL 2.0 or later: https://www.gnu.org/licenses/old-licenses/gpl-2.0.html


from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.http import HttpResponseRedirect
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.utils.translation import gettext_lazy as _
from django.views.generic import DetailView
from django.views.generic.base import TemplateView, View
from django.views.generic.edit import CreateView, UpdateView
from guardian.decorators import permission_required as object_permission_required

from tcms.bugs.forms import BugCommentForm, NewBugForm
from tcms.bugs.models import Bug, Severity
from tcms.core.helpers.comments import add_comment
from tcms.management.models import Component
from tcms.testruns.models import TestExecution
from tcms.utils import save_referer_redirect


@method_decorator(
    object_permission_required(
        "bugs.view_bug", (Bug, "pk", "pk"), accept_global_perms=True
    ),
    name="dispatch",
)
class Get(DetailView):
    model = Bug
    template_name = "bugs/get.html"
    http_method_names = ["get"]

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["comment_form"] = BugCommentForm()
        context["comment_form"].populate(self.object.pk)
        context["executions"] = self.object.executions.all()
        context["OBJECT_MENU_ITEMS"] = [
            (
                "...",
                [
                    (_("Edit"), reverse("bugs-edit", args=[self.object.pk])),
                    ("-", "-"),
                    (
                        _("Object permissions"),
                        reverse("admin:bugs_bug_permissions", args=[self.object.pk]),
                    ),
                    ("-", "-"),
                    (
                        _("Delete"),
                        reverse("admin:bugs_bug_delete", args=[self.object.pk]),
                    ),
                ],
            )
        ]

        return context


@method_decorator(permission_required("bugs.add_bug"), name="dispatch")
class New(CreateView):
    model = Bug
    form_class = NewBugForm
    template_name = "bugs/mutable.html"

    def _get_linked_execution(self):
        exec_id = (
            self.request.POST.get("execution_id")
            or self.request.GET.get("execution")
            or ""
        ).strip()
        if exec_id.isdigit():
            return (
                TestExecution.objects.select_related(
                    "run",
                    "case",
                    "build",
                    "build__version",
                    "build__version__product",
                    "assignee",
                    "tested_by",
                    "case__default_tester",
                )
                .filter(pk=int(exec_id))
                .first()
            )
        return None

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["page_title"] = _("New Bug")
        context["form_post_url"] = reverse("bugs-new")
        linked_exec = self._get_linked_execution()
        context["linked_execution"] = linked_exec
        context["next_exec_run_id"] = (
            self.request.POST.get("next_exec_run_id")
            or self.request.GET.get("run_id")
            or (linked_exec.run_id if linked_exec else "")
        )
        return context

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        initial_data = {"reporter": self.request.user}
        linked_exec = self._get_linked_execution()
        if linked_exec:
            run_label = linked_exec.run.run_code or f"TR-{linked_exec.run_id}"
            case_label = linked_exec.case.case_code or f"TC-{linked_exec.case_id}"
            default_sev = Severity.objects.order_by("-weight", "pk").first()
            initial_data.update(
                {
                    "summary": f"[{run_label} / {case_label}] Failed: {linked_exec.case.summary}"[:255],
                    "product": linked_exec.build.version.product_id,
                    "version": linked_exec.build.version_id,
                    "build": linked_exec.build_id,
                    "assignee": (
                        linked_exec.case.default_tester
                        or linked_exec.assignee
                        or linked_exec.run.default_tester
                    ),
                    "severity": default_sev.pk if default_sev else None,
                    "text": (
                        f"Test Run: {run_label} ({linked_exec.run.execution_phase})\n"
                        f"Test Case: {case_label} — {linked_exec.case.summary}\n"
                        f"Status: {linked_exec.status.name}\n\n"
                        f"Steps / Script:\n{linked_exec.case.text or '-'}\n\n"
                        f"Actual Results:\nExecution failed during {linked_exec.run.execution_phase}.\n"
                    ),
                }
            )
        kwargs["initial"].update(initial_data)  # pylint: disable=objects-update-used
        kwargs["request"] = self.request
        return kwargs

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        # clear fields which are set dynamically via JavaScript
        product_id = self.request.POST.get("product")
        if not product_id:
            linked_exec = self._get_linked_execution()
            if linked_exec:
                product_id = linked_exec.build.version.product_id
        form.populate(product_id if product_id is not None else -1)
        return form

    def get_success_url(self):
        next_run_id = (self.request.POST.get("next_exec_run_id") or "").strip()
        if next_run_id.isdigit():
            return f"{reverse('inventory-execute')}?run_id={next_run_id}"
        return super().get_success_url()

    def form_valid(self, form):
        response = super().form_valid(form)

        if not self.object.assignee:
            self.object.assignee = New.find_assignee(self.request.POST)
            self.object.save()
        add_comment([self.object], form.cleaned_data["text"], self.request.user)

        linked_exec = self._get_linked_execution()
        if linked_exec:
            self.object.executions.add(linked_exec)
            from tcms.inventory.models import InventoryAuditLog

            InventoryAuditLog.objects.create(
                case=linked_exec.case,
                action="bug_registered",
                from_status=linked_exec.status.name,
                to_status=f"BUG-{self.object.pk}",
                notes=(
                    f"Registered Debug defect BUG-{self.object.pk} ({self.object.summary}) "
                    f"from {linked_exec.run.run_code or f'TR-{linked_exec.run_id}'}."
                ),
                actor=self.request.user,
            )
            messages.success(
                self.request,
                _(
                    f"Registered Debug defect BUG-{self.object.pk} for {linked_exec.case.case_code or f'TC-{linked_exec.case_id}'}."
                ),
            )

        return response

    @staticmethod
    def assignee_from_components(components):
        """
        Return the first owner which is assigned to any of the
        components. This is as best as we can to automatically figure
        out who should be assigned to this bug.
        """
        for component in components:
            if component.initial_owner:
                return component.initial_owner

        return None

    @staticmethod
    def find_assignee(data):
        """
        Try to automatically find an assignee for Bug by first scanning
        TestCase components (if present) and then components for the
        product.
        """
        assignee = None
        if "_execution" in data:
            assignee = New.assignee_from_components(
                data["_execution"].case.component.all()
            )
            del data["_execution"]

        if not assignee:
            assignee = New.assignee_from_components(
                Component.objects.filter(product=data["product"])
            )

        return assignee

    @staticmethod
    def create_bug(data):
        """
        Helper method used within Issue Tracker integration.

        :param data: Untrusted input, usually via HTTP request
        :type data: dict
        :return: bug
        :rtype: Model
        """
        bug = None

        if "assignee" not in data or not data["assignee"]:
            data["assignee"] = New.find_assignee(data)

        text = data["text"]
        del data["text"]

        bug = Bug.objects.create(**data)
        add_comment([bug], text, bug.reporter)

        return bug


@method_decorator(
    object_permission_required(
        "bugs.change_bug", (Bug, "pk", "pk"), accept_global_perms=True
    ),
    name="dispatch",
)
class Edit(UpdateView):
    model = Bug
    form_class = NewBugForm
    template_name = "bugs/mutable.html"
    _values_before_update = {}

    def _record_changes(self, new_data):
        result = ""
        for field in self.model._meta.fields:
            field = field.name
            if (
                field in new_data
                and self._values_before_update[field] != new_data[field]
            ):
                _before_update = self._values_before_update[field]
                _after_update = new_data[field]
                result += f"{field.title()}: {_before_update} -> {_after_update}\n"
        if result:
            add_comment([self.object], result, self.request.user)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["request"] = self.request
        return kwargs

    def get_initial(self):
        return {
            "assignee": self.object.assignee,
        }

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["page_title"] = _("Edit bug")
        context["form_post_url"] = reverse(
            "bugs-edit",
            args=[
                self.object.pk,
            ],
        )
        return context

    def get_object(self, queryset=None):
        obj = super().get_object(queryset)
        for field in self.model._meta.fields:
            self._values_before_update[field.name] = getattr(obj, field.name)
        return obj

    def form_valid(self, form):
        self._record_changes(form.cleaned_data)
        return super().form_valid(form)

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        if self.request.POST.get("product"):
            form.populate(product_id=self.request.POST["product"])
        else:
            form.populate(product_id=self.object.product_id)
        return form


@method_decorator(permission_required("django_comments.add_comment"), name="dispatch")
class AddComment(View):
    http_methods = ["post"]

    def post(self, request):  # pylint: disable=no-self-use
        form = BugCommentForm(request.POST)
        request_action = request.POST.get("action")

        if form.is_valid():
            bug = form.cleaned_data["bug"]
            if form.cleaned_data["text"]:
                add_comment([bug], form.cleaned_data["text"], request.user)

            if request_action == "close":
                bug.status = False
                add_comment([bug], _("*bug closed*"), request.user)

            if request_action == "reopen":
                bug.status = True
                add_comment([bug], _("*bug reopened*"), request.user)
            bug.save()

            return HttpResponseRedirect(reverse("bugs-get", args=[bug.pk]))

        return save_referer_redirect(request)


@method_decorator(permission_required("bugs.view_bug"), name="dispatch")
class Search(TemplateView):
    template_name = "bugs/search.html"

    def get_context_data(self, **kwargs):
        form = NewBugForm(self.request.GET)
        form.populate(self.request.GET.get("product", -1))

        return {"form": form}
