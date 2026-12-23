"use client";

import { useGSAP } from "@gsap/react";
import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import Lenis from "lenis";
import { useEffect } from "react";

gsap.registerPlugin(ScrollTrigger, useGSAP);

// Scroll choreography for the landing page. The server markup is already the complete
// final state; everything here animates *from* an earlier state, so reduced motion, no JS
// and narrow screens all get the full static page. Only transform and opacity move.
const MOTION = "(prefers-reduced-motion: no-preference)";
const WIDE = `${MOTION} and (min-width: 768px)`;

export function LandingMotion() {
  // Smooth scroll, driven by GSAP's ticker so ScrollTrigger and Lenis share one clock.
  useEffect(() => {
    if (!matchMedia(MOTION).matches) return;
    const lenis = new Lenis({ lerp: 0.12 });
    lenis.on("scroll", ScrollTrigger.update);
    const raf = (time: number) => lenis.raf(time * 1000);
    gsap.ticker.add(raf);
    gsap.ticker.lagSmoothing(0);
    return () => {
      gsap.ticker.remove(raf);
      lenis.destroy();
    };
  }, []);

  useGSAP(() => {
    const mm = gsap.matchMedia();

    mm.add(MOTION, () => {
      // Page-load moment: the headline arrives by line, then the feed streams in.
      gsap.from("[data-line]", { yPercent: 60, opacity: 0, duration: 0.9, ease: "power3.out", stagger: 0.12 });
      gsap.from(".feed-row", { y: 14, opacity: 0, duration: 0.5, ease: "power2.out", stagger: 0.06, delay: 0.35 });

      // Showcase: the workspace tilts flat as it scrolls into view.
      gsap.fromTo(
        "[data-tilt]",
        { rotateX: 18, scale: 0.92, opacity: 0.55, transformOrigin: "50% 0%" },
        {
          rotateX: 0,
          scale: 1,
          opacity: 1,
          ease: "none",
          scrollTrigger: { trigger: ".showcase-stage", start: "top 90%", end: "top 25%", scrub: true },
        },
      );

      // Rules light up one at a time as they cross the middle of the screen.
      gsap.utils.toArray<HTMLElement>("[data-rule]").forEach((rule) => {
        gsap.from(rule, {
          opacity: 0.2,
          y: 24,
          ease: "none",
          scrollTrigger: { trigger: rule, start: "top 85%", end: "top 50%", scrub: true },
        });
      });

      // Proof numbers count up once.
      gsap.utils.toArray<HTMLElement>("[data-count]").forEach((el) => {
        const target = Number(el.dataset.count);
        const counter = { value: 0 };
        gsap.to(counter, {
          value: target,
          duration: 1.2,
          ease: "power2.out",
          scrollTrigger: { trigger: el, start: "top 85%", once: true },
          onUpdate: () => {
            el.textContent = String(Math.round(counter.value));
          },
        });
      });
    });

    mm.add(WIDE, () => {
      // Hero: pin the alert storm. Noise falls away, the cited records stay, the verdict lands.
      const storm = gsap.timeline({
        scrollTrigger: { trigger: "[data-storm]", start: "top top", end: "+=110%", pin: true, scrub: 0.6 },
      });
      storm
        .to("[data-row='noise']", { opacity: 0.14, x: () => gsap.utils.random(-28, 28), stagger: 0.02, ease: "none" })
        .from("[data-verdict]", { opacity: 0, y: 48, scale: 0.96, ease: "power2.out" }, ">-0.1");

      // Steps: pin the section and scroll the five panels sideways.
      const track = document.querySelector<HTMLElement>("[data-track]");
      const section = document.querySelector<HTMLElement>("[data-steps]");
      if (!track || !section) return;
      section.classList.add("steps-h");
      const viewport = track.parentElement!;
      const distance = () => {
        const pad = getComputedStyle(viewport);
        const inner = viewport.clientWidth - parseFloat(pad.paddingLeft) - parseFloat(pad.paddingRight);
        return Math.max(0, track.scrollWidth - inner);
      };
      const slide = gsap.to(track, {
        x: () => -distance(),
        ease: "none",
        scrollTrigger: {
          trigger: section,
          start: "top top",
          end: () => `+=${distance()}`,
          pin: true,
          scrub: 0.6,
          invalidateOnRefresh: true,
        },
      });
      // Inside the sideways scroll: rejected hypotheses fade and the causal wire draws.
      gsap.from("[data-wire]", {
        scaleY: 0,
        transformOrigin: "50% 0%",
        ease: "none",
        scrollTrigger: { trigger: "[data-wire]", containerAnimation: slide, start: "left 85%", end: "left 45%", scrub: true },
      });
      gsap.utils.toArray<HTMLElement>("[data-hyp]").forEach((hyp, i) => {
        gsap.from(hyp, {
          opacity: 0,
          x: 24,
          ease: "power2.out",
          scrollTrigger: { trigger: hyp, containerAnimation: slide, start: `left ${80 - i * 6}%`, end: `left ${60 - i * 6}%`, scrub: true },
        });
      });
      return () => section.classList.remove("steps-h");
    });

    return () => mm.revert();
  });

  return null;
}
