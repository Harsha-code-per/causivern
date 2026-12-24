// The landing story: one recorded incident, told backwards from its alert to its cause.
// Headings are written by hand; every record, time and number comes from the recorded run.
// A missing record fails the build instead of showing an invented one.
import type { Evidence } from "./contracts.generated";
import { RECORDED, secondsTaken } from "./recorded.ts";

const run = RECORDED.find((item) => item.name === "api-rate-limit");
if (!run) throw new Error("The landing story needs the api-rate-limit recording.");
const pkg = run.package;
// A record that several searches returned is still one record. Alerts are the signal itself.
const evidence = [
  ...new Map((pkg.evidence ?? []).map((item) => [`${item.component} ${item.observed_at} ${item.sha256}`, item])).values(),
].filter((item) => item.observed_at && item.source !== "alert");

function record(source: Evidence["source"], component: string, text: string): Evidence {
  const found = evidence.find(
    (item) => item.source === source && item.component === component && item.redacted_content.includes(text),
  );
  if (!found) throw new Error(`The recording no longer holds the ${source} record for ${component}.`);
  return found;
}

export const clock = (iso: string) => iso.slice(11, 16);
export const minutesBetween = (from: string, to: string) => Math.round((Date.parse(to) - Date.parse(from)) / 60_000);

const alert = record("execution", "Airflow:dag_carrier_rate_ingest", "freshness");
const quiet = record("metric", "Pub/Sub:carrier-rates-raw", "0.0 msg/s");
const refused = record("log", "carrier-integration-service", "429");
const cause = record("configuration", "carrier-integration-service", "RATE_LIMIT_REQUESTS_PER_MIN");

export const story = {
  pkg,
  events: run.events,
  seconds: Math.round(secondsTaken(run.events)),
  minutes: minutesBetween(cause.observed_at!, alert.observed_at!),
  alert,
  quiet,
  refused,
  cause,
  // What was in front of the engineer, in time order.
  records: evidence.sort((a, b) => a.observed_at!.localeCompare(b.observed_at!)),
};
