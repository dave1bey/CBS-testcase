from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Create or update the read-only Director group and executive user account."

    READ_ONLY_APPS = (
        "testcases",
        "testplans",
        "testruns",
        "bugs",
        "management",
        "inventory",
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--username",
            default="director",
            help="Username for the CBE Director account (default: director).",
        )
        parser.add_argument(
            "--password",
            default="Director@123",
            help="Password for the CBE Director account (default: Director@123).",
        )

    def handle(self, *args, **options):
        username = options["username"]
        password = options["password"]

        director_group, _created = Group.objects.get_or_create(name="Director")
        view_perms = Permission.objects.filter(
            content_type__app_label__in=self.READ_ONLY_APPS,
            codename__startswith="view_",
        )
        director_group.permissions.set(view_perms)

        user_model = get_user_model()
        user, created = user_model.objects.get_or_create(
            username=username,
            defaults={
                "first_name": "CBE",
                "last_name": "Director",
                "email": "director@cbe.local",
                "is_active": True,
                "is_staff": False,
                "is_superuser": False,
            },
        )
        user.first_name = "CBE"
        user.last_name = "Director"
        user.email = user.email or "director@cbe.local"
        user.is_active = True
        user.is_staff = False
        user.is_superuser = False
        user.set_password(password)
        user.save()

        user.user_permissions.clear()
        user.groups.set([director_group])

        action = "Created" if created else "Updated"
        self.stdout.write(
            self.style.SUCCESS(
                f"{action} read-only Director user '{user.username}' with {view_perms.count()} view_* permissions."
            )
        )
