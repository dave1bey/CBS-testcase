"""Single source of truth for strict 5-role CBE RBAC governance."""

from django.db.models import Q

CBE_ROLE_KEYS = ("Administrator", "QA Lead", "Approver", "Tester", "Director")

LEGACY_ROLE_ALIASES = {
    "reviewer": "Approver",
    "approver": "Approver",
    "qa lead": "QA Lead",
    "qa_lead": "QA Lead",
    "administrator": "Administrator",
    "admin": "Administrator",
    "tester": "Tester",
    "director": "Director",
}

ACTION_FLAG_KEYS = (
    "can_manage_rbac",
    "can_manage_projects",
    "can_delete_projects",
    "can_create_cases",
    "can_edit_cases",
    "can_delete_cases",
    "can_import_cases",
    "can_bulk_modify_cases",
    "can_approve_cases",
    "can_self_approve",
    "can_manage_runs",
    "can_execute_tests",
    "can_log_bugs",
    "can_manage_catalog",
    "can_view_director_report",
    "can_export_reports",
)


def _action_map(**overrides):
    data = {k: False for k in ACTION_FLAG_KEYS}
    data.update(overrides)
    return data


CBE_ROLE_DEFINITIONS = {
    "Administrator": {
        "key": "Administrator",
        "label": "Administrator",
        "badge": "adm",
        "rank": 5,
        "icon": "fa fa-shield",
        "is_staff": True,
        "summary": "Full governance, user roles, system administration, approvals, execution & exports.",
        "allowed_tabs": (
            "dashboard",
            "inventory_explorer",
            "inventory_analytics",
            "director_report",
            "approval_queue",
            "catalog_manager",
            "traceability",
            "release_readiness",
            "execution_workbench",
            "coverage_gaps",
            "audit_log",
            "test_plans",
            "test_cases",
            "test_runs",
            "bugs",
            "telemetry",
        ),
        "actions": _action_map(**{k: True for k in ACTION_FLAG_KEYS}),
    },
    "QA Lead": {
        "key": "QA Lead",
        "label": "QA Lead",
        "badge": "qalead",
        "rank": 4,
        "icon": "fa fa-briefcase",
        "is_staff": False,
        "summary": "Manage Projects, Cases, Runs, Import/Export, Catalog & Approvals (maker-checker enforced).",
        "allowed_tabs": (
            "dashboard",
            "inventory_explorer",
            "inventory_analytics",
            "director_report",
            "approval_queue",
            "catalog_manager",
            "traceability",
            "release_readiness",
            "execution_workbench",
            "coverage_gaps",
            "audit_log",
            "test_plans",
            "test_cases",
            "test_runs",
            "bugs",
            "telemetry",
        ),
        "actions": _action_map(
            can_manage_projects=True,
            can_delete_projects=True,
            can_create_cases=True,
            can_edit_cases=True,
            can_delete_cases=True,
            can_import_cases=True,
            can_bulk_modify_cases=True,
            can_approve_cases=True,
            can_self_approve=False,
            can_manage_runs=True,
            can_execute_tests=True,
            can_log_bugs=True,
            can_manage_catalog=True,
            can_view_director_report=True,
            can_export_reports=True,
        ),
    },
    "Approver": {
        "key": "Approver",
        "label": "Approver / Reviewer",
        "badge": "approver",
        "rank": 3,
        "icon": "fa fa-check-circle",
        "is_staff": False,
        "summary": "Review & Approve/Reject others' Cases & Runs, view Analytics & Executive PDF reports.",
        "allowed_tabs": (
            "dashboard",
            "inventory_explorer",
            "inventory_analytics",
            "director_report",
            "approval_queue",
            "traceability",
            "release_readiness",
            "coverage_gaps",
            "audit_log",
            "test_plans",
            "test_cases",
            "test_runs",
            "bugs",
            "telemetry",
        ),
        "actions": _action_map(
            can_approve_cases=True,
            can_self_approve=False,
            can_view_director_report=True,
            can_export_reports=True,
        ),
    },
    "Tester": {
        "key": "Tester",
        "label": "Tester",
        "badge": "tester",
        "rank": 2,
        "icon": "fa fa-play-circle",
        "is_staff": False,
        "summary": "Execute UAT/SIT tests (Passed/Failed/Idle) & log Bugs. Cannot delete, approve, or create Projects.",
        "allowed_tabs": (
            "dashboard",
            "inventory_explorer",
            "execution_workbench",
            "traceability",
            "coverage_gaps",
            "test_plans",
            "test_cases",
            "test_runs",
            "bugs",
        ),
        "actions": _action_map(
            can_execute_tests=True,
            can_log_bugs=True,
            can_export_reports=True,
        ),
    },
    "Director": {
        "key": "Director",
        "label": "Director (Read-Only)",
        "badge": "director",
        "rank": 1,
        "icon": "fa fa-line-chart",
        "is_staff": False,
        "summary": "Executive read-only Analytics, UAT/SIT KPI graphs & signed PDF briefing.",
        "allowed_tabs": (
            "director_report",
            "inventory_analytics",
        ),
        "actions": _action_map(
            can_view_director_report=True,
            can_export_reports=True,
        ),
    },
}

