import type { ReactNode } from "react";

export type ShellSection = "incidents" | "demo" | "proof" | "providers";
export type ConnectionStatus = "live" | "sample" | "unreachable";

const NAV: { section: ShellSection; href: string; label: string }[] = [
  { section: "incidents", href: "/workspace", label: "Incidents" },
  { section: "demo", href: "/demo", label: "Sample demo" },
  { section: "proof", href: "/proof", label: "Proof" },
  { section: "providers", href: "/settings", label: "Providers" },
];

const STATUS_COPY: Record<ConnectionStatus, string> = {
  live: "Live API, read-only sources",
  sample: "Sample data",
  unreachable: "API unreachable",
};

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
    <>
      <a href="#main" className="skip-link">
        {skipLabel}
      </a>
      <header className="app-bar">
        <a href="/" className="brand">
          <BrandMark />
          <span>Causivern</span>
        </a>
        <nav aria-label="Workspace navigation" className="app-nav">
          {NAV.map((item) => (
            <a
              key={item.section}
              href={item.href}
              className="nav-link"
              aria-current={item.section === section ? "page" : undefined}
            >
              {item.label}
            </a>
          ))}
        </nav>
        {status && (
          <p className={`conn conn-${status}`}>
            <span className="conn-dot" aria-hidden="true" />
            {STATUS_COPY[status]}
          </p>
        )}
      </header>
      {children}
    </>
  );
}
