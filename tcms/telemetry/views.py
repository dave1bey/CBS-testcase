from django.contrib.auth.decorators import permission_required
from django.utils.decorators import method_decorator
from django.views.generic import TemplateView


@method_decorator(permission_required("testcases.view_testcase"), name="dispatch")
class TestingBreakdownView(TemplateView):
    template_name = "telemetry/testing/breakdown.html"


@method_decorator(permission_required("testcases.view_testcase"), name="dispatch")
class TestingExecutionDashboard(TemplateView):
    template_name = "telemetry/testing/execution-dashboard.html"


@method_decorator(permission_required("testcases.view_testcase"), name="dispatch")
class TestingStatusMatrixView(TemplateView):
    template_name = "telemetry/testing/status-matrix.html"


@method_decorator(permission_required("testcases.view_testcase"), name="dispatch")
class TestingExecutionTrendsView(TemplateView):
    template_name = "telemetry/testing/execution-trends.html"


@method_decorator(permission_required("testcases.view_testcase"), name="dispatch")
class TestingTestCaseHealth(TemplateView):
    template_name = "telemetry/testing/test-case-health.html"
