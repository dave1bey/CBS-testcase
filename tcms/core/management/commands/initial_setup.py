import os

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import DEFAULT_DB_ALIAS, connections


class Command(BaseCommand):
    help = "Performs initial setup of *NEW* CTS installation."

    def add_arguments(self, parser):
        parser.add_argument(
            "--database",
            default=DEFAULT_DB_ALIAS,
            choices=tuple(connections),
            help='Specifies the database to use. Default is "default".',
        )

    def handle(self, *args, **kwargs):
        verbosity = kwargs["verbosity"]
        database = kwargs["database"]

        self.stdout.write("\n1. Applying migrations:")
        call_command("migrate", verbosity=verbosity, database=database)

        self.stdout.write("\n2. Creating superuser:")
        call_command("createsuperuser", verbosity=verbosity, database=database)

        self.stdout.write("\n3. Setting the domain name:")
        domain = os.environ.get("KIWI_TENANTS_DOMAIN")
        if not domain:
            domain = input("Enter CTS domain: ")  # nosec
        call_command(
            "set_domain", verbosity=verbosity, database=database, domain=domain
        )

        if "tcms_tenants" in settings.INSTALLED_APPS:
            self.stdout.write("\n4. Creating public & empty tenants:")
            call_command(
                "initialize_tenants",
                verbosity=verbosity,
                domain=domain,
            )

        self.stdout.write("\n5. Setting permissions:")
        call_command("refresh_permissions", verbosity=verbosity)

        if "tcms.inventory.apps.AppConfig" in settings.INSTALLED_APPS:
            from django.contrib.auth import get_user_model
            from tcms.inventory.rbac import (
                assign_user_cbe_role,
                get_user_cbe_role,
                sync_cbe_role_groups,
            )

            self.stdout.write("\n6. Syncing strict 5-role CBE governance groups:")
            synced = sync_cbe_role_groups()
            self.stdout.write(
                f"   Synced CBE roles: {', '.join(synced.keys())}"
            )
            user_model = get_user_model()
            for superuser in user_model.objects.filter(is_superuser=True):
                if not get_user_cbe_role(superuser):
                    assign_user_cbe_role(superuser, "Administrator")

        self.stdout.write("\nInitial setup finished.")
