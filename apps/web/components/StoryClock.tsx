"use client";

import { useEffect, useRef } from "react";

export type Stop = { time: string; note: string; label: string };

const toMinutes = (time: string) => Number(time.slice(0, 2)) * 60 + Number(time.slice(3));
const toTime = (total: number) =>
  `${String(Math.floor(total / 60)).padStart(2, "0")}:${String(Math.round(total) % 60).padStart(2, "0")}`;

/**
 * The story's clock. It runs backwards as the reader scrolls from the alert to the cause.
 * It repeats what each chapter already says in text, so it is hidden from screen readers.
 */
export function StoryClock({ stops }: { stops: Stop[] }) {
  const root = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const node = root.current;
    const chapters = [...document.querySelectorAll<HTMLElement>("[data-chapter]")];
    if (!node || chapters.length !== stops.length) return;
    const time = node.querySelector<HTMLElement>("[data-time]")!;
    const note = node.querySelector<HTMLElement>("[data-note]")!;
    const marks = [...node.querySelectorAll<HTMLElement>("[data-mark]")];
    const smooth = matchMedia("(prefers-reduced-motion: no-preference)").matches;
    let frame = 0;

    const draw = () => {
      frame = 0;
      const line = innerHeight * 0.6;
      const tops = chapters.map((chapter) => chapter.getBoundingClientRect().top);
      const at = Math.max(0, tops.findLastIndex((top) => top <= line));
      const next = Math.min(at + 1, stops.length - 1);
      const span = tops[next] - tops[at];
      // Hold each stop for half of its chapter, then run to the next one.
      const through = span > 0 ? Math.min(1, Math.max(0, ((line - tops[at]) / span - 0.5) * 2)) : 0;
      const [from, to] = [toMinutes(stops[at].time), toMinutes(stops[next].time)];
      time.textContent = smooth ? toTime(from + (to - from) * through) : stops[at].time;
      note.textContent = stops[at].note;
      node.dataset.at = String(at);
      marks.forEach((mark, i) => mark.toggleAttribute("data-on", i <= at));
    };
    const onScroll = () => {
      frame ||= requestAnimationFrame(draw);
    };
    draw();
    addEventListener("scroll", onScroll, { passive: true });
    addEventListener("resize", onScroll);
    return () => {
      cancelAnimationFrame(frame);
      removeEventListener("scroll", onScroll);
      removeEventListener("resize", onScroll);
    };
  }, [stops]);

  return (
    <div className="clock" ref={root} data-at="0" data-last={stops.length - 1} aria-hidden="true">
      <p className="clock-time" data-time>
        {stops[0].time}
      </p>
      <p className="clock-note" data-note>
        {stops[0].note}
      </p>
      <ol className="line">
        {stops.map((stop, i) => (
          <li key={stop.label} data-mark data-on={i === 0 ? "" : undefined}>
            {stop.label}
          </li>
        ))}
      </ol>
    </div>
  );
}
