"use client";

import { useEffect, useState } from "react";
import { Icon } from "./glyphs";
import { RAIL_KEY } from "./rail";

/**
 * Collapses the sidebar. When collapsed, this button sits on top of the logo and
 * appears in its place on hover and keyboard focus.
 */
export function RailToggle() {
  const [open, setOpen] = useState(true);
  useEffect(() => setOpen(document.documentElement.dataset.rail !== "closed"), []);

  const toggle = () => {
    const next = !open;
    setOpen(next);
    if (next) delete document.documentElement.dataset.rail;
    else document.documentElement.dataset.rail = "closed";
    try {
      localStorage.setItem(RAIL_KEY, next ? "open" : "closed");
    } catch {
      // Private mode: the choice lasts for this page only.
    }
  };

  const label = open ? "Collapse sidebar" : "Expand sidebar";
  return (
    <button type="button" className="rail-toggle" aria-expanded={open} aria-controls="rail-nav" aria-label={label} title={label} onClick={toggle}>
      <Icon name="panel" />
    </button>
  );
}
