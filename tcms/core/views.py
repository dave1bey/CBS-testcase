# -*- coding: utf-8 -*-
import os
import subprocess  # nosec:B404:import_subprocess
import time

from django import http
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.contrib.auth.password_validation import validate_password
from django.contrib.sites.models import Site
from django.db import DEFAULT_DB_ALIAS, connections
from django.db.migrations.executor import MigrationExecutor
from django.db.models import Count, Q
from django.forms import ValidationError
from django.http import HttpResponseRedirect, StreamingHttpResponse
from django.template import loader
from django.urls import reverse
from django.utils import timezone, translation
from django.utils.decorators import method_decorator
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _
from django.utils.translation import trans_real
from django.views import i18n
from django.views.decorators.csrf import requires_csrf_token
from django.views.generic.base import TemplateView, View

from tcms.inventory.charts import build_inventory_chart_context
from tcms.management.models import Product
from tcms.testcases.models import TestCase
from tcms.testplans.models import TestPlan
from tcms.testruns.models import TestRun


def is_director_user(user):
    """Return True for non-superuser members of the read-only Director group."""
    return bool(
        user
        and getattr(user, "is_authenticated", False)
        and not getattr(user, "is_superuser", False)
        and user.groups.filter(name="Director").exists()
    )


@method_decorator(login_required, name="dispatch")
class DashboardView(TemplateView):  # pylint: disable=missing-permission-required
    template_name = "dashboard.html"

    def dispatch(self, request, *args, **kwargs):
        from tcms.inventory.models import get_request_tab_state

        tab_state = get_request_tab_state(request.user, request=request)
        if "dashboard" not in tab_state["allowed_tabs"] and tab_state.get("first_url") and tab_state["first_url"] != "/":
            return HttpResponseRedirect(tab_state["first_url"])
        if is_director_user(request.user) and not tab_state["is_restricted"]:
            return HttpResponseRedirect(reverse("director-report"))
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        import sys

        # Cache heavy migration graph inspection across interactive page loads
        unapplied_count = getattr(DashboardView, "_cached_unapplied_migrations", None)
        if unapplied_count is None or "test" in sys.argv:
            executor = MigrationExecutor(connections[DEFAULT_DB_ALIAS])
            plan = executor.migration_plan(executor.loader.graph.leaf_nodes())
            unapplied_count = len(plan)
            DashboardView._cached_unapplied_migrations = unapplied_count

        if unapplied_count:
            messages.add_message(
                self.request,
                messages.ERROR,
                format_html(
                    _("You have {unapplied_migration_count} unapplied migration(s)."),
                    unapplied_migration_count=unapplied_count,
                ),
            )

        # Show deployment security warnings only in non-debug/production mode
        if not settings.DEBUG:
            site = Site.objects.get(pk=settings.SITE_ID)
            if site.domain == "127.0.0.1:8000":
                messages.add_message(
                    self.request,
                    messages.ERROR,
                    format_html(
                        _('Base URL is not configured! <a href="{admin_url}">Change it</a>'),
                        admin_url=reverse("admin:sites_site_change", args=[site.pk]),
                    ),
                )

            try:
                validate_password(settings.SECRET_KEY)
            except ValidationError:
                messages.add_message(
                    self.request,
                    messages.ERROR,
                    _("Your SECRET_KEY setting is unsecure. Please change it immediately"),
                )

            if not self.request.is_secure():
                messages.add_message(
                    self.request,
                    messages.WARNING,
                    _("You are not using a secure connection. Please enable SSL."),
                )

        # List all recent TestPlans and TestRuns
        test_plans = (
            TestPlan.objects.filter(author=self.request.user)
            .order_by("-pk")
            .select_related("product", "type")
            .annotate(num_runs=Count("run", distinct=True))
        )
        test_plans_disable_count = test_plans.filter(is_active=False).count()

        # pylint: disable=unsupported-binary-operation
        test_runs = (
            TestRun.objects.filter(
                Q(manager=self.request.user)
                | Q(default_tester=self.request.user)
                | Q(executions__assignee=self.request.user),
                stop_date__isnull=True,
            )
            .order_by("-pk")
            .distinct()
        )

        chart_ctx = build_inventory_chart_context(TestCase.objects.all())

        return {
            **chart_ctx,
            "test_plans_count": test_plans.count(),
            "test_plans_disable_count": test_plans_disable_count,
            "last_15_test_plans": test_plans.filter(is_active=True)[:15],
            "last_15_test_runs": test_runs[:15],
            "test_runs_count": test_runs.count(),
            "inventory_cases_count": chart_ctx["total_cases"],
            "inventory_plans_count": chart_ctx["total_plans"],
            "inventory_runs_count": TestRun.objects.filter(stop_date__isnull=True).count(),
            "inventory_products_count": Product.objects.count(),
            "inventory_approved_count": chart_ctx["approved_cases"],
            "inventory_review_count": TestCase.objects.filter(approval_status="in_review").count(),
            "inventory_regulatory_count": chart_ctx["regulatory_cases"],
        }