ROLE_CHOICES = [(k, CBE_ROLE_DEFINITIONS[k]["label"]) for k in CBE_ROLE_KEYS]

QA_APP_LABELS = (
    "attachments",
    "bugs",
    "django_comments",
    "linkreference",
    "management",
    "testcases",
    "testplans",
    "testruns",
)


def normalize_role_key(raw_role):
    """Map an input string or group name to a canonical CBE role key, or ''."""
    val = str(raw_role or "").strip()
    if not val:
        return ""
    if val in CBE_ROLE_DEFINITIONS:
        return val
    return LEGACY_ROLE_ALIASES.get(val.lower(), "")


def _permission_queryset_for_role(role_key, Permission):
    """Return strict Django Permission queryset matching a canonical CBE role."""
    if role_key == "Administrator":
        return Permission.objects.all()

    if role_key == "QA Lead":
        return Permission.objects.filter(
            content_type__app_label__in=QA_APP_LABELS
        ).exclude(
            content_type__app_label="attachments",
            codename="delete_foreign_attachments",
        )

    if role_key == "Approver":
        return Permission.objects.filter(
            Q(content_type__app_label__in=QA_APP_LABELS, codename__startswith="view_")
            | Q(content_type__app_label="django_comments", codename="add_comment")
        )

    if role_key == "Tester":
        return Permission.objects.filter(
            Q(content_type__app_label__in=QA_APP_LABELS, codename__startswith="view_")
            | Q(
                content_type__app_label="testruns",
                codename__in=(
                    "change_testexecution",
                    "add_testexecutiontag",
                    "delete_testexecutiontag",
                    "add_testexecutionproperty",
                ),
            )
            | Q(
                content_type__app_label="bugs",
                codename__in=(
                    "add_bug",
                    "change_bug",
                    "add_bug_executions",
                    "add_bug_tags",
                ),
            )
            | Q(content_type__app_label="attachments", codename="add_attachment")
            | Q(content_type__app_label="django_comments", codename="add_comment")
        )

    if role_key == "Director":
        return Permission.objects.filter(
            content_type__app_label__in=QA_APP_LABELS,
            codename__startswith="view_",
        )

    return Permission.objects.none()


def sync_cbe_role_groups(group_model=None):
    """Ensure all 5 canonical CBE Role groups exist with exact strict Django permissions."""
    from django.contrib.auth.models import Group, Permission

    grp_cls = group_model or Group
    synced = {}
    for role_key in CBE_ROLE_KEYS:
        group, _ = grp_cls.objects.get_or_create(name=role_key)
        perms = _permission_queryset_for_role(role_key, Permission)
        group.permissions.set(perms)
        synced[role_key] = group
    return synced


def detect_user_role_key(user, access_row=None):
    """Resolve user's canonical role key using superuser, explicit assignment, or Groups."""
    if not user or not getattr(user, "is_authenticated", False):
        return ""
    if getattr(user, "is_superuser", False):
        return "Administrator"

    if access_row is not None:
        explicit = normalize_role_key(getattr(access_row, "assigned_role", ""))
        if explicit:
            return explicit

    group_names = list(user.groups.values_list("name", flat=True))
    best_role = ""
    best_rank = -1
    for gname in group_names:
        rk = normalize_role_key(gname)
        if rk:
            rank = CBE_ROLE_DEFINITIONS[rk]["rank"]
            if rank > best_rank:
                best_rank = rank
                best_role = rk
    return best_role


