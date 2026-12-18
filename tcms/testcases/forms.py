# -*- coding: utf-8 -*-
from django import forms
from django.forms import inlineformset_factory

from tcms.core.forms.fields import UserField
from tcms.core.widgets import DurationWidget, SimpleMDE
from tcms.management.models import Classification, Component, Priority, Product
from tcms.testcases.fields import MultipleEmailField
from tcms.testcases.models import (
    Category,
    TestCase,
    TestCaseEmailSettings,
    TestCaseStatus,
)
from tcms.testplans.models import RegisteredTestType, TestPlan


class TestCaseForm(forms.ModelForm):
    class Meta:
        model = TestCase
        exclude = [  # pylint: disable=modelform-uses-exclude
            "reviewer",
            "tag",
            "component",
            "plan",
            "approved_by",
            "approved_at",
            "approval_notes",
        ]

    default_tester = UserField(required=False)
    priority = forms.ModelChoiceField(
        queryset=Priority.objects.filter(is_active=True),
        empty_label=None,
    )
    product = forms.ModelChoiceField(
        queryset=Product.objects.all(),
        empty_label=None,
    )
    setup_duration = forms.DurationField(
        widget=DurationWidget(),
        required=False,
    )
    testing_duration = forms.DurationField(
        widget=DurationWidget(),
        required=False,
    )
    text = forms.CharField(
        widget=SimpleMDE(),
        required=False,
    )
    application_name = forms.CharField(
        max_length=255,
        required=False,
    )

    def __init__(self, *args, **kwargs):
        request = kwargs.pop("request", None)
        self._request = request
        super().__init__(*args, **kwargs)
        for optional_choice in (
            "product",
            "category",
            "case_status",
            "priority",
            "author",
            "department",
            "test_type",
            "channel",
            "risk_level",
            "test_result",
            "approval_status",
        ):
            if optional_choice in self.fields:
                self.fields[optional_choice].required = False
        if (
            request
            and hasattr(request, "tenant")
            and request.tenant.schema_name != "public"
        ):
            tenant_users = request.tenant.authorized_users.all()
            self.fields["author"].queryset = tenant_users
            self.fields["default_tester"].queryset = tenant_users
        if self.instance.pk and self.instance.category_id and not self.data:
            self.initial.setdefault("application_name", self.instance.category.product.name)
        if (
            request
            and request.user.is_authenticated
            and not self.data
            and not self.instance.pk
        ):
            self.initial.setdefault("author", request.user)

    def clean_department(self):
        return self.cleaned_data.get("department") or "retail_banking"

    def clean_test_type(self):
        actor = self._request.user if (self._request and self._request.user.is_authenticated) else None
        return RegisteredTestType.normalize_and_register(
            self.cleaned_data.get("test_type"), actor=actor
        )

    def clean_channel(self):
        return self.cleaned_data.get("channel") or "all"

    def clean_risk_level(self):
        return self.cleaned_data.get("risk_level") or "medium"

    def clean_test_result(self):
        return self.cleaned_data.get("test_result") or "pending"

    def clean_approval_status(self):
        return self.cleaned_data.get("approval_status") or "draft"

    def clean(self):
        cleaned = super().clean()

        if (
            not cleaned.get("author")
            and self._request
            and self._request.user.is_authenticated
        ):
            cleaned["author"] = (
                self.instance.author if self.instance.pk else self._request.user
            )

        product = cleaned.get("product")
        app_name = (cleaned.get("application_name") or "").strip()[:255]
        if app_name:
            from tcms.testcases.models import RegisteredApplication

            classification, _ = Classification.objects.get_or_create(
                name="CBE Banking Systems"
            )
            product = Product.objects.filter(name__iexact=app_name).first()
            if not product:
                product, _ = Product.objects.get_or_create(
                    name=app_name,
                    defaults={"classification": classification},
                )
            RegisteredApplication.objects.get_or_create(
                name=product.name,
                defaults={"created_by": cleaned.get("author")},
            )
        if not product and self.instance.pk and self.instance.category_id:
            product = self.instance.category.product
        if not product:
            product = Product.objects.order_by("pk").first()
        if not product:
            classification, _ = Classification.objects.get_or_create(
                name="CBE Banking Systems"
            )
            product, _ = Product.objects.get_or_create(
                name="Core Banking (T24)",
                defaults={"classification": classification},
            )
        cleaned["product"] = product

        if app_name and (
            not cleaned.get("category") or cleaned["category"].product_id != product.pk
        ):
            cleaned["category"] = (
                Category.objects.filter(product=product).order_by("pk").first()
                or Category.objects.get_or_create(
                    product=product, name="--default--"
                )[0]
            )
        elif not cleaned.get("category"):
            if self.instance.pk and self.instance.category_id:
                cleaned["category"] = self.instance.category
            else:
                cleaned["category"] = (
                    Category.objects.filter(product=product).order_by("pk").first()
                    or Category.objects.get_or_create(
                        product=product, name="--default--"
                    )[0]
                )

        if not cleaned.get("case_status"):
            if self.instance.pk and self.instance.case_status_id:
                cleaned["case_status"] = self.instance.case_status
            else:
                cleaned["case_status"] = (
                    TestCaseStatus.objects.filter(is_confirmed=True).first()
                    or TestCaseStatus.objects.order_by("pk").first()
                )

        if not cleaned.get("priority"):
            if self.instance.pk and self.instance.priority_id:
                cleaned["priority"] = self.instance.priority
            else:
                risk_to_prio = {
                    "critical": "P1",
                    "high": "P2",
                    "medium": "P3",
                    "low": "P4",
                }
                prio_val = risk_to_prio.get(
                    cleaned.get("risk_level") or "medium", "P3"
                )
                cleaned["priority"] = (
                    Priority.objects.filter(
                        is_active=True, value__iexact=prio_val
                    ).first()
                    or Priority.objects.filter(is_active=True).order_by("pk").first()
                    or Priority.objects.order_by("pk").first()
                )

        dept = cleaned.get("department") or "retail_banking"
        raw_code = (cleaned.get("case_code") or "").strip()
        if not self.instance.pk:
            if (
                not raw_code
                or not TestCase.is_valid_department_code(raw_code, dept)
                or TestCase.objects.filter(case_code__iexact=raw_code).exists()
            ):
                cleaned["case_code"] = TestCase.generate_next_case_code(dept)
            else:
                cleaned["case_code"] = raw_code
        else:
            existing_code = raw_code or (self.instance.case_code or "").strip()
            if not existing_code or (
                TestCase.has_any_department_prefix(existing_code)
                and not TestCase.is_valid_department_code(existing_code, dept)
            ):
                cleaned["case_code"] = TestCase.generate_next_case_code(
                    dept, exclude_pk=self.instance.pk
                )
            else:
                cleaned["case_code"] = existing_code

        if self.instance.pk and self.data:
            for keep_field in (
                "kiwi_id",
                "test_result",
                "notes",
                "channel",
                "approval_status",
                "banking_module",
                "is_regulatory",
                "is_automated",
                "requirement",
                "default_tester",
                "script",
                "arguments",
                "extra_link",
            ):
                if keep_field not in self.data:
                    cleaned[keep_field] = getattr(self.instance, keep_field)

        return cleaned

    def populate(self, product_id=None):
        if product_id:
            self.fields["category"].queryset = Category.objects.filter(
                product_id=product_id
            )
        else:
            self.fields["category"].queryset = Category.objects.all()


