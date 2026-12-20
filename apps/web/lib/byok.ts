// Server-only helpers for the BYOK model provider settings surface (#33).
// Never import from client components or persist plaintext API keys anywhere in the browser.
import { NextResponse } from "next/server";
import { apiFetch, getApiConfig } from "./api";
import { PROVIDERS, type ProviderStatus } from "./byok-shared";

export {
  PROVIDERS,
  PROVIDER_LABEL,
  isValidProvider,
  type CatalogModel,
  type CredentialMeta,
  type PoolModelStatus,
  type ProviderId,
  type ProviderStatus,
} from "./byok-shared";

export type SettingsLoadResult =
  | { status: "ready"; mode: "live"; providers: ProviderStatus[] }
  | { status: "offline"; mode: "fixture"; providers: ProviderStatus[]; message: string }
  | { status: "unavailable"; mode: "live"; providers: ProviderStatus[]; message: string };

export function isSameOrigin(request: Request): boolean {
  const origin = request.headers.get("origin");
  if (!origin) return true;
  const host = request.headers.get("host");
  if (!host) return false;
  try {
    const parsedOrigin = new URL(origin);
    const expected = new URL(request.url);
    return (
      parsedOrigin.host === host &&
      parsedOrigin.protocol === expected.protocol
    );
  } catch {
    return false;
  }
}

export function noStoreJson(body: unknown, status: number): NextResponse {
  return NextResponse.json(body, {
    status,
    headers: { "Cache-Control": "no-store" },
  });
}

export async function readBoundedText(
  request: Request,
  limitBytes: number,
): Promise<{ ok: true; text: string } | { ok: false; status: number; detail: string }> {
  const declared = request.headers.get("content-length");
  if (declared !== null) {
    if (!/^[0-9]+$/.test(declared)) {
      return { ok: false, status: 400, detail: "invalid content-length" };
    }
    if (Number(declared) > limitBytes) {
      return { ok: false, status: 413, detail: "request exceeds size limit" };
    }
  }
  const stream = request.body;
  if (!stream) return { ok: true, text: "" };
  const reader = stream.getReader();
  const chunks: Uint8Array[] = [];
  let total = 0;
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      total += value.byteLength;
      if (total > limitBytes) {
        await reader.cancel().catch(() => undefined);
        return { ok: false, status: 413, detail: "request exceeds size limit" };
      }
      chunks.push(value);
    }
  } catch {
    return { ok: false, status: 400, detail: "could not read request body" };
  }
  const merged = new Uint8Array(total);
  let offset = 0;
  for (const chunk of chunks) {
    merged.set(chunk, offset);
    offset += chunk.byteLength;
  }
  return { ok: true, text: new TextDecoder("utf-8").decode(merged) };
}

export function placeholderProviders(): ProviderStatus[] {
  return PROVIDERS.map((provider) => ({
    provider,
    credential: {
      workspace_id: "offline",
      provider,
      configured: false,
      source: null,
      env_var: null,
      revision: 0,
      updated_at: null,
    },
    configured: false,
    free_access_confirmed: false,
    external_redacted_data_approved: false,
    disabled: false,
    cooldown_seconds: 0,
    daily_calls: 0,
    daily_tokens_reserved: 0,
    daily_calls_limit: null,
    daily_tokens_limit: null,
    calls_per_minute_limit: null,
    in_flight: 0,
    models: [],
  }));
}

export async function loadProviderSettings(): Promise<SettingsLoadResult> {
  const config = getApiConfig();
  if (!config) {
    return {
      status: "offline",
      mode: "fixture",
      providers: placeholderProviders(),
      message:
        "Offline mode: set CAUSIVERN_API_URL and CAUSIVERN_API_TOKEN on the server to manage encrypted BYOK provider keys. Nothing entered here is stored in the browser.",
    };
  }
  try {
    const res = await apiFetch(config, "/settings/providers");
    if (res.status === 404 || res.status === 405) {
      return {
        status: "unavailable",
        mode: "live",
        providers: placeholderProviders(),
        message:
          "Connected API does not expose /settings/providers yet. Start the scoped multi-worker API with a ByokSettingsService to enable server-side key management.",
      };
    }
    if (!res.ok) {
      return {
        status: "unavailable",
        mode: "live",
        providers: placeholderProviders(),
        message: `Provider settings could not be loaded (HTTP ${res.status}).`,
      };
    }
    const providers = (await res.json()) as ProviderStatus[];
    return { status: "ready", mode: "live", providers };
  } catch {
    return {
      status: "unavailable",
      mode: "live",
      providers: placeholderProviders(),
      message: "Could not reach the Causivern API to load provider settings.",
    };
  }
}
