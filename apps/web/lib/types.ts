export type ApiHealth = {
  status: string;
  app_name?: string;
  environment?: string;
  broker_provider?: string;
  market_data_provider?: string;
  llm_provider?: string;
  auth_enabled?: boolean;
};

export type RecommendationItem = {
  symbol: string;
  name: string;
  final_rank: number;
  recommendation_level: "A" | "B" | "C" | "D";
  total_score: number;
  quant_score: number;
  risk_score: number;
  llm_score_adjustment: number;
  hit_strategies: string[];
  reasons: string[];
  llm_explanation: string;
  counter_arguments: string[];
  risk_tags: string[];
  action_suggestion: string;
  confidence_level: number;
};

export type ScreenerCandidate = {
  symbol: string;
  base_score: number;
  rank_no: number;
};

export type StrategyItem = {
  strategy_key: string;
  strategy_name: string;
  category: string;
  enabled: boolean;
  version: string;
};

export type NotificationItem = {
  id: number;
  source_type: string;
  level: string;
  title: string;
  body: string;
  status: string;
  created_at: string;
};

export type InitStatus = {
  steps: string[];
  done: string[];
  finished: boolean;
  missing?: string[];
};

export type SettingItem = {
  config_key: string;
  config_value: string;
};

export type PaperOrderItem = {
  order_id: number;
  symbol: string;
  side: string;
  status: string;
  price: number;
  quantity: number;
};

export type PaperPositionItem = {
  symbol: string;
  quantity: number;
  avg_price: number;
};

export type PaperAsset = {
  account_id: number;
  cash: number;
  frozen_cash: number;
  market_value: number;
  total_assets: number;
  daily_pnl: number;
  total_pnl: number;
};

export type LiveOrderItem = {
  order_id: number;
  symbol: string;
  side: string;
  price: number;
  quantity: number;
  status: string;
};

export type LivePositionItem = {
  symbol: string;
  quantity: number;
  avg_price: number;
};

export type LiveAssetItem = {
  snapshot_time: string;
  cash: number;
  market_value: number;
  total_assets: number;
};

export type DataJob = {
  job_id: number;
  job_type: string;
  status: string;
  result: Record<string, unknown>;
  error_message: string | null;
};

export type DataQualityIssue = {
  id: number;
  issue_type: string;
  symbol: string;
  detail: string;
  created_at: string;
};

export type BacktestJob = {
  job_id: number;
  name: string;
  status: string;
  type: string;
};

export type BacktestReport = {
  job_id: number;
  metrics: Record<string, unknown>;
};

export type RuntimeHealth = {
  status: "ok" | "degraded";
  degraded_reasons: string[];
  services: Record<string, string>;
  resilience: {
    latest_backup_at: string;
    fresh_backup_within_24h: boolean;
    backup_count: number;
  };
  timestamp: string;
};

export type DrReadiness = {
  score: number;
  status: "ready" | "partial";
  checklist: Record<string, boolean>;
  latest_backup_marker: string;
  timestamp: string;
};

export type LiveGrayConfig = {
  live_gray_mode_enabled: boolean;
  live_gray_max_notional: number;
  live_gray_whitelist: string[];
  live_gray_blocklist: string[];
  live_auto_submit: boolean;
};

export type BrokerCapabilities = {
  provider: string;
  ready: boolean;
  supports: Record<string, boolean>;
  note?: string;
  required_fields?: string[];
};

export type BacktestReportDetail = {
  job_id: number;
  metrics: Record<string, unknown>;
  granularity: {
    daily_returns: Array<{ point_time: string; return: number }>;
    rolling_drawdown: Array<{ point_time: string; drawdown: number }>;
    trade_distribution: {
      buy_count: number;
      sell_count: number;
      avg_trade_notional: number;
    };
  };
};

export type PipelineStep = {
  step: string;
  label: string;
  status: string;
  duration_ms: number;
  detail: string;
  metrics: Record<string, unknown>;
};

export type PipelineReport = {
  status: string;
  provider: string;
  market_state: string;
  universe: string[];
  steps: PipelineStep[];
  duration_ms: number;
  completed_steps: number;
  failed_steps: number;
};

export type PipelineLatest = {
  has_run: boolean;
  count: number;
  items: Array<PipelineReport & { id: number; created_at: string }>;
};


export type ProfileRecommendationItem = {
  symbol: string;
  name: string;
  price: number;
  change_pct: number;
  amount: number;
  score: number;
  confidence: number;
  hit_strategies: Array<{ key: string; name: string; score: number }>;
  reasons: string[];
  risk_tags: string[];
  return_5d: number;
  return_20d: number;
  distance_ma20_pct: number;
  daily_range_10d_pct: number | null;
  average_amount_20d: number | null;
  daily_history: number;
  data_quality: "complete" | "limited";
  rank: number;
};

export type RecommendationProfile = {
  key: string;
  name: string;
  horizon: string;
  risk: string;
  description: string;
  eligibility_note?: string;
  excluded_count?: number;
  exclusion_reasons?: Array<{ reason: string; count: number }>;
  status: "ready" | "empty" | "unavailable";
  candidate_count: number;
  items: ProfileRecommendationItem[];
  strategy_keys?: string[];
  required_data?: string[];
  notice?: string;
};

export type RecommendationProfilesResponse = {
  market_state: string;
  provider: string;
  screener_run_id: number | null;
  candidate_count: number;
  excluded_data_quality_count?: number;
  profiles: RecommendationProfile[];
  notice: string;
};
