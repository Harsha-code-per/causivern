import { AppShell } from "./AppShell";

export type LoadingRoute = "reviews" | "providers";

const COPY: Record<LoadingRoute, { title: string; detail: string }> = {
  reviews: {
    title: "Loading incident workspace",
    detail: "Retrieving the latest review packages and evidence.",
  },
  providers: {
    title: "Loading provider settings",
    detail: "Retrieving provider status and quota configuration.",
  },
};

export function WorkspaceLoading({ route }: { route: LoadingRoute }) {
  const copy = COPY[route];
  return (
    <AppShell section={route === "reviews" ? "incidents" : "providers"} skipLabel="Skip to workspace status">
      <main id="main" className="page page-narrow loading-state" tabIndex={-1}>
        <div role="status" aria-live="polite">
          <h1 className="page-title">{copy.title}</h1>
          <p className="prose">{copy.detail}</p>
        </div>
        <div className="loading-skeleton" aria-hidden="true">
          <span className="loading-bar loading-bar-wide" />
          <span className="loading-bar" />
          <span className="loading-bar loading-bar-narrow" />
        </div>
      </main>
    </AppShell>
  );
}
