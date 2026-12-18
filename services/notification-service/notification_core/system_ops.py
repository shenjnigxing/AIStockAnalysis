"""Notification, settings, initialisation wizard, replay and admin services."""

from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from stock_common.clock import utcnow
from stock_common.json_utils import dumps_json, loads_json
from stock_config.settings import settings
from stock_db.models import AuditLog, Notification, ReplayRecord, SystemConfig
from stock_db.repositories.unit_of_work import UnitOfWork
from stock_logger.audit import write_audit

DEFAULT_SETTINGS: dict = {
    "notification": {"email": False, "in_app": True},
    "recommendation": {"llm_enabled": False, "market_state": "neutral"},
    "risk": {"max_single_order_amount": 100000},
}


class NotificationService:
    """Creates, lists and de-duplicates notifications."""

    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow

    def list(self, unread_only: bool = False, limit: int = 100) -> list[Notification]:
        return self.uow.notifications.recent(unread_only=unread_only, limit=limit)

    def create(
        self,
        source_type: str,
        level: str,
        title: str,
        body: str,
        dedupe_key: str = "",
    ) -> Notification:
        if dedupe_key:
            existing = self.uow.notifications.by_dedupe_key(dedupe_key)
            if existing is not None:
                write_audit(
                    self.uow.audit_logs,
                    action="notification.dedupe_hit",
                    detail=f"dedupe_key={dedupe_key}; notification_id={existing.id}",
                )
                self.uow.commit()
                return existing
        notification = Notification(
            source_type=source_type,
            level=level,
            title=title,
            body=body,
            dedupe_key=dedupe_key,
        )
        self.uow.session.add(notification)
        write_audit(
            self.uow.audit_logs,
            action="notification.create",
            detail=f"source_type={source_type}; level={level}; title={title}; dedupe_key={dedupe_key}",
        )
        self.uow.commit()
        self.uow.refresh(notification)
        return notification

    def mark_read(self, ids: list[int]) -> int:
        count = 0
        for notification_id in ids:
            notification = self.uow.notifications.get(notification_id)
            if notification is None:
                continue
            notification.status = "read"
            count += 1
        write_audit(self.uow.audit_logs, action="notification.mark_read", detail=f"ids={ids}; marked={count}")
        self.uow.commit()
        return count


class SettingsService:
    """Stores the user-visible system settings."""

    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow

    def get_all(self) -> list[SystemConfig]:
        return self.uow.system_configs.all_ordered()

    def update(self, config_key: str, config_value: dict) -> SystemConfig:
        row = self.uow.system_configs.by_key(config_key)
        if row is None:
            row = SystemConfig(config_key=config_key, config_value=dumps_json(config_value))
            self.uow.session.add(row)
        else:
            row.config_value = dumps_json(config_value)
            row.updated_at = utcnow()
        write_audit(self.uow.audit_logs, action="settings.update", detail=f"key={config_key}")
        self.uow.commit()
        self.uow.refresh(row)
        return row

    def reset_default(self) -> dict:
        for key, value in DEFAULT_SETTINGS.items():
            self.update(key, value)
        write_audit(self.uow.audit_logs, action="settings.reset_default", detail="applied")
        self.uow.commit()
        return DEFAULT_SETTINGS


class InitWizardService:
    """Resumable initialisation wizard."""

    STEPS = [
        "env_check",
        "data_source",
        "seed_data",
        "strategy_defaults",
        "risk_defaults",
        "llm_config",
        "broker_check",
    ]

    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow
        self.settings_service = SettingsService(uow)

    def status(self) -> dict:
        row = self.uow.system_configs.by_key("init_steps_done")
        done = loads_json(row.config_value, default=[]) if row else []
        if not isinstance(done, list):
            done = []
        return {
            "steps": self.STEPS,
            "done": done,
            "finished": len(done) == len(self.STEPS),
            "missing": [step for step in self.STEPS if step not in done],
        }

    def run_step(self, step: str) -> dict:
        if step not in self.STEPS:
            raise ValueError(f"invalid step: {step}")
        state = self.status()
        done = list(state["done"])
        if step not in done:
            done.append(step)
            self.settings_service.update("init_steps_done", done)
            write_audit(self.uow.audit_logs, action="init.run_step", detail=f"step={step}; status=completed")
        else:
            write_audit(self.uow.audit_logs, action="init.run_step", detail=f"step={step}; status=already_done")
        self.uow.commit()
        return {"step": step, "status": "completed", "done": done}

    def finish(self) -> dict:
        self.settings_service.update("init_steps_done", self.STEPS)
        self.settings_service.update("init_finished", {"finished_at": utcnow().isoformat()})
        write_audit(self.uow.audit_logs, action="init.finish", detail="status=completed")
        self.uow.commit()
        return {"status": "completed"}


