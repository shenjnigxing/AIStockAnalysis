"""Deprecated shim: use notification_core.system_ops directly."""

from notification_core.system_ops import (
    DEFAULT_SETTINGS,
    AdminService,
    InitWizardService,
    NotificationService,
    ReplayService,
    SettingsService,
)

__all__ = [
    "DEFAULT_SETTINGS",
    "AdminService",
    "InitWizardService",
    "NotificationService",
    "ReplayService",
    "SettingsService",
]
