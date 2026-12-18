"""Incremental, idempotent, resumable data synchronisation.

Every write goes through the repository layer; the service owns the business
rules (checkpointing, validation, quality issues) and the unit of work owns
the transaction.
"""

from __future__ import annotations

import json
import logging
import math
from datetime import date, datetime, timedelta
from typing import Any, Callable

from stock_common.clock import trading_day, utcnow
from stock_common.json_utils import dumps_json
from stock_db.models import SyncJob
from stock_db.repositories.unit_of_work import UnitOfWork
from stock_logger.audit import write_audit

logger = logging.getLogger(__name__)

#: A symbol without this much daily history is not tradeable yet.
MIN_HISTORY_DAYS = 21


def _validate_ohlc_row(row: dict[str, Any]) -> bool:
    """Validate a complete positive OHLC candle and non-negative activity."""
    try:
        values = {
            "open": float(row["open"]),
            "high": float(row["high"]),
            "low": float(row["low"]),
            "close": float(row["close"]),
            "volume": float(row.get("volume", 0) or 0),
            "amount": float(row.get("amount", 0) or 0),
        }
    except (KeyError, TypeError, ValueError):
        return False
    if not all(math.isfinite(value) for value in values.values()):
        return False
    if min(values["open"], values["high"], values["low"], values["close"]) <= 0:
        return False
    if values["high"] < max(values["open"], values["close"]):
        return False
    if values["low"] > min(values["open"], values["close"]):
        return False
    if values["high"] < values["low"]:
        return False
    if values["volume"] < 0 or values["amount"] < 0:
        return False
    return True


