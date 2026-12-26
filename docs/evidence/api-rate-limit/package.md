# Approval package for run d304e03d-c4fb-59e4-9dbb-ba1a9d2221ba

## Decision

**Pending human approval.**
Approval records a decision. It never applies the change.

## Summary

- Incident: 5e5c8c09-09d7-52a9-8ed1-890f711241da
- Revision: 1
- Completion: complete
- Outcome: incident
- Failure class: infrastructure_configuration
- Severity: high
- First affected component: carrier\-integration\-service
- Classification evidence: [40c831ee-9d9e-5c73-b933-724f4cad7b01](#evidence-40c831ee-9d9e-5c73-b933-724f4cad7b01)
- Rationale: Airflow task test\_fct\_shipment\_quotes\_freshness failed because logistics\_analytics\.fct\_shipment\_quotes data freshness threshold of 120 minutes was violated due to an upstream rate limit configuration change on carrier\-integration\-service\. Severity high is estimated from the cited records because no business impact was declared
- Business impact: Data freshness threshold violated for logistics\_analytics\.fct\_shipment\_quotes because carrier rate ingestion stopped \(read from the alert\, not declared\)
- Root cause location: carrier\-integration\-service
- Confidence: 0.75

## Diagnosis

- Symptom: Airflow task test\_fct\_shipment\_quotes\_freshness in DAG dag\_carrier\_rate\_ingest failed\: Data freshness threshold \(120m\) violated for logistics\_analytics\.fct\_shipment\_quotes\. ([05c3b16e-cc0e-5570-ae9a-c34d5201672d](#evidence-05c3b16e-cc0e-5570-ae9a-c34d5201672d), [b086b945-1805-58e3-ba21-3c7f75062b42](#evidence-b086b945-1805-58e3-ba21-3c7f75062b42))
- Root cause: The RATE\_LIMIT\_REQUESTS\_PER\_MIN and API\_TIER\_KEY configurations for carrier\-integration\-service were lowered\, causing requests to be rejected with a 429 status code and stopping Pub\/Sub message ingestion\.
- Confidence rationale: Configuration change directly correlates with the partner API rate limit error response \(429\)\, resulting in zero Pub\/Sub message throughput and subsequent freshness test failure\. Verified against 4 quoted record\(s\)\: signatures also matched api\_dependency\.
- Root cause evidence: [40c831ee-9d9e-5c73-b933-724f4cad7b01](#evidence-40c831ee-9d9e-5c73-b933-724f4cad7b01)
- Causal claim: The carrier\-integration\-service configuration was updated to reduce the rate limit to 60 requests per minute\. ([40c831ee-9d9e-5c73-b933-724f4cad7b01](#evidence-40c831ee-9d9e-5c73-b933-724f4cad7b01))
- Causal claim: Batch payload dispatch failed with a 429 response code due to exceeding the rate limit\. ([b529fff7-53a3-5ac2-8b69-62fa6b32bf57](#evidence-b529fff7-53a3-5ac2-8b69-62fa6b32bf57))
- Causal claim: Pub\/Sub topic carrier\-rates\-raw message throughput dropped to 0 msg\/s\. ([9b54299d-e54f-5cf8-a2bb-0a7080c49232](#evidence-9b54299d-e54f-5cf8-a2bb-0a7080c49232))
- Causal claim: Airflow task test\_fct\_shipment\_quotes\_freshness failed due to data freshness threshold violation\. ([b086b945-1805-58e3-ba21-3c7f75062b42](#evidence-b086b945-1805-58e3-ba21-3c7f75062b42))
- Causal link 464d9569-d0ee-5943-8afa-1036f24c9762 → 515c3879-9d86-5275-9eed-e86a83e7802c: [40c831ee-9d9e-5c73-b933-724f4cad7b01](#evidence-40c831ee-9d9e-5c73-b933-724f4cad7b01)
- Causal link 515c3879-9d86-5275-9eed-e86a83e7802c → 8b3401a3-8fff-54c4-b155-8d9751be6f44: [40c831ee-9d9e-5c73-b933-724f4cad7b01](#evidence-40c831ee-9d9e-5c73-b933-724f4cad7b01), [b529fff7-53a3-5ac2-8b69-62fa6b32bf57](#evidence-b529fff7-53a3-5ac2-8b69-62fa6b32bf57)
- Causal link 8b3401a3-8fff-54c4-b155-8d9751be6f44 → b8a74f25-55fe-53ba-880b-1391ffdb8208: [b529fff7-53a3-5ac2-8b69-62fa6b32bf57](#evidence-b529fff7-53a3-5ac2-8b69-62fa6b32bf57), [9b54299d-e54f-5cf8-a2bb-0a7080c49232](#evidence-9b54299d-e54f-5cf8-a2bb-0a7080c49232)
- Causal link b8a74f25-55fe-53ba-880b-1391ffdb8208 → db028cf5-2fa9-55a1-87b5-12a2d22c58a7: [9b54299d-e54f-5cf8-a2bb-0a7080c49232](#evidence-9b54299d-e54f-5cf8-a2bb-0a7080c49232), [b086b945-1805-58e3-ba21-3c7f75062b42](#evidence-b086b945-1805-58e3-ba21-3c7f75062b42)
- Causal link db028cf5-2fa9-55a1-87b5-12a2d22c58a7 → d465450c-33a7-5fef-a689-ad1a8f56ca3c: [b086b945-1805-58e3-ba21-3c7f75062b42](#evidence-b086b945-1805-58e3-ba21-3c7f75062b42), [05c3b16e-cc0e-5570-ae9a-c34d5201672d](#evidence-05c3b16e-cc0e-5570-ae9a-c34d5201672d)

## Dependency radius
- Origin: carrier\-integration\-service
- Upstream: None recorded
- Downstream: None recorded
- Evidence: None recorded
- No declared dependency edges connect to carrier\-integration\-service\; additional dependencies may exist
- 1 dependency link was read from the records\, not declared

## Hypotheses
- The carrier integration service exceeded the partner API rate limit after the config change\, preventing data from being fetched and published to Pub\/Sub\. (supported)
  - Supporting: [40c831ee-9d9e-5c73-b933-724f4cad7b01](#evidence-40c831ee-9d9e-5c73-b933-724f4cad7b01), [b529fff7-53a3-5ac2-8b69-62fa6b32bf57](#evidence-b529fff7-53a3-5ac2-8b69-62fa6b32bf57)
  - Refuting: None recorded
- The Dataflow job did not read any messages from the Pub\/Sub subscription due to upstream data loss\, causing the staging table to be empty\. (supported)
  - Supporting: [0cb0b3a1-dc2c-5764-a0a9-8ec9140f8f40](#evidence-0cb0b3a1-dc2c-5764-a0a9-8ec9140f8f40)
  - Refuting: None recorded
- The Pub\/Sub topic had zero message throughput\, indicating a possible misconfiguration or quota issue that stopped data ingestion\. (rejected)
  - Supporting: None recorded
  - Refuting: [9b54299d-e54f-5cf8-a2bb-0a7080c49232](#evidence-9b54299d-e54f-5cf8-a2bb-0a7080c49232), [b529fff7-53a3-5ac2-8b69-62fa6b32bf57](#evidence-b529fff7-53a3-5ac2-8b69-62fa6b32bf57)
- The freshness test failed due to a misconfigured threshold or scheduling delay\, not an actual data issue\. (rejected)
  - Supporting: None recorded
  - Refuting: [9b54299d-e54f-5cf8-a2bb-0a7080c49232](#evidence-9b54299d-e54f-5cf8-a2bb-0a7080c49232), [b086b945-1805-58e3-ba21-3c7f75062b42](#evidence-b086b945-1805-58e3-ba21-3c7f75062b42)

## Recommendations

### configuration at ConfigMap\/carrier\-integration\-config

Restore the RATE\_LIMIT\_REQUESTS\_PER\_MIN and API\_TIER\_KEY configurations in ConfigMap carrier\-integration\-config to their previous working values\.

**Why this change:** Restoring the previous rate limit and API tier key immediately removes the cause of the 429 rate limit errors\, allowing batch payload dispatches to resume and fixing message ingestion\.

Proposed patch (not applied):

```diff
--- ConfigMap/carrier-integration-config (applied 2026-12-20T07:12:00Z)
+++ ConfigMap/carrier-integration-config (active)
@@ -8,4 +8,4 @@
   TARGET_ENDPOINT: "https://api.apex-logistics-partner.net/v2/rates"
- RATE_LIMIT_REQUESTS_PER_MIN: "60"
+ RATE_LIMIT_REQUESTS_PER_MIN: "5000"
- API_TIER_KEY: "prod_tier_standard"
+ API_TIER_KEY: "prod_tier_enterprise"
```

Patch check: Matches the retrieved records
- All 3 removed\/context line\(s\) matched retrieved records\.

- Evidence: [40c831ee-9d9e-5c73-b933-724f4cad7b01](#evidence-40c831ee-9d9e-5c73-b933-724f4cad7b01)
- Impacted components: carrier\-integration\-service\, Airflow\:dag\_carrier\_rate\_ingest

Risks:
- Potential increase in API call volume to the external partner endpoint if traffic spikes unexpectedly\.
- Potential billing impact if the partner charges more for enterprise tier usage\.

Validation:
- Check carrier\-integration\-service logs for absence of HTTP 429 errors\. Expected\: no 429 errors from api\.apex\-logistics\-partner\.net\.
- Verify Pub\/Sub topic carrier\-rates\-raw message throughput\. Expected\: message throughput returns to baseline \(\~74\.2 msg\/s\)\.
- Run Airflow task test\_fct\_shipment\_quotes\_freshness\. Expected\: task succeeds without data freshness violations\.

Rollback:
- Reapply the lowered configuration \(RATE\_LIMIT\_REQUESTS\_PER\_MIN\: \"60\" and API\_TIER\_KEY\: \"prod\_tier\_standard\"\) to ConfigMap\/carrier\-integration\-config if necessary\.


## Guard against a repeat

**Prevent setting RATE\_LIMIT\_REQUESTS\_PER\_MIN below the minimum operational limit of 5000.** Proposed only. Nothing was installed.

- Watches: ConfigMap\/carrier\-integration\-config
- Setting or field: RATE\_LIMIT\_REQUESTS\_PER\_MIN
- Must be at least: 5000

Proven on this incident's own records ([40c831ee-9d9e-5c73-b933-724f4cad7b01](#evidence-40c831ee-9d9e-5c73-b933-724f4cad7b01)):
- Version before the change: lets it through
- Version that failed: stops it
- Proposed fix: lets it through

It would have stopped this incident 93 minutes before the first alert.

## Timeline
- 2026-12-20T06:40:00+00:00 · dbt\-runner · change record from dbt\-runner ([fed20089-f7bf-5b79-9ee5-46b73d6d99d2](#evidence-fed20089-f7bf-5b79-9ee5-46b73d6d99d2))
- 2026-12-20T07:12:00+00:00 · carrier\-integration\-service · configuration record from carrier\-integration\-service ([40c831ee-9d9e-5c73-b933-724f4cad7b01](#evidence-40c831ee-9d9e-5c73-b933-724f4cad7b01))
- 2026-12-20T07:50:11+00:00 · kafka\-prod\-core · log record from kafka\-prod\-core ([2fdca94d-6bf4-5d96-b501-2ed53206f141](#evidence-2fdca94d-6bf4-5d96-b501-2ed53206f141))
- 2026-12-20T08:04:12+00:00 · carrier\-integration\-service · log record from carrier\-integration\-service ([b529fff7-53a3-5ac2-8b69-62fa6b32bf57](#evidence-b529fff7-53a3-5ac2-8b69-62fa6b32bf57))
- 2026-12-20T08:15:00+00:00 · Pub\/Sub\:carrier\-rates\-raw · metric record from Pub\/Sub\:carrier\-rates\-raw ([9b54299d-e54f-5cf8-a2bb-0a7080c49232](#evidence-9b54299d-e54f-5cf8-a2bb-0a7080c49232))
- 2026-12-20T08:30:15+00:00 · Airflow\:dag\_inventory\_snapshot · execution record from Airflow\:dag\_inventory\_snapshot ([fb488564-ce95-500d-86f6-72b1f154e74b](#evidence-fb488564-ce95-500d-86f6-72b1f154e74b))
- 2026-12-20T08:35:00+00:00 · Dataflow\:stream\-carrier\-rates\-to\-bq · log record from Dataflow\:stream\-carrier\-rates\-to\-bq ([0cb0b3a1-dc2c-5764-a0a9-8ec9140f8f40](#evidence-0cb0b3a1-dc2c-5764-a0a9-8ec9140f8f40))
- 2026-12-20T08:40:00+00:00 · BigQuery\:logistics\_analytics · metric record from BigQuery\:logistics\_analytics ([1b90d5e9-13d0-58af-b123-4d843b0cd78c](#evidence-1b90d5e9-13d0-58af-b123-4d843b0cd78c))
- 2026-12-20T08:42:10+00:00 · Airflow\:dag\_carrier\_rate\_ingest · execution record from Airflow\:dag\_carrier\_rate\_ingest ([05c3b16e-cc0e-5570-ae9a-c34d5201672d](#evidence-05c3b16e-cc0e-5570-ae9a-c34d5201672d))
- 2026-12-20T08:45:00+00:00 · Airflow\:dag\_carrier\_rate\_ingest · execution record from Airflow\:dag\_carrier\_rate\_ingest ([b086b945-1805-58e3-ba21-3c7f75062b42](#evidence-b086b945-1805-58e3-ba21-3c7f75062b42))

## Dependencies
- Dataflow\:stream\-carrier\-rates\-to\-bq depends\_on Pub\/Sub\:carrier\-rates\-raw ([0cb0b3a1-dc2c-5764-a0a9-8ec9140f8f40](#evidence-0cb0b3a1-dc2c-5764-a0a9-8ec9140f8f40))

## Tool events
- 2f9798b6-f8ef-5080-927f-e3bf64d07406 · list\_records · success · [fed20089-f7bf-5b79-9ee5-46b73d6d99d2](#evidence-fed20089-f7bf-5b79-9ee5-46b73d6d99d2), [40c831ee-9d9e-5c73-b933-724f4cad7b01](#evidence-40c831ee-9d9e-5c73-b933-724f4cad7b01), [2fdca94d-6bf4-5d96-b501-2ed53206f141](#evidence-2fdca94d-6bf4-5d96-b501-2ed53206f141), [b529fff7-53a3-5ac2-8b69-62fa6b32bf57](#evidence-b529fff7-53a3-5ac2-8b69-62fa6b32bf57), [9b54299d-e54f-5cf8-a2bb-0a7080c49232](#evidence-9b54299d-e54f-5cf8-a2bb-0a7080c49232), [fb488564-ce95-500d-86f6-72b1f154e74b](#evidence-fb488564-ce95-500d-86f6-72b1f154e74b), [0cb0b3a1-dc2c-5764-a0a9-8ec9140f8f40](#evidence-0cb0b3a1-dc2c-5764-a0a9-8ec9140f8f40), [1b90d5e9-13d0-58af-b123-4d843b0cd78c](#evidence-1b90d5e9-13d0-58af-b123-4d843b0cd78c), [05c3b16e-cc0e-5570-ae9a-c34d5201672d](#evidence-05c3b16e-cc0e-5570-ae9a-c34d5201672d), [b086b945-1805-58e3-ba21-3c7f75062b42](#evidence-b086b945-1805-58e3-ba21-3c7f75062b42)
- aa85f6f7-c789-5c7d-b56c-509413ae13f8 · search · success · None recorded
- 295a8ac1-6001-51ab-874f-3b49e9e79e8a · search · success · None recorded
- cde062e2-fa81-52c1-bb24-60965bcf9900 · search · success · [db034173-c6d7-517c-b7b5-a36c60be276b](#evidence-db034173-c6d7-517c-b7b5-a36c60be276b)
- 6dd27fdb-5967-5a64-b6b2-7664c91c888c · search · success · [8ed21301-8db1-522f-bbf7-202aa9b96ab6](#evidence-8ed21301-8db1-522f-bbf7-202aa9b96ab6)
- 30e5b301-409e-5043-b93e-8c3405f5598b · search · success · [4952a833-a5ad-5c24-a107-18ae931591b1](#evidence-4952a833-a5ad-5c24-a107-18ae931591b1)
- fefe82bd-e367-5dd6-9edb-e5127070168a · search · success · [4e35a224-cbf4-5c90-8b95-701df57f4185](#evidence-4e35a224-cbf4-5c90-8b95-701df57f4185)
- 6662c0a2-ab36-5f1e-96df-64f8d9c9842e · search · success · [f0accf30-2db1-5893-8660-798d5ab9860a](#evidence-f0accf30-2db1-5893-8660-798d5ab9860a)
## Missing evidence

None recorded.

## Evidence index

### Evidence fed20089-f7bf-5b79-9ee5-46b73d6d99d2
- change · dbt\-runner · digest f0349979ca8ccf7eea00d22bb7533c49ff5f2d2151901678309b37eef41c7cb9
- Content: Helm release upgrade\: chart \'dbt\-runner\-service\' updated from version 1\.8\.0 to 1\.8\.1 by deployer\-bot in namespace \'data\-platform\'\.
### Evidence 40c831ee-9d9e-5c73-b933-724f4cad7b01
- configuration · carrier\-integration\-service · digest 4f574546f62d2141084f733a54a5bebad677b55b293c4b9208b1983a0133548e
- Content: \-\-\- ConfigMap\/carrier\-integration\-config \(active\) \+\+\+ ConfigMap\/carrier\-integration\-config \(applied 2026\-12\-20T07\:12\:00Z\) \@\@ \-8\,4 \+8\,4 \@\@ TARGET\_ENDPOINT\: \"https\:​\/\/api\.apex\-logistics\-partner\.net\/v2\/rates\" \- RATE\_LIMIT\_REQUESTS\_PER\_MIN\: \"5000\" \+ RATE\_LIMIT\_REQUESTS\_PER\_MIN\: \"60\" \- API\_TIER\_KEY\: \"prod\_tier\_enterprise\" \+ API\_TIER\_KEY\: \"prod\_tier\_standard\"
### Evidence 2fdca94d-6bf4-5d96-b501-2ed53206f141
- log · kafka\-prod\-core · digest 75147c0156e83d81c77f2af167fa22f6ef65d59850fd285a5c6db74c395ce030
- Content: \[2026\-12\-20 07\:50\:11\,102\] INFO \[KafkaServer id\=2\] Partition \[shipment\-events\, 4\] leader changed to broker 2\. Sync state verified complete\.
### Evidence b529fff7-53a3-5ac2-8b69-62fa6b32bf57
- log · carrier\-integration\-service · digest 1a2593602b1f1adeeaabc0387711e51fac93c93ae6486365fb6b456b5f4c4b2f
- Content: 2026\-12\-20T08\:04\:12\.891Z \[ERROR\] com\.apex\.partner\.ClientAdapter\: Batch payload dispatch failed to https\:​\/\/api\.apex\-logistics\-partner\.net\/v2\/rates\. Response code\: 429\, Body\: \{\"code\"\: \"REQUEST\_LIMIT\_EXCEEDED\"\, \"message\"\: \"API key prod\_tier\_standard exceeded max rate of 60 requests per minute\.\"\}
### Evidence 9b54299d-e54f-5cf8-a2bb-0a7080c49232
- metric · Pub\/Sub\:carrier\-rates\-raw · digest 7e8d604c716fd95564990d229e59f5d34ac24608c94ddddcd4266d846f1958ef
- Content: pubsub\.googleapis\.com\/topic\/send\_message\_count \{topic\_id\: \"carrier\-rates\-raw\"\}\: 0\.0 msg\/s \(previous 1h average\: 74\.2 msg\/s\)\.
### Evidence fb488564-ce95-500d-86f6-72b1f154e74b
- execution · Airflow\:dag\_inventory\_snapshot · digest 02a44ef74d175ccdab0fbdfa568785582a6db1ccb46ac6ad211ea10e3c828b29
- Content: DagRun id\=\'manual\_\_2026\-12\-20T08\:30\:00Z\'\, task\_id\=\'sync\_warehouse\_stock\' execution state changed to SUCCESS\. Duration\: 14\.2s\.
### Evidence 0cb0b3a1-dc2c-5764-a0a9-8ec9140f8f40
- log · Dataflow\:stream\-carrier\-rates\-to\-bq · digest a8562d348ce1eeab5fa997726533d9a50f557f42a3fb084174b3a69013276004
- Content: 2026\-12\-20T08\:35\:00\.004Z \[WARN\] org\.apache\.beam\.sdk\.io\.gcp\.pubsub\.PubsubIO\: No messages read from subscription projects\/logistics\-prod\/subscriptions\/carrier\-rates\-raw\-sub during 30\-minute processing window\.
### Evidence 1b90d5e9-13d0-58af-b123-4d843b0cd78c
- metric · BigQuery\:logistics\_analytics · digest b28282d5a5f3686846bb60bef84793160ce578545d2bba12ef95545b0a75f047
- Content: bigquery\.googleapis\.com\/query\/scanned\_bytes \{dataset\_id\: \"logistics\_analytics\"\, table\_id\: \"dim\_warehouses\"\}\: total\_bytes\_scanned\_count\=4521000\, avg\_query\_duration\_ms\=118\.
### Evidence 05c3b16e-cc0e-5570-ae9a-c34d5201672d
- execution · Airflow\:dag\_carrier\_rate\_ingest · digest 3dcf9b7a8ec34d8f682795172c0185e7372345da5fc1f664de1bbfa4a26e6acd
- Content: Executing task \'run\_dbt\_staging\' in DAG \'dag\_carrier\_rate\_ingest\'\. Command\: \'dbt run \-\-select stg\_carrier\_rates\'\. Output\: OK created sql table model staging\.stg\_carrier\_rates \.\.\. \[CREATE TABLE \(0\.0 rows affected\) in 2\.1s\]\.
### Evidence b086b945-1805-58e3-ba21-3c7f75062b42
- execution · Airflow\:dag\_carrier\_rate\_ingest · digest 9a2485282cebe09d27fb08d6136001edf736ac90f5f601ca98274cc8b7f568bb
- Content: Executing task \'test\_fct\_shipment\_quotes\_freshness\' in DAG \'dag\_carrier\_rate\_ingest\'\. Output\: FAIL 1 \- dbt test dbt\_utils\_source\_freshness\_fct\_shipment\_quotes\. Query result\: max\(loaded\_at\) \= 2026\-12\-20 06\:14\:22 UTC\. Threshold\: 120 minutes\.
### Evidence db034173-c6d7-517c-b7b5-a36c60be276b
- log · carrier\-integration\-service · digest 1a2593602b1f1adeeaabc0387711e51fac93c93ae6486365fb6b456b5f4c4b2f
- Content: 2026\-12\-20T08\:04\:12\.891Z \[ERROR\] com\.apex\.partner\.ClientAdapter\: Batch payload dispatch failed to https\:​\/\/api\.apex\-logistics\-partner\.net\/v2\/rates\. Response code\: 429\, Body\: \{\"code\"\: \"REQUEST\_LIMIT\_EXCEEDED\"\, \"message\"\: \"API key prod\_tier\_standard exceeded max rate of 60 requests per minute\.\"\}
### Evidence 8ed21301-8db1-522f-bbf7-202aa9b96ab6
- configuration · carrier\-integration\-service · digest 4f574546f62d2141084f733a54a5bebad677b55b293c4b9208b1983a0133548e
- Content: \-\-\- ConfigMap\/carrier\-integration\-config \(active\) \+\+\+ ConfigMap\/carrier\-integration\-config \(applied 2026\-12\-20T07\:12\:00Z\) \@\@ \-8\,4 \+8\,4 \@\@ TARGET\_ENDPOINT\: \"https\:​\/\/api\.apex\-logistics\-partner\.net\/v2\/rates\" \- RATE\_LIMIT\_REQUESTS\_PER\_MIN\: \"5000\" \+ RATE\_LIMIT\_REQUESTS\_PER\_MIN\: \"60\" \- API\_TIER\_KEY\: \"prod\_tier\_enterprise\" \+ API\_TIER\_KEY\: \"prod\_tier\_standard\"
### Evidence 4952a833-a5ad-5c24-a107-18ae931591b1
- log · Dataflow\:stream\-carrier\-rates\-to\-bq · digest a8562d348ce1eeab5fa997726533d9a50f557f42a3fb084174b3a69013276004
- Content: 2026\-12\-20T08\:35\:00\.004Z \[WARN\] org\.apache\.beam\.sdk\.io\.gcp\.pubsub\.PubsubIO\: No messages read from subscription projects\/logistics\-prod\/subscriptions\/carrier\-rates\-raw\-sub during 30\-minute processing window\.
### Evidence 4e35a224-cbf4-5c90-8b95-701df57f4185
- metric · Pub\/Sub\:carrier\-rates\-raw · digest 7e8d604c716fd95564990d229e59f5d34ac24608c94ddddcd4266d846f1958ef
- Content: pubsub\.googleapis\.com\/topic\/send\_message\_count \{topic\_id\: \"carrier\-rates\-raw\"\}\: 0\.0 msg\/s \(previous 1h average\: 74\.2 msg\/s\)\.
### Evidence f0accf30-2db1-5893-8660-798d5ab9860a
- metric · Pub\/Sub\:carrier\-rates\-raw · digest 7e8d604c716fd95564990d229e59f5d34ac24608c94ddddcd4266d846f1958ef
- Content: pubsub\.googleapis\.com\/topic\/send\_message\_count \{topic\_id\: \"carrier\-rates\-raw\"\}\: 0\.0 msg\/s \(previous 1h average\: 74\.2 msg\/s\)\.

## Usage

- Total model calls: 5
- Total tool calls: 8
- Provider: deterministic · model playbook\-v1
  - Prompt version: playbook\-1
  - Model calls: 0 · tool calls: 8
  - Elapsed: 3 ms
- Provider: groq · model openai\/gpt\-oss\-20b
  - Prompt version: reason\-v6
  - Model calls: 1 · tool calls: 0
  - Elapsed: 2777 ms
- Provider: groq · model openai\/gpt\-oss\-120b
  - Prompt version: reason\-v6
  - Model calls: 1 · tool calls: 0
  - Elapsed: 276 ms
- Provider: gemini · model gemini\-3\.5\-flash\-lite
  - Prompt version: reason\-v6
  - Model calls: 1 · tool calls: 0
  - Elapsed: 5680 ms
- Provider: gemini · model gemini\-3\.5\-flash\-lite
  - Prompt version: reason\-v6
  - Model calls: 1 · tool calls: 0
  - Elapsed: 1995 ms
- Provider: gemini · model gemini\-3\.5\-flash\-lite
  - Prompt version: reason\-v6
  - Model calls: 1 · tool calls: 0
  - Elapsed: 1213 ms
