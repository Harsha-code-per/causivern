"use client";

import { useState } from "react";

export type Row = { id: string; time: string; source: string; component: string; text: string };

/** The hero puzzle: real records from one incident. The visitor may guess the cause. */
export function SpotTheCause({
  rows,
  causeId,
  alertId,
  seconds,
  minutes,
}: {
  rows: Row[];
  causeId: string;
  alertId: string;
  seconds: number;
  minutes: number;
}) {
  const [picked, setPicked] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const solved = open || picked === causeId;
  const say = solved
    ? `${open && picked !== causeId ? "It was this one." : "Yes, that one."} It happened ${minutes} minutes before the alert and set off nothing. Causivern traced it in ${seconds} seconds.`
    : picked === alertId
      ? "That is the alert itself. It shows where the problem ended up."
      : picked
        ? "Not that one. Nothing ties it to the alert."
        : "One of these records caused the last one. Which?";

  return (
    <section className="puzzle" aria-labelledby="puzzle-title">
      <h2 id="puzzle-title" className="puzzle-say" role="status">
        {say}
      </h2>
      <ol className="puzzle-rows">
        {rows.map((row) => {
          const state =
            solved && row.id === causeId ? "is-cause" : row.id === alertId ? "is-alert" : picked === row.id ? "is-wrong" : solved ? "is-dim" : "";
          return (
            <li key={row.id}>
              <button type="button" className={`puzzle-row ${state}`} aria-pressed={picked === row.id} onClick={() => setPicked(row.id)}>
                <time>{row.time}</time>
                <span className="puzzle-text">
                  <strong>{row.component}</strong> {row.text}
                </span>
              </button>
            </li>
          );
        })}
      </ol>
      <p className="puzzle-foot">
        {solved ? (
          <a href="#story">Follow it back, stop by stop</a>
        ) : (
          <button type="button" className="link-button" onClick={() => setOpen(true)}>
            Show me the cause
          </button>
        )}
      </p>
    </section>
  );
}