def _coerce_trade_date(value: Any) -> date | None:
    """Normalise supported date representations without guessing malformed values."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            return None
    return None


def _normalise_execution_metadata(row: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """Keep only explicit, internally consistent execution metadata.

    Missing or malformed limit data does not invalidate an otherwise valid
    OHLC candle; it makes that session ineligible for simulated fills.
    """
    suspension = row.get("is_suspended")
    if suspension not in (None, True, False):
        suspension = None

    raw_up = row.get("limit_up_price")
    raw_down = row.get("limit_down_price")
    supplied = (
        raw_up is not None
        or raw_down is not None
        or row.get("limit_rule_source") not in (None, "", "unknown")
        or row.get("limit_rule_version") not in (None, "", "unknown")
    )
    source = str(row.get("limit_rule_source", "unknown") or "unknown")
    version = str(row.get("limit_rule_version", "unknown") or "unknown")

    try:
        limit_up = float(raw_up) if raw_up is not None else None
        limit_down = float(raw_down) if raw_down is not None else None
    except (TypeError, ValueError):
        limit_up = limit_down = None

    limits_valid = (
        limit_up is not None
        and limit_down is not None
        and math.isfinite(limit_up)
        and math.isfinite(limit_down)
        and limit_down > 0
        and limit_up > limit_down
        and source != "unknown"
        and version != "unknown"
    )
    if not limits_valid:
        return ({
            "is_suspended": suspension,
            "limit_up_price": None,
            "limit_down_price": None,
            "limit_rule_source": "unknown",
            "limit_rule_version": "unknown",
        }, supplied)

    return ({
        "is_suspended": suspension,
        "limit_up_price": limit_up,
        "limit_down_price": limit_down,
        "limit_rule_source": source,
        "limit_rule_version": version,
    }, False)


class DataSyncService:
    """Runs and tracks market data synchronisation jobs."""

    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow
        self.adapter = self._build_adapter()

    @staticmethod
    def _build_adapter():
        from data_ingest.market_data import AkshareMarketDataAdapter

        return AkshareMarketDataAdapter()

    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------
    def _audit(self, action: str, detail: str) -> None:
        write_audit(self.uow.audit_logs, action=action, detail=detail)

    def _target_symbols(self, symbols: list[str] | None) -> list[str]:
        if symbols:
            return [str(symbol) for symbol in symbols]
        resolved = self.uow.stock_master.active_symbols(limit=200)
        if not resolved:
            raise RuntimeError(
                "证券主数据为空，请先成功同步证券主数据，不能使用默认证券列表代替真实数据。"
            )
        return resolved

    def _run_job(
        self,
        job_type: str,
        params: dict[str, Any],
        runner: Callable[[SyncJob], dict[str, Any]],
    ) -> SyncJob:
        job = SyncJob(
            job_type=job_type,
            status="running",
            params_json=dumps_json(params),
            started_at=utcnow(),
        )
        self.uow.session.add(job)
        self._audit("data.sync.start", f"job_type={job_type}; params={dumps_json(params)}")
        self.uow.commit()
        self.uow.refresh(job)
        job_id = job.id

        try:
            result = runner(job)
            # Daily sync can succeed for most symbols while individual
            # upstream requests fail. Do not report that mixed outcome as a
            # fully successful job.
            job.status = "partial" if result.get("failed_symbols") else "completed"
            job.result_json = dumps_json(result)
            job.finished_at = utcnow()
            self._audit("data.sync.completed", f"job_id={job_id}; job_type={job_type}")
            self.uow.commit()
            self.uow.refresh(job)
            return job
        except Exception as exc:
            logger.exception("Data sync job failed: job_id=%s job_type=%s", job_id, job_type)
            self.uow.rollback()
            job = self.uow.sync_jobs.get(job_id)
            if job is None:
                raise
            job.status = "failed"
            job.error_message = str(exc)
            job.finished_at = utcnow()
            self._audit("data.sync.failed", f"job_id={job_id}; job_type={job_type}; error={exc}")
            self.uow.commit()
            self.uow.refresh(job)
            return job

    # ------------------------------------------------------------------
    # jobs
    # ------------------------------------------------------------------
    def sync_master(self, force_full: bool = False) -> SyncJob:
        def runner(_: SyncJob) -> dict[str, Any]:
            rows = self.adapter.fetch_stock_master()
            written = self.uow.stock_master.upsert(rows)
            checkpoint = self.uow.sync_checkpoints.get_or_create("master", "all")
            checkpoint.checkpoint_value = utcnow().isoformat()
            self.uow.commit()
            return {
                "rows": written,
                "force_full": force_full,
                "provider": self.adapter.provider_name,
                "upstream_provider": self.adapter.upstream_usage.get(
                    "master", self.adapter.provider_name
                ),
            }

        return self._run_job("master", {"force_full": force_full}, runner)

    def sync_calendar(self, start_date: date | None, end_date: date | None) -> SyncJob:
        def runner(_: SyncJob) -> dict[str, Any]:
            end = end_date or trading_day()
            start = start_date or (end - timedelta(days=30))
            rows = self.adapter.fetch_trading_calendar(start, end)
            written = self.uow.trading_calendar.upsert(rows)
            self.uow.commit()
            return {"rows": written, "start_date": start.isoformat(), "end_date": end.isoformat()}

        return self._run_job(
            "calendar",
            {"start_date": start_date, "end_date": end_date},
            runner,
        )

    def sync_daily(
        self,
        symbols: list[str] | None,
        start_date: date | None,
        end_date: date | None,
    ) -> SyncJob:
        def runner(_: SyncJob) -> dict[str, Any]:
            target_symbols = self._target_symbols(symbols)
            end = end_date or trading_day()
            total_rows = 0
            failed: list[str] = []
            upstream_by_symbol: dict[str, str] = {}
            calendar_validation_by_symbol: dict[str, str] = {}

            for symbol in target_symbols:
                checkpoint = self.uow.sync_checkpoints.get_or_create("daily", symbol)
                default_start = end - timedelta(days=7)
                from_checkpoint = (
                    date.fromisoformat(checkpoint.checkpoint_value) + timedelta(days=1)
                    if checkpoint.checkpoint_value
                    else default_start
                )
                start = start_date or from_checkpoint
                if start > end:
                    continue
                try:
                    fetched = self.adapter.fetch_daily_bars(symbol=symbol, start_date=start, end_date=end)
                except Exception as exc:
                    failed.append(symbol)
                    self.uow.data_quality_issues.add(
                        issue_type="daily_sync_failed",
                        symbol=symbol,
                        detail=f"range={start.isoformat()}..{end.isoformat()}; error={exc}",
                    )
                    self.uow.commit()
                    continue

                if not fetched:
                    failed.append(symbol)
                    self.uow.data_quality_issues.add(
                        issue_type="daily_sync_empty",
                        symbol=symbol,
                        detail=f"range={start.isoformat()}..{end.isoformat()}; checkpoint_not_advanced=true",
                    )
                    self.uow.commit()
                    continue

                upstream_provider = self.adapter.upstream_usage.get(
                    "daily", self.adapter.provider_name
                )
                upstream_by_symbol[symbol] = upstream_provider
                # This is local ingestion time, not the provider's historical publication time.
                ingested_at = utcnow()
                rows = []
                invalid_count = 0
                for row in fetched:
                    trade_date = _coerce_trade_date(row.get("trade_date"))
                    if trade_date is None or trade_date < start or trade_date > end:
                        invalid_count += 1
                        self.uow.data_quality_issues.add(
                            issue_type="invalid_trade_date",
                            symbol=symbol,
                            detail=f"range={start.isoformat()}..{end.isoformat()}; value={row.get('trade_date')!r}",
                        )
                        continue
                    if not _validate_ohlc_row(row):
                        invalid_count += 1
                        self.uow.data_quality_issues.add(
                            issue_type="invalid_ohlc",
                            symbol=symbol,
                            detail=f"date={trade_date.isoformat()}",
                        )
                        continue
                    execution_metadata, metadata_unverified = _normalise_execution_metadata(row)
                    if metadata_unverified:
                        self.uow.data_quality_issues.add(
                            issue_type="execution_constraints_unknown",
                            symbol=symbol,
                            detail=f"date={trade_date.isoformat()}; OHLC retained; simulated execution restricted",
                        )
                    rows.append({
                        **row,
                        "trade_date": trade_date,
                        "source_provider": self.adapter.provider_name,
                        "upstream_provider": upstream_provider,
                        # The normal daily endpoints request adjust="" (raw/unadjusted).
                        "adjustment_basis": "raw",
                        "ingested_at": ingested_at,
                        **execution_metadata,
                    })

                # Reject the entire symbol batch when any row is malformed; do not
                # persist a partial history or advance its resumable checkpoint.
                if invalid_count or len(rows) != len(fetched):
                    failed.append(symbol)
                    self.uow.data_quality_issues.add(
                        issue_type="daily_sync_batch_rejected",
                        symbol=symbol,
                        detail=f"invalid_rows={invalid_count}; fetched_rows={len(fetched)}; checkpoint_not_advanced=true",
                    )
                    self.uow.commit()
                    continue

                trade_dates = [row["trade_date"] for row in rows]
                if len(set(trade_dates)) != len(trade_dates):
                    failed.append(symbol)
                    self.uow.data_quality_issues.add(
                        issue_type="daily_sync_duplicate_dates",
                        symbol=symbol,
                        detail=f"range={start.isoformat()}..{end.isoformat()}; checkpoint_not_advanced=true",
                    )
                    self.uow.commit()
                    continue

                expected_open_dates = self.uow.trading_calendar.open_dates_between(start, end)
                calendar_validation_by_symbol[symbol] = (
                    "checked_known_open_dates" if expected_open_dates else "unverified_no_known_open_dates"
                )
                missing_dates = sorted(expected_open_dates - set(trade_dates))
                if missing_dates:
                    calendar_validation_by_symbol[symbol] = "failed_missing_known_open_dates"
                    failed.append(symbol)
                    missing_text = ",".join(item.isoformat() for item in missing_dates[:20])
                    self.uow.data_quality_issues.add(
                        issue_type="daily_sync_history_gap",
                        symbol=symbol,
                        detail=f"missing_open_dates={missing_text}; checkpoint_not_advanced=true",
                    )
                    self.uow.commit()
                    continue

                rows.sort(key=lambda item: item["trade_date"])
                total_rows += self.uow.daily_bars.upsert(rows)
                checkpoint.checkpoint_value = end.isoformat()
                self.uow.commit()

            providers = sorted(set(upstream_by_symbol.values()))
            return {
                "rows": total_rows,
                "symbols": len(target_symbols),
                "failed_symbols": failed,
                "source_provider": self.adapter.provider_name,
                "upstream_provider": providers[0] if len(providers) == 1 else ("mixed" if providers else self.adapter.provider_name),
                "upstream_providers": providers,
                "upstream_by_symbol": upstream_by_symbol,
                "calendar_validation_by_symbol": calendar_validation_by_symbol,
            }

        params = {"symbols": symbols, "start_date": start_date, "end_date": end_date}
        return self._run_job("daily", params, runner)

    def sync_minute(
        self,
        symbols: list[str] | None,
        start_time: datetime | None,
        end_time: datetime | None,
    ) -> SyncJob:
        def runner(_: SyncJob) -> dict[str, Any]:
            target_symbols = self._target_symbols(symbols)
            end = end_time or utcnow().replace(second=0, microsecond=0)
            total_rows = 0
            upstream_by_symbol: dict[str, str] = {}
            for symbol in target_symbols:
                checkpoint = self.uow.sync_checkpoints.get_or_create("minute", symbol)
                default_start = end - timedelta(minutes=30)
                from_checkpoint = (
                    datetime.fromisoformat(checkpoint.checkpoint_value) + timedelta(minutes=1)
                    if checkpoint.checkpoint_value
                    else default_start
                )
                start = start_time or from_checkpoint
                if start > end:
                    continue
                fetched = self.adapter.fetch_minute_bars(
                    symbol=symbol, start_time=start, end_time=end
                )
                upstream_provider = self.adapter.upstream_usage.get(
                    "minute", self.adapter.provider_name
                )
                upstream_by_symbol[symbol] = upstream_provider
                rows = [
                    {
                        **row,
                        "source_provider": self.adapter.provider_name,
                        "upstream_provider": upstream_provider,
                    }
                    for row in fetched
                ]
                total_rows += self.uow.minute_bars.upsert(rows)
                checkpoint.checkpoint_value = end.isoformat()
                self.uow.commit()
            providers = sorted(set(upstream_by_symbol.values()))
            return {
                "rows": total_rows,
                "symbols": len(target_symbols),
                "source_provider": self.adapter.provider_name,
                "upstream_provider": providers[0] if len(providers) == 1 else ("mixed" if providers else self.adapter.provider_name),
                "upstream_providers": providers,
                "upstream_by_symbol": upstream_by_symbol,
            }

        params = {"symbols": symbols, "start_time": start_time, "end_time": end_time}
        return self._run_job("minute", params, runner)

    def sync_realtime(self, symbols: list[str] | None, all_market: bool = False) -> SyncJob:
        """Sync a realtime snapshot.

        With ``all_market`` the whole market snapshot is stored (bounded by
        MARKET_DATA_REALTIME_LIMIT) instead of a fixed symbol list, which is
        what the research pipeline needs to pick its universe by liquidity.
        """
        def runner(_: SyncJob) -> dict[str, Any]:
            if all_market and not symbols:
                target_symbols: list[str] = []
            else:
                target_symbols = self._target_symbols(symbols)
            fetched = self.adapter.fetch_realtime_quotes(target_symbols)
            upstream_provider = self.adapter.upstream_usage.get(
                "realtime", self.adapter.provider_name
            )
            rows = [
                {
                    **row,
                    "source_provider": self.adapter.provider_name,
                    "upstream_provider": upstream_provider,
                }
                for row in fetched
            ]
            written = self.uow.realtime_quotes.upsert(rows)
            checkpoint = self.uow.sync_checkpoints.get_or_create("realtime", "all")
            checkpoint.checkpoint_value = utcnow().isoformat()
            self.uow.commit()
            return {
                "rows": written,
                "symbols": len(target_symbols),
                "scope": "market" if all_market and not symbols else "symbols",
                "source_provider": self.adapter.provider_name,
                "upstream_provider": upstream_provider,
                "upstream_providers": [upstream_provider] if written else [],
            }

        return self._run_job("realtime", {"symbols": symbols, "all_market": all_market}, runner)

    # ------------------------------------------------------------------
    # queries
    # ------------------------------------------------------------------
    def list_jobs(self, limit: int = 50) -> list[SyncJob]:
        return self.uow.sync_jobs.recent(limit=limit)

    def get_job(self, job_id: int) -> SyncJob | None:
        return self.uow.sync_jobs.get(job_id)

    def list_quality_issues(self, limit: int = 100) -> list[Any]:
        return self.uow.data_quality_issues.recent(limit=limit)

    def retry_job(self, job_id: int) -> SyncJob | None:
        old_job = self.get_job(job_id)
        if old_job is None:
            return None
        params = json.loads(old_job.params_json or "{}")
        job_type = old_job.job_type
        if job_type == "master":
            return self.sync_master(force_full=bool(params.get("force_full", False)))
        if job_type == "calendar":
            return self.sync_calendar(
                start_date=date.fromisoformat(params["start_date"]) if params.get("start_date") else None,
                end_date=date.fromisoformat(params["end_date"]) if params.get("end_date") else None,
            )
        if job_type == "daily":
            return self.sync_daily(
                symbols=params.get("symbols"),
                start_date=date.fromisoformat(params["start_date"]) if params.get("start_date") else None,
                end_date=date.fromisoformat(params["end_date"]) if params.get("end_date") else None,
            )
        if job_type == "minute":
            return self.sync_minute(
                symbols=params.get("symbols"),
                start_time=datetime.fromisoformat(params["start_time"]) if params.get("start_time") else None,
                end_time=datetime.fromisoformat(params["end_time"]) if params.get("end_time") else None,
            )
        if job_type == "realtime":
            return self.sync_realtime(symbols=params.get("symbols"))
        raise ValueError(f"Unsupported job_type: {job_type}")
