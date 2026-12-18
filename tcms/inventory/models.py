from django.conf import settings
from django.db import models
from django.urls import reverse


PORTAL_TABS = (
    {
        "key": "dashboard",
        "label": "Dashboard",
        "group": "Workspace",
        "icon": "fa fa-home",
        "description": "Main CBS QA overview cards and recent workspaces.",
        "url_name": "core-views-index",
        "exact_paths": ("/",),
        "prefixes": (),
    },
    {
        "key": "inventory_explorer",
        "label": "Inventory Explorer",
        "group": "Workspace",
        "icon": "fa fa-sitemap",
        "description": "Searchable CBE test case & department inventory explorer.",
        "url_name": "inventory-explorer",
        "exact_paths": ("/inventory/",),
        "prefixes": ("/inventory/export/",),
    },
    {
        "key": "inventory_analytics",
        "label": "Analytics & Sign-Off",
        "group": "Workspace",
        "icon": "fa fa-bar-chart",
        "description": "Division analytics, approval metrics, and sign-off views.",
        "url_name": "inventory-analytics",
        "exact_paths": (),
        "prefixes": ("/inventory/analytics/",),
    },
    {
        "key": "director_report",
        "label": "Director Executive Report",
        "group": "Workspace",
        "icon": "fa fa-line-chart",
        "description": "Executive UAT/SIT KPI graphs, gauges, and PDF briefing.",
        "url_name": "director-report",
        "exact_paths": (),
        "prefixes": ("/inventory/director/",),
    },
    {
        "key": "approval_queue",
        "label": "Approval Queue",
        "group": "CBE Inventory & QA",
        "icon": "fa fa-check-square-o",
        "description": "Review and approve pending test cases across divisions.",
        "url_name": "inventory-workflow",
        "exact_paths": (),
        "prefixes": ("/inventory/workflow/",),
    },
    {
        "key": "catalog_manager",
        "label": "Catalog Manager",
        "group": "CBE Inventory & QA",
        "icon": "fa fa-cubes",
        "description": "Manage products, classifications, priorities, and components.",
        "url_name": "inventory-catalog",
        "exact_paths": (),
        "prefixes": ("/inventory/catalog/",),
    },
    {
        "key": "traceability",
        "label": "Traceability Matrix",
        "group": "CBE Inventory & QA",
        "icon": "fa fa-code-fork",
        "description": "Requirement-to-case-to-defect coverage matrix.",
        "url_name": "inventory-traceability",
        "exact_paths": (),
        "prefixes": ("/inventory/traceability/",),
    },
    {
        "key": "release_readiness",
        "label": "Release Readiness",
        "group": "CBE Inventory & QA",
        "icon": "fa fa-shield",
        "description": "Go-live readiness gates across UAT and SIT phases.",
        "url_name": "inventory-releases",
        "exact_paths": (),
        "prefixes": ("/inventory/releases/",),
    },
    {
        "key": "execution_workbench",
        "label": "Execution Workbench",
        "group": "CBE Inventory & QA",
        "icon": "fa fa-play-circle",
        "description": "Run UAT/SIT test cases and record Passed, Failed, or Idle.",
        "url_name": "inventory-execute",
        "exact_paths": (),
        "prefixes": ("/inventory/execute/",),
    },
    {
        "key": "coverage_gaps",
        "label": "Coverage Gaps",
        "group": "CBE Inventory & QA",
        "icon": "fa fa-search-minus",
        "description": "Identify untested scripts, missing runs, or gaps.",
        "url_name": "inventory-gaps",
        "exact_paths": (),
        "prefixes": ("/inventory/coverage-gaps/",),
    },
    {
        "key": "audit_log",
        "label": "Audit Log",
        "group": "CBE Inventory & QA",
        "icon": "fa fa-history",
        "description": "Compliance history of inventory and status changes.",
        "url_name": "inventory-audit",
        "exact_paths": (),
        "prefixes": ("/inventory/audit/",),
    },
    {
        "key": "test_plans",
        "label": "Test Plans",
        "group": "Test Management",
        "icon": "fa fa-clipboard",
        "description": "Create, filter, edit, and export CBE Test Plans.",
        "url_name": "plans-search",
        "exact_paths": (),
        "prefixes": ("/plan/", "/plans/"),
    },
    {
        "key": "test_cases",
        "label": "Test Cases",
        "group": "Test Management",
        "icon": "fa fa-check-square",
        "description": "Create, import Excel, search, and manage Test Cases.",
        "url_name": "testcases-search",
        "exact_paths": (),
        "prefixes": ("/case/", "/cases/"),
    },
    {
        "key": "test_runs",
        "label": "Test Runs",
        "group": "Test Management",
        "icon": "fa fa-play-circle-o",
        "description": "Create UAT/SIT Test Runs, import suites, and search runs.",
        "url_name": "testruns-search",
        "exact_paths": (),
        "prefixes": ("/runs/", "/run/"),
    },
    {
        "key": "bugs",
        "label": "Bugs / Defects",
        "group": "Test Management",
        "icon": "fa fa-bug",
        "description": "Register and track defects linked to failed executions.",
        "url_name": "bugs-search",
        "exact_paths": (),
        "prefixes": ("/bugs/",),
    },
    {
        "key": "telemetry",
        "label": "Telemetry & Metrics",
        "group": "Telemetry",
        "icon": "fa fa-tachometer",
        "description": "Testing breakdown, execution trends, and test case health.",
        "url_name": "testing-breakdown",
        "exact_paths": (),
        "prefixes": ("/telemetry/",),
    },
)

PORTAL_TAB_MAP = {item["key"]: item for item in PORTAL_TABS}
PORTAL_TAB_KEYS = tuple(item["key"] for item in PORTAL_TABS)

