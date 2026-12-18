# -*- coding: utf-8 -*-
from django import forms
from django.utils.translation import gettext_lazy as _

from tcms.core.forms.fields import UserField
from tcms.management.models import Build, Product, Version
from tcms.rpc.api.forms import DateTimeField
from tcms.testcases.models import TestCase
from tcms.testruns.models import Environment, TestRun


class NewRunForm(forms.ModelForm):
    class Meta:
        model = TestRun
        exclude = ("tag", "cc", "approved_at")  # pylint: disable=modelform-uses-exclude

    run_code = forms.CharField(required=False, max_length=32)
    test_type = forms.CharField(required=False, max_length=100)
    execution_phase = forms.CharField(required=False, max_length=32)
    approved_by = UserField(required=False)
    manager = UserField(required=False)
    default_tester = UserField(required=False)
    start_date = DateTimeField(required=False)
    stop_date = DateTimeField(required=False)
    planned_start = DateTimeField(required=False)
    planned_stop = DateTimeField(required=False)

    def __init__(self, *args, **kwargs):
        request = kwargs.pop("request", None)
        super().__init__(*args, **kwargs)
        self.request = request
        if (
            request
            and hasattr(request, "tenant")
            and request.tenant.schema_name != "public"
        ):
            tenant_users = request.tenant.authorized_users.all()
            self.fields["manager"].queryset = tenant_users
            self.fields["default_tester"].queryset = tenant_users
            self.fields["approved_by"].queryset = tenant_users

    case = forms.ModelMultipleChoiceField(
        queryset=TestCase.objects.none(),
        required=False,
    )

    product = forms.ModelChoiceField(
        queryset=Product.objects.all(),
        required=False,
    )

    matrix_type = forms.ChoiceField(
        choices=(
            ("full", _("Full")),
            ("pairwise", _("Pairwise")),
        ),
        required=False,
    )

    environment = forms.ModelMultipleChoiceField(
        queryset=Environment.objects.all(),
        required=False,
    )

    def clean_run_code(self):
        if self.instance and self.instance.pk:
            return self.instance.run_code or TestRun.generate_next_run_code()
        return TestRun.generate_next_run_code()

    def clean_test_type(self):
        from tcms.testplans.models import RegisteredTestType

        raw = (self.cleaned_data.get("test_type") or "").strip()
        if not raw:
            plan = self.cleaned_data.get("plan")
            raw = getattr(plan, "test_type", "") or "functional"
        return RegisteredTestType.normalize_and_register(raw)

    def clean_execution_phase(self):
        raw_phase = (self.cleaned_data.get("execution_phase") or "").strip()
        test_type = self.cleaned_data.get("test_type") or "functional"
        return TestRun.normalize_execution_phase(raw_phase, test_type)

    def clean_manager(self):
        manager = self.cleaned_data.get("manager")
        if manager:
            return manager
        if self.instance and self.instance.pk and self.instance.manager_id:
            return self.instance.manager
        if self.request and getattr(self.request, "user", None) and self.request.user.is_authenticated:
            return self.request.user
        plan = self.cleaned_data.get("plan")
        if plan and plan.author_id:
            return plan.author
        raise forms.ValidationError(_("This field is required."))

    def populate(self, plan_id):
        from tcms.testplans.models import TestPlan

        if plan_id:
            # plan is ModelChoiceField which contains all the plans
            # as we need only the plan for current run we filter the queryset
            self.fields["plan"].queryset = TestPlan.objects.filter(pk=plan_id)
            plan_obj = self.fields["plan"].queryset.first()
            if plan_obj:
                self.fields["product"].queryset = Product.objects.filter(
                    pk=plan_obj.product_id,
                )
                self.fields["build"].queryset = Build.objects.filter(
                    version_id=plan_obj.product_version_id,
                    is_active=True,
                )
        else:
            self.fields["plan"].queryset = TestPlan.objects.filter(
                is_active=True
            ).order_by("-pk")
            self.fields["build"].queryset = Build.objects.filter(is_active=True)

        self.fields["case"].queryset = TestCase.objects.filter(
            case_status__is_confirmed=True
        ).all()


class SearchRunForm(forms.ModelForm):
    class Meta:
        model = TestRun
        fields = "__all__"

    # overriden widget
    manager = UserField(required=False)
    default_tester = UserField(required=False)
    approved_by = UserField(required=False)

    # extra fields
    run_code = forms.CharField(required=False, max_length=64)
    test_type = forms.CharField(required=False, max_length=100)
    execution_phase = forms.CharField(required=False, max_length=32)
    product = forms.ModelChoiceField(queryset=Product.objects.all(), required=False)
    version = forms.ModelChoiceField(queryset=Version.objects.none(), required=False)
    running = forms.IntegerField(required=False)

    def populate(self, product_id=None):
        from tcms.testplans.models import TestPlan

        self.fields["plan"].queryset = TestPlan.objects.filter(
            is_active=True
        ).order_by("-pk")
        if product_id:
            self.fields["version"].queryset = Version.objects.filter(
                product__pk=product_id
            )
            self.fields["build"].queryset = Build.objects.filter(
                version__product=product_id
            )
            self.fields["plan"].queryset = self.fields["plan"].queryset.filter(
                product_id=product_id
            )
