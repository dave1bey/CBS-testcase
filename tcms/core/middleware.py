# pylint: disable=no-self-use, too-few-public-methods

from django.conf import settings
from django.contrib.sites.models import Site
from django.db.utils import OperationalError, ProgrammingError
from django.http import HttpResponseRedirect
from django.urls import reverse
from django.utils.deprecation import MiddlewareMixin


class CheckDBStructureExistsMiddleware(MiddlewareMixin):
    def process_request(self, request):
        if request.path == "/init-db/":
            return None
        try:
            Site.objects.get(pk=settings.SITE_ID)
        except (OperationalError, ProgrammingError):
            # Redirect to Setup view
            return HttpResponseRedirect(reverse("init-db"))
        return None


class ExtraHeadersMiddleware(MiddlewareMixin):
    """
    This is enabled only during testing and development. The actual headers
    are configured in `etc/nginx.conf`!
    """

    def process_response(self, request, response):
        if settings.DEBUG:
            response.headers["Content-Security-Policy"] = (
                "script-src 'self' cdn.crowdin.com *.ethicalads.io plausible.io;"
            )

            if request.path.find("/uploads/") > -1:
                response.headers["Content-Type"] = "text/plain"

        return response


class UserTabAccessMiddleware(MiddlewareMixin):
    """Enforce administrator-configured per-user portal tab restrictions."""

    EXEMPT_PREFIXES = (
        "/accounts/",
        "/admin/",
        "/grappelli/",
        "/static/",
        "/uploads/",
        "/jsi18n/",
        "/json-rpc/",
        "/xml-rpc/",
        "/init-db/",
        "/inventory/template/",
        "/inventory/admin-tabs/",
        "/set-language/",
    )

    def process_request(self, request):
        user = getattr(request, "user", None)
        if not user or not getattr(user, "is_authenticated", False):
            return None
        if getattr(user, "is_superuser", False):
            return None

        path = request.path or "/"
        for prefix in self.EXEMPT_PREFIXES:
            if path.startswith(prefix):
                return None

        from tcms.inventory.models import (
            PORTAL_TABS,
            get_request_tab_state,
            match_tab_key_for_path,
        )

        tab_state = get_request_tab_state(user, request=request)
        if not tab_state["is_restricted"]:
            return None

        tab_key = match_tab_key_for_path(path)
        if tab_key is None:
            return None

        allowed_tabs = tab_state["allowed_tabs"]
        if tab_key in allowed_tabs:
            return None

        from django.contrib import messages
        from django.http import HttpResponseForbidden, HttpResponseRedirect, JsonResponse
        from django.urls import reverse
        from django.utils.translation import gettext as _

        if request.headers.get("x-requested-with") == "XMLHttpRequest":
            return JsonResponse(
                {"error": _("This module tab is not enabled for your account.")},
                status=403,
            )

        target_url = None
        for tab in PORTAL_TABS:
            if tab["key"] in allowed_tabs:
                try:
                    target_url = reverse(tab["url_name"])
                    break
                except Exception:
                    continue

        if target_url and target_url != path:
            messages.warning(
                request,
                _("That tab is not enabled for your account. Redirected to your allowed workspace."),
            )
            return HttpResponseRedirect(target_url)

        return HttpResponseForbidden(
            _("Your administrator has not enabled any portal tabs for your account.")
        )