TAB_ACCESS_PRESETS = {
    "plans_cases": {
        "label": "Test Plans & Cases Only",
        "tabs": ["test_plans", "test_cases"],
    },
    "tester_core": {
        "label": "Tester & Execution",
        "tabs": ["dashboard", "test_cases", "test_runs", "execution_workbench", "bugs"],
    },
    "qa_lead": {
        "label": "QA Lead Suite",
        "tabs": [
            "dashboard",
            "inventory_explorer",
            "approval_queue",
            "traceability",
            "release_readiness",
            "test_plans",
            "test_cases",
            "test_runs",
            "execution_workbench",
            "bugs",
        ],
    },
    "director_view": {
        "label": "Executive Reports Only",
        "tabs": ["director_report", "inventory_analytics"],
    },
}


class InventoryAuditLog(models.Model):
    case = models.ForeignKey(
        "testcases.TestCase",
        related_name="inventory_logs",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
    )
    action = models.CharField(max_length=64, db_index=True)
    from_status = models.CharField(max_length=32, blank=True, default="")
    to_status = models.CharField(max_length=32, blank=True, default="")
    notes = models.TextField(blank=True, default="")
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="inventory_audit_logs",
        null=True,
        on_delete=models.SET_NULL,
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at", "-pk"]

    def __str__(self):
        target = f"TC-{self.case_id}" if self.case_id else "Inventory"
        return f"{target}: {self.action} ({self.from_status} -> {self.to_status})"


class UserTabAccess(models.Model):
    """Per-user sidebar/module visibility and URL access control managed by administrators."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        related_name="tab_access",
        on_delete=models.CASCADE,
    )
    is_restricted = models.BooleanField(default=False, db_index=True)
    allowed_tabs = models.JSONField(default=list, blank=True)
    notes = models.CharField(max_length=255, blank=True, default="")
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="updated_tab_access_rules",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["user__username"]
        verbose_name = "User Tab Access"
        verbose_name_plural = "User Tab Access Rules"

    def __str__(self):
        if not self.is_restricted:
            return f"{self.user.username}: All Tabs"
        return f"{self.user.username}: {', '.join(self.allowed_tabs or []) or 'None'}"


def is_tab_admin_user(user):
    """Return True if the user can administer per-user tab permissions."""
    if not user or not getattr(user, "is_authenticated", False):
        return False
    if getattr(user, "is_superuser", False):
        return True
    return user.has_perm("auth.change_user")


def is_director_role_user(user):
    """Return True if the user belongs to the read-only Director group and is not a superuser."""
    if not user or not getattr(user, "is_authenticated", False):
        return False
    if getattr(user, "is_superuser", False):
        return False
    cached = getattr(user, "_cbe_is_director_cache", None)
    if cached is not None:
        return cached
    result = user.groups.filter(name="Director").exists()
    user._cbe_is_director_cache = result
    return result


def get_request_tab_state(user, request=None):
    """Compute and memoize per-request tab permissions in at most 1-2 lightweight queries."""
    if request is not None:
        cached_state = getattr(request, "_cbe_tab_state", None)
        if cached_state is not None and cached_state.get("user_id") == getattr(user, "pk", None):
            return cached_state

    if not user or not getattr(user, "is_authenticated", False):
        state = {
            "user_id": None,
            "allowed_tabs": set(),
            "is_restricted": False,
            "is_director": False,
            "can_manage": False,
            "first_url": "/",
        }
    elif getattr(user, "is_superuser", False):
        state = {
            "user_id": user.pk,
            "allowed_tabs": set(PORTAL_TAB_KEYS),
            "is_restricted": False,
            "is_director": False,
            "can_manage": True,
            "first_url": "/",
        }
    else:
        try:
            access = (
                UserTabAccess.objects.filter(user_id=user.pk)
                .only("is_restricted", "allowed_tabs")
                .first()
            )
        except Exception:
            access = None

        is_restricted = bool(access and access.is_restricted)
        is_director = is_director_role_user(user)
        if is_restricted:
            allowed_tabs = {key for key in (access.allowed_tabs or []) if key in PORTAL_TAB_MAP}
        elif is_director:
            allowed_tabs = {"director_report"}
        else:
            allowed_tabs = set(PORTAL_TAB_KEYS)

        first_url = "/"
        for tab in PORTAL_TABS:
            if tab["key"] in allowed_tabs:
                try:
                    first_url = reverse(tab["url_name"])
                    break
                except Exception:
                    continue

        state = {
            "user_id": user.pk,
            "allowed_tabs": allowed_tabs,
            "is_restricted": is_restricted,
            "is_director": is_director,
            "can_manage": is_tab_admin_user(user),
            "first_url": first_url,
        }

    if request is not None:
        request._cbe_tab_state = state
    return state


def get_allowed_tabs_for_user(user):
    """Return the set of allowed PORTAL_TABS keys for the given user."""
    return get_request_tab_state(user)["allowed_tabs"]


def is_user_tab_restricted(user):
    """Return True when a non-superuser user has an active UserTabAccess restriction."""
    return get_request_tab_state(user)["is_restricted"]


def match_tab_key_for_path(path):
    """Map an HTTP request path to its PORTAL_TABS key, or None if not tab-gated."""
    if not path:
        return None
    normalized = path if path.startswith("/") else f"/{path}"
    for tab in PORTAL_TABS:
        if normalized in tab["exact_paths"]:
            return tab["key"]
    for tab in PORTAL_TABS:
        for prefix in tab["prefixes"]:
            if normalized.startswith(prefix):
                return tab["key"]
    return None


def resolve_first_allowed_url(user):
    """Return the first navigable URL path permitted for the user, or None."""
    state = get_request_tab_state(user)
    return state["first_url"] if state["allowed_tabs"] else None

