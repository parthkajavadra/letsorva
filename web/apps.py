from django.apps import AppConfig


class WebConfig(AppConfig):
    name = "web"

    def ready(self):
        from . import checks  # noqa: F401  (registers the launch checks)
