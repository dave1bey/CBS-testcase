from django.contrib import admin

from tcms.inventory.models import InventoryAuditLog, UserTabAccess


@admin.register(InventoryAuditLog)
class InventoryAuditLogAdmin(admin.ModelAdmin):
    list_display = ("id", "case", "action", "from_status", "to_status", "actor", "created_at")
    list_filter = ("action", "to_status")
    search_fields = ("case__summary", "case__case_code", "notes", "actor__username")
    readonly_fields = ("case", "action", "from_status", "to_status", "notes", "actor", "created_at")


@admin.register(UserTabAccess)
class UserTabAccessAdmin(admin.ModelAdmin):
    list_display = ("user", "assigned_role", "assigned_department", "is_restricted", "allowed_tabs", "updated_by", "updated_at")
    list_filter = ("assigned_role", "assigned_department", "is_restricted")
    search_fields = ("user__username", "user__email", "notes")
    readonly_fields = ("updated_by", "updated_at")

