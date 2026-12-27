import os

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Idempotently bootstrap domain, permissions, optional admin/director users, and seed data for Render."

    def handle(self, *args, **options):
        render_host = os.environ.get("RENDER_EXTERNAL_HOSTNAME", "").strip()
        if render_host:
            try:
                call_command("set_domain", domain=render_host, verbosity=1)
            except Exception as exc:
                self.stderr.write(f"Warning: set_domain skipped ({exc})")

        call_command("refresh_permissions", verbosity=1)

        from tcms.inventory.rbac import assign_user_cbe_role, sync_cbe_role_groups

        synced_roles = sync_cbe_role_groups()
        self.stdout.write(
            self.style.SUCCESS(
                f"Synced 5 strict CBE role groups: {', '.join(synced_roles.keys())}."
            )
        )

        User = get_user_model()
        admin_user = os.environ.get("ADMIN_USERNAME", "").strip()
        admin_pass = os.environ.get("ADMIN_PASSWORD", "").strip()
        admin_email = os.environ.get("ADMIN_EMAIL", "admin@cbe.local").strip()
        if admin_user and admin_pass:
            adm_obj, created = User.objects.get_or_create(
                username=admin_user,
                defaults={"email": admin_email, "is_superuser": True, "is_staff": True},
            )
            if created:
                adm_obj.set_password(admin_pass)
                adm_obj.is_superuser = True
                adm_obj.is_staff = True
                adm_obj.save()
                self.stdout.write(self.style.SUCCESS(f"Created superuser '{admin_user}'."))
            assign_user_cbe_role(adm_obj, "Administrator")

        director_user = os.environ.get("DIRECTOR_USERNAME", "director").strip()
        director_pass = os.environ.get("DIRECTOR_PASSWORD", "").strip()
        if director_user and director_pass:
            if not User.objects.filter(username=director_user).exists():
                call_command(
                    "setup_director_user",
                    username=director_user,
                    password=director_pass,
                )
            dir_obj = User.objects.filter(username=director_user).first()
            if dir_obj:
                assign_user_cbe_role(dir_obj, "Director")

        if os.environ.get("SEED_CBE_MOCK_DATA", "false").lower() == "true":
            from tcms.testplans.models import TestPlan

            if not TestPlan.objects.exists():
                call_command("seed_mock_data")
                self.stdout.write(self.style.SUCCESS("Seeded initial CBE mock data."))

        self.stdout.write(self.style.SUCCESS("Render bootstrap complete."))
