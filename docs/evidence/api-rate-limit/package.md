# Approval package for run d304e03d-c4fb-59e4-9dbb-ba1a9d2221ba

## Decision

**Pending human approval.**
Approval records a decision. It never applies the change.

## Summary

- Incident: 5e5c8c09-09d7-52a9-8ed1-890f711241da
- Revision: 1
- Completion: complete
- Outcome: incident
- Failure class: api_dependency
- Severity: high
- First affected component: carrier\-integration\-service
- Classification evidence: [40c831ee-9d9e-5c73-b933-724f4cad7b01](#evidence-40c831ee-9d9e-5c73-b933-724f4cad7b01), [b529fff7-53a3-5ac2-8b69-62fa6b32bf57](#evidence-b529fff7-53a3-5ac2-8b69-62fa6b32bf57), [b086b945-1805-58e3-ba21-3c7f75062b42](#evidence-b086b945-1805-58e3-ba21-3c7f75062b42)
- Rationale: Data freshness threshold violated due to upstream carrier rate ingestion failure\. Severity high is estimated from the cited records because no business impact was declared
- Business impact: Shipment quotes data is stale\, affecting downstream logistics analytics that rely on fresh carrier rates \(read from the records\, not declared\)
- Root cause location: carrier\-integration\-service
- Confidence: 0.81

## Diagnosis

- Symptom: Airflow task test\_fct\_shipment\_quotes\_freshness in DAG dag\_carrier\_rate\_ingest failed\: Data freshness threshold \(120m\) violated for logistics\_analytics\.fct\_shipment\_quotes\. ([05c3b16e-cc0e-5570-ae9a-c34d5201672d](#evidence-05c3b16e-cc0e-5570-ae9a-c34d5201672d), [b086b945-1805-58e3-ba21-3c7f75062b42](#evidence-b086b945-1805-58e3-ba21-3c7f75062b42))
- Root cause: Rate limit configuration was reduced\, causing the carrier‑integration‑service to hit the partner API limit and stop publishing carrier rates\.
- Confidence rationale: Multiple independent records directly link the config change to API rate‑limit errors and downstream data starvation\, matching the alert\. Verified against 4 quoted record\(s\)\: 1 unverified citation\(s\) were dropped\.
- Root cause evidence: [40c831ee-9d9e-5c73-b933-724f4cad7b01](#evidence-40c831ee-9d9e-5c73-b933-724f4cad7b01), [b529fff7-53a3-5ac2-8b69-62fa6b32bf57](#evidence-b529fff7-53a3-5ac2-8b69-62fa6b32bf57)
- Causal claim: ConfigMap change lowered RATE\_LIMIT\_REQUESTS\_PER\_MIN to 60\. ([40c831ee-9d9e-5c73-b933-724f4cad7b01](#evidence-40c831ee-9d9e-5c73-b933-724f4cad7b01))
- Causal claim: Carrier‑integration‑service received 429 errors from partner API due to the new limit\. ([b529fff7-53a3-5ac2-8b69-62fa6b32bf57](#evidence-b529fff7-53a3-5ac2-8b69-62fa6b32bf57))
- Causal claim: Dataflow read no messages\, resulting in an empty staging table and freshness test failure\. ([0cb0b3a1-dc2c-5764-a0a9-8ec9140f8f40](#evidence-0cb0b3a1-dc2c-5764-a0a9-8ec9140f8f40), [05c3b16e-cc0e-5570-ae9a-c34d5201672d](#evidence-05c3b16e-cc0e-5570-ae9a-c34d5201672d))
- Causal link 464d9569-d0ee-5943-8afa-1036f24c9762 → 515c3879-9d86-5275-9eed-e86a83e7802c: [40c831ee-9d9e-5c73-b933-724f4cad7b01](#evidence-40c831ee-9d9e-5c73-b933-724f4cad7b01), [b529fff7-53a3-5ac2-8b69-62fa6b32bf57](#evidence-b529fff7-53a3-5ac2-8b69-62fa6b32bf57)
- Causal link 515c3879-9d86-5275-9eed-e86a83e7802c → 8b3401a3-8fff-54c4-b155-8d9751be6f44: [40c831ee-9d9e-5c73-b933-724f4cad7b01](#evidence-40c831ee-9d9e-5c73-b933-724f4cad7b01), [b529fff7-53a3-5ac2-8b69-62fa6b32bf57](#evidence-b529fff7-53a3-5ac2-8b69-62fa6b32bf57)
- Causal link 8b3401a3-8fff-54c4-b155-8d9751be6f44 → db028cf5-2fa9-55a1-87b5-12a2d22c58a7: [b529fff7-53a3-5ac2-8b69-62fa6b32bf57](#evidence-b529fff7-53a3-5ac2-8b69-62fa6b32bf57), [0cb0b3a1-dc2c-5764-a0a9-8ec9140f8f40](#evidence-0cb0b3a1-dc2c-5764-a0a9-8ec9140f8f40), [05c3b16e-cc0e-5570-ae9a-c34d5201672d](#evidence-05c3b16e-cc0e-5570-ae9a-c34d5201672d)
- Causal link db028cf5-2fa9-55a1-87b5-12a2d22c58a7 → d465450c-33a7-5fef-a689-ad1a8f56ca3c: [0cb0b3a1-dc2c-5764-a0a9-8ec9140f8f40](#evidence-0cb0b3a1-dc2c-5764-a0a9-8ec9140f8f40), [05c3b16e-cc0e-5570-ae9a-c34d5201672d](#evidence-05c3b16e-cc0e-5570-ae9a-c34d5201672d), [b086b945-1805-58e3-ba21-3c7f75062b42](#evidence-b086b945-1805-58e3-ba21-3c7f75062b42)

## Dependency radius
- Origin: carrier\-integration\-service
- Upstream: None recorded
- Downstream: None recorded
- Evidence: None recorded
- No declared dependency edges connect to carrier\-integration\-service\; additional dependencies may exist
- 1 dependency link was read from the records\, not declared

## Hypotheses
- The carrier integration service hit the partner API rate limit due to a config change\, preventing carrier rates from being published\. (supported)
  - Supporting: [40c831ee-9d9e-5c73-b933-724f4cad7b01](#evidence-40c831ee-9d9e-5c73-b933-724f4cad7b01), [b529fff7-53a3-5ac2-8b69-62fa6b32bf57](#evidence-b529fff7-53a3-5ac2-8b69-62fa6b32bf57)
  - Refuting: None recorded
- The Dataflow job failed to read messages from the Pub\/Sub subscription because of misconfiguration or resource limits\. (rejected)
  - Supporting: None recorded
  - Refuting: [0cb0b3a1-dc2c-5764-a0a9-8ec9140f8f40](#evidence-0cb0b3a1-dc2c-5764-a0a9-8ec9140f8f40)
- The Helm upgrade of dbt‑runner introduced a bug that caused dbt to skip loading data into staging tables\. (rejected)
  - Supporting: None recorded
  - Refuting: [fed20089-f7bf-5b79-9ee5-46b73d6d99d2](#evidence-fed20089-f7bf-5b79-9ee5-46b73d6d99d2)
- The dbt freshness test threshold or logic is incorrect\, causing a false alarm\. (rejected)
  - Supporting: None recorded
  - Refuting: [b086b945-1805-58e3-ba21-3c7f75062b42](#evidence-b086b945-1805-58e3-ba21-3c7f75062b42)

## Recommendations

### configuration at ConfigMap\/carrier\-integration\-config

Restore the rate limit requests per minute and API tier key back to their previous production configuration values in the carrier\-integration\-config ConfigMap\.

**Why this change:** Restoring RATE\_LIMIT\_REQUESTS\_PER\_MIN to 5000 and API\_TIER\_KEY to prod\_tier\_enterprise directly reverts the problematic change that caused HTTP 429 rate limit errors from the partner API\, allowing carrier rates to resume publishing immediately\.

Proposed patch (not applied):

```diff
--- ConfigMap/carrier-integration-config (applied 2026-12-20T07:12:00Z)
+++ ConfigMap/carrier-integration-config (desired)
@@ -8,4 +8,4 @@
   TARGET_ENDPOINT: "https://api.apex-logistics-partner.net/v2/rates"
- RATE_LIMIT_REQUESTS_PER_MIN: "60"
+ RATE_LIMIT_REQUESTS_PER_MIN: "5000"
- API_TIER_KEY: "prod_tier_standard"
+ API_TIER_KEY: "prod_tier_enterprise"
```

Patch check: Matches the retrieved records
- All 3 removed\/context line\(s\) matched retrieved records\.

- Evidence: [40c831ee-9d9e-5c73-b933-724f4cad7b01](#evidence-40c831ee-9d9e-5c73-b933-724f4cad7b01), [b529fff7-53a3-5ac2-8b69-62fa6b32bf57](#evidence-b529fff7-53a3-5ac2-8b69-62fa6b32bf57)
- Impacted components: carrier\-integration\-service\, Airflow\:dag\_carrier\_rate\_ingest

Risks:
- Partner API could experience higher request volume if upstream traffic spikes unexpectedly\.
- Potential cost increases if the enterprise tier usage exceeds contracted volume\.

Validation:
- Verify carrier\-integration\-service logs show successful batch payload dispatches with HTTP 200 responses\.
- Check Pub\/Sub topic carrier\-rates\-raw message count returns to normal levels \(\~74\.2 msg\/s\)\.
- Run Airflow DAG dag\_carrier\_rate\_ingest and confirm test\_fct\_shipment\_quotes\_freshness task passes\.

Rollback:
- Reapply the ConfigMap with RATE\_LIMIT\_REQUESTS\_PER\_MIN set back to \'60\' and API\_TIER\_KEY set to \'prod\_tier\_standard\'\.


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
- d8e4f4c9-9ae1-52fa-a28d-0dfa92e66cdf · search · success · [09440c4d-899d-5e68-8f3f-a651eeb44fb3](#evidence-09440c4d-899d-5e68-8f3f-a651eeb44fb3)
- 106c703f-09b7-5415-9824-4c592dac292f · search · success · [1411f477-b60f-558d-a428-e884fc537eac](#evidence-1411f477-b60f-558d-a428-e884fc537eac)
- 30e5b301-409e-5043-b93e-8c3405f5598b · search · success · [4952a833-a5ad-5c24-a107-18ae931591b1](#evidence-4952a833-a5ad-5c24-a107-18ae931591b1)
- 76e15b38-4e86-51db-9250-6e6de3060b9d · search · success · [64e3b4ef-b2c2-5df4-96b3-821062711fee](#evidence-64e3b4ef-b2c2-5df4-96b3-821062711fee)
- f15390cb-9309-5ce4-bc82-32244ff9c9cc · search · success · [fe843072-7407-5001-aad2-52b4c36120a7](#evidence-fe843072-7407-5001-aad2-52b4c36120a7)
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
### Evidence 09440c4d-899d-5e68-8f3f-a651eeb44fb3
- configuration · carrier\-integration\-service · digest 4f574546f62d2141084f733a54a5bebad677b55b293c4b9208b1983a0133548e
- Content: \-\-\- ConfigMap\/carrier\-integration\-config \(active\) \+\+\+ ConfigMap\/carrier\-integration\-config \(applied 2026\-12\-20T07\:12\:00Z\) \@\@ \-8\,4 \+8\,4 \@\@ TARGET\_ENDPOINT\: \"https\:​\/\/api\.apex\-logistics\-partner\.net\/v2\/rates\" \- RATE\_LIMIT\_REQUESTS\_PER\_MIN\: \"5000\" \+ RATE\_LIMIT\_REQUESTS\_PER\_MIN\: \"60\" \- API\_TIER\_KEY\: \"prod\_tier\_enterprise\" \+ API\_TIER\_KEY\: \"prod\_tier\_standard\"
### Evidence 1411f477-b60f-558d-a428-e884fc537eac
- log · carrier\-integration\-service · digest 1a2593602b1f1adeeaabc0387711e51fac93c93ae6486365fb6b456b5f4c4b2f
- Content: 2026\-12\-20T08\:04\:12\.891Z \[ERROR\] com\.apex\.partner\.ClientAdapter\: Batch payload dispatch failed to https\:​\/\/api\.apex\-logistics\-partner\.net\/v2\/rates\. Response code\: 429\, Body\: \{\"code\"\: \"REQUEST\_LIMIT\_EXCEEDED\"\, \"message\"\: \"API key prod\_tier\_standard exceeded max rate of 60 requests per minute\.\"\}
### Evidence 4952a833-a5ad-5c24-a107-18ae931591b1
- log · Dataflow\:stream\-carrier\-rates\-to\-bq · digest a8562d348ce1eeab5fa997726533d9a50f557f42a3fb084174b3a69013276004
- Content: 2026\-12\-20T08\:35\:00\.004Z \[WARN\] org\.apache\.beam\.sdk\.io\.gcp\.pubsub\.PubsubIO\: No messages read from subscription projects\/logistics\-prod\/subscriptions\/carrier\-rates\-raw\-sub during 30\-minute processing window\.
### Evidence 64e3b4ef-b2c2-5df4-96b3-821062711fee
- log · Dataflow\:stream\-carrier\-rates\-to\-bq · digest a8562d348ce1eeab5fa997726533d9a50f557f42a3fb084174b3a69013276004
- Content: 2026\-12\-20T08\:35\:00\.004Z \[WARN\] org\.apache\.beam\.sdk\.io\.gcp\.pubsub\.PubsubIO\: No messages read from subscription projects\/logistics\-prod\/subscriptions\/carrier\-rates\-raw\-sub during 30\-minute processing window\.
### Evidence fe843072-7407-5001-aad2-52b4c36120a7
- change · dbt\-runner · digest f0349979ca8ccf7eea00d22bb7533c49ff5f2d2151901678309b37eef41c7cb9
- Content: Helm release upgrade\: chart \'dbt\-runner\-service\' updated from version 1\.8\.0 to 1\.8\.1 by deployer\-bot in namespace \'data\-platform\'\.

## Usage

- Total model calls: 3
- Total tool calls: 8
- Provider: deterministic · model playbook\-v1
  - Prompt version: playbook\-1
  - Model calls: 0 · tool calls: 8
  - Elapsed: 4 ms
- Provider: groq · model openai\/gpt\-oss\-20b
  - Prompt version: reason\-v5
  - Model calls: 1 · tool calls: 0
  - Elapsed: 2508 ms
- Provider: groq · model openai\/gpt\-oss\-120b
  - Prompt version: reason\-v5
  - Model calls: 1 · tool calls: 0
  - Elapsed: 5652 ms
- Provider: gemini · model gemini\-3\.5\-flash\-lite
  - Prompt version: reason\-v5
  - Model calls: 1 · tool calls: 0
  - Elapsed: 7638 ms
