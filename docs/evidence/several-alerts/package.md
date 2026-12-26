# Approval package for run 2ad90cba-3be4-5e2e-8f0e-159c720867b7

## Decision

**Pending human approval.**
Approval records a decision. It never applies the change.

## Summary

- Incident: 1da9d3b1-768a-5bf5-aa9d-109922211631
- Revision: 1
- Completion: complete
- Outcome: incident
- Failure class: schema_contract
- Severity: high
- First affected component: warehouse\_inventory\_db
- Classification evidence: [8b83cd3a-a7f3-5530-93c3-c7fe16d09560](#evidence-8b83cd3a-a7f3-5530-93c3-c7fe16d09560), [38b84c5e-5dd9-586e-8894-f2c41a199089](#evidence-38b84c5e-5dd9-586e-8894-f2c41a199089), [8315be50-ac76-53fc-8c71-e3f961c0ff94](#evidence-8315be50-ac76-53fc-8c71-e3f961c0ff94), [b0c2c830-f078-5499-8f2e-cb6ce237e144](#evidence-b0c2c830-f078-5499-8f2e-cb6ce237e144), [3bfef646-e6f5-55a0-b386-09909fdc76a6](#evidence-3bfef646-e6f5-55a0-b386-09909fdc76a6)
- Rationale: Data freshness SLA for telemetry\_mart\.fct\_daily\_inventory\_summary is breached because the table has not updated since 06\:15 UTC due to an upstream database schema change\. Severity high is estimated from the cited records because no business impact was declared
- Business impact: Table telemetry\_mart\.fct\_daily\_inventory\_summary has not updated since 06\:15 UTC\, breaching the 60\-minute freshness SLA \(read from the records\, not declared\)
- Root cause location: warehouse\_inventory\_db
- Confidence: 0.75

## Diagnosis

- Symptom: \[ALERT\] DataFreshnessSLA\: Table telemetry\_mart\.fct\_daily\_inventory\_summary has not updated in \> 120 minutes \(SLA threshold\: 60m\)\. ([8b83cd3a-a7f3-5530-93c3-c7fe16d09560](#evidence-8b83cd3a-a7f3-5530-93c3-c7fe16d09560), [8315be50-ac76-53fc-8c71-e3f961c0ff94](#evidence-8315be50-ac76-53fc-8c71-e3f961c0ff94), [38b84c5e-5dd9-586e-8894-f2c41a199089](#evidence-38b84c5e-5dd9-586e-8894-f2c41a199089), [5a9c4613-c105-52a9-999c-5ec5ef48a370](#evidence-5a9c4613-c105-52a9-999c-5ec5ef48a370))
- Root cause: A database migration altered the type of warehouse\_id from INT to VARCHAR\(32\) in the source inventory database\, breaking downstream dbt staging model assumptions\.
- Confidence rationale: The evidence directly connects the database column type alteration\, Kafka schema propagation\, dbt test type mismatch failure\, and Airflow task failure to the downstream freshness SLA breach\. Verified against 4 quoted record\(s\)\: signatures also matched pipeline\.
- Root cause evidence: [8b83cd3a-a7f3-5530-93c3-c7fe16d09560](#evidence-8b83cd3a-a7f3-5530-93c3-c7fe16d09560)
- Causal claim: The source table inventory\_snapshots had its warehouse\_id column type altered from INT to VARCHAR\(32\)\. ([8b83cd3a-a7f3-5530-93c3-c7fe16d09560](#evidence-8b83cd3a-a7f3-5530-93c3-c7fe16d09560))
- Causal claim: Kafka Connect propagated the schema change event for warehouse\_id from INT32 to STRING\. ([8315be50-ac76-53fc-8c71-e3f961c0ff94](#evidence-8315be50-ac76-53fc-8c71-e3f961c0ff94))
- Causal claim: The dbt staging model stg\_inventory\_snapshots failed its not\_null test because the compilation context still expected int64\. ([38b84c5e-5dd9-586e-8894-f2c41a199089](#evidence-38b84c5e-5dd9-586e-8894-f2c41a199089))
- Causal claim: Airflow marked the dependent inventory analytics tasks as UPSTREAM\_FAILED\, preventing fct\_daily\_inventory\_summary from updating\. ([5a9c4613-c105-52a9-999c-5ec5ef48a370](#evidence-5a9c4613-c105-52a9-999c-5ec5ef48a370))
- Causal link a77e39ed-cb07-51a8-988d-48cb8b63aa9e → 3207da67-08dd-5f20-b357-44b1747a21ba: [8b83cd3a-a7f3-5530-93c3-c7fe16d09560](#evidence-8b83cd3a-a7f3-5530-93c3-c7fe16d09560)
- Causal link 3207da67-08dd-5f20-b357-44b1747a21ba → 04601e9b-d11c-59f4-9507-369614248a65: [8b83cd3a-a7f3-5530-93c3-c7fe16d09560](#evidence-8b83cd3a-a7f3-5530-93c3-c7fe16d09560), [8315be50-ac76-53fc-8c71-e3f961c0ff94](#evidence-8315be50-ac76-53fc-8c71-e3f961c0ff94)
- Causal link 04601e9b-d11c-59f4-9507-369614248a65 → 1c7c2179-02ef-5220-8c3b-c0e95ffa09f0: [8315be50-ac76-53fc-8c71-e3f961c0ff94](#evidence-8315be50-ac76-53fc-8c71-e3f961c0ff94), [38b84c5e-5dd9-586e-8894-f2c41a199089](#evidence-38b84c5e-5dd9-586e-8894-f2c41a199089)
- Causal link 1c7c2179-02ef-5220-8c3b-c0e95ffa09f0 → 90a36e0c-0ad5-5e60-81be-ca4468d9b690: [38b84c5e-5dd9-586e-8894-f2c41a199089](#evidence-38b84c5e-5dd9-586e-8894-f2c41a199089), [5a9c4613-c105-52a9-999c-5ec5ef48a370](#evidence-5a9c4613-c105-52a9-999c-5ec5ef48a370)
- Causal link 90a36e0c-0ad5-5e60-81be-ca4468d9b690 → e693e803-c180-539f-9dd9-6c3e26badba0: [5a9c4613-c105-52a9-999c-5ec5ef48a370](#evidence-5a9c4613-c105-52a9-999c-5ec5ef48a370), [8b83cd3a-a7f3-5530-93c3-c7fe16d09560](#evidence-8b83cd3a-a7f3-5530-93c3-c7fe16d09560), [8315be50-ac76-53fc-8c71-e3f961c0ff94](#evidence-8315be50-ac76-53fc-8c71-e3f961c0ff94), [38b84c5e-5dd9-586e-8894-f2c41a199089](#evidence-38b84c5e-5dd9-586e-8894-f2c41a199089)

## Dependency radius
- Origin: warehouse\_inventory\_db
- Upstream: None recorded
- Downstream: airflow\.dag\_inventory\_analytics\, dbt\.stg\_inventory\_snapshots\, kafka\_connect\.cdc\_inventory
- Evidence: [38b84c5e-5dd9-586e-8894-f2c41a199089](#evidence-38b84c5e-5dd9-586e-8894-f2c41a199089), [8315be50-ac76-53fc-8c71-e3f961c0ff94](#evidence-8315be50-ac76-53fc-8c71-e3f961c0ff94), [8b83cd3a-a7f3-5530-93c3-c7fe16d09560](#evidence-8b83cd3a-a7f3-5530-93c3-c7fe16d09560), [b0c2c830-f078-5499-8f2e-cb6ce237e144](#evidence-b0c2c830-f078-5499-8f2e-cb6ce237e144)
- 3 dependency links were read from the records\, not declared

## Hypotheses
- The warehouse\_id type change from INT to STRING caused dbt to cast to int64\, producing nulls and failing the not\_null test\, blocking downstream table updates\. (supported)
  - Supporting: [8b83cd3a-a7f3-5530-93c3-c7fe16d09560](#evidence-8b83cd3a-a7f3-5530-93c3-c7fe16d09560), [38b84c5e-5dd9-586e-8894-f2c41a199089](#evidence-38b84c5e-5dd9-586e-8894-f2c41a199089)
  - Refuting: None recorded
- The dbt test failure set the upstream task to FAILED\, causing the build\_fct\_daily\_inventory\_summary task to be marked UPSTREAM\_FAILED and preventing the table from refreshing\. (supported)
  - Supporting: [b0c2c830-f078-5499-8f2e-cb6ce237e144](#evidence-b0c2c830-f078-5499-8f2e-cb6ce237e144), [5a9c4613-c105-52a9-999c-5ec5ef48a370](#evidence-5a9c4613-c105-52a9-999c-5ec5ef48a370)
  - Refuting: None recorded
- The source data for inventory\_snapshots contained null warehouse\_id values\, leading to test failures and stale table updates\. (rejected)
  - Supporting: None recorded
  - Refuting: [8b83cd3a-a7f3-5530-93c3-c7fe16d09560](#evidence-8b83cd3a-a7f3-5530-93c3-c7fe16d09560), [8315be50-ac76-53fc-8c71-e3f961c0ff94](#evidence-8315be50-ac76-53fc-8c71-e3f961c0ff94)

## Recommendations

### code at dbt\.stg\_inventory\_snapshots

Update the dbt staging model to cast the warehouse\_id field to string instead of int64 to match the new source schema\.

**Why this change:** The source schema change altered warehouse\_id to VARCHAR\(32\)\, causing the int64 cast to fail or produce nulls\. Changing the cast to string aligns the model with the new source type\, resolving the not\_null test failure\.

Proposed patch (not applied):

```diff
--- a/models/staging/stg_inventory_snapshots.sql
+++ b/models/staging/stg_inventory_snapshots.sql
@@ -1,3 +1,3 @@
-    safe_cast(json_extract_scalar(raw_payload, '$.warehouse_id') as int64) as warehouse_id
+    safe_cast(json_extract_scalar(raw_payload, '$.warehouse_id') as string) as warehouse_id
```

Patch check: Matches the retrieved records
- All 1 removed\/context line\(s\) matched retrieved records\.
- Target location \'dbt\.stg\_inventory\_snapshots\' was not named in the retrieved records\.

- Evidence: [8b83cd3a-a7f3-5530-93c3-c7fe16d09560](#evidence-8b83cd3a-a7f3-5530-93c3-c7fe16d09560)
- Impacted components: warehouse\_inventory\_db\, alertmanager\, airflow\.dag\_inventory\_analytics\, dbt\.stg\_inventory\_snapshots\, kafka\_connect\.cdc\_inventory

Risks:
- Downstream models expecting an integer warehouse\_id may fail if they perform arithmetic or strict type checks\.
- Data quality tests expecting integer format may need updating\.

Validation:
- Run dbt test \-\-select stg\_inventory\_snapshots and expect 0 failures\.
- Verify that warehouse\_id values in the staging table are non\-null strings\.
- Check that downstream fct\_daily\_inventory\_summary builds successfully\.

Rollback:
- Revert the change in stg\_inventory\_snapshots\.sql to cast warehouse\_id as int64\.
- Re\-run dbt build to restore the previous state\.


## Timeline
- 2026-12-20T06:18:40+00:00 · warehouse\_inventory\_db · change record from warehouse\_inventory\_db ([8b83cd3a-a7f3-5530-93c3-c7fe16d09560](#evidence-8b83cd3a-a7f3-5530-93c3-c7fe16d09560))
- 2026-12-20T06:20:01+00:00 · kafka\_connect\.cdc\_inventory · log record from kafka\_connect\.cdc\_inventory ([8315be50-ac76-53fc-8c71-e3f961c0ff94](#evidence-8315be50-ac76-53fc-8c71-e3f961c0ff94))
- 2026-12-20T06:45:12+00:00 · gke\.cluster\-prod\-us\-central1 · log record from gke\.cluster\-prod\-us\-central1 ([298511a1-a576-57eb-8adb-5018648fb143](#evidence-298511a1-a576-57eb-8adb-5018648fb143))
- 2026-12-20T07:00:15+00:00 · argo\_cd\.billing\-service · change record from argo\_cd\.billing\-service ([a90b1290-9b2b-5a3f-9d8a-cb1cae645a38](#evidence-a90b1290-9b2b-5a3f-9d8a-cb1cae645a38))
- 2026-12-20T07:12:03+00:00 · dbt\.stg\_inventory\_snapshots · execution record from dbt\.stg\_inventory\_snapshots ([38b84c5e-5dd9-586e-8894-f2c41a199089](#evidence-38b84c5e-5dd9-586e-8894-f2c41a199089))
- 2026-12-20T07:12:05+00:00 · airflow\.dag\_inventory\_analytics · log record from airflow\.dag\_inventory\_analytics ([b0c2c830-f078-5499-8f2e-cb6ce237e144](#evidence-b0c2c830-f078-5499-8f2e-cb6ce237e144))
- 2026-12-20T07:30:00+00:00 · kafka\.broker\-3 · metric record from kafka\.broker\-3 ([ab3ed4bc-1301-5e6f-aeda-71367254801f](#evidence-ab3ed4bc-1301-5e6f-aeda-71367254801f))
- 2026-12-20T08:00:00+00:00 · airflow\.dag\_carrier\_settlements · execution record from airflow\.dag\_carrier\_settlements ([77488736-e5c6-55fd-ac5c-da95b78c2a6a](#evidence-77488736-e5c6-55fd-ac5c-da95b78c2a6a))
- 2026-12-20T08:12:00+00:00 · airflow\.dag\_inventory\_analytics · log record from airflow\.dag\_inventory\_analytics ([5a9c4613-c105-52a9-999c-5ec5ef48a370](#evidence-5a9c4613-c105-52a9-999c-5ec5ef48a370))
- 2026-12-20T08:45:00+00:00 · bigquery\.telemetry\_mart\.fct\_daily\_inventory\_summary · metric record from bigquery\.telemetry\_mart\.fct\_daily\_inventory\_summary ([3bfef646-e6f5-55a0-b386-09909fdc76a6](#evidence-3bfef646-e6f5-55a0-b386-09909fdc76a6))

## Dependencies
- kafka\_connect\.cdc\_inventory depends\_on warehouse\_inventory\_db ([8315be50-ac76-53fc-8c71-e3f961c0ff94](#evidence-8315be50-ac76-53fc-8c71-e3f961c0ff94), [8b83cd3a-a7f3-5530-93c3-c7fe16d09560](#evidence-8b83cd3a-a7f3-5530-93c3-c7fe16d09560))
- dbt\.stg\_inventory\_snapshots depends\_on kafka\_connect\.cdc\_inventory ([38b84c5e-5dd9-586e-8894-f2c41a199089](#evidence-38b84c5e-5dd9-586e-8894-f2c41a199089), [8315be50-ac76-53fc-8c71-e3f961c0ff94](#evidence-8315be50-ac76-53fc-8c71-e3f961c0ff94))
- airflow\.dag\_inventory\_analytics depends\_on dbt\.stg\_inventory\_snapshots ([b0c2c830-f078-5499-8f2e-cb6ce237e144](#evidence-b0c2c830-f078-5499-8f2e-cb6ce237e144), [38b84c5e-5dd9-586e-8894-f2c41a199089](#evidence-38b84c5e-5dd9-586e-8894-f2c41a199089))

## Tool events
- 2f9798b6-f8ef-5080-927f-e3bf64d07406 · list\_records · success · [8b83cd3a-a7f3-5530-93c3-c7fe16d09560](#evidence-8b83cd3a-a7f3-5530-93c3-c7fe16d09560), [8315be50-ac76-53fc-8c71-e3f961c0ff94](#evidence-8315be50-ac76-53fc-8c71-e3f961c0ff94), [298511a1-a576-57eb-8adb-5018648fb143](#evidence-298511a1-a576-57eb-8adb-5018648fb143), [a90b1290-9b2b-5a3f-9d8a-cb1cae645a38](#evidence-a90b1290-9b2b-5a3f-9d8a-cb1cae645a38), [38b84c5e-5dd9-586e-8894-f2c41a199089](#evidence-38b84c5e-5dd9-586e-8894-f2c41a199089), [b0c2c830-f078-5499-8f2e-cb6ce237e144](#evidence-b0c2c830-f078-5499-8f2e-cb6ce237e144), [ab3ed4bc-1301-5e6f-aeda-71367254801f](#evidence-ab3ed4bc-1301-5e6f-aeda-71367254801f), [77488736-e5c6-55fd-ac5c-da95b78c2a6a](#evidence-77488736-e5c6-55fd-ac5c-da95b78c2a6a), [5a9c4613-c105-52a9-999c-5ec5ef48a370](#evidence-5a9c4613-c105-52a9-999c-5ec5ef48a370), [3bfef646-e6f5-55a0-b386-09909fdc76a6](#evidence-3bfef646-e6f5-55a0-b386-09909fdc76a6)
- 30792b92-53a7-50e5-b643-5e9396985d3f · search · success · None recorded
- 0d63f76c-6c52-57fd-b530-da3cda6c2bba · search · success · None recorded
- 0c62a62e-20a7-577e-b860-17331d68037e · search · success · None recorded
- e7279d83-a7c6-5f26-aa72-734763369232 · search · success · [3fb88183-6e44-5004-9dcc-a0fa8b5cb370](#evidence-3fb88183-6e44-5004-9dcc-a0fa8b5cb370)
- 7562db6f-1209-57be-83ad-52fe5d3b4a33 · search · success · [48b1c20d-e605-5711-bc71-1cf509eee134](#evidence-48b1c20d-e605-5711-bc71-1cf509eee134)
- cd6e9b52-c2e7-5b20-8d6b-fd8549063fb9 · search · success · [1ac63fa1-41b0-5b59-bc35-ea4be859463f](#evidence-1ac63fa1-41b0-5b59-bc35-ea4be859463f)
- a340e9a2-9d90-5627-b782-987179ab8b94 · search · success · [bdff7406-9ed0-5c3e-930b-692533825683](#evidence-bdff7406-9ed0-5c3e-930b-692533825683)
## Missing evidence

None recorded.

## Evidence index

### Evidence 8b83cd3a-a7f3-5530-93c3-c7fe16d09560
- change · warehouse\_inventory\_db · digest 7fe1cc175da492345ecd6796b8cab7bb0169d85fa3578850fce3e2fee4c1842f
- Content: Flyway Community Edition 9\.16\.0 by Redgate Database\: jdbc\:postgresql\:​\/\/inv\-db\-prod\.internal\:5432\/inventory Executing SQL migration\: V4\.12\_\_alpha\_warehouse\_code\_migration\.sql \[INFO\] Migration V4\.12\_\_alpha\_warehouse\_code\_migration\.sql applied successfully \(Execution time\: 1\.42s\) SQL Statement executed\: ALTER TABLE inventory\_snapshots ALTER COLUMN warehouse\_id TYPE VARCHAR\(32\)\;
### Evidence 8315be50-ac76-53fc-8c71-e3f961c0ff94
- log · kafka\_connect\.cdc\_inventory · digest cc2d636aea17abd42dacb840ea94ed094363415f1323d661750179092066db20
- Content: 2026\-12\-20 06\:20\:01\,811 INFO \[cdc\_inventory\|task\-0\] \[io\.debezium\.connector\.postgresql\.PostgresSchema\] Processing schema change event for relation public\.inventory\_snapshots\: field \'warehouse\_id\' schema modified from INT32 to STRING\. Kafka Topic\: cdc\.inventory\.public\.inventory\_snapshots
### Evidence 298511a1-a576-57eb-8adb-5018648fb143
- log · gke\.cluster\-prod\-us\-central1 · digest 6d3e1aebda302e84e1ee80c960339575e11ae62644a5d2f8ee3383a2917b33a8
- Content: \{\"timestamp\"\: \"2026\-12\-20T06\:45\:12Z\"\, \"logger\"\: \"cluster\-autoscaler\"\, \"message\"\: \"Scale\-up triggered\. Adding node group node\-pool\-highmem\-8 \(\+2 nodes\) due to unschedulable pods in namespace default\.\"\, \"decision\"\: \"SCALE\_UP\"\}
### Evidence a90b1290-9b2b-5a3f-9d8a-cb1cae645a38
- change · argo\_cd\.billing\-service · digest 3a7a3da31b54a8602824bd54e03dd97927a4467e7aa1553f6496347a913c1e90
- Content: \{\"timestamp\"\: \"2026\-12\-20T07\:00\:15Z\"\, \"application\"\: \"billing\-service\"\, \"sync\_status\"\: \"Synced\"\, \"health\_status\"\: \"Healthy\"\, \"revision\"\: \"commit 9f8a12d\"\, \"target\_tag\"\: \"v2\.14\.0\"\}
### Evidence 38b84c5e-5dd9-586e-8894-f2c41a199089
- execution · dbt\.stg\_inventory\_snapshots · digest 2bd0132c1cb34a73512486bc6d5ae4789cf891956cd93baeecd76722e46eb3fa
- Content: 07\:12\:03\.119283 \[info \] \[Thread\-1 \]\: Running 1 test\.\.\. 07\:12\:03\.401821 \[info \] \[Thread\-1 \]\: Executing compiled query for test\: not\_null\_stg\_inventory\_snapshots\_warehouse\_id 07\:12\:03\.401990 \[debug\] \[Thread\-1 \]\: Compiled SQL\: SELECT count\(\*\) AS failures FROM \`prod\-data\-platform\`\.\`analytics\_staging\`\.\`stg\_inventory\_snapshots\` WHERE warehouse\_id IS NULL 07\:12\:04\.582109 \[error\] \[Thread\-1 \]\: FAIL 482100 not\_null\_stg\_inventory\_snapshots\_warehouse\_id \.\.\.\.\. \[FAIL 482100 in 4\.12s\] Model compilation context\: safe\_cast\(json\_extract\_scalar\(raw\_payload\, \'\$\.warehouse\_id\'\) as int64\) as warehouse\_id
### Evidence b0c2c830-f078-5499-8f2e-cb6ce237e144
- log · airflow\.dag\_inventory\_analytics · digest 68aa7be3bc556d334f14781e4aac1f00d9b6740f56d518a5a6c2bb51116dfe19
- Content: \[2026\-12\-20 07\:12\:05\,421\] \{taskinstance\.py\:1851\} ERROR \- Task failed with exception\: Command \'dbt test \-\-select stg\_inventory\_snapshots\' returned non\-zero exit status 1\. Logs\: Completed with 1 failure\. Upstream models compiled\, downstream execution halted for job run id 849102\.
### Evidence ab3ed4bc-1301-5e6f-aeda-71367254801f
- metric · kafka\.broker\-3 · digest aea214dc802b4c0aedd456bcf1cb3c805c413cea924ff9e0065e508f8e55c30f
- Content: \{\"metric\"\: \"kafka\_server\_brokermetric\_bytesinpersec\"\, \"topic\"\: \"telemetry\.events\"\, \"broker\_id\"\: 3\, \"value\"\: 14892011\, \"unit\"\: \"bytes\/sec\"\, \"status\"\: \"NORMAL\"\}
### Evidence 77488736-e5c6-55fd-ac5c-da95b78c2a6a
- execution · airflow\.dag\_carrier\_settlements · digest 3d18e476db12b002c0f178bfda74ebe177292582dcf47b0bffb5a4b6cef75371
- Content: \[2026\-12\-20 08\:00\:00\,004\] \{dagrun\.py\:612\} INFO \- Marked run \<DagRun dag\_carrier\_settlements \@ 2026\-12\-20 07\:00\:00\+00\:00\> as SUCCESS\. Total execution time\: 142\.18s\.
### Evidence 5a9c4613-c105-52a9-999c-5ec5ef48a370
- log · airflow\.dag\_inventory\_analytics · digest 506978507546a414e889102e980970a24977a914ffbb540d0e28e8937b54a313
- Content: \[2026\-12\-20 08\:12\:00\,102\] \{taskinstance\.py\:1104\} INFO \- Dependencies not met for task \'build\_fct\_daily\_inventory\_summary\'\: Task \'dbt\_test\_staging\' is in state \'FAILED\'\. Task state set to UPSTREAM\_FAILED\.
### Evidence 3bfef646-e6f5-55a0-b386-09909fdc76a6
- metric · bigquery\.telemetry\_mart\.fct\_daily\_inventory\_summary · digest 4c2c93d4d18777bc4946dde5feef6e8831208da6525c443731009724fd0043b2
- Content: \{\"table\_id\"\: \"prod\-data\-platform\:telemetry\_mart\.fct\_daily\_inventory\_summary\"\, \"last\_modified\_timestamp\"\: \"2026\-12\-20T06\:15\:22Z\"\, \"row\_count\"\: 18491022\, \"freshness\_lag\_seconds\"\: 8978\}
### Evidence 3fb88183-6e44-5004-9dcc-a0fa8b5cb370
- execution · dbt\.stg\_inventory\_snapshots · digest 2bd0132c1cb34a73512486bc6d5ae4789cf891956cd93baeecd76722e46eb3fa
- Content: 07\:12\:03\.119283 \[info \] \[Thread\-1 \]\: Running 1 test\.\.\. 07\:12\:03\.401821 \[info \] \[Thread\-1 \]\: Executing compiled query for test\: not\_null\_stg\_inventory\_snapshots\_warehouse\_id 07\:12\:03\.401990 \[debug\] \[Thread\-1 \]\: Compiled SQL\: SELECT count\(\*\) AS failures FROM \`prod\-data\-platform\`\.\`analytics\_staging\`\.\`stg\_inventory\_snapshots\` WHERE warehouse\_id IS NULL 07\:12\:04\.582109 \[error\] \[Thread\-1 \]\: FAIL 482100 not\_null\_stg\_inventory\_snapshots\_warehouse\_id \.\.\.\.\. \[FAIL 482100 in 4\.12s\] Model compilation context\: safe\_cast\(json\_extract\_scalar\(raw\_payload\, \'\$\.warehouse\_id\'\) as int64\) as warehouse\_id
### Evidence 48b1c20d-e605-5711-bc71-1cf509eee134
- execution · dbt\.stg\_inventory\_snapshots · digest 2bd0132c1cb34a73512486bc6d5ae4789cf891956cd93baeecd76722e46eb3fa
- Content: 07\:12\:03\.119283 \[info \] \[Thread\-1 \]\: Running 1 test\.\.\. 07\:12\:03\.401821 \[info \] \[Thread\-1 \]\: Executing compiled query for test\: not\_null\_stg\_inventory\_snapshots\_warehouse\_id 07\:12\:03\.401990 \[debug\] \[Thread\-1 \]\: Compiled SQL\: SELECT count\(\*\) AS failures FROM \`prod\-data\-platform\`\.\`analytics\_staging\`\.\`stg\_inventory\_snapshots\` WHERE warehouse\_id IS NULL 07\:12\:04\.582109 \[error\] \[Thread\-1 \]\: FAIL 482100 not\_null\_stg\_inventory\_snapshots\_warehouse\_id \.\.\.\.\. \[FAIL 482100 in 4\.12s\] Model compilation context\: safe\_cast\(json\_extract\_scalar\(raw\_payload\, \'\$\.warehouse\_id\'\) as int64\) as warehouse\_id
### Evidence 1ac63fa1-41b0-5b59-bc35-ea4be859463f
- log · airflow\.dag\_inventory\_analytics · digest 506978507546a414e889102e980970a24977a914ffbb540d0e28e8937b54a313
- Content: \[2026\-12\-20 08\:12\:00\,102\] \{taskinstance\.py\:1104\} INFO \- Dependencies not met for task \'build\_fct\_daily\_inventory\_summary\'\: Task \'dbt\_test\_staging\' is in state \'FAILED\'\. Task state set to UPSTREAM\_FAILED\.
### Evidence bdff7406-9ed0-5c3e-930b-692533825683
- log · airflow\.dag\_inventory\_analytics · digest 68aa7be3bc556d334f14781e4aac1f00d9b6740f56d518a5a6c2bb51116dfe19
- Content: \[2026\-12\-20 07\:12\:05\,421\] \{taskinstance\.py\:1851\} ERROR \- Task failed with exception\: Command \'dbt test \-\-select stg\_inventory\_snapshots\' returned non\-zero exit status 1\. Logs\: Completed with 1 failure\. Upstream models compiled\, downstream execution halted for job run id 849102\.

## Usage

- Total model calls: 6
- Total tool calls: 8
- Provider: deterministic · model playbook\-v1
  - Prompt version: playbook\-1
  - Model calls: 0 · tool calls: 8
  - Elapsed: 7 ms
- Provider: groq · model openai\/gpt\-oss\-20b
  - Prompt version: reason\-v5
  - Model calls: 1 · tool calls: 0
  - Elapsed: 1784 ms
- Provider: groq · model openai\/gpt\-oss\-120b
  - Prompt version: reason\-v5
  - Model calls: 1 · tool calls: 0
  - Elapsed: 335 ms
- Provider: gemini · model gemini\-3\.5\-flash\-lite
  - Prompt version: reason\-v5
  - Model calls: 1 · tool calls: 0
  - Elapsed: 8811 ms
- Provider: gemini · model gemini\-3\.5\-flash\-lite
  - Prompt version: reason\-v5
  - Model calls: 1 · tool calls: 0
  - Elapsed: 11973 ms
- Provider: groq · model qwen\/qwen3\.8\-27b
  - Prompt version: reason\-v5
  - Model calls: 1 · tool calls: 0
  - Elapsed: 1451 ms
- Provider: groq · model qwen\/qwen3\.8\-27b
  - Prompt version: reason\-v5
  - Model calls: 1 · tool calls: 0
  - Elapsed: 2084 ms