def assign_user_cbe_role(
    user,
    role_key,
    department="",
    allowed_tabs=None,
    is_restricted=False,
    notes="",
    actor=None,
):
    """Assign a strict CBE Role (or revoke to Unassigned), syncing Groups, perms, staff flag & tab rules."""
    from django.contrib.auth.models import Group
    from tcms.inventory.models import PORTAL_TAB_MAP, UserTabAccess

    norm_role = normalize_role_key(role_key)
    synced_groups = sync_cbe_role_groups(Group)

    managed_names = set(CBE_ROLE_KEYS) | {"Reviewer"}
    old_managed_groups = list(user.groups.filter(name__in=managed_names))
    if old_managed_groups:
        user.groups.remove(*old_managed_groups)

    if norm_role:
        target_group = synced_groups[norm_role]
        user.groups.add(target_group)
        if not user.is_superuser:
            user.is_staff = bool(CBE_ROLE_DEFINITIONS[norm_role]["is_staff"])
        role_tabs = set(CBE_ROLE_DEFINITIONS[norm_role]["allowed_tabs"])
        cleaned_tabs = [
            k for k in (allowed_tabs or []) if k in PORTAL_TAB_MAP and k in role_tabs
        ]
    else:
        # Strict revocation to Unassigned: strip direct permissions and staff access
        user.user_permissions.clear()
        if not user.is_superuser:
            user.is_staff = False
        cleaned_tabs = []
        is_restricted = False

    user.save(update_fields=["is_staff"])

    UserTabAccess.objects.update_or_create(
        user=user,
        defaults={
            "assigned_role": norm_role,
            "assigned_department": department or "",
            "is_restricted": bool(is_restricted and norm_role),
            "allowed_tabs": cleaned_tabs if (is_restricted and norm_role) else [],
            "notes": (notes or "")[:255],
            "updated_by": actor if getattr(actor, "is_authenticated", False) else None,
        },
    )
    if hasattr(user, "_cbe_is_director_cache"):
        delattr(user, "_cbe_is_director_cache")
    return norm_role


def compute_legacy_perm_caps(user):
    """Derive action capabilities when a test user has direct model permissions without a role Group."""
    return _action_map(
        can_manage_rbac=bool(user.has_perm("auth.change_user")),
        can_manage_projects=bool(user.has_perm("testplans.add_testplan")),
        can_delete_projects=bool(user.has_perm("testplans.delete_testplan")),
        can_create_cases=bool(user.has_perm("testcases.add_testcase")),
        can_edit_cases=bool(user.has_perm("testcases.change_testcase")),
        can_delete_cases=bool(user.has_perm("testcases.delete_testcase")),
        can_import_cases=bool(user.has_perm("testcases.add_testcase")),
        can_bulk_modify_cases=bool(user.has_perm("testcases.change_testcase")),
        can_approve_cases=bool(user.has_perm("testcases.change_testcase")),
        can_self_approve=False,
        can_manage_runs=bool(user.has_perm("testruns.add_testrun")),
        can_execute_tests=bool(user.has_perm("testruns.change_testexecution")),
        can_log_bugs=bool(user.has_perm("bugs.add_bug")),
        can_manage_catalog=bool(user.has_perm("management.add_product")),
        can_view_director_report=bool(user.has_perm("testcases.view_testcase")),
        can_export_reports=bool(
            user.has_perm("testcases.view_testcase")
            or user.has_perm("testplans.view_testplan")
        ),
    )


