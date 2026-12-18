"use client";

import { useRouter } from "next/navigation";
import { useState, useTransition } from "react";

import { runResearchPipeline } from "../../lib/api";
import type { PipelineReport } from "../../lib/types";

const MARKET_STATES = [
  { value: "neutral", label: "中性" },
  { value: "bullish", label: "偏强" },
  { value: "weak", label: "偏弱" },
  { value: "panic", label: "恐慌" }
];

const STEP_ORDER = [
  "master",
  "calendar",
  "realtime",
  "universe",
  "daily",
  "screener",
  "strategies",
  "recommendation"
];

function statusText(value: string): string {
  return ({ completed: "完成", failed: "失败", skipped: "跳过" } as Record<string, string>)[value] ?? value;
}

function stepIcon(value: string): string {
  return ({ completed: "✓", failed: "✕", skipped: "–" } as Record<string, string>)[value] ?? "•";
}

export function ResearchPipelinePanel({ initial }: { initial?: PipelineReport | null }) {
  const router = useRouter();
  const [, startTransition] = useTransition();
  const [report, setReport] = useState<PipelineReport | null>(initial ?? null);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [marketState, setMarketState] = useState("neutral");
  const [universe, setUniverse] = useState("");
  const [topN, setTopN] = useState("20");

  const run = async () => {
    setRunning(true);
    setError(null);
    const symbols = universe
      .split(/[,;\s]+/)
      .map((item) => item.trim())
      .filter(Boolean);
    const result = await runResearchPipeline({
      symbols: symbols.length ? symbols : undefined,
      market_state: marketState,
      llm_enabled: false,
      top_n: Number(topN) || 20
    });
    setRunning(false);
    if (!result.ok || !result.data) {
      setError(result.error ?? "流水线执行失败，请查看后端日志");
      return;
    }
    setReport(result.data);
    startTransition(() => {
      router.refresh();
    });
  };

  const steps = report
    ? STEP_ORDER.map((key) => report.steps.find((item) => item.step === key)).filter(
        (item): item is NonNullable<typeof item> => Boolean(item)
      )
    : [];

  return (
    <section className="card pipelinePanel">
      <div className="pipelineHead">
        <div>
          <span className="eyebrow">ONE CLICK RESEARCH</span>
          <h2>一键研究流水线</h2>
          <p>同步真实行情 → 选定研究域 → 筛选候选 → 评估战法 → 生成推荐</p>
        </div>
        {report && (
          <span className={`dataStatus status-${report.status}`}>
            {report.status === "completed" ? "流水线完成" : report.status === "degraded" ? "部分步骤失败" : "流水线失败"}
          </span>
        )}
      </div>

      <div className="pipelineControls">
        <label>
          <span>市场状态</span>
          <select value={marketState} onChange={(event) => setMarketState(event.target.value)}>
            {MARKET_STATES.map((item) => (
              <option key={item.value} value={item.value}>{item.label}</option>
            ))}
          </select>
        </label>
        <label>
          <span>研究域（留空按成交额自动选取）</span>
          <input
            value={universe}
            onChange={(event) => setUniverse(event.target.value)}
            placeholder="000001,600000,600519"
          />
        </label>
        <label>
          <span>候选数量</span>
          <input
            value={topN}
            onChange={(event) => setTopN(event.target.value)}
            inputMode="numeric"
          />
        </label>
        <button type="button" className="pipelineRunButton" onClick={run} disabled={running}>
          {running ? "流水线执行中…" : "运行研究流水线"}
        </button>
      </div>

      {error ? <p className="pipelineError">执行失败：{error}</p> : null}

      {report ? (
        <div className="pipelineSummary">
          <span>状态 {report.status}</span>
          <span>数据源 {report.provider}</span>
          <span>研究域 {report.universe.length} 只</span>
          <span>完成 {report.completed_steps} 步</span>
          <span>失败 {report.failed_steps} 步</span>
          <span>耗时 {(report.duration_ms / 1000).toFixed(1)} 秒</span>
        </div>
      ) : null}

      {steps.length ? (
        <ol className="pipelineSteps">
          {steps.map((step) => (
            <li key={step.step} className={`pipelineStep step-${step.status}`}>
              <span className="pipelineStepIcon">{stepIcon(step.status)}</span>
              <div className="pipelineStepBody">
                <div className="pipelineStepTitle">
                  <strong>{step.label}</strong>
                  <span>{statusText(step.status)}</span>
                  <em>{step.duration_ms} ms</em>
                </div>
                <p>{step.detail}</p>
              </div>
            </li>
          ))}
        </ol>
      ) : (
        <p className="pipelineEmpty">尚未运行流水线。点击上方按钮即可完成「同步数据 → 战法评估 → 推荐生成」的完整流程。</p>
      )}
    </section>
  );
}