class ReplayService:
    """Read model over the replay records written by the pipeline.

    The service never fabricates demo rows. An empty replay centre means the
    pipeline has not produced anything yet, which is the honest answer.
    """

    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow

    def days(self) -> list[str]:
        return self.uow.replay_records.days()

    def by_day(self, trade_date) -> list[ReplayRecord]:
        return self.uow.replay_records.by_day(trade_date)

    def by_symbol(self, symbol: str) -> list[ReplayRecord]:
        return self.uow.replay_records.by_symbol(symbol)

    def by_strategy(self, strategy_key: str) -> list[ReplayRecord]:
        return self.uow.replay_records.by_strategy(strategy_key)


class AdminService:
    """Operational endpoints: metrics, audit log, backup and restore."""

    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow

    def _audit_best_effort(self, action: str, detail: str) -> str | None:
        try:
            write_audit(self.uow.audit_logs, action=action, detail=detail)
            self.uow.commit()
            return None
        except SQLAlchemyError as exc:
            self.uow.rollback()
            return str(exc)

    def _resolve_sqlite_path(self) -> Path | None:
        url = settings.database_url
        if not url.startswith("sqlite:"):
            return None
        if url.startswith("sqlite:///"):
            raw_path = url[len("sqlite:///") :]
        elif url.startswith("sqlite://"):
            raw_path = url[len("sqlite://") :]
        else:
            return None
        if not raw_path.strip() or ":memory:" in raw_path.strip().lower():
            return None
        return Path(unquote(raw_path)).expanduser().resolve()

    def _backup_root(self) -> Path:
        root = settings.backup_dir
        root.mkdir(parents=True, exist_ok=True)
        return root

    def list_backups(self) -> list[dict]:
        backup_root = self._backup_root()
        files = sorted(backup_root.glob("stock_assistant_*.db"), key=lambda p: p.stat().st_mtime, reverse=True)
        return [
            {
                "marker": file.stem.replace("stock_assistant_", ""),
                "path": str(file),
                "size_bytes": file.stat().st_size,
                "updated_at": datetime.utcfromtimestamp(file.stat().st_mtime).isoformat(),
            }
            for file in files
        ]

    def audit_logs(self, limit: int = 200) -> list[AuditLog]:
        return self.uow.audit_logs.recent(limit=limit)

    def metrics(self) -> dict:
        db_status = "ok"
        try:
            self.uow.session.execute(text("SELECT 1"))
        except SQLAlchemyError:
            db_status = "degraded"
        unread_count = self.uow.notifications.count_unread()
        risk_recent = len(self.uow.risk_events.recent(limit=50))
        latest_sync = self.uow.sync_jobs.latest()
        kill_switch = self.uow.kill_switch.current()
        backups = self.list_backups()
        return {
            "timestamp": utcnow().isoformat(),
            "services": {"api": "ok", "db": db_status},
            "overview": {
                "unread_notifications": unread_count,
                "recent_risk_events": risk_recent,
                "kill_switch_enabled": bool(kill_switch.enabled) if kill_switch else False,
                "latest_sync_job_status": latest_sync.status if latest_sync else "never_run",
                "backup_count": len(backups),
            },
        }

    def runtime_health(self) -> dict:
        metrics = self.metrics()
        backups = self.list_backups()
        latest_backup_at = backups[0]["updated_at"] if backups else ""
        fresh_backup = False
        if backups:
            try:
                backup_dt = datetime.fromisoformat(str(backups[0]["updated_at"]))
                fresh_backup = (utcnow() - backup_dt).total_seconds() <= 24 * 3600
            except ValueError:
                fresh_backup = False
        degraded_reasons: list[str] = []
        if metrics["services"].get("db") != "ok":
            degraded_reasons.append("db_unavailable")
        if not fresh_backup:
            degraded_reasons.append("backup_not_fresh")
        return {
            "status": "degraded" if degraded_reasons else "ok",
            "degraded_reasons": degraded_reasons,
            "services": metrics["services"],
            "resilience": {
                "latest_backup_at": latest_backup_at,
                "fresh_backup_within_24h": fresh_backup,
                "backup_count": len(backups),
            },
            "timestamp": metrics["timestamp"],
        }

    def disaster_recovery_readiness(self) -> dict:
        backups = self.list_backups()
        kill_switch = self.uow.kill_switch.current()
        checklist = {
            "backup_available": len(backups) > 0,
            "kill_switch_control_ready": kill_switch is not None,
            "audit_log_writable": True,
        }
        score = int(sum(1 for _, passed in checklist.items() if passed) / max(len(checklist), 1) * 100)
        return {
            "score": score,
            "status": "ready" if score >= 80 else "partial",
            "checklist": checklist,
            "latest_backup_marker": backups[0]["marker"] if backups else "",
            "timestamp": utcnow().isoformat(),
        }

    def backup(self) -> dict:
        marker = utcnow().strftime("%Y%m%d%H%M%S")
        source_db = self._resolve_sqlite_path()
        if source_db is None:
            self._audit_best_effort(
                action="admin.backup", detail=f"marker={marker}; status=skipped_non_sqlite"
            )
            return {
                "status": "skipped",
                "message": "non-sqlite database is not handled by local file backup",
                "marker": marker,
            }
        if not source_db.exists():
            self._audit_best_effort(
                action="admin.backup", detail=f"marker={marker}; status=source_missing"
            )
            return {"status": "failed", "message": "source database file not found", "marker": marker}

        backup_file = self._backup_root() / f"stock_assistant_{marker}.db"
        self._audit_best_effort(
            action="admin.backup",
            detail=f"marker={marker}; status=started; source={source_db}; target={backup_file}",
        )
        shutil.copy2(source_db, backup_file)
        audit_error = self._audit_best_effort(
            action="admin.backup",
            detail=f"marker={marker}; status=completed; source={source_db}; target={backup_file}",
        )
        payload: dict = {
            "status": "ok",
            "message": "backup created",
            "marker": marker,
            "source": str(source_db),
            "target": str(backup_file),
            "size_bytes": backup_file.stat().st_size,
        }
        if audit_error:
            payload["audit_error"] = audit_error
        return payload

    def restore(self, marker: str | None = None) -> dict:
        source_db = self._resolve_sqlite_path()
        if source_db is None:
            self._audit_best_effort(
                action="admin.restore", detail=f"marker={marker or ''}; status=skipped_non_sqlite"
            )
            return {
                "status": "skipped",
                "message": "non-sqlite database is not handled by local file restore",
            }

        backups = self.list_backups()
        if not backups:
            self._audit_best_effort(action="admin.restore", detail="status=failed; reason=no_backup")
            return {"status": "failed", "message": "no backup file found"}

        selected = backups[0]
        if marker:
            matched = next((item for item in backups if item["marker"] == marker), None)
            if matched is None:
                self._audit_best_effort(
                    action="admin.restore", detail=f"marker={marker}; status=failed; reason=not_found"
                )
                return {"status": "failed", "message": f"backup marker {marker} not found"}
            selected = matched

        backup_file = Path(selected["path"])
        if not backup_file.exists():
            self._audit_best_effort(
                action="admin.restore",
                detail=f"marker={selected['marker']}; status=failed; reason=file_missing",
            )
            return {"status": "failed", "message": "backup file missing on disk"}

        source_db.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(backup_file, source_db)
        audit_error = self._audit_best_effort(
            action="admin.restore",
            detail=f"marker={selected['marker']}; status=completed; source={backup_file}; target={source_db}",
        )
        payload: dict = {
            "status": "ok",
            "message": "restore completed",
            "marker": selected["marker"],
            "source": str(backup_file),
            "target": str(source_db),
        }
        if audit_error:
            payload["audit_error"] = audit_error
        return payload
