"use client";

import { useMemo, useState } from "react";
import { useRouter } from "next/navigation";

type OpsResponse = {
  ok: boolean;
  status: number;
  error: string | null;
  data: unknown;
};

type FieldKind = "text" | "number" | "select" | "boolean" | "textarea" | "csv";

type FieldOption = {
  label: string;
  value: string;
};

export type ActionField = {
  name: string;
  label: string;
  kind: FieldKind;
  defaultValue?: string | number | boolean;
  options?: FieldOption[];
  numeric?: boolean;
  placeholder?: string;
  required?: boolean;
  payloadKey?: string;
  includeInPayload?: boolean;
  hidden?: boolean;
};

function setByPath(target: Record<string, unknown>, keyPath: string, value: unknown): void {
  const parts = keyPath.split(".");
  let cursor: Record<string, unknown> = target;
  for (let i = 0; i < parts.length - 1; i += 1) {
    const key = parts[i];
    const current = cursor[key];
    if (!current || typeof current !== "object" || Array.isArray(current)) {
      cursor[key] = {};
    }
    cursor = cursor[key] as Record<string, unknown>;
  }
  cursor[parts[parts.length - 1]] = value;
}

function normalizeValue(field: ActionField, rawValue: string | boolean): unknown {
  if (field.kind === "boolean") return Boolean(rawValue);
  if (field.kind === "number" || field.numeric) {
    if (rawValue === "") return 0;
    const parsed = Number(rawValue);
    return Number.isFinite(parsed) ? parsed : 0;
  }
  if (field.kind === "csv") {
    return String(rawValue)
      .split(",")
      .map((item) => item.trim())
      .filter((item) => item.length > 0);
  }
  return String(rawValue);
}

function interpolatePath(template: string, values: Record<string, string | boolean>): string {
  let path = template;
  for (const [key, value] of Object.entries(values)) {
    path = path.replaceAll(`{${key}}`, encodeURIComponent(String(value)));
  }
  return path;
}

export function ApiActionFieldsForm({
  title,
  path,
  pathTemplate,
  fields,
  method = "POST",
  buttonText = "执行",
  distinctFields,
  refreshAfterSuccess = true
}: {
  title: string;
  path: string;
  pathTemplate?: string;
  fields: ActionField[];
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  buttonText?: string;
  refreshAfterSuccess?: boolean;
  distinctFields?: [string, string];
}) {
  const router = useRouter();
  const [isPending, setIsPending] = useState(false);
  const [result, setResult] = useState<OpsResponse | null>(null);
  const [inputError, setInputError] = useState<string | null>(null);
  const [values, setValues] = useState<Record<string, string | boolean>>(() => {
    const initial: Record<string, string | boolean> = {};
    for (const field of fields) {
      if (field.kind === "boolean") {
        initial[field.name] = Boolean(field.defaultValue ?? false);
      } else {
        initial[field.name] = String(field.defaultValue ?? "");
      }
    }
    return initial;
  });

  const requestPath = useMemo(() => interpolatePath(pathTemplate || path, values), [path, pathTemplate, values]);

  const submit = async () => {
    setInputError(null);

    for (const field of fields) {
      if (!field.required) continue;
      const value = values[field.name];
      if (field.kind === "boolean") continue;
      if (String(value ?? "").trim() === "") {
        setInputError(`字段「${field.label}」为必填项。`);
        return;
      }
    }

    if (distinctFields && values[distinctFields[0]] === values[distinctFields[1]]) {
      setInputError("请选择两个不同的回测任务。");
      return;
    }

    const payload: Record<string, unknown> = {};
    for (const field of fields) {
      if (field.includeInPayload === false) continue;
      const raw = values[field.name];
      const normalized = normalizeValue(field, raw ?? "");
      setByPath(payload, field.payloadKey || field.name, normalized);
    }

    setIsPending(true);
    try {
      const response = await fetch("/api/ops", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ path: requestPath, method, payload })
      });
      const body = (await response.json()) as OpsResponse;
      setResult({ ...body, ok: response.ok && body.ok });
      if (response.ok && body.ok && refreshAfterSuccess) router.refresh();
    } catch {
      setResult({
        ok: false,
        status: 0,
        error: "network_error",
        data: null
      });
    } finally {
      setIsPending(false);
    }
  };

  return (
    <div className="actionPanel">
      <h3>{title}</h3>
      {fields.length > 0 ? (
        <div className="fieldGrid">
          {fields.filter((field) => !field.hidden).map((field) => {
            const value = values[field.name];
            return (
              <label key={field.name} className="formRow">
                <span className="fieldLabel">{field.label}</span>
                {field.kind === "select" ? (
                  <select
                    className="fieldInput"
                    value={String(value ?? "")}
                    onChange={(event) => setValues((prev) => ({ ...prev, [field.name]: event.target.value }))}
                  >
                    {(field.options || []).map((option) => (
                      <option key={option.value} value={option.value}>
                        {option.label}
                      </option>
                    ))}
                  </select>
                ) : null}
                {field.kind === "boolean" ? (
                  <input
                    className="fieldCheckbox"
                    type="checkbox"
                    checked={Boolean(value)}
                    onChange={(event) => setValues((prev) => ({ ...prev, [field.name]: event.target.checked }))}
                  />
                ) : null}
                {field.kind === "textarea" ? (
                  <textarea
                    className="fieldInput"
                    value={String(value ?? "")}
                    rows={4}
                    placeholder={field.placeholder}
                    onChange={(event) => setValues((prev) => ({ ...prev, [field.name]: event.target.value }))}
                  />
                ) : null}
                {["text", "number", "csv"].includes(field.kind) ? (
                  <input
                    className="fieldInput"
                    type={field.kind === "number" ? "number" : "text"}
                    value={String(value ?? "")}
                    placeholder={field.placeholder}
                    onChange={(event) => setValues((prev) => ({ ...prev, [field.name]: event.target.value }))}
                  />
                ) : null}
              </label>
            );
          })}
        </div>
      ) : null}
      {inputError ? <p className="inputError" role="alert">{inputError}</p> : null}
      <button type="button" className="actionButton" onClick={submit} disabled={isPending}>
        {isPending ? "执行中..." : buttonText}
      </button>
      {result ? (
        <p className={result.ok ? "actionFeedback actionFeedbackSuccess" : "actionFeedback actionFeedbackError"} role="status">
          {result.ok
            ? "操作已完成，数据列表将在刷新后更新。"
            : result.status === 409
              ? "当前数据条件不满足。请检查历史行情是否已同步、参数范围是否有效。"
              : result.status === 404
                ? "目标记录不存在或已处理，请刷新列表后重试。"
                : result.status >= 500
                  ? "服务暂不可用，请检查后端连接；详细诊断仅保留在服务端。"
                  : "操作未完成，请核对输入内容后重试。"}
        </p>
      ) : null}
    </div>
  );
}
