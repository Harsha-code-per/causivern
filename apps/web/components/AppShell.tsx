import type { ReactNode } from "react";
import { Icon } from "./glyphs";
import { Heartbeat } from "./Heartbeat";
import { RailToggle } from "./RailToggle";

export type ShellSection = "incidents" | "demo" | "proof" | "providers";
export type ConnectionStatus = "live" | "sample" | "unreachable";

const NAV: { section: ShellSection; href: string; label: string }[] = [
  { section: "incidents", href: "/workspace", label: "Incidents" },
  { section: "demo", href: "/demo", label: "Demo" },
  { section: "proof", href: "/proof", label: "Results" },
  { section: "providers", href: "/settings", label: "Providers" },
];

export function BrandMark() {
  // Two routes converging on one node: many signals, one cause.
  return (
    <svg className="brand-mark" viewBox="0 0 28 28" aria-hidden="true" focusable="false">
      <path d="M3 4c6 0 9 4 11 10M3 24c6 0 9-4 11-10M14 14h9" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" />
      <circle cx="24" cy="14" r="3" fill="var(--sodium)" />
    </svg>
  );
}

export function AppShell({
  section,
  status,
  skipLabel = "Skip to content",
  children,
}: {
  section: ShellSection;
  status?: ConnectionStatus;
  skipLabel?: string;
  children: ReactNode;
}) {
  return (
    <div className="console">
      <a href="#main" className="skip-link">
        {skipLabel}
      </a>
      <header className="rail">
        <div className="rail-head">
          <a href="/" className="brand">
            <BrandMark />
            <span className="rail-label">Causivern</span>
          </a>
          <RailToggle />
        </div>
        <nav aria-label="Workspace navigation" className="rail-nav" id="rail-nav">
          {NAV.map((item) => (
            <a
              key={item.section}
              href={item.href}
              className="nav-link"
              aria-current={item.section === section ? "page" : undefined}
            >
              <Icon name={item.section} />
              <span className="rail-label">{item.label}</span>
              <span className="rail-tip" aria-hidden="true">{item.label}</span>
            </a>
          ))}
        </nav>
        {status && (
          <div className="rail-foot">
            <Heartbeat initial={status} />
          </div>
        )}
      </header>
      <div className="console-main">{children}</div>
    </div>
  );
}