def build_role_state_for_user(user, access_row=None):
    """Compute complete role, department, lock status, allowed tabs, and action flags."""
    from django.urls import reverse
    from tcms.inventory.models import PORTAL_TAB_KEYS, PORTAL_TAB_MAP, PORTAL_TABS

    if not user or not getattr(user, "is_authenticated", False):
        return {
            "user_id": None,
            "role_key": "",
            "role_label": "Guest",
            "role_badge": "unassigned",
            "assigned_department": "",
            "assigned_department_label": "All Departments",
            "is_unassigned_locked": False,
            "allowed_tabs": set(),
            "role_max_tabs": set(),
            "is_restricted": False,
            "is_director": False,
            "can_manage": False,
            "caps": _action_map(),
            "first_url": "/",
        }

    if getattr(user, "is_superuser", False):
        role_def = CBE_ROLE_DEFINITIONS["Administrator"]
        return {
            "user_id": user.pk,
            "role_key": "Administrator",
            "role_label": "Administrator",
            "role_badge": "adm",
            "assigned_department": "",
            "assigned_department_label": "All Departments",
            "is_unassigned_locked": False,
            "allowed_tabs": set(PORTAL_TAB_KEYS),
            "role_max_tabs": set(PORTAL_TAB_KEYS),
            "is_restricted": False,
            "is_director": False,
            "can_manage": True,
            "caps": dict(role_def["actions"]),
            "first_url": "/",
        }

    role_key = detect_user_role_key(user, access_row=access_row)
    assigned_dept = (getattr(access_row, "assigned_department", "") or "").strip()
    dept_label = "All Departments"
    if assigned_dept:
        from tcms.testcases.models import TestCase

        dept_label = dict(TestCase.DEPARTMENT_CHOICES).get(assigned_dept, assigned_dept)

    is_restricted = bool(access_row and access_row.is_restricted)

    if role_key:
        role_def = CBE_ROLE_DEFINITIONS[role_key]
        role_max_tabs = {k for k in role_def["allowed_tabs"] if k in PORTAL_TAB_MAP}
        if is_restricted:
            custom_tabs = {
                k for k in (access_row.allowed_tabs or []) if k in role_max_tabs
            }
            allowed_tabs = custom_tabs
        else:
            allowed_tabs = role_max_tabs

        caps = dict(role_def["actions"])
        role_label = role_def["label"]
        role_badge = role_def["badge"]
        is_unassigned_locked = False
    elif is_restricted:
        # Backward-compatible custom tab restriction for users configured solely via UserTabAccess
        allowed_tabs = {
            k for k in (access_row.allowed_tabs or []) if k in PORTAL_TAB_MAP
        }
        role_max_tabs = set(PORTAL_TAB_KEYS)
        caps = compute_legacy_perm_caps(user)
        role_label = "Custom Tab Policy"
        role_badge = "restricted"
        is_unassigned_locked = False
    elif user.user_permissions.exists():
        # Compatibility fallback for test accounts granted direct Django model permissions without a Group
        allowed_tabs = set(PORTAL_TAB_KEYS)
        role_max_tabs = set(PORTAL_TAB_KEYS)
        caps = compute_legacy_perm_caps(user)
        role_label = "Direct Permissions"
        role_badge = "full"
        is_unassigned_locked = False
    else:
        # Strict lockout for any user without an assigned CBE Role
        allowed_tabs = set()
        role_max_tabs = set()
        caps = _action_map()
        role_label = "Unassigned (Locked)"
        role_badge = "unassigned"
        is_unassigned_locked = True

    first_url = "/"
    if role_key == "Director" and "director_report" in allowed_tabs:
        try:
            first_url = reverse("director-report")
        except Exception:
            first_url = "/"
    else:
        for tab in PORTAL_TABS:
            if tab["key"] in allowed_tabs:
                try:
                    first_url = reverse(tab["url_name"])
                    break
                except Exception:
                    continue

    return {
        "user_id": user.pk,
        "role_key": role_key or "unassigned",
        "role_label": role_label,
        "role_badge": role_badge,
        "assigned_department": assigned_dept,
        "assigned_department_label": dept_label,
        "is_unassigned_locked": is_unassigned_locked,
        "allowed_tabs": allowed_tabs,
        "role_max_tabs": role_max_tabs,
        "is_restricted": is_restricted,
        "is_director": (role_key == "Director"),
        "can_manage": bool(caps.get("can_manage_rbac")),
        "caps": caps,
        "first_url": first_url,
    }
