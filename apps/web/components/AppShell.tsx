import type { ReactNode } from "react";
import { Icon } from "./glyphs";
import { Heartbeat } from "./Heartbeat";
import { LiveStatus } from "./LiveStatus";
import { RailToggle } from "./RailToggle";

export type ShellSection = "incidents" | "demo" | "proof" | "providers";
export type ConnectionStatus = "live" | "sample" | "unreachable";
export type RecentItem = { id: string; href: string; title: string; current: boolean };

const NAV: { section: ShellSection; href: string; label: string }[] = [
  { section: "incidents", href: "/workspace", label: "Your incidents" },
  { section: "demo", href: "/demo", label: "Demo" },
  { section: "proof", href: "/proof", label: "Results" },
];
// Server settings: shown only once the operator is there, so nobody else meets its password.
const OPERATOR_NAV: typeof NAV = [{ section: "providers", href: "/settings", label: "Providers" }];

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
  recent = [],
  skipLabel = "Skip to content",
  children,
}: {
  section: ShellSection;
  status?: ConnectionStatus;
  recent?: RecentItem[];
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
        <div className="rail-body" id="rail-body">
          <nav aria-label="Workspace navigation" className="rail-nav">
            {(section === "providers" ? [...NAV, ...OPERATOR_NAV] : NAV).map((item) => (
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
            {section === "incidents" && status !== "sample" && (
              <form action="/api/signout" method="post">
                <button type="submit" className="nav-link">
                  <Icon name="signout" />
                  <span className="rail-label">Sign out</span>
                  <span className="rail-tip" aria-hidden="true">Sign out</span>
                </button>
              </form>
            )}
          </nav>
          {recent.length > 0 && (
            <nav aria-label="Recent incidents" className="rail-recent">
              <h2>Recent</h2>
              {recent.map((item) => (
                <a key={item.id} href={item.href} aria-current={item.current ? "page" : undefined}>
                  {item.title}
                </a>
              ))}
            </nav>
          )}
        </div>
        <div className="rail-foot">
          {(section === "demo" || section === "proof") && <LiveStatus />}
          {status && <Heartbeat initial={status} />}
        </div>
      </header>
      <div className="console-main">{children}</div>
    </div>
  );
}
