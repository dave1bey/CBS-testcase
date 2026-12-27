# -*- coding: utf-8 -*-
from django.conf import settings
from django.contrib.auth.models import Group, Permission


def generate_output(output, permissions, group):
    """
    Generates verbose output for added permissions
    """
    if output:
        for perm in permissions:
            output.write(
                f"{perm.content_type.app_label}.{perm.codename} added to {group.name} group"
            )


def assign_default_group_permissions(
    output=None,
    refresh_all=False,
    group_model=Group,
    admin_permissions_filter=None,
    tester_permissions_filter=None,
):
    """Ensure all 5 strict CBE Role groups (Administrator, QA Lead, Approver, Tester, Director) exist with scoped perms."""
    from tcms.inventory.rbac import sync_cbe_role_groups

    synced = sync_cbe_role_groups(group_model=group_model)
    if output:
        for name, grp in synced.items():
            output.write(f"Synced strict role '{name}' ({grp.permissions.count()} perms)")


def initiate_user_with_default_setups(user):
    """
    Add default groups and sync strict CBE role permissions without granting Django admin staff access.
    """
    assign_default_group_permissions()

    default_groups = Group.objects.filter(name__in=settings.DEFAULT_GROUPS)
    for grp in default_groups:
        user.groups.add(grp)

    user.is_staff = user.groups.filter(name="Administrator").exists()
    user.save()
