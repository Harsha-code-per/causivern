"use client";

import { useEffect, useRef, useState } from "react";
import { BrandMark } from "./AppShell";
import { Icon } from "./glyphs";
import { LiveStatus } from "./LiveStatus";

const LINKS = [
  { href: "/#story", label: "How it works" },
  { href: "/proof", label: "Results" },
  { href: "/demo", label: "Demo" },
];

/** How far up a visitor scrolls before the navbar returns: more than two wheel notches. */
const RETURN_AFTER = 260;

/**
 * The public navbar: the full width of the screen and bare over the hero. Past the hero it
 * leaves while the visitor reads down and comes back, frosted, when they clearly scroll up.
 */
export function SiteNav() {
  const [state, setState] = useState<"bare" | "away" | "back">("bare");
  const menu = useRef<HTMLDivElement>(null);

  useEffect(() => {
    // The furthest point of the current direction. Going down hides the navbar at once; it
    // returns only after RETURN_AFTER px back up, so a nudge while reading leaves it alone.
    let turn = scrollY;
    let shown = true;
    const onScroll = () => {
      if (scrollY < innerHeight * 0.5) {
        shown = true;
        turn = scrollY;
        setState("bare");
        return;
      }
      turn = shown ? Math.min(turn, scrollY) : Math.max(turn, scrollY);
      if (shown ? scrollY - turn > 6 : turn - scrollY > RETURN_AFTER) {
        shown = !shown;
        turn = scrollY;
        setState(shown ? "back" : "away");
      }
    };
    onScroll();
    addEventListener("scroll", onScroll, { passive: true });
    return () => removeEventListener("scroll", onScroll);
  }, []);

  return (
    <header className="site-nav" data-state={state}>
      <a href="/" className="brand" aria-label="Causivern home">
        <BrandMark />
        <span>Causivern</span>
      </a>
      <nav aria-label="Site" className="site-links">
        {LINKS.map((item) => (
          <a key={item.href} href={item.href}>{item.label}</a>
        ))}
      </nav>
      <div className="site-live">
        <LiveStatus />
        <a href="/signin" className="site-signin">Sign in</a>
        <a href="/signup" className="btn btn-sodium site-signup">Sign up</a>
      </div>
      <button type="button" className="site-menu-button" popoverTarget="site-menu" aria-label="Open menu">
        <Icon name="menu" />
      </button>
      {/* A native popover: Escape and focus return come with the browser. */}
      <div id="site-menu" popover="auto" data-lenis-prevent ref={menu} className="site-menu">
        <button type="button" className="site-menu-button" popoverTarget="site-menu" popoverTargetAction="hide" aria-label="Close menu">
          <Icon name="close" />
        </button>
        <nav aria-label="Menu">
          {[...LINKS, { href: "/signin", label: "Sign in" }, { href: "/signup", label: "Sign up" }].map((item) => (
            <a key={item.href} href={item.href} onClick={() => menu.current?.hidePopover()}>{item.label}</a>
          ))}
        </nav>
      </div>
    </header>
  );
}
