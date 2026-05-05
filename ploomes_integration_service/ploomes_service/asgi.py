"""ASGI config for ploomes_integration_service."""

import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "ploomes_service.settings")

application = get_asgi_application()
