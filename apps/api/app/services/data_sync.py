"""Deprecated shim: use data_ingest.data_sync directly."""

from data_ingest.data_sync import MIN_HISTORY_DAYS, DataSyncService

__all__ = ["MIN_HISTORY_DAYS", "DataSyncService"]
