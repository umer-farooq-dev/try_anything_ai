from .base import *  # noqa: F403

DEBUG = env.bool("DEBUG", default=True)  # noqa: F405

if env.bool("ENABLE_BROWSER_RELOAD", default=False):  # noqa: F405
    INSTALLED_APPS += ["django_browser_reload"]  # noqa: F405
    MIDDLEWARE += ["django_browser_reload.middleware.BrowserReloadMiddleware"]  # noqa: F405

