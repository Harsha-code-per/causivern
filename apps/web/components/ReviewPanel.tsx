"use client";

import { useRouter } from "next/navigation";
import { useEffect, useLayoutEffect, useReducer, useRef, useState } from "react";
import type { Completion, Decision, RunState } from "../lib/contracts.generated";
import {
  EMPTY_REVIEW_FORM,
  REVIEW_DECISION_COPY,
  RUN_STATE_LABEL,
  reviewEligibility,
  reviewFormReducer,
} from "../lib/view";

type ReviewPanelProps = {
  mode: "live" | "fixture";
  runId: string;
  revision: number;
  state: RunState;
  completion: Completion;
  hasGuard: boolean;
};

const MAX_FEEDBACK = 4000;

export function ReviewPanel({
  mode,
  runId,
  revision,
  state,
  completion,
  hasGuard,
}: ReviewPanelProps) {
  const [acceptGuard, setAcceptGuard] = useState(false);
  const router = useRouter();
  const [form, dispatch] = useReducer(reviewFormReducer, EMPTY_REVIEW_FORM);
  const triggerRefs = useRef<Record<Decision, HTMLButtonElement | null>>({
    approve: null,
    reject: null,
    request_investigation: null,
  });
  const restoreFocusFor = useRef<Decision | null>(null);
  const shouldRestoreFocus = useRef(false);
  const currentRun = useRef({ runId, revision });
  const confirmRef = useRef<HTMLButtonElement | null>(null);

  const { feedback, pendingDecision, submitting, error, statusMessage, attemptKey, recorded } =
    form;
  const eligibility = reviewEligibility(mode, state, completion, revision);
  const anyAction =
    !recorded &&
    (eligibility.canApprove || eligibility.canReject || eligibility.canRequestMore);

  useEffect(() => {
    if (pendingDecision !== null) {
      confirmRef.current?.focus();
    } else if (shouldRestoreFocus.current) {
      shouldRestoreFocus.current = false;
      const decision = restoreFocusFor.current;
      if (decision) triggerRefs.current[decision]?.focus();
    }
  }, [pendingDecision]);

  useLayoutEffect(() => {
    dispatch({ type: "run_changed", sameRun: currentRun.current.runId === runId });
    setAcceptGuard(false);
    currentRun.current = { runId, revision };
  }, [runId, revision]);

  function beginDecision(decision: Decision) {
    restoreFocusFor.current = decision;
    dispatch({ type: "begin", decision, attemptKey: crypto.randomUUID() });
  }

  function cancelDecision() {
    if (submitting) return;
    shouldRestoreFocus.current = true;
    dispatch({ type: "cancel" });
  }

  async function submitConfirmed() {
    if (!pendingDecision || submitting) return;
    const decision = pendingDecision;
    const key = attemptKey ?? crypto.randomUUID();
    dispatch({ type: "submitting" });
    try {
      const response = await fetch(`/api/runs/${encodeURIComponent(runId)}/review`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          revision,
          idempotency_key: key,
          decision,
          feedback: feedback.trim().length > 0 ? feedback.trim() : null,
          guard_accepted: hasGuard && decision !== "request_investigation" ? acceptGuard : null,
        }),
      });
      const data = (await response.json().catch(() => null)) as
        | { detail?: string; run_id?: string }
        | null;
      if (currentRun.current.runId !== runId || currentRun.current.revision !== revision) return;
      if (!response.ok) {
        dispatch({
          type: "failed",
          message:
            typeof data?.detail === "string"
              ? data.detail
              : `Review submission failed (${response.status}).`,
        });
        return;
      }
      dispatch({ type: "recorded", decision });
      router.refresh();
    } catch {
      if (currentRun.current.runId !== runId || currentRun.current.revision !== revision) return;
      dispatch({
        type: "failed",
        message:
          "Network error while submitting review decision. Retry safely; your request is idempotent.",
      });
    }
  }

  return (
    <section aria-labelledby="review-title" aria-busy={submitting} className="review-panel" onKeyDown={(event) => { if (event.key === "Escape" && pendingDecision && !submitting) { event.preventDefault(); cancelDecision(); } }}>
      <div className="review-head">
        <h2 id="review-title" className="section-title">
          Human review
        </h2>
        <span className={`badge badge-state-${state}`}>
          {RUN_STATE_LABEL[state]} · Rev {revision}
        </span>
      </div>

      <p className="note">
        Approval records a human decision only. Investigated systems remain strictly read-only.
      </p>

      {mode === "live" && (
        <div className="export-row" role="group" aria-label={`Export artifacts for revision ${revision}`}>
          <a
            href={`/api/runs/${encodeURIComponent(runId)}/package.md?revision=${revision}`}
            className="export-link"
          >
            Download Markdown package (rev {revision})
          </a>
          <a
            href={`/api/runs/${encodeURIComponent(runId)}/package.json?revision=${revision}`}
            className="export-link"
          >
            Download JSON package (rev {revision})
          </a>
          <a
            href={`/api/runs/${encodeURIComponent(runId)}/trace?revision=${revision}`}
            className="export-link"
          >
            Download audit trace (rev {revision})
          </a>
        </div>
      )}

      {eligibility.reason && <p className="review-notice">{eligibility.reason}</p>}

      {anyAction && (
        <div className="review-form">
          <label htmlFor="review-feedback" className="field-label">
            Reviewer notes (optional when approving, required otherwise; never paste secrets)
          </label>
          <textarea
            id="review-feedback"
            className="feedback-input"
            rows={3}
            maxLength={MAX_FEEDBACK}
            value={feedback}
            disabled={submitting}
            onChange={(event) =>
              dispatch({ type: "feedback", value: event.target.value })
            }
            placeholder="Summarize rationale, missing checks, or follow-up questions..."
          />
          <p className="char-count">
            {feedback.length} / {MAX_FEEDBACK} characters
          </p>

          {hasGuard && (
            <label className="guard-choice">
              <input
                type="checkbox"
                checked={acceptGuard}
                disabled={submitting || pendingDecision !== null}
                onChange={(event) => setAcceptGuard(event.target.checked)}
              />
              <span>Also accept the guard. You install it yourself.</span>
            </label>
          )}

          {pendingDecision === null ? (
            <div className="review-actions">
              <button
                type="button"
                ref={(node) => {
                  if (node) triggerRefs.current.approve = node;
                }}
                className="btn btn-primary"
                disabled={!eligibility.canApprove || submitting}
                onClick={() => beginDecision("approve")}
              >
                Approve
              </button>
              <button
                type="button"
                ref={(node) => {
                  if (node) triggerRefs.current.request_investigation = node;
                }}
                className="btn btn-secondary"
                disabled={!eligibility.canRequestMore || submitting}
                onClick={() => beginDecision("request_investigation")}
              >
                Request more investigation
              </button>
              <button
                type="button"
                ref={(node) => {
                  if (node) triggerRefs.current.reject = node;
                }}
                className="btn btn-danger"
                disabled={!eligibility.canReject || submitting}
                onClick={() => beginDecision("reject")}
              >
                Reject
              </button>
            </div>
          ) : (
            <div
              className="confirm-box"
              role="group"
              aria-labelledby="confirm-title"
              aria-describedby="confirm-consequence"

            >
              <p id="confirm-title" className="confirm-title">
                Confirm: {REVIEW_DECISION_COPY[pendingDecision].label}
              </p>
              <p id="confirm-consequence" className="confirm-copy">
                {REVIEW_DECISION_COPY[pendingDecision].consequence}
              </p>
              <div className="review-actions">
                <button
                  type="button"
                  ref={confirmRef}
                  className={
                    pendingDecision === "reject" ? "btn btn-danger" : "btn btn-primary"
                  }
                  disabled={submitting}
                  onClick={submitConfirmed}
                >
                  {submitting
                    ? "Submitting..."
                    : REVIEW_DECISION_COPY[pendingDecision].confirmLabel}
                </button>
                <button
                  type="button"
                  className="btn btn-secondary"
                  disabled={submitting}
                  onClick={cancelDecision}
                >
                  Cancel
                </button>
              </div>
            </div>
          )}
        </div>
      )}

      {error && (
        <p role="alert" className="review-error">
          {error}
        </p>
      )}
      <p role="status" aria-live="polite" className="review-status">
        {statusMessage ?? ""}
      </p>
    </section>
  );
}
