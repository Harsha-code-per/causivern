// Pure BYOK provider metadata and validation helpers (safe for client and Node tests).
export const PROVIDERS = [
  "nvidia",
  "amd",
  "groq",
  "gemini",
  "openrouter",
  "compatible",
] as const;

export type ProviderId = (typeof PROVIDERS)[number];

export const PROVIDER_LABEL: Record<ProviderId, string> = {
  nvidia: "NVIDIA NIM",
  amd: "AMD / Fireworks",
  groq: "Groq",
  gemini: "Google Gemini",
  openrouter: "OpenRouter (:free only)",
  compatible: "Approved OpenAI-compatible",
};

export type CredentialMeta = {
  workspace_id: string;
  provider: ProviderId;
  configured: boolean;
  source: "vault" | "env" | null;
  env_var: string | null;
  revision: number;
  updated_at: string | null;
};

export type PoolModelStatus = {
  model: string;
  tier: string;
  enabled: boolean;
  eligible: boolean;
  latency_ms: number | null;
  cooldown_seconds: number;
  last_error: string | null;
};

export type ProviderStatus = {
  provider: ProviderId;
  credential: CredentialMeta;
  configured: boolean;
  free_access_confirmed: boolean;
  external_redacted_data_approved: boolean;
  disabled: boolean;
  cooldown_seconds: number;
  daily_calls: number;
  daily_tokens_reserved: number;
  daily_calls_limit: number | null;
  daily_tokens_limit: number | null;
  calls_per_minute_limit: number | null;
  in_flight: number;
  models: PoolModelStatus[];
};

export type CatalogModel = {
  id: string;
  context_tokens: number | null;
  max_output_tokens: number | null;
  active: boolean | null;
  zero_list_price: boolean | null;
};

const PROVIDER_SET = new Set<string>(PROVIDERS);

export function isValidProvider(value: string): value is ProviderId {
  return PROVIDER_SET.has(value);
}

export function quotaPercent(used: number, limit: number | null): number {
  if (!limit || limit <= 0) return 0;
  return Math.min(100, Math.round((used / limit) * 100));
}

export function formatErrorDetail(data: unknown, fallback: string): string {
  if (data && typeof data === "object") {
    const rec = data as Record<string, unknown>;
    if (typeof rec.detail === "string") return rec.detail;
    if (rec.detail && typeof rec.detail === "object") {
      const inner = (rec.detail as Record<string, unknown>).error;
      if (typeof inner === "string") return inner.replaceAll("_", " ");
    }
  }
  return fallback;
}
