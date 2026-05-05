"""WSGI config for ploomes_integration_service."""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "ploomes_service.settings")

application = get_wsgi_application()
