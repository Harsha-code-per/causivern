// Quiet status marks used instead of coloured pills.
import type { ReactNode } from "react";
import type { RunState } from "../lib/contracts.generated";
import { RUN_STATE_LABEL } from "../lib/view";

const SEVERITY_BARS: Record<string, number> = { critical: 4, high: 3, medium: 2, low: 1, unknown: 0 };

/** Four signal bars; filled bars show severity. The text stays readable for everyone. */
export function SeverityGlyph({ severity, showLabel = true }: { severity: string; showLabel?: boolean }) {
  const filled = SEVERITY_BARS[severity] ?? 0;
  return (
    <span className={`sev sev-${severity}`}>
      <svg viewBox="0 0 16 12" className="sev-bars" aria-hidden="true" focusable="false">
        {[0, 1, 2, 3].map((i) => (
          <rect key={i} x={i * 4} y={9 - i * 3} width="3" height={3 + i * 3} rx="0.6" className={i < filled ? "on" : "off"} />
        ))}
      </svg>
      {showLabel ? <span>{severity === "unknown" ? "Severity unknown" : `${severity[0].toUpperCase()}${severity.slice(1)}`}</span> : <span className="visually-hidden">Severity {severity}</span>}
    </span>
  );
}

const STATE_TONE: Record<RunState, "warn" | "live" | "fault" | "idle"> = {
  queued: "idle",
  investigating: "warn",
  awaiting_review: "warn",
  approved: "live",
  rejected: "fault",
  superseded: "idle",
  failed: "fault",
};

export function StateDot({ state }: { state: RunState }) {
  return (
    <span className={`dot-label tone-${STATE_TONE[state]}`}>
      <span className="dot" aria-hidden="true" />
      {RUN_STATE_LABEL[state]}
    </span>
  );
}

export function Dot({ tone, children }: { tone: "warn" | "live" | "fault" | "idle"; children: ReactNode }) {
  return (
    <span className={`dot-label tone-${tone}`}>
      <span className="dot" aria-hidden="true" />
      {children}
    </span>
  );
}

const ICONS = {
  incidents: "M3 5h14M3 10h14M3 15h9",
  demo: "M5 3.5v13l11-6.5z",
  proof: "M4 10.5l4 4 8-9",
  providers: "M10 3v3M10 14v3M3 10h3M14 10h3M5.2 5.2l2.1 2.1M12.7 12.7l2.1 2.1M5.2 14.8l2.1-2.1M12.7 7.3l2.1-2.1",
  signout: "M8 4H4v12h4M8 10h9M13.5 6.5L17 10l-3.5 3.5",
  panel: "M3 4.5h14v11H3zM8 4.5v11",
  menu: "M3 7h14M3 13h14",
  close: "M5 5l10 10M15 5L5 15",
  replay: "M4 10a6 6 0 1 0 2-4.5M4 3v3.5h3.5",
} as const;

export function Icon({ name }: { name: keyof typeof ICONS }) {
  return (
    <svg viewBox="0 0 20 20" className="icon" aria-hidden="true" focusable="false">
      <path d={ICONS[name]} fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
