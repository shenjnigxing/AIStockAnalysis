# Schema Overview

The schema lives in `packages/db/stock_db/models.py` and is migrated by
`packages/db/stock_db/migrations.py`. Migrations are ordered and recorded in
the `schema_migrations` table, so `init_db()` is safe to run on every start.

| Group | Tables |
| --- | --- |
| Reference | `stock_master`, `trading_calendar`, `event_feeds` |
| Market data | `daily_bars`, `minute_bars`, `realtime_quotes` |
| Synchronisation | `sync_jobs`, `sync_checkpoints`, `data_quality_issues` |
| Screening | `screener_presets`, `screener_runs`, `screener_candidates` |
| Strategies | `strategy_definitions`, `strategy_param_versions`, `strategy_runs`, `strategy_signals`, `strategy_live_whitelist` |
| Recommendations | `recommendation_runs`, `recommendations`, `recommendation_snapshots` |
| Backtests | `backtest_jobs`, `backtest_reports`, `backtest_trades`, `backtest_equity_curves`, `backtest_compare_records` |
| Simulation | `paper_accounts`, `paper_orders`, `paper_trades`, `paper_positions`, `paper_assets` |
| Live trading | `order_previews`, `live_orders`, `live_trades`, `live_positions`, `live_assets`, `broker_status_logs` |
| Risk | `risk_configs`, `risk_events`, `kill_switch_status` |
| Operations | `notifications`, `replay_records`, `replay_comments`, `system_configs`, `audit_logs`, `schema_migrations` |

## Conventions

- Every timestamp is naive UTC and is written through `stock_common.clock.utcnow`.
- Business days follow the market timezone (Asia/Shanghai), not the machine timezone.
- Market data rows carry `source_provider`. A provider switch never mixes snapshots.
- Money is stored as `Float` for compatibility with SQLite and PostgreSQL alike.
