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
    <>
      <a href="#main" className="skip-link">
        Skip to workspace status
      </a>
      <header className="masthead">
        <div className="masthead-brand">
          <p className="product">Causivern</p>
          <nav aria-label="Workspace navigation" className="masthead-nav">
            <a
              href="/"
              className="nav-link"
              aria-current={route === "reviews" ? "page" : undefined}
            >
              Reviews
            </a>
            <a
              href="/settings"
              className="nav-link"
              aria-current={route === "providers" ? "page" : undefined}
            >
              Providers
            </a>
          </nav>
        </div>
        <p className="mode-pill">Loading</p>
      </header>
      <main id="main" className="state loading-state" tabIndex={-1}>
        <div role="status" aria-live="polite">
          <h1>{copy.title}</h1>
          <p>{copy.detail}</p>
        </div>
        <div className="loading-skeleton" aria-hidden="true">
          <span className="loading-bar loading-bar-wide" />
          <span className="loading-bar" />
          <span className="loading-bar loading-bar-narrow" />
        </div>
      </main>
    </>
  );
}
