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
- Rationale: Data freshness SLA breach caused by dbt test failure due to schema contract change upstream in the source database\. Severity high is estimated from the cited records because no business impact was declared
- Business impact: Table telemetry\_mart\.fct\_daily\_inventory\_summary has not updated in \> 120 minutes\, breaching the 60m SLA threshold \(read from the records\, not declared\)
- Root cause location: warehouse\_inventory\_db
- Confidence: 0.75

## Diagnosis

- Symptom: \[ALERT\] DataFreshnessSLA\: Table telemetry\_mart\.fct\_daily\_inventory\_summary has not updated in \> 120 minutes \(SLA threshold\: 60m\)\. ([8b83cd3a-a7f3-5530-93c3-c7fe16d09560](#evidence-8b83cd3a-a7f3-5530-93c3-c7fe16d09560), [8315be50-ac76-53fc-8c71-e3f961c0ff94](#evidence-8315be50-ac76-53fc-8c71-e3f961c0ff94), [38b84c5e-5dd9-586e-8894-f2c41a199089](#evidence-38b84c5e-5dd9-586e-8894-f2c41a199089), [5a9c4613-c105-52a9-999c-5ec5ef48a370](#evidence-5a9c4613-c105-52a9-999c-5ec5ef48a370), [3bfef646-e6f5-55a0-b386-09909fdc76a6](#evidence-3bfef646-e6f5-55a0-b386-09909fdc76a6))
- Root cause: A schema migration on the source inventory database altered the warehouse\_id column type from INT32 to STRING\, which broke downstream dbt casting and validation logic\.
- Confidence rationale: Clear lineage from the database migration changing column types\, Kafka capturing the schema change\, dbt test failing due to type mismatch in casting logic\, and Airflow halting downstream tasks leading to the SLA breach\. Verified against 5 quoted record\(s\)\: signatures also matched pipeline\.
- Root cause evidence: [8b83cd3a-a7f3-5530-93c3-c7fe16d09560](#evidence-8b83cd3a-a7f3-5530-93c3-c7fe16d09560)
- Causal claim: The source database table inventory\_snapshots had its warehouse\_id column type altered from INT32 to VARCHAR\(32\)\. ([8b83cd3a-a7f3-5530-93c3-c7fe16d09560](#evidence-8b83cd3a-a7f3-5530-93c3-c7fe16d09560))
- Causal claim: Kafka Connect processed the schema change event\, modifying the field schema for cdc\.inventory\.public\.inventory\_snapshots\. ([8315be50-ac76-53fc-8c71-e3f961c0ff94](#evidence-8315be50-ac76-53fc-8c71-e3f961c0ff94))
- Causal claim: The dbt staging model test failed because its casting logic expected an integer type\. ([38b84c5e-5dd9-586e-8894-f2c41a199089](#evidence-38b84c5e-5dd9-586e-8894-f2c41a199089))
- Causal claim: Airflow task execution failed and downstream summaries were skipped\, triggering freshness SLA alerts\. ([5a9c4613-c105-52a9-999c-5ec5ef48a370](#evidence-5a9c4613-c105-52a9-999c-5ec5ef48a370), [3bfef646-e6f5-55a0-b386-09909fdc76a6](#evidence-3bfef646-e6f5-55a0-b386-09909fdc76a6))
- Causal link a77e39ed-cb07-51a8-988d-48cb8b63aa9e → 3207da67-08dd-5f20-b357-44b1747a21ba: [8b83cd3a-a7f3-5530-93c3-c7fe16d09560](#evidence-8b83cd3a-a7f3-5530-93c3-c7fe16d09560)
- Causal link 3207da67-08dd-5f20-b357-44b1747a21ba → 04601e9b-d11c-59f4-9507-369614248a65: [8b83cd3a-a7f3-5530-93c3-c7fe16d09560](#evidence-8b83cd3a-a7f3-5530-93c3-c7fe16d09560), [8315be50-ac76-53fc-8c71-e3f961c0ff94](#evidence-8315be50-ac76-53fc-8c71-e3f961c0ff94)
- Causal link 04601e9b-d11c-59f4-9507-369614248a65 → 1c7c2179-02ef-5220-8c3b-c0e95ffa09f0: [8315be50-ac76-53fc-8c71-e3f961c0ff94](#evidence-8315be50-ac76-53fc-8c71-e3f961c0ff94), [38b84c5e-5dd9-586e-8894-f2c41a199089](#evidence-38b84c5e-5dd9-586e-8894-f2c41a199089)
- Causal link 1c7c2179-02ef-5220-8c3b-c0e95ffa09f0 → 90a36e0c-0ad5-5e60-81be-ca4468d9b690: [38b84c5e-5dd9-586e-8894-f2c41a199089](#evidence-38b84c5e-5dd9-586e-8894-f2c41a199089), [5a9c4613-c105-52a9-999c-5ec5ef48a370](#evidence-5a9c4613-c105-52a9-999c-5ec5ef48a370), [3bfef646-e6f5-55a0-b386-09909fdc76a6](#evidence-3bfef646-e6f5-55a0-b386-09909fdc76a6)
- Causal link 90a36e0c-0ad5-5e60-81be-ca4468d9b690 → e693e803-c180-539f-9dd9-6c3e26badba0: [5a9c4613-c105-52a9-999c-5ec5ef48a370](#evidence-5a9c4613-c105-52a9-999c-5ec5ef48a370), [3bfef646-e6f5-55a0-b386-09909fdc76a6](#evidence-3bfef646-e6f5-55a0-b386-09909fdc76a6), [8b83cd3a-a7f3-5530-93c3-c7fe16d09560](#evidence-8b83cd3a-a7f3-5530-93c3-c7fe16d09560), [8315be50-ac76-53fc-8c71-e3f961c0ff94](#evidence-8315be50-ac76-53fc-8c71-e3f961c0ff94), [38b84c5e-5dd9-586e-8894-f2c41a199089](#evidence-38b84c5e-5dd9-586e-8894-f2c41a199089)

## Dependency radius
- Origin: warehouse\_inventory\_db
- Upstream: None recorded
- Downstream: airflow\.dag\_inventory\_analytics\, dbt\.stg\_inventory\_snapshots\, kafka\_connect\.cdc\_inventory
- Evidence: [38b84c5e-5dd9-586e-8894-f2c41a199089](#evidence-38b84c5e-5dd9-586e-8894-f2c41a199089), [8315be50-ac76-53fc-8c71-e3f961c0ff94](#evidence-8315be50-ac76-53fc-8c71-e3f961c0ff94), [8b83cd3a-a7f3-5530-93c3-c7fe16d09560](#evidence-8b83cd3a-a7f3-5530-93c3-c7fe16d09560), [b0c2c830-f078-5499-8f2e-cb6ce237e144](#evidence-b0c2c830-f078-5499-8f2e-cb6ce237e144)
- 3 dependency links were read from the records\, not declared

## Hypotheses
- The database schema change of warehouse\_id from INT32 to STRING caused the dbt casting logic to fail\, blocking the downstream pipeline\. (supported)
  - Supporting: [8b83cd3a-a7f3-5530-93c3-c7fe16d09560](#evidence-8b83cd3a-a7f3-5530-93c3-c7fe16d09560), [38b84c5e-5dd9-586e-8894-f2c41a199089](#evidence-38b84c5e-5dd9-586e-8894-f2c41a199089)
  - Refuting: None recorded
- The pipeline is stuck in an UPSTREAM\_FAILED state because the dbt test failure was not automatically remediated or bypassed\. (supported)
  - Supporting: [5a9c4613-c105-52a9-999c-5ec5ef48a370](#evidence-5a9c4613-c105-52a9-999c-5ec5ef48a370)
  - Refuting: None recorded
- The GKE cluster scale\-up event indicates resource contention that might have delayed or killed the dbt execution process\, appearing as a test failure\. (rejected)
  - Supporting: None recorded
  - Refuting: [298511a1-a576-57eb-8adb-5018648fb143](#evidence-298511a1-a576-57eb-8adb-5018648fb143), [38b84c5e-5dd9-586e-8894-f2c41a199089](#evidence-38b84c5e-5dd9-586e-8894-f2c41a199089)

## Recommendations

### code at analytics\_staging\.stg\_inventory\_snapshots

Update the dbt staging model casting logic for warehouse\_id from int64 to string to match the source schema migration\.

**Why this change:** Updating the cast to string directly accommodates the upstream schema change in the source database without requiring a risky rollback of the database migration\. This is the smallest change necessary to unblock downstream dbt tests and data pipelines\.

Proposed patch (not applied):

```diff
--- a/models/staging/stg_inventory_snapshots.sql
+++ b/models/staging/stg_inventory_snapshots.sql
@@ -1 +1 @@
-safe_cast(json_extract_scalar(raw_payload, '$.warehouse_id') as int64) as warehouse_id
+safe_cast(json_extract_scalar(raw_payload, '$.warehouse_id') as string) as warehouse_id
```

Patch check: Matches the retrieved records
- All 1 removed\/context line\(s\) matched retrieved records\.

- Evidence: [8b83cd3a-a7f3-5530-93c3-c7fe16d09560](#evidence-8b83cd3a-a7f3-5530-93c3-c7fe16d09560)
- Impacted components: warehouse\_inventory\_db\, alertmanager\, airflow\.dag\_inventory\_analytics\, dbt\.stg\_inventory\_snapshots\, kafka\_connect\.cdc\_inventory

Risks:
- Downstream models expecting an integer warehouse\_id might fail if they have not been updated or cast explicitly\.
- Potential type mismatch in join keys if other tables still treat warehouse\_id strictly as an integer\.

Validation:
- Run \`dbt test \-\-select stg\_inventory\_snapshots\` and expect 0 failures\.
- Run \`airflow dags trigger dag\_inventory\_analytics\` and expect the DAG to complete successfully\.
- Verify BigQuery table \`telemetry\_mart\.fct\_daily\_inventory\_summary\` updates and freshness lag drops below 60 minutes\.

Rollback:
- Revert the staging model code change back to casting as int64 via git revert\.
- Trigger dbt run to restore previous casting behavior\.


## Guard against a repeat

**Stops casting warehouse\_id as int64 in stg\_inventory\_snapshots.** Proposed only. Nothing was installed.

- Watches: analytics\_staging\.stg\_inventory\_snapshots
- Must not contain: as int64

Partly proven on this incident's own records ([38b84c5e-5dd9-586e-8894-f2c41a199089](#evidence-38b84c5e-5dd9-586e-8894-f2c41a199089)):
- Version before the change: not shown in the records
- Version that failed: stops it
- Proposed fix: lets it through
- No record shows the watched place in a version that worked

It would have stopped this incident 93 minutes before the first alert.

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
- c763bc8a-0f3a-5acf-a43c-229b09fcff4d · search · success · [124929e5-c254-5afc-a8ae-c09f9aaeb87a](#evidence-124929e5-c254-5afc-a8ae-c09f9aaeb87a), [15181722-aea2-5f76-b1a4-bf1ff2248be7](#evidence-15181722-aea2-5f76-b1a4-bf1ff2248be7)
- ae34da40-ac6e-5032-9681-9622ae53fe3c · search · success · [b4ca1b20-86c4-529f-9aaa-acc011753059](#evidence-b4ca1b20-86c4-529f-9aaa-acc011753059)
- 7755549c-1dee-5595-b150-f6c915cae495 · search · success · None recorded
- cddb716b-c9cf-5336-a3b8-a72061099dbf · search · success · [d95f268d-f9a4-515c-94af-298f9a7cf26c](#evidence-d95f268d-f9a4-515c-94af-298f9a7cf26c)
- 13f6736b-dcd8-540e-b66a-9a81293dd1ee · search · success · [9dd5f214-e49a-53ed-ba24-4e5f0d339a0d](#evidence-9dd5f214-e49a-53ed-ba24-4e5f0d339a0d)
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
### Evidence 124929e5-c254-5afc-a8ae-c09f9aaeb87a
- execution · dbt\.stg\_inventory\_snapshots · digest 2bd0132c1cb34a73512486bc6d5ae4789cf891956cd93baeecd76722e46eb3fa
- Content: 07\:12\:03\.119283 \[info \] \[Thread\-1 \]\: Running 1 test\.\.\. 07\:12\:03\.401821 \[info \] \[Thread\-1 \]\: Executing compiled query for test\: not\_null\_stg\_inventory\_snapshots\_warehouse\_id 07\:12\:03\.401990 \[debug\] \[Thread\-1 \]\: Compiled SQL\: SELECT count\(\*\) AS failures FROM \`prod\-data\-platform\`\.\`analytics\_staging\`\.\`stg\_inventory\_snapshots\` WHERE warehouse\_id IS NULL 07\:12\:04\.582109 \[error\] \[Thread\-1 \]\: FAIL 482100 not\_null\_stg\_inventory\_snapshots\_warehouse\_id \.\.\.\.\. \[FAIL 482100 in 4\.12s\] Model compilation context\: safe\_cast\(json\_extract\_scalar\(raw\_payload\, \'\$\.warehouse\_id\'\) as int64\) as warehouse\_id
### Evidence 15181722-aea2-5f76-b1a4-bf1ff2248be7
- log · airflow\.dag\_inventory\_analytics · digest 68aa7be3bc556d334f14781e4aac1f00d9b6740f56d518a5a6c2bb51116dfe19
- Content: \[2026\-12\-20 07\:12\:05\,421\] \{taskinstance\.py\:1851\} ERROR \- Task failed with exception\: Command \'dbt test \-\-select stg\_inventory\_snapshots\' returned non\-zero exit status 1\. Logs\: Completed with 1 failure\. Upstream models compiled\, downstream execution halted for job run id 849102\.
### Evidence b4ca1b20-86c4-529f-9aaa-acc011753059
- execution · dbt\.stg\_inventory\_snapshots · digest 2bd0132c1cb34a73512486bc6d5ae4789cf891956cd93baeecd76722e46eb3fa
- Content: 07\:12\:03\.119283 \[info \] \[Thread\-1 \]\: Running 1 test\.\.\. 07\:12\:03\.401821 \[info \] \[Thread\-1 \]\: Executing compiled query for test\: not\_null\_stg\_inventory\_snapshots\_warehouse\_id 07\:12\:03\.401990 \[debug\] \[Thread\-1 \]\: Compiled SQL\: SELECT count\(\*\) AS failures FROM \`prod\-data\-platform\`\.\`analytics\_staging\`\.\`stg\_inventory\_snapshots\` WHERE warehouse\_id IS NULL 07\:12\:04\.582109 \[error\] \[Thread\-1 \]\: FAIL 482100 not\_null\_stg\_inventory\_snapshots\_warehouse\_id \.\.\.\.\. \[FAIL 482100 in 4\.12s\] Model compilation context\: safe\_cast\(json\_extract\_scalar\(raw\_payload\, \'\$\.warehouse\_id\'\) as int64\) as warehouse\_id
### Evidence d95f268d-f9a4-515c-94af-298f9a7cf26c
- log · airflow\.dag\_inventory\_analytics · digest 506978507546a414e889102e980970a24977a914ffbb540d0e28e8937b54a313
- Content: \[2026\-12\-20 08\:12\:00\,102\] \{taskinstance\.py\:1104\} INFO \- Dependencies not met for task \'build\_fct\_daily\_inventory\_summary\'\: Task \'dbt\_test\_staging\' is in state \'FAILED\'\. Task state set to UPSTREAM\_FAILED\.
### Evidence 9dd5f214-e49a-53ed-ba24-4e5f0d339a0d
- log · gke\.cluster\-prod\-us\-central1 · digest 6d3e1aebda302e84e1ee80c960339575e11ae62644a5d2f8ee3383a2917b33a8
- Content: \{\"timestamp\"\: \"2026\-12\-20T06\:45\:12Z\"\, \"logger\"\: \"cluster\-autoscaler\"\, \"message\"\: \"Scale\-up triggered\. Adding node group node\-pool\-highmem\-8 \(\+2 nodes\) due to unschedulable pods in namespace default\.\"\, \"decision\"\: \"SCALE\_UP\"\}

## Usage

- Total model calls: 7
- Total tool calls: 9
- Provider: deterministic · model playbook\-v1
  - Prompt version: playbook\-1
  - Model calls: 0 · tool calls: 9
  - Elapsed: 15 ms
- Provider: gemini · model gemini\-3\.1\-flash\-lite
  - Prompt version: reason\-v7
  - Model calls: 1 · tool calls: 0
  - Elapsed: 1532 ms
- Provider: gemini · model gemini\-3\.5\-flash\-lite
  - Prompt version: reason\-v7
  - Model calls: 1 · tool calls: 0
  - Elapsed: 6091 ms
- Provider: gemini · model gemini\-3\.5\-flash\-lite
  - Prompt version: reason\-v7
  - Model calls: 1 · tool calls: 0
  - Elapsed: 5484 ms
- Provider: gemini · model gemini\-3\.5\-flash\-lite
  - Prompt version: reason\-v7
  - Model calls: 1 · tool calls: 0
  - Elapsed: 2512 ms
- Provider: openrouter · model nvidia\/nemotron\-3\.5\-lightning\:free
  - Prompt version: reason\-v7
  - Model calls: 1 · tool calls: 0
  - Elapsed: 49 ms
- Provider: openrouter · model nvidia\/nemotron\-3\.5\-lightning\:free
  - Prompt version: reason\-v7
  - Model calls: 1 · tool calls: 0
  - Elapsed: 90 ms
- Provider: gemini · model gemini\-3\.5\-flash\-lite
  - Prompt version: reason\-v7
  - Model calls: 1 · tool calls: 0
  - Elapsed: 2695 ms