# only useful b/c we want to override the cc_list field
class CaseNotifyForm(forms.ModelForm):
    class Meta:
        model = TestCaseEmailSettings
        fields = "__all__"

    cc_list = MultipleEmailField(required=False)


# note: these fields can't change during runtime !
_email_settings_fields = []  # pylint: disable=invalid-name
for field in TestCaseEmailSettings._meta.fields:
    _email_settings_fields.append(field.name)


# for usage in CreateView, UpdateView
CaseNotifyFormSet = inlineformset_factory(  # pylint: disable=invalid-name
    TestCase,
    TestCaseEmailSettings,
    form=CaseNotifyForm,
    fields=_email_settings_fields,
    can_delete=False,
    can_order=False,
)


class SearchCaseForm(forms.ModelForm):
    class Meta:
        model = TestCase
        fields = "__all__"

    # overriden initial values
    product = forms.ModelChoiceField(queryset=Product.objects.all(), required=False)
    category = forms.ModelChoiceField(queryset=Category.objects.none(), required=False)
    component = forms.ModelChoiceField(
        queryset=Component.objects.none(), required=False
    )

    # overriden widgets
    priority = forms.ModelMultipleChoiceField(
        queryset=Priority.objects.filter(is_active=True),
        widget=forms.CheckboxSelectMultiple(),
        required=False,
    )
    case_status = forms.ModelMultipleChoiceField(
        queryset=TestCaseStatus.objects.all(),
        widget=forms.CheckboxSelectMultiple(),
        required=False,
    )

    def clean_department(self):
        return self.cleaned_data.get("department") or "retail_banking"

    def clean_test_type(self):
        actor = self._request.user if (self._request and self._request.user.is_authenticated) else None
        return RegisteredTestType.normalize_and_register(
            self.cleaned_data.get("test_type"), actor=actor
        )

    def clean_channel(self):
        return self.cleaned_data.get("channel") or "all"

    def clean_risk_level(self):
        return self.cleaned_data.get("risk_level") or "medium"

    def clean_test_result(self):
        return self.cleaned_data.get("test_result") or "pending"

    def clean_approval_status(self):
        return self.cleaned_data.get("approval_status") or "draft"

    def populate(self, product_id=None):
        if product_id:
            self.fields["category"].queryset = Category.objects.filter(
                product_id=product_id
            )
            self.fields["component"].queryset = Component.objects.filter(
                product_id=product_id
            )


class CloneCaseForm(forms.Form):  # pylint: disable=must-inherit-from-model-form
    case = forms.ModelMultipleChoiceField(
        queryset=TestCase.objects.all(),
    )
    plan = forms.ModelMultipleChoiceField(
        queryset=TestPlan.objects.all(),
        required=False,
    )

    def populate(self, case_ids):
        self.fields["case"].queryset = TestCase.objects.filter(pk__in=case_ids)
        plan_ids = self.fields["case"].queryset.values_list("plan", flat=True)
        self.fields["plan"].queryset = TestPlan.objects.filter(pk__in=plan_ids)
