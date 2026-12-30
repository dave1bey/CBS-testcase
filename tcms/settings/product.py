# pylint: disable=wildcard-import, unused-wildcard-import

"""
Django settings for product env.
"""

import os

from tcms.settings.common import *  # noqa: F401,F403
from tcms.utils.settings import import_local_settings

# Debug settings
DEBUG = False

# Optional comma-separated HTTPS origins when deployed behind IP/custom domains
_extra_csrf_origins = os.environ.get("KIWI_CSRF_TRUSTED_ORIGINS", "").strip()
if _extra_csrf_origins:
    CSRF_TRUSTED_ORIGINS = [
        origin.strip() for origin in _extra_csrf_origins.split(",") if origin.strip()
    ]


try:
    from .local_settings import *  # noqa: F401,F403
except ImportError:
    pass

try:
    import tcms_settings_dir

    import_local_settings(os.path.dirname(tcms_settings_dir.__file__))
except ImportError:
    pass
