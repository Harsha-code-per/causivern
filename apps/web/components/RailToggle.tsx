"use client";

import { useEffect, useState } from "react";
import { Icon } from "./glyphs";
import { RAIL_KEY, RAIL_WIDE } from "./rail";

/**
 * Collapses the sidebar. When collapsed, this button sits on top of the logo and
 * appears in its place on hover and keyboard focus.
 */
export function RailToggle() {
  const [open, setOpen] = useState(true);
  useEffect(() => setOpen(document.documentElement.dataset.rail !== "closed"), []);

  const show = (next: boolean) => {
    setOpen(next);
    if (next) delete document.documentElement.dataset.rail;
    else document.documentElement.dataset.rail = "closed";
    if (innerWidth < RAIL_WIDE) return; // Opened over the page: not a lasting choice.
    try {
      localStorage.setItem(RAIL_KEY, next ? "open" : "closed");
    } catch {
      // Private mode: the choice lasts for this page only.
    }
  };

  // While it lies over the page, Escape or a click outside puts it away.
  useEffect(() => {
    if (!open) return;
    const away = (event: KeyboardEvent | PointerEvent) => {
      if (innerWidth >= RAIL_WIDE || innerWidth < 640) return;
      const outside = event instanceof KeyboardEvent ? event.key === "Escape" : !(event.target as Element).closest(".rail");
      if (outside) show(false);
    };
    addEventListener("keydown", away);
    addEventListener("pointerdown", away);
    return () => {
      removeEventListener("keydown", away);
      removeEventListener("pointerdown", away);
    };
  }, [open]);

  const label = open ? "Collapse sidebar" : "Expand sidebar";
  return (
    <button type="button" className="rail-toggle" aria-expanded={open} aria-controls="rail-body" aria-label={label} onClick={() => show(!open)}>
      <Icon name="panel" />
      <span className="rail-tip" aria-hidden="true">{label}</span>
    </button>
  );
}
