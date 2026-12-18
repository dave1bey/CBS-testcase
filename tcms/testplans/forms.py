# -*- coding: utf-8 -*-
from django import forms
from django.forms import inlineformset_factory

from tcms.core.forms.fields import UserField
from tcms.core.widgets import SimpleMDE
from tcms.management.models import Classification, Product, Version
from tcms.testplans.models import (
    PlanType,
    RegisteredTestType,
    TestPlan,
    TestPlanEmailSettings,
)


class NewPlanForm(forms.ModelForm):
    class Meta:
        model = TestPlan
        exclude = ("tag", "department", "parent", "extra_link")  # pylint: disable=modelform-uses-exclude

    text = forms.CharField(widget=SimpleMDE(), required=False)

    def __init__(self, *args, **kwargs):
        request = kwargs.pop("request", None)
        self._request = request
        super().__init__(*args, **kwargs)
        for optional_field in (
            "plan_code",
            "test_type",
            "target_finish_date",
            "product",
            "product_version",
            "type",
            "author",
        ):
            if optional_field in self.fields:
                self.fields[optional_field].required = False
        if (
            request
            and hasattr(request, "tenant")
            and request.tenant.schema_name != "public"
        ):
            self.fields["author"].queryset = request.tenant.authorized_users.all()

    def clean_test_type(self):
        actor = self._request.user if (self._request and self._request.user.is_authenticated) else None
        return RegisteredTestType.normalize_and_register(
            self.cleaned_data.get("test_type"), actor=actor
        )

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
        if not product and self.instance.pk and self.instance.product_id:
            product = self.instance.product
        if not product:
            product = Product.objects.order_by("pk").first()
        if not product:
            classification, _ = Classification.objects.get_or_create(
                name="CBE Banking Systems"
            )
            product, _ = Product.objects.get_or_create(
                name="CBE General",
                defaults={"classification": classification},
            )
        cleaned["product"] = product

        version = cleaned.get("product_version")
        if version and version.product_id != product.pk:
            version = None
        if not version and self.instance.pk and self.instance.product_version_id:
            if self.instance.product_version.product_id == product.pk:
                version = self.instance.product_version
        if not version:
            version, _ = Version.objects.get_or_create(
                product=product, value="unspecified"
            )
        cleaned["product_version"] = version

        plan_type = cleaned.get("type")
        if not plan_type and self.instance.pk and self.instance.type_id:
            plan_type = self.instance.type
        if not plan_type:
            plan_type = PlanType.objects.order_by("pk").first()
        if not plan_type:
            plan_type, _ = PlanType.objects.get_or_create(name="Functional")
        cleaned["type"] = plan_type

        raw_code = (cleaned.get("plan_code") or "").strip()
        if not self.instance.pk:
            if (
                not raw_code
                or not TestPlan.is_valid_plan_code(raw_code)
                or TestPlan.objects.filter(plan_code__iexact=raw_code).exists()
            ):
                cleaned["plan_code"] = TestPlan.generate_next_plan_code()
            else:
                cleaned["plan_code"] = raw_code
        else:
            existing_code = raw_code or (self.instance.plan_code or "").strip()
            if not existing_code:
                cleaned["plan_code"] = TestPlan.generate_next_plan_code(
                    exclude_pk=self.instance.pk
                )
            else:
                cleaned["plan_code"] = existing_code
        return cleaned

    def populate(self, product_id):
        if product_id:
            self.fields["product_version"].queryset = Version.objects.filter(
                product_id=product_id
            )
        else:
            self.fields["product_version"].queryset = Version.objects.all()


# note: these fields can't change during runtime !
_email_settings_fields = []  # pylint: disable=invalid-name
for field in TestPlanEmailSettings._meta.fields:
    _email_settings_fields.append(field.name)


# for usage in CreateView, UpdateView
PlanNotifyFormSet = inlineformset_factory(  # pylint: disable=invalid-name
    TestPlan,
    TestPlanEmailSettings,
    fields=_email_settings_fields,
    can_delete=False,
    can_order=False,
)


class SearchPlanForm(forms.ModelForm):
    class Meta:
        model = TestPlan
        fields = "__all__"

    # overriden widget
    author = UserField()

    # extra fields
    default_tester = UserField()

    def populate(self, product_id=None):
        if product_id:
            self.fields["product_version"].queryset = Version.objects.filter(
                product_id=product_id
            )
        else:
            self.fields["product_version"].queryset = Version.objects.none()


class ClonePlanForm(forms.Form):  # pylint: disable=must-inherit-from-model-form
    name = forms.CharField(required=True)

    product = forms.ModelChoiceField(
        queryset=Product.objects.all(),
        empty_label=None,
    )
    version = forms.ModelChoiceField(
        queryset=Version.objects.none(),
        empty_label=None,
    )

    copy_testcases = forms.BooleanField(required=False)
    parent = forms.ModelChoiceField(
        queryset=TestPlan.objects.none(),
        empty_label=None,
        required=False,
    )

    def populate(self, product_pk, parent_pk=None):
        if product_pk:
            self.fields["version"].queryset = Version.objects.filter(
                product_id=product_pk
            )
        else:
            self.fields["version"].queryset = Version.objects.none()

        if parent_pk:
            self.fields["parent"].queryset = TestPlan.objects.filter(pk=parent_pk)
        else:
            self.fields["parent"].queryset = TestPlan.objects.none()
