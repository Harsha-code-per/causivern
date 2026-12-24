"use client";

import Lenis from "lenis";
import "lenis/dist/lenis.css";
import { useEffect } from "react";

/**
 * Runs before first paint, so nothing flashes before it is hidden. Without JavaScript, with
 * reduced motion, or if the page's scripts never arrive, everything is simply visible.
 */
export const MOTION_SCRIPT = `try{if(matchMedia("(prefers-reduced-motion: no-preference)").matches){var d=document.documentElement.dataset;d.motion="wait";setTimeout(function(){if(d.motion==="wait")delete d.motion},5000)}}catch{}`;

/**
 * The page's one motion engine. The CSS decides what moves; this only reports position.
 * - `data-reveal`: gets `data-in` once it has come on screen.
 * Lenis eases wheel, keyboard and anchor scrolling; the page still scrolls natively, so nothing else changes.
 * - `data-scrub`: gets `--p`, 0 to 1. "pin" measures scroll through a tall section,
 *   and adds `data-started` once that section is pinned. "enter" measures an element's rise from the bottom of the screen.
 */
export function Motion() {
  useEffect(() => {
    const root = document.documentElement;
    if (!root.dataset.motion) return;
    root.dataset.motion = "on";
    const lenis = new Lenis({ autoRaf: true, anchors: true, smoothKeyboard: true });

    const seen = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (!entry.isIntersecting && entry.boundingClientRect.top > 0) continue;
          (entry.target as HTMLElement).dataset.in = "";
          seen.unobserve(entry.target);
        }
      },
      { rootMargin: "0px 0px -18% 0px" },
    );
    document.querySelectorAll("[data-reveal]").forEach((el) => seen.observe(el));

    const scrubbed = [...document.querySelectorAll<HTMLElement>("[data-scrub]")];
    let frame = 0;
    const measure = () => {
      frame = 0;
      // Read every box first, then write, so the browser lays the page out once.
      const at = scrubbed.map((el) => {
        const box = el.getBoundingClientRect();
        return el.dataset.scrub === "pin" ? -box.top / Math.max(1, box.height - innerHeight) : (innerHeight - box.top) / (innerHeight * 0.75);
      });
      scrubbed.forEach((el, i) => {
        el.style.setProperty("--p", Math.min(1, Math.max(0, at[i])).toFixed(4));
        if (el.dataset.scrub === "pin") el.toggleAttribute("data-started", at[i] >= 0);
      });
    };
    const queue = () => {
      frame ||= requestAnimationFrame(measure);
    };
    measure();
    addEventListener("scroll", queue, { passive: true });
    addEventListener("resize", queue);
    return () => {
      lenis.destroy();
      cancelAnimationFrame(frame);
      seen.disconnect();
      removeEventListener("scroll", queue);
      removeEventListener("resize", queue);
    };
  }, []);
  return null;
}
