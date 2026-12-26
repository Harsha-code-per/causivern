# Approval package for run b7207f45-dbf0-5331-8534-18bb20096209

## Decision

**Pending human approval.**
Approval records a decision. It never applies the change.

## Summary

- Incident: 9fa82a5a-809b-5cca-b8ca-1abc6d879900
- Revision: 1
- Completion: complete
- Outcome: incident
- Failure class: schema_contract
- Severity: high
- First affected component: warehouse\-fulfillment\-service
- Classification evidence: [32ea3432-d795-5bd8-b7aa-ed96501fe333](#evidence-32ea3432-d795-5bd8-b7aa-ed96501fe333), [5b6d5389-3a56-5585-8837-350766003a22](#evidence-5b6d5389-3a56-5585-8837-350766003a22)
- Rationale: An upstream schema change to warehouse\-fulfillment\-service modified package\_weight from a float to a dict object\, causing downstream JSON extraction in BigQuery via dbt to return null\, which triggered a dbt not\_null test failure in the billing summary DAG\. Severity high is estimated from the cited records because no business impact was declared
- Business impact: Billing shipment metrics and downstream reports are failing and unavailable because package\_weight values evaluate to null \(read from the records\, not declared\)
- Root cause location: warehouse\-fulfillment\-service
- Confidence: 0.95

## Diagnosis

- Symptom: DAG task failure\: dag\_billing\_daily\_summary\.dbt\_test\_fct\_shipment\_billing ([e9857318-1647-5996-af40-86c3cebc1f37](#evidence-e9857318-1647-5996-af40-86c3cebc1f37), [6f7ba366-d986-5458-b31f-8944310287ca](#evidence-6f7ba366-d986-5458-b31f-8944310287ca))
- Root cause: The warehouse\-fulfillment\-service updated the package\_weight schema from a float to a nested dict object containing val and unit\.
- Confidence rationale: Clear git commit showing producer schema change of package\_weight to a dict\, matching metrics showing null ratio jumping to 1\.0 immediately following the change\, and dbt query failing to extract the nested JSON value\. Verified against 5 quoted record\(s\)\.
- Root cause evidence: [32ea3432-d795-5bd8-b7aa-ed96501fe333](#evidence-32ea3432-d795-5bd8-b7aa-ed96501fe333)
- Causal claim: The producer service changed package\_weight from float to a dict schema\. ([32ea3432-d795-5bd8-b7aa-ed96501fe333](#evidence-32ea3432-d795-5bd8-b7aa-ed96501fe333))
- Causal claim: Pub\/Sub delivered events containing the new nested package\_weight object structure\. ([b5303c77-cd6c-5d91-9bda-4592cd2eaed8](#evidence-b5303c77-cd6c-5d91-9bda-4592cd2eaed8))
- Causal claim: The dbt staging model used SAFE\_CAST with JSON\_VALUE expecting a float\, which returned null for the new dict object\, raising the null ratio to 100\%\. ([73410dcd-6fd1-5de1-9693-757fb42a8067](#evidence-73410dcd-6fd1-5de1-9693-757fb42a8067), [6b9a151a-e452-5870-8128-fb396c0f8e30](#evidence-6b9a151a-e452-5870-8128-fb396c0f8e30))
- Causal claim: The dbt not\_null test failed due to all rows in fct\_shipment\_billing having null package\_weight\_kg\. ([5b6d5389-3a56-5585-8837-350766003a22](#evidence-5b6d5389-3a56-5585-8837-350766003a22))
- Causal link af13d60d-64c7-5c62-a05e-358690748b4f → c840567a-3706-5e29-8f46-f4f68cbda86d: [32ea3432-d795-5bd8-b7aa-ed96501fe333](#evidence-32ea3432-d795-5bd8-b7aa-ed96501fe333)
- Causal link c840567a-3706-5e29-8f46-f4f68cbda86d → 498bb21d-2a56-5759-aa4b-729e446a8b70: [32ea3432-d795-5bd8-b7aa-ed96501fe333](#evidence-32ea3432-d795-5bd8-b7aa-ed96501fe333), [b5303c77-cd6c-5d91-9bda-4592cd2eaed8](#evidence-b5303c77-cd6c-5d91-9bda-4592cd2eaed8)
- Causal link 498bb21d-2a56-5759-aa4b-729e446a8b70 → d1404ccf-b4f3-5174-8404-4b720f52183a: [b5303c77-cd6c-5d91-9bda-4592cd2eaed8](#evidence-b5303c77-cd6c-5d91-9bda-4592cd2eaed8), [73410dcd-6fd1-5de1-9693-757fb42a8067](#evidence-73410dcd-6fd1-5de1-9693-757fb42a8067), [6b9a151a-e452-5870-8128-fb396c0f8e30](#evidence-6b9a151a-e452-5870-8128-fb396c0f8e30)
- Causal link d1404ccf-b4f3-5174-8404-4b720f52183a → e1a3bb0c-08ff-57e7-adff-fb02bf1d48de: [73410dcd-6fd1-5de1-9693-757fb42a8067](#evidence-73410dcd-6fd1-5de1-9693-757fb42a8067), [6b9a151a-e452-5870-8128-fb396c0f8e30](#evidence-6b9a151a-e452-5870-8128-fb396c0f8e30), [5b6d5389-3a56-5585-8837-350766003a22](#evidence-5b6d5389-3a56-5585-8837-350766003a22)
- Causal link e1a3bb0c-08ff-57e7-adff-fb02bf1d48de → 1a250378-2b90-5b95-8e67-106b067e41ae: [5b6d5389-3a56-5585-8837-350766003a22](#evidence-5b6d5389-3a56-5585-8837-350766003a22), [e9857318-1647-5996-af40-86c3cebc1f37](#evidence-e9857318-1647-5996-af40-86c3cebc1f37), [6f7ba366-d986-5458-b31f-8944310287ca](#evidence-6f7ba366-d986-5458-b31f-8944310287ca)

## Dependency radius
- Origin: warehouse\-fulfillment\-service
- Upstream: None recorded
- Downstream: None recorded
- Evidence: None recorded
- No declared dependency edges connect to warehouse\-fulfillment\-service\; additional dependencies may exist

## Hypotheses
- The recent change to package\_weight from a float to a dict caused downstream JSON extraction to return null\, triggering the dbt not\_null test failure\. (supported)
  - Supporting: [32ea3432-d795-5bd8-b7aa-ed96501fe333](#evidence-32ea3432-d795-5bd8-b7aa-ed96501fe333), [73410dcd-6fd1-5de1-9693-757fb42a8067](#evidence-73410dcd-6fd1-5de1-9693-757fb42a8067)
  - Refuting: None recorded
- The dbt model incorrectly casts JSON\_VALUE of package\_weight to FLOAT64\, producing nulls when the field is a nested object\, leading to the test failure\. (supported)
  - Supporting: [6b9a151a-e452-5870-8128-fb396c0f8e30](#evidence-6b9a151a-e452-5870-8128-fb396c0f8e30)
  - Refuting: None recorded
- The source Pub\/Sub messages are missing or null package\_weight values\, resulting in nulls in the staging table and the dbt test failure\. (rejected)
  - Supporting: None recorded
  - Refuting: [b5303c77-cd6c-5d91-9bda-4592cd2eaed8](#evidence-b5303c77-cd6c-5d91-9bda-4592cd2eaed8)
- The dbt not\_null test was misconfigured or flaky\, reporting nulls even though data was present\, causing a false alarm\. (rejected)
  - Supporting: None recorded
  - Refuting: [73410dcd-6fd1-5de1-9693-757fb42a8067](#evidence-73410dcd-6fd1-5de1-9693-757fb42a8067)

## Recommendations

### code at models\/staging\/stg\_warehouse\_events\.sql

Update the dbt staging model to correctly extract the numerical value from the new nested package\_weight dictionary structure\.

Proposed patch (not applied):

```diff
--- a/models/staging/stg_warehouse_events.sql
+++ b/models/staging/stg_warehouse_events.sql
@@ -6,3 +6,3 @@
   JSON_VALUE(payload_json, '$.event_id') AS event_id,
   JSON_VALUE(payload_json, '$.package_id') AS package_id,
-  SAFE_CAST(JSON_VALUE(payload_json, '$.package_weight') AS FLOAT64) AS package_weight_kg,
+  SAFE_CAST(JSON_VALUE(payload_json, '$.package_weight.val') AS FLOAT64) AS package_weight_kg,
   ingested_at
```

- Evidence: [32ea3432-d795-5bd8-b7aa-ed96501fe333](#evidence-32ea3432-d795-5bd8-b7aa-ed96501fe333)
- Impacted components: warehouse\-fulfillment\-service\, airflow

Risks:
- Historical data before the schema change might have float values instead of dictionaries\, requiring conditional parsing or backfilling\.

Validation:
- Run dbt test \-\-select fct\_shipment\_billing to ensure the not\_null test passes\.

Rollback:
- Revert the SQL change in models\/staging\/stg\_warehouse\_events\.sql if the producer rolls back its schema change\.


## Timeline
- 2026-10-14T11:20:00+00:00 · pubsub · past\_incident record from pubsub ([f21df7e8-ecb5-5e20-9e01-f6227bca915f](#evidence-f21df7e8-ecb5-5e20-9e01-f6227bca915f))
- 2026-12-19T14:00:00+00:00 · dbt · change record from dbt ([f4a5ce90-e014-5c8e-a433-09a63e66e728](#evidence-f4a5ce90-e014-5c8e-a433-09a63e66e728))
- 2026-12-20T06:45:10+00:00 · warehouse\-fulfillment\-service · change record from warehouse\-fulfillment\-service ([32ea3432-d795-5bd8-b7aa-ed96501fe333](#evidence-32ea3432-d795-5bd8-b7aa-ed96501fe333))
- 2026-12-20T07:05:33+00:00 · dataflow · log record from dataflow ([c4020654-64f5-53c6-bb4c-2decd9d8a1b5](#evidence-c4020654-64f5-53c6-bb4c-2decd9d8a1b5))
- 2026-12-20T07:12:04+00:00 · pubsub · source\_data record from pubsub ([b5303c77-cd6c-5d91-9bda-4592cd2eaed8](#evidence-b5303c77-cd6c-5d91-9bda-4592cd2eaed8))
- 2026-12-20T07:45:12+00:00 · airflow · log record from airflow ([e9857318-1647-5996-af40-86c3cebc1f37](#evidence-e9857318-1647-5996-af40-86c3cebc1f37))
- 2026-12-20T08:00:00+00:00 · bigquery · metric record from bigquery ([73410dcd-6fd1-5de1-9693-757fb42a8067](#evidence-73410dcd-6fd1-5de1-9693-757fb42a8067))
- 2026-12-20T08:00:00+00:00 · bigquery · metric record from bigquery ([80a6e261-db34-54af-a950-2bb225f535eb](#evidence-80a6e261-db34-54af-a950-2bb225f535eb))
- 2026-12-20T08:15:00+00:00 · dbt · code record from dbt ([6b9a151a-e452-5870-8128-fb396c0f8e30](#evidence-6b9a151a-e452-5870-8128-fb396c0f8e30))
- 2026-12-20T08:15:45+00:00 · dbt · log record from dbt ([5b6d5389-3a56-5585-8837-350766003a22](#evidence-5b6d5389-3a56-5585-8837-350766003a22))
- 2026-12-20T08:16:00+00:00 · airflow · alert record from airflow ([6f7ba366-d986-5458-b31f-8944310287ca](#evidence-6f7ba366-d986-5458-b31f-8944310287ca))

## Dependencies

## Tool events
- 2f9798b6-f8ef-5080-927f-e3bf64d07406 · list\_records · success · [f21df7e8-ecb5-5e20-9e01-f6227bca915f](#evidence-f21df7e8-ecb5-5e20-9e01-f6227bca915f), [f4a5ce90-e014-5c8e-a433-09a63e66e728](#evidence-f4a5ce90-e014-5c8e-a433-09a63e66e728), [32ea3432-d795-5bd8-b7aa-ed96501fe333](#evidence-32ea3432-d795-5bd8-b7aa-ed96501fe333), [c4020654-64f5-53c6-bb4c-2decd9d8a1b5](#evidence-c4020654-64f5-53c6-bb4c-2decd9d8a1b5), [b5303c77-cd6c-5d91-9bda-4592cd2eaed8](#evidence-b5303c77-cd6c-5d91-9bda-4592cd2eaed8), [e9857318-1647-5996-af40-86c3cebc1f37](#evidence-e9857318-1647-5996-af40-86c3cebc1f37), [73410dcd-6fd1-5de1-9693-757fb42a8067](#evidence-73410dcd-6fd1-5de1-9693-757fb42a8067), [80a6e261-db34-54af-a950-2bb225f535eb](#evidence-80a6e261-db34-54af-a950-2bb225f535eb), [6b9a151a-e452-5870-8128-fb396c0f8e30](#evidence-6b9a151a-e452-5870-8128-fb396c0f8e30), [5b6d5389-3a56-5585-8837-350766003a22](#evidence-5b6d5389-3a56-5585-8837-350766003a22), [6f7ba366-d986-5458-b31f-8944310287ca](#evidence-6f7ba366-d986-5458-b31f-8944310287ca)
- 37a78744-1c1a-5839-8e62-d829cd838647 · search · success · None recorded
- bd585d46-ce6f-591c-b24e-7727c9c6ebc0 · search · success · None recorded
- f563bb26-1671-5669-8cae-788d158b6e08 · search · success · None recorded
- 8eb2b9ab-cc25-5911-b0ee-7137a37c84bd · search · success · [7526da0e-7fb3-5f57-837b-d092d132dbb0](#evidence-7526da0e-7fb3-5f57-837b-d092d132dbb0)
- 0a8a0e65-85f6-5bc7-b269-12baa2ccfd08 · search · success · None recorded
## Missing evidence

None recorded.

## Evidence index

### Evidence f21df7e8-ecb5-5e20-9e01-f6227bca915f
- past_incident · pubsub · digest aa9659c9d3ed84a661bf8f7fafa6eb82d9c7a4095469f31bd5a7766f460f23a0
- Content: \{\"incident\_id\"\: \"INC\-4091\"\, \"title\"\: \"PubSub quota rate limit exceeded on warehouse\-telemetry topic\"\, \"root\_cause\"\: \"Publisher client burst without backoff\"\, \"resolution\"\: \"Increased publisher quota to 50MB\/s\"\}
### Evidence f4a5ce90-e014-5c8e-a433-09a63e66e728
- change · dbt · digest e512ac8856da898a7ec0150576f36cf6a30bdcd291bfa3a4c131f6aa0932f7c6
- Content: packages\.yml diff\: \- package\: dbt\-labs\/dbt\_utils version\: 1\.1\.1 \+ package\: dbt\-labs\/dbt\_utils version\: 1\.3\.0
### Evidence 32ea3432-d795-5bd8-b7aa-ed96501fe333
- change · warehouse\-fulfillment\-service · digest f98ff10f343e099ba2d06dcfc1c6c2e2018c857cd6b31c9427a19a9e4a935236
- Content: commit 8f3a19b4c0211d7e8b912a Author\: dev\-team\-alpha \<\[REDACTED\]\> Date\: Sun Dec 20 06\:42\:15 2026 feat\(events\)\: update package weight schema to include measurement unit \-\-\- a\/src\/events\/schemas\/package\_dispatched\.py \+\+\+ b\/src\/events\/schemas\/package\_dispatched\.py \@\@ \-12\,3 \+12\,4 \@\@ class PackageDispatchedEvent\: \- package\_weight\: float \+ package\_weight\: dict \# \{\"val\"\: float\, \"unit\"\: str\}
### Evidence c4020654-64f5-53c6-bb4c-2decd9d8a1b5
- log · dataflow · digest 69992a9ebb590b1950b5da10b04697fe15a1b8dcbc2efc9454979c5a5986a205
- Content: 2026\-12\-20T07\:05\:33\.412Z INFO \[org\.apache\.beam\.runners\.dataflow\.util\.MonitoringUtil\] Autoscaling\: Resizing worker pool from 4 to 2 workers based on throughput trends\.
### Evidence b5303c77-cd6c-5d91-9bda-4592cd2eaed8
- source_data · pubsub · digest c38a1672fe5817d91973f42416e615204484801d69be3a1934666d5857e680a3
- Content: \{\"subscription\"\: \"projects\/logistics\-data\-prod\/subscriptions\/raw\-warehouse\-telemetry\-sub\"\, \"message\_id\"\: \"981273918231\"\, \"publish\_time\"\: \"2026\-12\-20T07\:12\:03\.112Z\"\, \"data\"\: \{\"event\_id\"\: \"evt\_883109\"\, \"package\_id\"\: \"PKG\-90412\"\, \"package\_weight\"\: \{\"val\"\: 18\.45\, \"unit\"\: \"kg\"\}\, \"timestamp\"\: 1797750723\}\}
### Evidence e9857318-1647-5996-af40-86c3cebc1f37
- log · airflow · digest 7bdb400141c4a75bf857919659e19afff66f88d7ee02bb7434c2a84c22604418
- Content: \[2026\-12\-20 07\:45\:12\,301\] \{taskinstance\.py\:1150\} INFO \- Starting attempt 2 of 3 for task sync\_customer\_crm in dag dag\_crm\_ingest \[2026\-12\-20 07\:45\:18\,912\] \{taskinstance\.py\:1280\} INFO \- TaskInstance mark\_success\: dag\_id\=dag\_crm\_ingest\, task\_id\=sync\_customer\_crm
### Evidence 73410dcd-6fd1-5de1-9693-757fb42a8067
- metric · bigquery · digest 2f54c9cabbdffd3e5c043086e43ecea0df01bba685bcaefe30216d3c0c1db73a
- Content: \{\"metric\"\: \"table\_null\_ratio\"\, \"project\"\: \"logistics\-data\-prod\"\, \"dataset\"\: \"analytics\_staging\"\, \"table\"\: \"stg\_warehouse\_events\"\, \"column\"\: \"package\_weight\_kg\"\, \"timestamps\"\: \[\"06\:00\"\, \"07\:00\"\, \"08\:00\"\]\, \"values\"\: \[0\.0001\, 0\.4215\, 1\.0000\]\}
### Evidence 80a6e261-db34-54af-a950-2bb225f535eb
- metric · bigquery · digest 956c9c642fdeb5dd24168e766d1a5bf9a91d74d32df3b2a25f7e8e78604f1a25
- Content: \{\"metric\"\: \"slots\_allocated\_avg\"\, \"project\"\: \"logistics\-data\-prod\"\, \"reservation\"\: \"prod\-analytics\-reservation\"\, \"timestamps\"\: \[\"06\:00\"\, \"07\:00\"\, \"08\:00\"\]\, \"values\"\: \[42\.1\, 48\.5\, 45\.2\]\, \"limit\"\: 500\}
### Evidence 6b9a151a-e452-5870-8128-fb396c0f8e30
- code · dbt · digest 72ac58d6c8c1f6ee3d9ffa8c72bfb1335103328ebb103a2bd72f6e2308f8f402
- Content: \-\- models\/staging\/stg\_warehouse\_events\.sql WITH raw AS \( SELECT payload\_json\, ingested\_at FROM \{\{ source\(\'raw\_events\'\, \'warehouse\_telemetry\'\) \}\} \) SELECT JSON\_VALUE\(payload\_json\, \'\$\.event\_id\'\) AS event\_id\, JSON\_VALUE\(payload\_json\, \'\$\.package\_id\'\) AS package\_id\, SAFE\_CAST\(JSON\_VALUE\(payload\_json\, \'\$\.package\_weight\'\) AS FLOAT64\) AS package\_weight\_kg\, ingested\_at FROM raw
### Evidence 5b6d5389-3a56-5585-8837-350766003a22
- log · dbt · digest 4e0db58c638c4536341f39a49ca46e69567b34df028901125d544373424dc84a
- Content: 15\:45\:42 Running 1 test on model fct\_shipment\_billing\.\.\. 15\:45\:44 FAILURE test not\_null\_fct\_shipment\_billing\_package\_weight\_kg \[FAIL 4821 in 1\.82s\] 15\:45\:44 Compiled SQL for failing test\: SELECT count\(\*\) as failures FROM \`prod\_analytics\`\.\`fct\_shipment\_billing\` WHERE package\_weight\_kg IS NULL\;
### Evidence 6f7ba366-d986-5458-b31f-8944310287ca
- alert · airflow · digest 34db4ef3408aaba9b4fd1b5574d54720be2505ecfb1be56209b974e3757635e0
- Content: \{\"dag\_id\"\: \"dag\_billing\_daily\_summary\"\, \"task\_id\"\: \"dbt\_test\_fct\_shipment\_billing\"\, \"execution\_date\"\: \"2026\-12\-20T08\:00\:00Z\"\, \"state\"\: \"failed\"\, \"log\_url\"\: \"http\:​\/\/airflow\.internal\.logistics\.local\/log\?dag\_id\=dag\_billing\_daily\_summary\&task\_id\=dbt\_test\_fct\_shipment\_billing\&execution\_date\=2026\-12\-20T08\:00\:00Z\"\}
### Evidence 7526da0e-7fb3-5f57-837b-d092d132dbb0
- code · dbt · digest 72ac58d6c8c1f6ee3d9ffa8c72bfb1335103328ebb103a2bd72f6e2308f8f402
- Content: \-\- models\/staging\/stg\_warehouse\_events\.sql WITH raw AS \( SELECT payload\_json\, ingested\_at FROM \{\{ source\(\'raw\_events\'\, \'warehouse\_telemetry\'\) \}\} \) SELECT JSON\_VALUE\(payload\_json\, \'\$\.event\_id\'\) AS event\_id\, JSON\_VALUE\(payload\_json\, \'\$\.package\_id\'\) AS package\_id\, SAFE\_CAST\(JSON\_VALUE\(payload\_json\, \'\$\.package\_weight\'\) AS FLOAT64\) AS package\_weight\_kg\, ingested\_at FROM raw

## Usage

- Total model calls: 3
- Total tool calls: 6
- Provider: deterministic · model playbook\-v1
  - Prompt version: playbook\-1
  - Model calls: 0 · tool calls: 6
  - Elapsed: 4 ms
- Provider: groq · model openai\/gpt\-oss\-20b
  - Prompt version: reason\-v3
  - Model calls: 1 · tool calls: 0
  - Elapsed: 1724 ms
- Provider: groq · model openai\/gpt\-oss\-120b
  - Prompt version: reason\-v3
  - Model calls: 1 · tool calls: 0
  - Elapsed: 6101 ms
- Provider: gemini · model gemini\-3\.5\-flash\-lite
  - Prompt version: reason\-v3
  - Model calls: 1 · tool calls: 0
  - Elapsed: 10838 ms
