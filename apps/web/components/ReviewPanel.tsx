"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import type { Completion, Decision, RunState } from "../lib/contracts.generated";
import { RUN_STATE_LABEL, reviewEligibility } from "../lib/view";

type ReviewPanelProps = {
  mode: "live" | "fixture";
  runId: string;
  revision: number;
  state: RunState;
  completion: Completion;
};

const MAX_FEEDBACK = 4000;

const DECISION_COPY: Record<
  Decision,
  { label: string; confirmLabel: string; consequence: string }
> = {
  approve: {
    label: "Approve diagnosis",
    confirmLabel: "Confirm approval",
    consequence:
      "Records your human approval as a terminal decision. Causivern does not execute any change on investigated systems.",
  },
  reject: {
    label: "Reject diagnosis",
    confirmLabel: "Confirm rejection",
    consequence:
      "Records your rejection as a terminal decision and closes this run without modifying any source system.",
  },
  request_investigation: {
    label: "Request more investigation",
    confirmLabel: "Start new revision",
    consequence:
      "Records your feedback and opens a bounded new investigation revision while preserving this snapshot.",
  },
};

export function ReviewPanel({
  mode,
  runId,
  revision,
  state,
  completion,
}: ReviewPanelProps) {
  const router = useRouter();
  const [feedback, setFeedback] = useState("");
  const [pendingDecision, setPendingDecision] = useState<Decision | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [attemptKey, setAttemptKey] = useState<string | null>(null);

  const eligibility = reviewEligibility(mode, state, completion, revision);
  const anyAction =
    eligibility.canApprove || eligibility.canReject || eligibility.canRequestMore;

  function beginDecision(decision: Decision) {
    setError(null);
    setStatusMessage(null);
    if (decision === "request_investigation" && feedback.trim().length === 0) {
      setError("Add feedback describing what evidence or check is needed next.");
      return;
    }
    setPendingDecision(decision);
    setAttemptKey(crypto.randomUUID());
  }

  async function submitConfirmed() {
    if (!pendingDecision) return;
    const key = attemptKey ?? crypto.randomUUID();
    setSubmitting(true);
    setError(null);
    try {
      const response = await fetch(`/api/runs/${encodeURIComponent(runId)}/review`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          revision,
          idempotency_key: key,
          decision: pendingDecision,
          feedback: feedback.trim().length > 0 ? feedback.trim() : null,
        }),
      });
      const data = (await response.json().catch(() => null)) as
        | { detail?: string; run_id?: string }
        | null;
      if (!response.ok) {
        setError(
          typeof data?.detail === "string"
            ? data.detail
            : `Review submission failed (${response.status}).`,
        );
        return;
      }
      setStatusMessage(
        `Decision recorded: ${DECISION_COPY[pendingDecision].label}. No source systems were modified.`,
      );
      setPendingDecision(null);
      setAttemptKey(null);
      setFeedback("");
      router.refresh();
    } catch {
      setError("Network error while submitting review decision. Retry safely; your request is idempotent.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section aria-labelledby="review-title" className="review-panel">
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
        <p className="export-row">
          <a
            href={`/api/runs/${encodeURIComponent(runId)}/package.md?revision=${revision}`}
            className="export-link"
          >
            Download Markdown package (rev {revision})
          </a>
        </p>
      )}

      {eligibility.reason && <p className="review-notice">{eligibility.reason}</p>}

      {anyAction && (
        <div className="review-form">
          <label htmlFor="review-feedback" className="field-label">
            Reviewer notes (required to request more investigation; never paste secrets)
          </label>
          <textarea
            id="review-feedback"
            className="feedback-input"
            rows={3}
            maxLength={MAX_FEEDBACK}
            value={feedback}
            disabled={submitting}
            onChange={(event) => {
              setFeedback(event.target.value);
              if (pendingDecision) {
                setPendingDecision(null);
                setAttemptKey(null);
              }
              if (error) setError(null);
            }}
            placeholder="Summarize rationale, missing checks, or follow-up questions..."
          />
          <p className="char-count">
            {feedback.length} / {MAX_FEEDBACK} characters
          </p>

          {pendingDecision === null ? (
            <div className="review-actions">
              <button
                type="button"
                className="btn btn-primary"
                disabled={!eligibility.canApprove || submitting}
                onClick={() => beginDecision("approve")}
              >
                Approve
              </button>
              <button
                type="button"
                className="btn btn-secondary"
                disabled={!eligibility.canRequestMore || submitting}
                onClick={() => beginDecision("request_investigation")}
              >
                Request more investigation
              </button>
              <button
                type="button"
                className="btn btn-danger"
                disabled={!eligibility.canReject || submitting}
                onClick={() => beginDecision("reject")}
              >
                Reject
              </button>
            </div>
          ) : (
            <div className="confirm-box" role="group" aria-labelledby="confirm-title">
              <p id="confirm-title" className="confirm-title">
                Confirm: {DECISION_COPY[pendingDecision].label}
              </p>
              <p className="confirm-copy">{DECISION_COPY[pendingDecision].consequence}</p>
              <div className="review-actions">
                <button
                  type="button"
                  className={
                    pendingDecision === "reject" ? "btn btn-danger" : "btn btn-primary"
                  }
                  disabled={submitting}
                  onClick={submitConfirmed}
                >
                  {submitting
                    ? "Submitting..."
                    : DECISION_COPY[pendingDecision].confirmLabel}
                </button>
                <button
                  type="button"
                  className="btn btn-secondary"
                  disabled={submitting}
                  onClick={() => {
                    setPendingDecision(null);
                    setAttemptKey(null);
                  }}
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
      <p aria-live="polite" className="review-status">
        {statusMessage ?? ""}
      </p>
    </section>
  );
}