@requires_csrf_token
def server_error(request):  # pylint: disable=missing-permission-required
    """
    Render the error page with request object which supports
    static URLs so we can load a nice picture.
    """
    template = loader.get_template("500.html")
    return http.HttpResponseServerError(template.render({}, request))


class IterOpen(subprocess.Popen):  # pylint: disable=missing-permission-required
    """
    Popen which allows us to iterate over the output so we can
    stream it back to the browser with some extra eye candy!
    """

    still_waiting = True
    has_completed = False

    @property
    def timestamp(self):
        return timezone.now().isoformat().replace("T", " ") + " init-db: "

    def __iter__(self):
        os.set_blocking(self.stdout.fileno(), False)
        return self

    def __next__(self):
        line = self.stdout.readline()

        if not line:
            time.sleep(3)
            if self.still_waiting:
                return self.timestamp + "waiting for migrations to start\n"

        if "init-db is done" in line:
            self.has_completed = True
            return self.timestamp + "Complete!\n"

        if self.has_completed:
            raise StopIteration

        self.still_waiting = False
        return self.timestamp + line


class InitDBView(TemplateView):  # pylint: disable=missing-permission-required
    template_name = "initdb.html"

    def get(self, request, *args, **kwargs):
        try:
            _ = get_user_model().objects.first()
            return HttpResponseRedirect("/")
        except Exception:  # nosec:B110:try_except_pass pylint: disable=broad-except
            pass

        return super().get(request, *args, **kwargs)

    def post(self, request):  # pylint: disable=no-self-use
        try:
            _ = get_user_model().objects.first()
            return HttpResponseRedirect("/")
        except Exception:  # nosec:B110:try_except_pass pylint: disable=broad-except
            pass

        # Default production installation
        manage_path = "/Kiwi/manage.py"
        if not os.path.exists(manage_path):
            # Development installation
            manage_path = os.path.join(settings.TCMS_ROOT_PATH, "..", "manage.py")

        if "init_db" in request.POST:
            # Perform migrations
            proc = IterOpen(
                [manage_path, "init_db"],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                bufsize=1,  # line buffered
                universal_newlines=True,
            )
            response = StreamingHttpResponse(
                proc, content_type="text/plain; charset=utf-8"
            )
            response["Cache-Control"] = "no-cache"
            return response

        return HttpResponseRedirect(reverse("init-db"))


class TranslationMode(View):  # pylint: disable=missing-permission-required
    """
    Turns on and off translation mode by switching language to
    Esperanto!
    """

    @staticmethod
    def get_browser_language(request):
        """
        Returns *ONLY* the language that is sent by the browser via the
        Accept-Language headers. Defaults to ``settings.LANGUAGE_CODE`` if
        that doesn't work!

        This is the language we switch back to when translation mode is turned off.

        Copied from the bottom half of
        ``django.utils.translation.trans_real.get_language_from_request()``

        .. note::

            Using ``get_language_from_request()`` doesn't work for us because
            it first inspects session and cookies and we've already set Esperanto
            in both the session and the cookie!
        """
        accept = request.META.get("HTTP_ACCEPT_LANGUAGE", "")
        for accept_lang, _unused in trans_real.parse_accept_lang_header(accept):
            if accept_lang == "*":
                break

            if not trans_real.language_code_re.search(accept_lang):
                continue

            try:
                return translation.get_supported_language_variant(accept_lang)
            except LookupError:
                continue

        try:
            return translation.get_supported_language_variant(settings.LANGUAGE_CODE)
        except LookupError:
            return settings.LANGUAGE_CODE

    def get(self, request):
        """
        In the HTML template we'd like to work with simple links
        however the view which actually switches the language needs
        to be called via POST so we simulate that here!

        If the URL doesn't explicitly specify language then we turn-off
        translation mode by switching back to browser preferred language.
        """
        browser_lang = self.get_browser_language(request)
        _request_lang = request.GET.get(i18n.LANGUAGE_QUERY_PARAMETER, browser_lang)
        post_body = f"{i18n.LANGUAGE_QUERY_PARAMETER}={_request_lang}"
        request.META["REQUEST_METHOD"] = "POST"
        request.META["CONTENT_LENGTH"] = len(post_body)
        request.META["CONTENT_TYPE"] = "application/x-www-form-urlencoded"

        post_request = request.__class__(request.META)
        # pylint: disable=protected-access
        post_request._post = http.QueryDict(post_body, encoding=post_request._encoding)

        return i18n.set_language(post_request)
