export default function Loading() {
  return (
    <>
      <a href="#main" className="skip-link">
        Skip to workspace status
      </a>
      <header className="masthead">
        <div className="masthead-brand">
          <p className="product">Causivern</p>
          <nav aria-label="Workspace navigation" className="masthead-nav">
            <a href="/" className="nav-link">
              Reviews
            </a>
            <a href="/settings" className="nav-link">
              Providers
            </a>
          </nav>
        </div>
        <p className="mode-pill">Loading</p>
      </header>
      <main id="main" className="state loading-state" aria-busy="true" tabIndex={-1}>
        <div role="status" aria-live="polite">
          <h1>Loading workspace</h1>
          <p>Retrieving the latest review packages, evidence and provider settings.</p>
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
