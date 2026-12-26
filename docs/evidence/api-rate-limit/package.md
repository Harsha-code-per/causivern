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
- First affected component: Airflow\:dag\_carrier\_rate\_ingest
- Classification evidence: [40c831ee-9d9e-5c73-b933-724f4cad7b01](#evidence-40c831ee-9d9e-5c73-b933-724f4cad7b01)
- Rationale: Freshness check failed for logistics\_analytics\.fct\_shipment\_quotes due to an API integration rate limit configuration change that blocked new carrier rates from being published and ingested\. Severity high is estimated from the cited records because no business impact was declared
- Business impact: Unknown\: no usable business impact declaration was retrieved
- Root cause location: carrier\-integration\-service
- Confidence: 0.75

## Diagnosis

- Symptom: Airflow task test\_fct\_shipment\_quotes\_freshness in DAG dag\_carrier\_rate\_ingest failed\: Data freshness threshold \(120m\) violated for logistics\_analytics\.fct\_shipment\_quotes\. ([05c3b16e-cc0e-5570-ae9a-c34d5201672d](#evidence-05c3b16e-cc0e-5570-ae9a-c34d5201672d), [b086b945-1805-58e3-ba21-3c7f75062b42](#evidence-b086b945-1805-58e3-ba21-3c7f75062b42))
- Root cause: The carrier\-integration\-service configuration was updated to downgrade the rate limit and API tier key\, causing rate limit exceeded errors when dispatching requests to the external API\.
- Confidence rationale: The configuration change in carrier\-integration\-service directly correlates with the 429 rate limit error logs\, zero message publishing metrics\, and downstream freshness test failures\. Verified against 4 quoted record\(s\)\: signatures also matched api\_dependency\.
- Root cause evidence: [40c831ee-9d9e-5c73-b933-724f4cad7b01](#evidence-40c831ee-9d9e-5c73-b933-724f4cad7b01)
- Causal claim: The carrier\-integration\-service configuration was modified to downgrade the request rate limit and API tier key\. ([40c831ee-9d9e-5c73-b933-724f4cad7b01](#evidence-40c831ee-9d9e-5c73-b933-724f4cad7b01))
- Causal claim: The service began encountering 429 Too Many Requests errors when dispatching payloads to the external partner API\. ([b529fff7-53a3-5ac2-8b69-62fa6b32bf57](#evidence-b529fff7-53a3-5ac2-8b69-62fa6b32bf57))
- Causal claim: Publishing of carrier rates ceased\, resulting in zero messages sent to the Pub\/Sub topic and stale data in BigQuery\. ([9b54299d-e54f-5cf8-a2bb-0a7080c49232](#evidence-9b54299d-e54f-5cf8-a2bb-0a7080c49232))
- Causal claim: The Airflow freshness check failed because data in logistics\_analytics\.fct\_shipment\_quotes exceeded the 120\-minute threshold\. ([b086b945-1805-58e3-ba21-3c7f75062b42](#evidence-b086b945-1805-58e3-ba21-3c7f75062b42))
- Causal link 464d9569-d0ee-5943-8afa-1036f24c9762 → 515c3879-9d86-5275-9eed-e86a83e7802c: [40c831ee-9d9e-5c73-b933-724f4cad7b01](#evidence-40c831ee-9d9e-5c73-b933-724f4cad7b01)
- Causal link 515c3879-9d86-5275-9eed-e86a83e7802c → 8b3401a3-8fff-54c4-b155-8d9751be6f44: [40c831ee-9d9e-5c73-b933-724f4cad7b01](#evidence-40c831ee-9d9e-5c73-b933-724f4cad7b01), [b529fff7-53a3-5ac2-8b69-62fa6b32bf57](#evidence-b529fff7-53a3-5ac2-8b69-62fa6b32bf57)
- Causal link 8b3401a3-8fff-54c4-b155-8d9751be6f44 → b8a74f25-55fe-53ba-880b-1391ffdb8208: [b529fff7-53a3-5ac2-8b69-62fa6b32bf57](#evidence-b529fff7-53a3-5ac2-8b69-62fa6b32bf57), [9b54299d-e54f-5cf8-a2bb-0a7080c49232](#evidence-9b54299d-e54f-5cf8-a2bb-0a7080c49232)
- Causal link b8a74f25-55fe-53ba-880b-1391ffdb8208 → db028cf5-2fa9-55a1-87b5-12a2d22c58a7: [9b54299d-e54f-5cf8-a2bb-0a7080c49232](#evidence-9b54299d-e54f-5cf8-a2bb-0a7080c49232), [b086b945-1805-58e3-ba21-3c7f75062b42](#evidence-b086b945-1805-58e3-ba21-3c7f75062b42)
- Causal link db028cf5-2fa9-55a1-87b5-12a2d22c58a7 → d465450c-33a7-5fef-a689-ad1a8f56ca3c: [b086b945-1805-58e3-ba21-3c7f75062b42](#evidence-b086b945-1805-58e3-ba21-3c7f75062b42), [05c3b16e-cc0e-5570-ae9a-c34d5201672d](#evidence-05c3b16e-cc0e-5570-ae9a-c34d5201672d)

## Dependency radius
- Origin: Airflow\:dag\_carrier\_rate\_ingest
- Upstream: None recorded
- Downstream: None recorded
- Evidence: None recorded
- No declared dependency edges connect to Airflow\:dag\_carrier\_rate\_ingest\; additional dependencies may exist

## Hypotheses
- The carrier integration service’s API key downgrade to standard caused rate‑limit exceeded errors\, preventing new carrier rates from being fetched and published to Pub\/Sub\, leading to stale data in fct\_shipment\_quotes\. (supported)
  - Supporting: [40c831ee-9d9e-5c73-b933-724f4cad7b01](#evidence-40c831ee-9d9e-5c73-b933-724f4cad7b01), [b529fff7-53a3-5ac2-8b69-62fa6b32bf57](#evidence-b529fff7-53a3-5ac2-8b69-62fa6b32bf57)
  - Refuting: None recorded
- The Dataflow job failed to read messages because the Pub\/Sub subscription carrier‑rates‑raw‑sub was paused or misconfigured\, causing no data to be processed into BigQuery\. (rejected)
  - Supporting: None recorded
  - Refuting: [9b54299d-e54f-5cf8-a2bb-0a7080c49232](#evidence-9b54299d-e54f-5cf8-a2bb-0a7080c49232), [b529fff7-53a3-5ac2-8b69-62fa6b32bf57](#evidence-b529fff7-53a3-5ac2-8b69-62fa6b32bf57)
- The dbt freshness test threshold is incorrectly set to 120 minutes\, causing a false alarm when data is actually fresh enough\. (rejected)
  - Supporting: None recorded
  - Refuting: [b086b945-1805-58e3-ba21-3c7f75062b42](#evidence-b086b945-1805-58e3-ba21-3c7f75062b42), [9b54299d-e54f-5cf8-a2bb-0a7080c49232](#evidence-9b54299d-e54f-5cf8-a2bb-0a7080c49232)

## Recommendations

### configuration at ConfigMap\/carrier\-integration\-config

Revert the carrier\-integration\-service configuration to restore enterprise tier settings and the higher rate limit\.

Proposed patch (not applied):

```diff
--- ConfigMap/carrier-integration-config (active)
+++ ConfigMap/carrier-integration-config (corrected)
@@ -8,4 +8,4 @@
   TARGET_ENDPOINT: "https://api.apex-logistics-partner.net/v2/rates"
- RATE_LIMIT_REQUESTS_PER_MIN: "60"
+ RATE_LIMIT_REQUESTS_PER_MIN: "5000"
- API_TIER_KEY: "prod_tier_standard"
+ API_TIER_KEY: "prod_tier_enterprise"
```

- Evidence: [40c831ee-9d9e-5c73-b933-724f4cad7b01](#evidence-40c831ee-9d9e-5c73-b933-724f4cad7b01)
- Impacted components: carrier\-integration\-service\, Airflow\:dag\_carrier\_rate\_ingest

Risks:
- Exceeding external API quotas if partner side limits are strict\.

Validation:
- Check carrier\-integration\-service logs for absence of 429 errors\.
- Verify Pub\/Sub send\_message\_count metric returns to expected throughput\.

Rollback:
- Re\-apply the previous ConfigMap configuration if rate\-limiting persists\.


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

## Tool events
- 2f9798b6-f8ef-5080-927f-e3bf64d07406 · list\_records · success · [fed20089-f7bf-5b79-9ee5-46b73d6d99d2](#evidence-fed20089-f7bf-5b79-9ee5-46b73d6d99d2), [40c831ee-9d9e-5c73-b933-724f4cad7b01](#evidence-40c831ee-9d9e-5c73-b933-724f4cad7b01), [2fdca94d-6bf4-5d96-b501-2ed53206f141](#evidence-2fdca94d-6bf4-5d96-b501-2ed53206f141), [b529fff7-53a3-5ac2-8b69-62fa6b32bf57](#evidence-b529fff7-53a3-5ac2-8b69-62fa6b32bf57), [9b54299d-e54f-5cf8-a2bb-0a7080c49232](#evidence-9b54299d-e54f-5cf8-a2bb-0a7080c49232), [fb488564-ce95-500d-86f6-72b1f154e74b](#evidence-fb488564-ce95-500d-86f6-72b1f154e74b), [0cb0b3a1-dc2c-5764-a0a9-8ec9140f8f40](#evidence-0cb0b3a1-dc2c-5764-a0a9-8ec9140f8f40), [1b90d5e9-13d0-58af-b123-4d843b0cd78c](#evidence-1b90d5e9-13d0-58af-b123-4d843b0cd78c), [05c3b16e-cc0e-5570-ae9a-c34d5201672d](#evidence-05c3b16e-cc0e-5570-ae9a-c34d5201672d), [b086b945-1805-58e3-ba21-3c7f75062b42](#evidence-b086b945-1805-58e3-ba21-3c7f75062b42)
- aa85f6f7-c789-5c7d-b56c-509413ae13f8 · search · success · None recorded
- 295a8ac1-6001-51ab-874f-3b49e9e79e8a · search · success · None recorded
- 2dfd6c0d-748f-5f5f-bc80-39dc2aae0f1e · search · success · [e8fabbc3-8820-52bb-930d-c25ad7c745db](#evidence-e8fabbc3-8820-52bb-930d-c25ad7c745db), [2abbb06c-e110-5214-b0c7-b8b6a54c1e5e](#evidence-2abbb06c-e110-5214-b0c7-b8b6a54c1e5e)
- 106c703f-09b7-5415-9824-4c592dac292f · search · success · [1411f477-b60f-558d-a428-e884fc537eac](#evidence-1411f477-b60f-558d-a428-e884fc537eac)
- 1ea727c5-160f-50b3-b53f-965c052f236b · search · success · [aa7534fc-285c-5e34-bb42-99626062d258](#evidence-aa7534fc-285c-5e34-bb42-99626062d258)
- 521013e4-7447-5971-8b67-962b35108e8b · search · success · [8b58ce1d-a4cf-50ec-8058-418c20b3e270](#evidence-8b58ce1d-a4cf-50ec-8058-418c20b3e270)
- 8b60b05d-f465-547a-8587-1f27febe5e2f · search · success · [85d2b538-9183-583a-ab0a-44fb5f546932](#evidence-85d2b538-9183-583a-ab0a-44fb5f546932)
## Missing evidence

- Business impact was not available\; severity is unknown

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
### Evidence e8fabbc3-8820-52bb-930d-c25ad7c745db
- configuration · carrier\-integration\-service · digest 4f574546f62d2141084f733a54a5bebad677b55b293c4b9208b1983a0133548e
- Content: \-\-\- ConfigMap\/carrier\-integration\-config \(active\) \+\+\+ ConfigMap\/carrier\-integration\-config \(applied 2026\-12\-20T07\:12\:00Z\) \@\@ \-8\,4 \+8\,4 \@\@ TARGET\_ENDPOINT\: \"https\:​\/\/api\.apex\-logistics\-partner\.net\/v2\/rates\" \- RATE\_LIMIT\_REQUESTS\_PER\_MIN\: \"5000\" \+ RATE\_LIMIT\_REQUESTS\_PER\_MIN\: \"60\" \- API\_TIER\_KEY\: \"prod\_tier\_enterprise\" \+ API\_TIER\_KEY\: \"prod\_tier\_standard\"
### Evidence 2abbb06c-e110-5214-b0c7-b8b6a54c1e5e
- log · carrier\-integration\-service · digest 1a2593602b1f1adeeaabc0387711e51fac93c93ae6486365fb6b456b5f4c4b2f
- Content: 2026\-12\-20T08\:04\:12\.891Z \[ERROR\] com\.apex\.partner\.ClientAdapter\: Batch payload dispatch failed to https\:​\/\/api\.apex\-logistics\-partner\.net\/v2\/rates\. Response code\: 429\, Body\: \{\"code\"\: \"REQUEST\_LIMIT\_EXCEEDED\"\, \"message\"\: \"API key prod\_tier\_standard exceeded max rate of 60 requests per minute\.\"\}
### Evidence 1411f477-b60f-558d-a428-e884fc537eac
- log · carrier\-integration\-service · digest 1a2593602b1f1adeeaabc0387711e51fac93c93ae6486365fb6b456b5f4c4b2f
- Content: 2026\-12\-20T08\:04\:12\.891Z \[ERROR\] com\.apex\.partner\.ClientAdapter\: Batch payload dispatch failed to https\:​\/\/api\.apex\-logistics\-partner\.net\/v2\/rates\. Response code\: 429\, Body\: \{\"code\"\: \"REQUEST\_LIMIT\_EXCEEDED\"\, \"message\"\: \"API key prod\_tier\_standard exceeded max rate of 60 requests per minute\.\"\}
### Evidence aa7534fc-285c-5e34-bb42-99626062d258
- log · Dataflow\:stream\-carrier\-rates\-to\-bq · digest a8562d348ce1eeab5fa997726533d9a50f557f42a3fb084174b3a69013276004
- Content: 2026\-12\-20T08\:35\:00\.004Z \[WARN\] org\.apache\.beam\.sdk\.io\.gcp\.pubsub\.PubsubIO\: No messages read from subscription projects\/logistics\-prod\/subscriptions\/carrier\-rates\-raw\-sub during 30\-minute processing window\.
### Evidence 8b58ce1d-a4cf-50ec-8058-418c20b3e270
- log · Dataflow\:stream\-carrier\-rates\-to\-bq · digest a8562d348ce1eeab5fa997726533d9a50f557f42a3fb084174b3a69013276004
- Content: 2026\-12\-20T08\:35\:00\.004Z \[WARN\] org\.apache\.beam\.sdk\.io\.gcp\.pubsub\.PubsubIO\: No messages read from subscription projects\/logistics\-prod\/subscriptions\/carrier\-rates\-raw\-sub during 30\-minute processing window\.
### Evidence 85d2b538-9183-583a-ab0a-44fb5f546932
- execution · Airflow\:dag\_carrier\_rate\_ingest · digest 9a2485282cebe09d27fb08d6136001edf736ac90f5f601ca98274cc8b7f568bb
- Content: Executing task \'test\_fct\_shipment\_quotes\_freshness\' in DAG \'dag\_carrier\_rate\_ingest\'\. Output\: FAIL 1 \- dbt test dbt\_utils\_source\_freshness\_fct\_shipment\_quotes\. Query result\: max\(loaded\_at\) \= 2026\-12\-20 06\:14\:22 UTC\. Threshold\: 120 minutes\.

## Usage

- Total model calls: 7
- Total tool calls: 8
- Provider: deterministic · model playbook\-v1
  - Prompt version: playbook\-1
  - Model calls: 0 · tool calls: 8
  - Elapsed: 3 ms
- Provider: groq · model openai\/gpt\-oss\-20b
  - Prompt version: reason\-v2
  - Model calls: 1 · tool calls: 0
  - Elapsed: 2164 ms
- Provider: groq · model openai\/gpt\-oss\-120b
  - Prompt version: reason\-v2
  - Model calls: 1 · tool calls: 0
  - Elapsed: 62 ms
- Provider: gemini · model gemini\-3\.5\-flash\-lite
  - Prompt version: reason\-v2
  - Model calls: 1 · tool calls: 0
  - Elapsed: 3983 ms
- Provider: groq · model qwen\/qwen3\.8\-27b
  - Prompt version: reason\-v2
  - Model calls: 1 · tool calls: 0
  - Elapsed: 69 ms
- Provider: groq · model openai\/gpt\-oss\-20b
  - Prompt version: reason\-v2
  - Model calls: 1 · tool calls: 0
  - Elapsed: 63 ms
- Provider: openrouter · model nvidia\/nemotron\-3\.5\-lightning\:free
  - Prompt version: reason\-v2
  - Model calls: 1 · tool calls: 0
  - Elapsed: 81 ms
- Provider: gemini · model gemini\-3\.5\-flash\-lite
  - Prompt version: reason\-v2
  - Model calls: 1 · tool calls: 0
  - Elapsed: 4443 ms
