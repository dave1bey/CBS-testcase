from django.apps import AppConfig as DjangoAppConfig


class AppConfig(DjangoAppConfig):
    name = "tcms.inventory"
    verbose_name = "CBE Test Case Inventory"
