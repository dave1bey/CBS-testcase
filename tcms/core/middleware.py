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
    """Enforce strict CBE role, unassigned account lockout, and per-user portal tab restrictions."""

    AUTH_ONLY_PREFIXES = (
        "/accounts/",
        "/admin/logout/",
        "/admin/password_change/",
        "/static/",
        "/uploads/",
        "/jsi18n/",
        "/init-db/",
        "/set-language/",
        "/user-manual/",
    )

    ADMIN_GOV_PREFIXES = (
        "/inventory/admin-tabs/",
        "/admin/",
        "/admin-users/",
        "/admin-groups/",
        "/grappelli/",
    )

    def process_request(self, request):
        user = getattr(request, "user", None)
        if not user or not getattr(user, "is_authenticated", False):
            return None
        if getattr(user, "is_superuser", False):
            return None

        path = request.path or "/"
        for prefix in self.AUTH_ONLY_PREFIXES:
            if path.startswith(prefix):
                return None

        from django.contrib import messages
        from django.http import HttpResponseForbidden, HttpResponseRedirect, JsonResponse
        from django.shortcuts import render
        from django.urls import reverse
        from django.utils.translation import gettext as _
        from tcms.inventory.models import (
            PORTAL_TABS,
            get_request_tab_state,
            match_tab_key_for_path,
        )

        tab_state = get_request_tab_state(user, request=request)
        is_ajax = (
            request.headers.get("x-requested-with") == "XMLHttpRequest"
            or path.startswith(("/json-rpc/", "/xml-rpc/"))
        )

        if tab_state.get("is_unassigned_locked"):
            if is_ajax:
                return JsonResponse(
                    {
                        "error": _(
                            "Access denied: no CBE role is assigned to your account. Contact your Administrator."
                        )
                    },
                    status=403,
                )
            return render(request, "inventory/no_role.html", {"tab_state": tab_state}, status=403)

        # Restrict governance & Django admin routes exclusively to Administrator / superuser
        for admin_prefix in self.ADMIN_GOV_PREFIXES:
            if path.startswith(admin_prefix):
                if not tab_state.get("can_manage"):
                    if is_ajax:
                        return JsonResponse(
                            {"error": _("Administrator role is required.")},
                            status=403,
                        )
                    messages.error(
                        request,
                        _("Access denied: only Administrators can access governance and user management."),
                    )
                    target = tab_state.get("first_url") or "/"
                    if target != path:
                        return HttpResponseRedirect(target)
                    return HttpResponseForbidden(_("Administrator role is required."))
                return None

        if path.startswith(("/json-rpc/", "/xml-rpc/", "/inventory/template/", "/inventory/export/", "/plan/export/", "/plans/export/")):
            return None

        tab_key = match_tab_key_for_path(path)
        if tab_key is None:
            return None

        allowed_tabs = tab_state["allowed_tabs"]
        if tab_key in allowed_tabs:
            return None

        if is_ajax:
            return JsonResponse(
                {"error": _("This module tab is not permitted for your role or policy.")},
                status=403,
            )

        target_url = tab_state.get("first_url")
        if not target_url or target_url == path:
            target_url = None
            for tab in PORTAL_TABS:
                if tab["key"] in allowed_tabs:
                    try:
                        candidate = reverse(tab["url_name"])
                        if candidate != path:
                            target_url = candidate
                            break
                    except Exception:
                        continue

        if target_url and target_url != path:
            messages.warning(
                request,
                _("Access restricted for your role (%(role)s). Redirected to your authorized workspace.")
                % {"role": tab_state.get("role_label", "Restricted")},
            )
            return HttpResponseRedirect(target_url)

        return HttpResponseForbidden(
            _("Your administrator has not enabled any portal tabs for your account.")
        )

