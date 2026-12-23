"""Reusable failure-class playbooks (#10).

A playbook declares generic signatures that identify evidence of a failure class.
No playbook names an incident, bundle or component. Alerts never count as cause
evidence because they report symptoms. Matching runs on redacted content only.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from causivern_contracts.models import Evidence, FailureClass, SourceKind

EPOCH = datetime(1970, 1, 1, tzinfo=UTC)

# Where a cause most plausibly lives: changes and configuration beat the symptoms
# they produce. Alerts are excluded entirely.
LOCATION_PRIORITY: tuple[SourceKind, ...] = (
    SourceKind.CHANGE,
    SourceKind.CONFIG,
    SourceKind.CODE,
    SourceKind.SOURCE_DATA,
    SourceKind.EXECUTION,
    SourceKind.LOG,
    SourceKind.METRIC,
    SourceKind.INCIDENT,
    SourceKind.METADATA,
)


@dataclass(frozen=True)
class Signature:
    """A generic marker of a failure class.

    `context` must also match the same record. A `corroborating` signature never
    starts a match on its own: it is kept only when a non-corroborating signature
    of the same playbook matched, so ordinary configuration or queries cannot
    become a root cause by themselves.
    """

    kinds: frozenset[SourceKind]
    pattern: re.Pattern[str]
    context: re.Pattern[str] | None = None
    corroborating: bool = False
    # A weak signature often describes a symptom of another class. It is used only
    # when no specific signature of any class matched.
    weak: bool = False

    def matches(self, item: Evidence) -> bool:
        if item.source not in self.kinds:
            return False
        text = item.redacted_content
        if not any(
            not _negated_before(text, hit.start())
            for hit in self.pattern.finditer(text)
        ):
            return False
        return self.context is None or bool(self.context.search(text))


@dataclass(frozen=True)
class SupportQuery:
    """A literal read-only search query for evidence that may support a class.

    Queries never name an incident, bundle or component. Callers send the phrase
    through a read-only search tool with `source=query.source`, which applies the
    permitted source kind before the search result limit; local signature matching
    still decides whether a record supports the class. The default investigation
    reads every permitted record as a baseline, so these reusable queries are
    optional hints for targeted retrieval.
    """

    source: SourceKind
    phrase: str


@dataclass(frozen=True)
class Playbook:
    failure_class: FailureClass
    summary: str
    signatures: tuple[Signature, ...]
    action: str
    change: str
    risks: tuple[str, ...]
    validation: tuple[str, ...]
    rollback: tuple[str, ...]
    evidence_queries: tuple[SupportQuery, ...] = ()
    # What belongs to this class, and what does not. Used to brief a reasoning model.
    guidance: str = ""


def _query(source: SourceKind, phrase: str) -> SupportQuery:
    normalized = " ".join(phrase.strip().split())
    if not normalized:
        raise ValueError("evidence query phrase cannot be empty")
    return SupportQuery(source, normalized)


def _queries(
    sources: Sequence[SourceKind], phrases: Sequence[str]
) -> tuple[SupportQuery, ...]:
    return tuple(_query(source, phrase) for source in sources for phrase in phrases)


def _sig(
    kinds: Sequence[SourceKind],
    pattern: str,
    *,
    context: str | None = None,
    corroborating: bool = False,
    case_sensitive: bool = False,
    weak: bool = False,
) -> Signature:
    flags = 0 if case_sensitive else re.IGNORECASE
    return Signature(
        frozenset(kinds),
        re.compile(pattern, flags),
        re.compile(context, re.IGNORECASE) if context else None,
        corroborating,
        weak,
    )


_LOG = SourceKind.LOG
_EXEC = SourceKind.EXECUTION
_METRIC = SourceKind.METRIC
_CHANGE = SourceKind.CHANGE
_CONFIG = SourceKind.CONFIG
_CODE = SourceKind.CODE
_DATA = SourceKind.SOURCE_DATA

PLAYBOOKS: tuple[Playbook, ...] = (
    Playbook(
        failure_class=FailureClass.PIPELINE,
        guidance="orchestration, scheduling, dependency order, task resources, late or missing upstream files, stuck or skipped runs.",
        summary="A pipeline task failed or was killed",
        signatures=(
            _sig([_LOG, _EXEC], r"OOMKilled|exited 137|out of memory|status FAILED"),
            _sig(
                [_LOG, _EXEC],
                r"sensor(?:Timeout| (?:has )?timed out)|worker (?:lost|died)|heartbeat (?:lost|timed? ?out)|zombie|deadlock detected|missed (?:its )?schedule",
            ),
            _sig(
                [_LOG, _EXEC],
                r"upstream_failed|\btask (?:failed|timed out)|[\"'\s:=]state[\"'\s:=]+failed|dag ?run (?:failed|timed out)",
                weak=True,
            ),
        ),
        evidence_queries=_queries(
            [_LOG, _EXEC],
            ("OOMKilled", "exited 137", "out of memory", "status FAILED"),
        ),
        action="configuration",
        change="Raise the memory limit of {component} or reduce its batch size, then rerun the failed batch",
        risks=("Higher memory cost per run", "Smaller batches run longer"),
        validation=(
            "Rerun the failed batch in staging and confirm a zero exit status",
        ),
        rollback=("Restore the previous memory limit and batch size",),
    ),
    Playbook(
        failure_class=FailureClass.SCHEMA,
        guidance="a producer changed, renamed, removed or retyped a field, table or message contract that a consumer relies on.",
        summary="A response or table schema changed incompatibly",
        signatures=(
            _sig(
                [_CHANGE, _LOG],
                r"removed field|KeyError|schema (?:mismatch|violation|incompatible)|contract (?:violation|failed|broken)",
            ),
            _sig(
                [_CHANGE, _LOG],
                r"has changed type|type mismatch|schema (?:does not match|drift)|does not match (?:table|schema)|unrecognized name|no such (?:field|column)|(?:column|field)\b[^\n]{0,60}\b(?:not found|does not exist|renamed|was removed)|(?:renamed?|dropped?|removed?) (?:the )?(?:column|field)",
            ),
        ),
        evidence_queries=_queries(
            [_CHANGE, _LOG],
            (
                "removed field",
                "KeyError",
                "schema mismatch",
                "schema violation",
                "schema incompatible",
                "contract violation",
                "contract failed",
                "contract broken",
            ),
        ),
        action="code",
        change="Restore or version the removed field in {component}",
        risks=("Consumers may still depend on the removed field",),
        validation=("Run consumer contract tests against the new build",),
        rollback=("Redeploy the previous release",),
    ),
    Playbook(
        failure_class=FailureClass.SQL,
        guidance="query or model logic is wrong: joins, filters, aggregation, deduplication, incremental or partition logic. The code runs but returns wrong rows, or the SQL itself errors.",
        summary="A transformation filter or join changed",
        # A clause alone is ordinary SQL. A change marker in the same record is required.
        signatures=(
            _sig(
                [_CODE],
                r"\b(?:WHERE|JOIN|GROUP BY|HAVING)\b",
                context=r"\b(?:was|previously|formerly|changed from)\b",
                case_sensitive=True,
            ),
            _sig(
                [_CHANGE],
                r"\b(?:join|where|filter|group by|having|dedup(?:e|lication)?|partition by)\b",
                context=r"\b(?:was|previously|dropped|removed|replaced?|refactor(?:ed)?|changed?|instead of)\b",
            ),
            _sig(
                [_LOG],
                r"syntax error[^\n]{0,40}\bat\b|division by zero|ambiguous column|aggregate function|must match at most one source row",
            ),
        ),
        evidence_queries=_queries([_CODE], ("WHERE", "JOIN", "GROUP BY", "HAVING")),
        action="code",
        change="Revert the changed filter or join in the {component} transformation",
        risks=("Reverting may reintroduce the earlier data issue",),
        validation=("Compare output row counts with the prior day after the rerun",),
        rollback=("Restore the previous transformation version",),
    ),
    Playbook(
        failure_class=FailureClass.GCP,
        guidance="a managed Google Cloud service is degraded, out of quota or slots, or its own settings are wrong (BigQuery, Pub/Sub, Dataflow, Composer, GCS).",
        summary="A managed cloud service is unavailable",
        signatures=(
            _sig(
                [_LOG],
                r"ServiceUnavailable|googleapis[^\n]{0,80}\b(?:503|unavailable)\b",
            ),
            _sig(
                [_LOG],
                r"quota exceeded|resourcesExceeded|RESOURCE_EXHAUSTED|backendError|slots? (?:are )?exhausted|exceeded quota",
            ),
            _sig(
                [_CONFIG, _CHANGE],
                r"slot_capacity|max_slots|reservation",
                corroborating=True,
            ),
            _sig(
                [_METRIC],
                r"publish_errors(?:_per_min)?[\"\s:=]+(?:[1-9]\d*|0\.\d*[1-9])",
            ),
        ),
        evidence_queries=(
            *_queries([_LOG], ("ServiceUnavailable", "googleapis")),
            *_queries([_METRIC], ("publish_errors",)),
        ),
        action="wait",
        change="Wait for the cloud service behind {component} to recover, then replay the backlog",
        risks=("Ingestion stays delayed until the service recovers",),
        validation=("Confirm publish errors return to zero before replaying",),
        rollback=("No change is proposed",),
    ),
    Playbook(
        failure_class=FailureClass.IDENTITY,
        guidance="credentials, IAM roles, certificates, secrets, DNS, firewall or network reachability stop one component from reaching another.",
        summary="A credential is expired or denied",
        signatures=(
            _sig([_LOG], r"invalid_grant|PERMISSION_DENIED|token expired"),
            _sig(
                [_LOG],
                r"\b(?:401 Unauthorized|403 Forbidden)\b|access denied|does not have [^\n]{0,80}\b(?:access|permission)|permission denied|certificate has expired|x509:|authentication failed|invalid credentials",
            ),
            _sig(
                [_CHANGE, _CONFIG],
                r"(?:removed?|revoked?|deleted?)[^\n]{0,80}\b(?:roles?/|iam|binding|permission|grant)",
            ),
            _sig([_CONFIG], r"key_expires", corroborating=True),
        ),
        evidence_queries=(
            *_queries([_LOG], ("invalid_grant", "PERMISSION_DENIED", "token expired")),
            *_queries([_CONFIG], ("key_expires",)),
        ),
        action="permission",
        change="Rotate the expired credential used by {component}",
        risks=("Rotation may break other consumers that share the key",),
        validation=("Run a test sync with the new credential",),
        rollback=("Restore the previous credential if the sync still fails",),
    ),
    Playbook(
        failure_class=FailureClass.INFRASTRUCTURE,
        guidance="compute, cluster, container, scaling, storage or deployment configuration changed or ran out (GKE, Kafka, Terraform, Helm), outside managed-service quotas.",
        summary="A timeout in gateway configuration is too strict",
        signatures=(
            _sig([_LOG], r"timed out after"),
            _sig(
                [_LOG],
                r"cpu throttl|\bevicted\b|CrashLoopBackOff|no space left on device|disk pressure|FailedScheduling|insufficient (?:cpu|memory)|liveness probe failed",
            ),
            _sig(
                [_CHANGE],
                r"\b(?:replicas?|resources\.|limits?|requests?|machine_type|node_pool|firewall|subnet)\b[^\n]{0,60}(?:->|=>|\bfrom\b[^\n]{0,30}\bto\b)",
            ),
            _sig([_CONFIG], r"timeout_seconds=\d", corroborating=True),
        ),
        evidence_queries=(
            *_queries([_LOG], ("timed out after",)),
            *_queries([_CONFIG], ("timeout_seconds",)),
        ),
        action="configuration",
        change="Restore the previous timeout setting in {component}",
        risks=("Longer timeouts hold connections open",),
        validation=("Replay failing requests and watch the 502 rate",),
        rollback=("Reapply the current timeout value",),
    ),
    Playbook(
        failure_class=FailureClass.API,
        guidance="an external or internal API, or a library dependency, fails, throttles, times out or changes version.",
        summary="An upstream API is rate limiting requests",
        signatures=(
            _sig([_LOG], r"\b429\b|Too Many Requests"),
            _sig(
                [_LOG],
                r"circuit breaker[^\n]{0,20}\bopen|https?://[^\n]{0,120}\b50[0234]\b|\b50[0234]\b[^\n]{0,40}https?://|max retries exceeded|rate limit(?:ed| exceeded)|ModuleNotFoundError|ImportError",
            ),
            _sig(
                [_METRIC],
                r"http_429(?:_ratio|_count)?[\"\s:=]+(?:count\s+)?(?:[1-9]\d*|0\.\d*[1-9])",
            ),
        ),
        evidence_queries=(
            *_queries([_LOG], ("Too Many Requests", "429")),
            *_queries([_METRIC], ("http_429",)),
        ),
        action="configuration",
        change="Add backoff for calls to {component} and request a higher quota if needed",
        risks=("Enrichment runs slower while backoff is active",),
        validation=("Confirm the 429 ratio returns to baseline",),
        rollback=("Remove the backoff configuration",),
    ),
    Playbook(
        failure_class=FailureClass.DATA_QUALITY,
        guidance="the source delivered bad data: duplicates, nulls, wrong units, late, partial, malformed or out-of-range values. The code and schema did not change.",
        summary="Source data is missing required values",
        signatures=(
            _sig([_DATA], r"\bnull\b|missing values"),
            _sig(
                [_DATA, _LOG],
                r"\bduplicates?\b[^\n]{0,40}\b(?:rows?|records?|keys?|numbers?|ids?|files?)|delivered twice|out of range|malformed (?:row|record|csv|json)|empty file|unexpected value|failed expectation",
            ),
        ),
        evidence_queries=_queries([_DATA], ("null", "missing values")),
        action="data",
        change="Restore the required field in the {component} export or quarantine affected rows",
        risks=("Quarantined rows delay downstream models",),
        validation=("Re-measure the null rate after the next export",),
        rollback=("Restore the previous export version",),
    ),
    Playbook(
        failure_class=FailureClass.APPLICATION,
        guidance="a bug in service or framework code: exceptions, wrong logic, time zones, concurrency, memory leaks, or a framework upgrade that changed behaviour.",
        summary="Application code throws errors after a change",
        signatures=(
            _sig([_LOG], r"TypeError|ReferenceError|NullPointer|cannot read"),
            _sig(
                [_LOG],
                r"\b(?:Value|Attribute|Index|Assertion|Runtime)Error\b|panic:|unhandled exception|IllegalStateException|ConcurrentModification",
            ),
        ),
        evidence_queries=_queries(
            [_LOG], ("TypeError", "ReferenceError", "NullPointer", "cannot read")
        ),
        action="code",
        change="Roll back {component} to the previous release or fix the failing handler",
        risks=("A rollback removes the release's other changes",),
        validation=("Replay failed requests on staging",),
        rollback=("Redeploy the previous release",),
    ),
)

RECOVERY = re.compile(
    r"back to|reclaimed|maintenance window|within threshold|below threshold"
    r"|auto-?resolved|(?:reduced|lower|no) (?:volume|traffic|data) (?:is )?expected|planned (?:backfill|pause|downtime)",
    re.IGNORECASE,
)
# A recovery phrase preceded by one of these (e.g. "not back to baseline") is not recovery.
NEGATION_WORDS = (
    r"\b(?:not|never|no|still|without|isn't|wasn't|aren't|hasn't|haven't)\b"
)
NEGATION = re.compile(NEGATION_WORDS + r"[^.;\n]{0,30}$", re.IGNORECASE)
_NEGATION_WORD = re.compile(NEGATION_WORDS, re.IGNORECASE)
_CLAUSE_END = re.compile(r"[.;!?\n]")
DEPENDENCY_NAME = re.compile(
    r"\b[a-z][a-z0-9]*-(?:db|api|cache|queue|service|gateway)\b"
)


_GENERIC_COMPONENT_WORDS = {
    "api",
    "service",
    "worker",
    "config",
    "configuration",
    "account",
    "job",
    "db",
    "node",
}


def _associated(item: Evidence, primary: Evidence) -> bool:
    if item.component == primary.component:
        return True
    left = (
        set(re.findall(r"[a-z0-9]+", item.component.lower())) - _GENERIC_COMPONENT_WORDS
    )
    right = (
        set(re.findall(r"[a-z0-9]+", primary.component.lower()))
        - _GENERIC_COMPONENT_WORDS
    )
    return bool(
        left & right
        and item.observed_at is not None
        and primary.observed_at is not None
        and timedelta(0)
        <= primary.observed_at - item.observed_at
        <= timedelta(minutes=15)
    )


def matches(
    playbook: Playbook, items: Sequence[Evidence], *, weak: bool = False
) -> tuple[Evidence, ...]:
    primary = {
        item.id
        for item in items
        if any(
            sig.matches(item)
            for sig in playbook.signatures
            if not sig.corroborating and (weak or not sig.weak)
        )
    }
    if not primary:
        return ()
    return tuple(
        item
        for item in items
        if item.id in primary
        or (
            any(sig.corroborating and sig.matches(item) for sig in playbook.signatures)
            and any(
                _associated(item, support) for support in items if support.id in primary
            )
        )
    )


def location_of(items: Sequence[Evidence]) -> str | None:
    """Component of the highest-priority cause-capable item, ties broken by time."""
    candidates = [item for item in items if item.source != SourceKind.ALERT]
    if not candidates:
        return None
    best = min(
        candidates,
        key=lambda item: (
            LOCATION_PRIORITY.index(item.source),
            item.observed_at is None,
            item.observed_at or EPOCH,
            str(item.id),
        ),
    )
    return best.component


def dependency_names(items: Sequence[Evidence]) -> set[str]:
    names: set[str] = set()
    for item in items:
        names.update(DEPENDENCY_NAME.findall(item.redacted_content))
    return names


def is_recovery(item: Evidence) -> bool:
    if item.source == SourceKind.ALERT:
        return False
    text = item.redacted_content
    return any(
        not NEGATION.search(text[max(0, hit.start() - 40) : hit.start()])
        for hit in RECOVERY.finditer(text)
    )


@dataclass(frozen=True)
class Refutation:
    """A literal phrase that contradicts one failure class.

    `phrase` doubles as the read-only search needle. Hits are always re-verified
    locally by `refutes`, so tool-side matching differences cannot cause a rejection.
    """

    kinds: frozenset[SourceKind]
    phrase: str
    pattern: re.Pattern[str]

    def refutes(self, item: Evidence, supporting: Sequence[Evidence]) -> bool:
        if item.source not in self.kinds:
            return False
        # A record that supports the hypothesis cannot also be its refutation.
        if item.locator in {s.locator for s in supporting}:
            return False
        # A contradiction must concern a component the hypothesis is about.
        if not item.component or item.component not in {
            s.component for s in supporting
        }:
            return False
        text = item.redacted_content.lower()
        return any(
            not _negated_before(text, m.start()) for m in self.pattern.finditer(text)
        )


def _negated_before(text: str, start: int) -> bool:
    """True when a negation word appears earlier in the phrase's clause.

    Clauses end at sentence punctuation or a newline. Negation scope is deliberately
    conservative: an ambiguous earlier negation leaves a contradiction unconfirmed
    instead of rejecting a hypothesis, while an unrelated prior sentence does not.
    """
    clause = _CLAUSE_END.split(text[:start])[-1]
    return bool(_NEGATION_WORD.search(clause))


def _ref(kinds: Sequence[SourceKind], phrase: str) -> Refutation:
    phrase = phrase.lower()
    pattern = re.compile(r"(?<![a-z0-9_])" + re.escape(phrase) + r"(?![a-z0-9_])")
    return Refutation(frozenset(kinds), phrase, pattern)


_LOG_EXEC = (SourceKind.LOG, SourceKind.EXECUTION)
_LOG_METRIC = (SourceKind.LOG, SourceKind.METRIC)

REFUTATIONS: dict[FailureClass, tuple[Refutation, ...]] = {
    FailureClass.PIPELINE: (
        _ref(_LOG_EXEC, "status succeeded"),
        _ref(_LOG_EXEC, "exited 0"),
        _ref(_LOG_EXEC, "completed successfully"),
    ),
    FailureClass.SCHEMA: (
        _ref((SourceKind.CHANGE, SourceKind.LOG), "backward compatible"),
        _ref((SourceKind.CHANGE, SourceKind.LOG), "no breaking change"),
    ),
    FailureClass.SQL: (
        _ref((SourceKind.CODE, SourceKind.CHANGE), "query unchanged"),
        _ref((SourceKind.CODE, SourceKind.CHANGE), "filter unchanged"),
    ),
    FailureClass.GCP: (
        _ref(_LOG_METRIC, "service healthy"),
        _ref(_LOG_METRIC, "health check passed"),
    ),
    FailureClass.IDENTITY: (
        _ref((SourceKind.LOG, SourceKind.CONFIG), "token valid"),
        _ref((SourceKind.LOG, SourceKind.CONFIG), "authentication succeeded"),
    ),
    FailureClass.INFRASTRUCTURE: (
        _ref(_LOG_METRIC, "no timeouts"),
        _ref(_LOG_METRIC, "latency normal"),
    ),
    FailureClass.API: (
        _ref(_LOG_METRIC, "no rate limiting"),
        _ref(_LOG_METRIC, "no throttling"),
    ),
    FailureClass.DATA_QUALITY: (
        _ref((SourceKind.SOURCE_DATA, SourceKind.METRIC), "completeness 100%"),
        _ref((SourceKind.SOURCE_DATA, SourceKind.METRIC), "no data gaps"),
    ),
    FailureClass.APPLICATION: (
        _ref(_LOG_METRIC, "no exceptions"),
        _ref(_LOG_METRIC, "no errors"),
    ),
}


def refutations_for(playbook: Playbook) -> tuple[Refutation, ...]:
    return REFUTATIONS.get(playbook.failure_class, ())
