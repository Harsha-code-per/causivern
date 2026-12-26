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
- Rationale: An upstream change to the event schema altered package\_weight to a dictionary\, but the downstream dbt staging model still extracts it using JSON\_VALUE and casts it as FLOAT64\, returning NULL and failing the downstream not\_null test\. Severity high is estimated from the cited records because no business impact was declared
- Business impact: The daily billing summary DAG failed its not\_null test on fct\_shipment\_billing because all shipment package weight measurements evaluated to NULL \(read from the records\, not declared\)
- Root cause location: warehouse\-fulfillment\-service
- Confidence: 0.95

## Diagnosis

- Symptom: DAG task failure\: dag\_billing\_daily\_summary\.dbt\_test\_fct\_shipment\_billing ([e9857318-1647-5996-af40-86c3cebc1f37](#evidence-e9857318-1647-5996-af40-86c3cebc1f37), [6f7ba366-d986-5458-b31f-8944310287ca](#evidence-6f7ba366-d986-5458-b31f-8944310287ca))
- Root cause: The warehouse\-fulfillment\-service updated the package\_weight schema from a float to a dictionary containing val and unit\, breaking downstream consumers expecting a scalar float\.
- Confidence rationale: The commit on warehouse\-fulfillment\-service explicitly shows package\_weight changing to a dict\, the BigQuery metric shows null ratio spiking to 100\% starting at 07\:00\, and the dbt staging model code confirms it casts package\_weight as FLOAT64 directly via JSON\_VALUE\. Verified against 4 quoted record\(s\)\.
- Root cause evidence: [32ea3432-d795-5bd8-b7aa-ed96501fe333](#evidence-32ea3432-d795-5bd8-b7aa-ed96501fe333)
- Causal claim: The upstream warehouse\-fulfillment\-service changed the package\_weight field from a float to a dictionary\. ([32ea3432-d795-5bd8-b7aa-ed96501fe333](#evidence-32ea3432-d795-5bd8-b7aa-ed96501fe333))
- Causal claim: The dbt staging model used JSON\_VALUE and SAFE\_CAST on the new nested structure\, resulting in NULL values for package\_weight\_kg\. ([6b9a151a-e452-5870-8128-fb396c0f8e30](#evidence-6b9a151a-e452-5870-8128-fb396c0f8e30), [73410dcd-6fd1-5de1-9693-757fb42a8067](#evidence-73410dcd-6fd1-5de1-9693-757fb42a8067))
- Causal claim: The downstream dbt test failed because all package\_weight\_kg values evaluated to NULL\. ([5b6d5389-3a56-5585-8837-350766003a22](#evidence-5b6d5389-3a56-5585-8837-350766003a22))
- Causal link af13d60d-64c7-5c62-a05e-358690748b4f → c840567a-3706-5e29-8f46-f4f68cbda86d: [32ea3432-d795-5bd8-b7aa-ed96501fe333](#evidence-32ea3432-d795-5bd8-b7aa-ed96501fe333)
- Causal link c840567a-3706-5e29-8f46-f4f68cbda86d → 498bb21d-2a56-5759-aa4b-729e446a8b70: [32ea3432-d795-5bd8-b7aa-ed96501fe333](#evidence-32ea3432-d795-5bd8-b7aa-ed96501fe333), [6b9a151a-e452-5870-8128-fb396c0f8e30](#evidence-6b9a151a-e452-5870-8128-fb396c0f8e30), [73410dcd-6fd1-5de1-9693-757fb42a8067](#evidence-73410dcd-6fd1-5de1-9693-757fb42a8067)
- Causal link 498bb21d-2a56-5759-aa4b-729e446a8b70 → d1404ccf-b4f3-5174-8404-4b720f52183a: [6b9a151a-e452-5870-8128-fb396c0f8e30](#evidence-6b9a151a-e452-5870-8128-fb396c0f8e30), [73410dcd-6fd1-5de1-9693-757fb42a8067](#evidence-73410dcd-6fd1-5de1-9693-757fb42a8067), [5b6d5389-3a56-5585-8837-350766003a22](#evidence-5b6d5389-3a56-5585-8837-350766003a22)
- Causal link d1404ccf-b4f3-5174-8404-4b720f52183a → 1a250378-2b90-5b95-8e67-106b067e41ae: [5b6d5389-3a56-5585-8837-350766003a22](#evidence-5b6d5389-3a56-5585-8837-350766003a22), [e9857318-1647-5996-af40-86c3cebc1f37](#evidence-e9857318-1647-5996-af40-86c3cebc1f37), [6f7ba366-d986-5458-b31f-8944310287ca](#evidence-6f7ba366-d986-5458-b31f-8944310287ca)

## Dependency radius
- Origin: warehouse\-fulfillment\-service
- Upstream: None recorded
- Downstream: None recorded
- Evidence: None recorded
- No declared dependency edges connect to warehouse\-fulfillment\-service\; additional dependencies may exist

## Hypotheses
- The upstream service changed the package\_weight field from a float to a dictionary\, causing the downstream dbt model\'s SAFE\_CAST to return NULL\. (supported)
  - Supporting: [32ea3432-d795-5bd8-b7aa-ed96501fe333](#evidence-32ea3432-d795-5bd8-b7aa-ed96501fe333), [73410dcd-6fd1-5de1-9693-757fb42a8067](#evidence-73410dcd-6fd1-5de1-9693-757fb42a8067), [6b9a151a-e452-5870-8128-fb396c0f8e30](#evidence-6b9a151a-e452-5870-8128-fb396c0f8e30)
  - Refuting: None recorded
- The dbt staging model logic is outdated and fails to parse the new nested JSON structure introduced by the upstream service\. (supported)
  - Supporting: [6b9a151a-e452-5870-8128-fb396c0f8e30](#evidence-6b9a151a-e452-5870-8128-fb396c0f8e30), [32ea3432-d795-5bd8-b7aa-ed96501fe333](#evidence-32ea3432-d795-5bd8-b7aa-ed96501fe333)
  - Refuting: None recorded
- The upgrade of dbt\_utils to version 1\.3\.0 introduced a regression or change in how tests handle null values in the fct\_shipment\_billing model\. (rejected)
  - Supporting: None recorded
  - Refuting: [f4a5ce90-e014-5c8e-a433-09a63e66e728](#evidence-f4a5ce90-e014-5c8e-a433-09a63e66e728), [73410dcd-6fd1-5de1-9693-757fb42a8067](#evidence-73410dcd-6fd1-5de1-9693-757fb42a8067)
- The source data is malformed or missing the expected weight values for a subset of events\, causing the downstream null check to fail\. (rejected)
  - Supporting: None recorded
  - Refuting: [b5303c77-cd6c-5d91-9bda-4592cd2eaed8](#evidence-b5303c77-cd6c-5d91-9bda-4592cd2eaed8), [73410dcd-6fd1-5de1-9693-757fb42a8067](#evidence-73410dcd-6fd1-5de1-9693-757fb42a8067)

## Recommendations

### code at models\/staging\/stg\_warehouse\_events\.sql

Update the dbt staging model to correctly extract the numerical weight value from the new nested JSON dictionary structure\.

**Why this change:** Updating the JSON extraction path to access the \'val\' key of the package\_weight dictionary resolves the NULL values in package\_weight\_kg without requiring changes to upstream event producers\.

Proposed patch (not applied):

```diff
--- a/models/staging/stg_warehouse_events.sql
+++ b/models/staging/stg_warehouse_events.sql
@@ -5,3 +5,3 @@
   JSON_VALUE(payload_json, '$.package_id') AS package_id,
-  SAFE_CAST(JSON_VALUE(payload_json, '$.package_weight') AS FLOAT64) AS package_weight_kg,
+  SAFE_CAST(JSON_VALUE(payload_json, '$.package_weight.val') AS FLOAT64) AS package_weight_kg,
   ingested_at
```

Patch check: Matches the retrieved records
- All 3 removed\/context line\(s\) matched retrieved records\.

- Evidence: [32ea3432-d795-5bd8-b7aa-ed96501fe333](#evidence-32ea3432-d795-5bd8-b7aa-ed96501fe333)
- Impacted components: warehouse\-fulfillment\-service\, airflow

Risks:
- If upstream changes the dictionary structure again\, the model will fail\.
- Assuming all weights are in kg without checking the unit field could cause incorrect data if units vary\.

Validation:
- Run \`dbt test \-\-select fct\_shipment\_billing\` and expect zero failures for the not\_null test\.
- Query \`analytics\_staging\.stg\_warehouse\_events\` to verify \`package\_weight\_kg\` contains non\-null float values\.

Rollback:
- Revert models\/staging\/stg\_warehouse\_events\.sql to use \`\$\.package\_weight\` instead of \`\$\.package\_weight\.val\`\.
- Run \`dbt run \-\-select stg\_warehouse\_events\` to apply the rollback\.


## Guard against a repeat

**Stops casting nested package weight dictionary directly to float without extracting val.** Proposed only. Nothing was installed.

- Watches: models\/staging\/stg\_warehouse\_events\.sql
- Must keep: \$\.package\_weight\.val

Partly proven on this incident's own records ([6b9a151a-e452-5870-8128-fb396c0f8e30](#evidence-6b9a151a-e452-5870-8128-fb396c0f8e30)):
- Version before the change: not shown in the records
- Version that failed: stops it
- Proposed fix: lets it through
- No record shows the watched place in a version that worked

It would have stopped this incident 1 minutes before the first alert.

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
- 9919b410-058e-5dcc-ad58-1d2c6eadfc30 · search · success · [2a3cf4c3-d1ce-53b5-9ef8-f3e0d9763726](#evidence-2a3cf4c3-d1ce-53b5-9ef8-f3e0d9763726), [15c64e7f-ed7d-59d9-b7c6-fce0491fa995](#evidence-15c64e7f-ed7d-59d9-b7c6-fce0491fa995), [aa9f50e0-2d9e-5a0c-9a66-2385e6b0be93](#evidence-aa9f50e0-2d9e-5a0c-9a66-2385e6b0be93), [5e7688a5-7283-5d57-a2d5-9522ca48db68](#evidence-5e7688a5-7283-5d57-a2d5-9522ca48db68), [ec609b12-b824-5dea-b9dd-f08dcee7a803](#evidence-ec609b12-b824-5dea-b9dd-f08dcee7a803)
- 4ef11dc2-ac8c-5fbd-a9cf-404aff8f35a1 · search · success · [f23c8bb8-333f-550e-93d7-0ab1a4b23afa](#evidence-f23c8bb8-333f-550e-93d7-0ab1a4b23afa)
- feda387e-90a4-524f-8dcd-08e10ef8cb37 · search · success · [6dfd93b2-e52e-5005-b19a-23abee4ad3da](#evidence-6dfd93b2-e52e-5005-b19a-23abee4ad3da)
- 8eb2b9ab-cc25-5911-b0ee-7137a37c84bd · search · success · [7526da0e-7fb3-5f57-837b-d092d132dbb0](#evidence-7526da0e-7fb3-5f57-837b-d092d132dbb0)
- 52630668-fa84-5707-a799-a648f7b2fc19 · search · success · [c49eafe9-04c1-57ca-92fc-171635fe9773](#evidence-c49eafe9-04c1-57ca-92fc-171635fe9773)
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
### Evidence 2a3cf4c3-d1ce-53b5-9ef8-f3e0d9763726
- change · warehouse\-fulfillment\-service · digest f98ff10f343e099ba2d06dcfc1c6c2e2018c857cd6b31c9427a19a9e4a935236
- Content: commit 8f3a19b4c0211d7e8b912a Author\: dev\-team\-alpha \<\[REDACTED\]\> Date\: Sun Dec 20 06\:42\:15 2026 feat\(events\)\: update package weight schema to include measurement unit \-\-\- a\/src\/events\/schemas\/package\_dispatched\.py \+\+\+ b\/src\/events\/schemas\/package\_dispatched\.py \@\@ \-12\,3 \+12\,4 \@\@ class PackageDispatchedEvent\: \- package\_weight\: float \+ package\_weight\: dict \# \{\"val\"\: float\, \"unit\"\: str\}
### Evidence 15c64e7f-ed7d-59d9-b7c6-fce0491fa995
- source_data · pubsub · digest c38a1672fe5817d91973f42416e615204484801d69be3a1934666d5857e680a3
- Content: \{\"subscription\"\: \"projects\/logistics\-data\-prod\/subscriptions\/raw\-warehouse\-telemetry\-sub\"\, \"message\_id\"\: \"981273918231\"\, \"publish\_time\"\: \"2026\-12\-20T07\:12\:03\.112Z\"\, \"data\"\: \{\"event\_id\"\: \"evt\_883109\"\, \"package\_id\"\: \"PKG\-90412\"\, \"package\_weight\"\: \{\"val\"\: 18\.45\, \"unit\"\: \"kg\"\}\, \"timestamp\"\: 1797750723\}\}
### Evidence aa9f50e0-2d9e-5a0c-9a66-2385e6b0be93
- metric · bigquery · digest 2f54c9cabbdffd3e5c043086e43ecea0df01bba685bcaefe30216d3c0c1db73a
- Content: \{\"metric\"\: \"table\_null\_ratio\"\, \"project\"\: \"logistics\-data\-prod\"\, \"dataset\"\: \"analytics\_staging\"\, \"table\"\: \"stg\_warehouse\_events\"\, \"column\"\: \"package\_weight\_kg\"\, \"timestamps\"\: \[\"06\:00\"\, \"07\:00\"\, \"08\:00\"\]\, \"values\"\: \[0\.0001\, 0\.4215\, 1\.0000\]\}
### Evidence 5e7688a5-7283-5d57-a2d5-9522ca48db68
- code · dbt · digest 72ac58d6c8c1f6ee3d9ffa8c72bfb1335103328ebb103a2bd72f6e2308f8f402
- Content: \-\- models\/staging\/stg\_warehouse\_events\.sql WITH raw AS \( SELECT payload\_json\, ingested\_at FROM \{\{ source\(\'raw\_events\'\, \'warehouse\_telemetry\'\) \}\} \) SELECT JSON\_VALUE\(payload\_json\, \'\$\.event\_id\'\) AS event\_id\, JSON\_VALUE\(payload\_json\, \'\$\.package\_id\'\) AS package\_id\, SAFE\_CAST\(JSON\_VALUE\(payload\_json\, \'\$\.package\_weight\'\) AS FLOAT64\) AS package\_weight\_kg\, ingested\_at FROM raw
### Evidence ec609b12-b824-5dea-b9dd-f08dcee7a803
- log · dbt · digest 4e0db58c638c4536341f39a49ca46e69567b34df028901125d544373424dc84a
- Content: 15\:45\:42 Running 1 test on model fct\_shipment\_billing\.\.\. 15\:45\:44 FAILURE test not\_null\_fct\_shipment\_billing\_package\_weight\_kg \[FAIL 4821 in 1\.82s\] 15\:45\:44 Compiled SQL for failing test\: SELECT count\(\*\) as failures FROM \`prod\_analytics\`\.\`fct\_shipment\_billing\` WHERE package\_weight\_kg IS NULL\;
### Evidence f23c8bb8-333f-550e-93d7-0ab1a4b23afa
- change · warehouse\-fulfillment\-service · digest f98ff10f343e099ba2d06dcfc1c6c2e2018c857cd6b31c9427a19a9e4a935236
- Content: commit 8f3a19b4c0211d7e8b912a Author\: dev\-team\-alpha \<\[REDACTED\]\> Date\: Sun Dec 20 06\:42\:15 2026 feat\(events\)\: update package weight schema to include measurement unit \-\-\- a\/src\/events\/schemas\/package\_dispatched\.py \+\+\+ b\/src\/events\/schemas\/package\_dispatched\.py \@\@ \-12\,3 \+12\,4 \@\@ class PackageDispatchedEvent\: \- package\_weight\: float \+ package\_weight\: dict \# \{\"val\"\: float\, \"unit\"\: str\}
### Evidence 6dfd93b2-e52e-5005-b19a-23abee4ad3da
- code · dbt · digest 72ac58d6c8c1f6ee3d9ffa8c72bfb1335103328ebb103a2bd72f6e2308f8f402
- Content: \-\- models\/staging\/stg\_warehouse\_events\.sql WITH raw AS \( SELECT payload\_json\, ingested\_at FROM \{\{ source\(\'raw\_events\'\, \'warehouse\_telemetry\'\) \}\} \) SELECT JSON\_VALUE\(payload\_json\, \'\$\.event\_id\'\) AS event\_id\, JSON\_VALUE\(payload\_json\, \'\$\.package\_id\'\) AS package\_id\, SAFE\_CAST\(JSON\_VALUE\(payload\_json\, \'\$\.package\_weight\'\) AS FLOAT64\) AS package\_weight\_kg\, ingested\_at FROM raw
### Evidence 7526da0e-7fb3-5f57-837b-d092d132dbb0
- code · dbt · digest 72ac58d6c8c1f6ee3d9ffa8c72bfb1335103328ebb103a2bd72f6e2308f8f402
- Content: \-\- models\/staging\/stg\_warehouse\_events\.sql WITH raw AS \( SELECT payload\_json\, ingested\_at FROM \{\{ source\(\'raw\_events\'\, \'warehouse\_telemetry\'\) \}\} \) SELECT JSON\_VALUE\(payload\_json\, \'\$\.event\_id\'\) AS event\_id\, JSON\_VALUE\(payload\_json\, \'\$\.package\_id\'\) AS package\_id\, SAFE\_CAST\(JSON\_VALUE\(payload\_json\, \'\$\.package\_weight\'\) AS FLOAT64\) AS package\_weight\_kg\, ingested\_at FROM raw
### Evidence c49eafe9-04c1-57ca-92fc-171635fe9773
- change · dbt · digest e512ac8856da898a7ec0150576f36cf6a30bdcd291bfa3a4c131f6aa0932f7c6
- Content: packages\.yml diff\: \- package\: dbt\-labs\/dbt\_utils version\: 1\.1\.1 \+ package\: dbt\-labs\/dbt\_utils version\: 1\.3\.0

## Usage

- Total model calls: 7
- Total tool calls: 6
- Provider: deterministic · model playbook\-v1
  - Prompt version: playbook\-1
  - Model calls: 0 · tool calls: 6
  - Elapsed: 8 ms
- Provider: openrouter · model nvidia\/nemotron\-3\.5\-lightning\:free
  - Prompt version: reason\-v7
  - Model calls: 1 · tool calls: 0
  - Elapsed: 45 ms
- Provider: gemini · model gemini\-3\.1\-flash\-lite
  - Prompt version: reason\-v7
  - Model calls: 1 · tool calls: 0
  - Elapsed: 1546 ms
- Provider: gemini · model gemini\-3\.5\-flash\-lite
  - Prompt version: reason\-v7
  - Model calls: 1 · tool calls: 0
  - Elapsed: 5719 ms
- Provider: gemini · model gemini\-3\.5\-flash\-lite
  - Prompt version: reason\-v7
  - Model calls: 1 · tool calls: 0
  - Elapsed: 2103 ms
- Provider: openrouter · model nvidia\/nemotron\-3\.5\-lightning\:free
  - Prompt version: reason\-v7
  - Model calls: 1 · tool calls: 0
  - Elapsed: 49 ms
- Provider: gemini · model gemini\-3\.5\-flash\-lite
  - Prompt version: reason\-v7
  - Model calls: 1 · tool calls: 0
  - Elapsed: 2261 ms
- Provider: gemini · model gemini\-3\.5\-flash\-lite
  - Prompt version: reason\-v7
  - Model calls: 1 · tool calls: 0
  - Elapsed: 4914 ms
