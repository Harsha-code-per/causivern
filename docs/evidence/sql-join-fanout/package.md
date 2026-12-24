# Approval package for run cd36d444-1c4c-5809-a5cd-f573ba4b46bd

## Summary

- Incident: 89a5b8c1-bbe4-58dd-b99e-229828788814
- Revision: 1
- Run state: awaiting_review
- Completion: complete
- Outcome: incident
- Failure class: sql_transformation
- Severity: high
- First affected component: dag\_finance\_nightly\_audit
- Classification evidence: [f6d2241b-e1ae-5817-bc3b-19a32faef1a8](#evidence-f6d2241b-e1ae-5817-bc3b-19a32faef1a8)
- Rationale: The financial reconciliation audit DAG failed due to an inflated billing total caused by a faulty join refactor in the fct\_shipment\_billing model\. Severity high is estimated from the cited records because no business impact was declared
- Business impact: Unknown\: no usable business impact declaration was retrieved
- Root cause location: models\/marts\/finance\/fct\_shipment\_billing\.sql
- Confidence: 0.70

## Diagnosis

- Symptom: Alert\: FinancialReconciliationVarianceExceeded triggered in Airflow DAG dag\_finance\_nightly\_audit\. Variance ratio 0\.555 exceeds threshold 0\.005\. ([1444e04f-a10e-5cf0-a368-4e3450801ad9](#evidence-1444e04f-a10e-5cf0-a368-4e3450801ad9))
- Root cause: A code commit refactored the join logic in models\/marts\/finance\/fct\_shipment\_billing\.sql\, removing the effective date range condition and creating a Cartesian product\/duplicate rows\.
- Confidence rationale: The code commit directly shows the exact change that removed the temporal and join constraints\, and subsequent execution logs confirm a massive row count inflation and failing uniqueness tests corresponding with the audit failure\. Verified against 3 quoted record\(s\)\: signatures also matched pipeline\; 1 unverified citation\(s\) were dropped\.
- Root cause evidence: [f6d2241b-e1ae-5817-bc3b-19a32faef1a8](#evidence-f6d2241b-e1ae-5817-bc3b-19a32faef1a8)
- Causal claim: A developer committed a refactor to fct\_shipment\_billing\.sql removing the effective date condition from the carrier surcharge join\. ([f6d2241b-e1ae-5817-bc3b-19a32faef1a8](#evidence-f6d2241b-e1ae-5817-bc3b-19a32faef1a8))
- Causal claim: The dbt model executed\, causing row counts to more than triple and uniqueness tests to fail due to duplicate rows\. ([4db46c42-99df-5263-8180-4212f2bce823](#evidence-4db46c42-99df-5263-8180-4212f2bce823))
- Causal claim: The nightly financial audit DAG detected a significant financial variance between the inflated total billed amount and the expected telemetry\. ([1444e04f-a10e-5cf0-a368-4e3450801ad9](#evidence-1444e04f-a10e-5cf0-a368-4e3450801ad9))
- Causal link 3572e08d-9d97-525e-8eb7-80df9db31430 → fd691c9b-bb85-5327-bf42-b9e3d466bdb0: [f6d2241b-e1ae-5817-bc3b-19a32faef1a8](#evidence-f6d2241b-e1ae-5817-bc3b-19a32faef1a8)
- Causal link fd691c9b-bb85-5327-bf42-b9e3d466bdb0 → 8b9c53ca-80b0-5838-95fc-3460062b5fbd: [f6d2241b-e1ae-5817-bc3b-19a32faef1a8](#evidence-f6d2241b-e1ae-5817-bc3b-19a32faef1a8), [4db46c42-99df-5263-8180-4212f2bce823](#evidence-4db46c42-99df-5263-8180-4212f2bce823)
- Causal link 8b9c53ca-80b0-5838-95fc-3460062b5fbd → 1f9adbd8-019d-5a9b-828b-1352cfc0dbf1: [4db46c42-99df-5263-8180-4212f2bce823](#evidence-4db46c42-99df-5263-8180-4212f2bce823), [1444e04f-a10e-5cf0-a368-4e3450801ad9](#evidence-1444e04f-a10e-5cf0-a368-4e3450801ad9)
- Causal link 1f9adbd8-019d-5a9b-828b-1352cfc0dbf1 → c11695c9-2bdd-583b-a010-1a7e74886ab4: [1444e04f-a10e-5cf0-a368-4e3450801ad9](#evidence-1444e04f-a10e-5cf0-a368-4e3450801ad9)

## Dependency radius
- Origin: dag\_finance\_nightly\_audit
- Upstream: None recorded
- Downstream: None recorded
- Evidence: None recorded
- No declared dependency edges connect to dag\_finance\_nightly\_audit\; additional dependencies may exist

## Hypotheses
- The recent refactor of the join logic in fct\_shipment\_billing\.sql introduced a Cartesian product or incorrect join condition\, causing duplicate rows and inflated financial totals\. (supported)
  - Supporting: [f6d2241b-e1ae-5817-bc3b-19a32faef1a8](#evidence-f6d2241b-e1ae-5817-bc3b-19a32faef1a8)
  - Refuting: None recorded
- The upstream source for carrier surcharges contains duplicate records or overlapping effective date ranges\, which\, when joined\, causes the downstream model to multiply billing amounts\. (rejected)
  - Supporting: None recorded
  - Refuting: [f6d2241b-e1ae-5817-bc3b-19a32faef1a8](#evidence-f6d2241b-e1ae-5817-bc3b-19a32faef1a8)
- The IAM label change applied to the compliance auditor role inadvertently restricted access to specific partitions or datasets\, causing the audit query to return incomplete or incorrect data\. (rejected)
  - Supporting: None recorded
  - Refuting: [1444e04f-a10e-5cf0-a368-4e3450801ad9](#evidence-1444e04f-a10e-5cf0-a368-4e3450801ad9)

## Recommendations

### code at models\/marts\/finance\/fct\_shipment\_billing\.sql

Restore the effective date range condition in the carrier surcharge join in fct\_shipment\_billing\.sql\.
Evidence: [f6d2241b-e1ae-5817-bc3b-19a32faef1a8](#evidence-f6d2241b-e1ae-5817-bc3b-19a32faef1a8)
Impacted components: models\/marts\/finance\/fct\_shipment\_billing\.sql\, dag\_finance\_nightly\_audit
Proposed patch: diff \-\-git a\/models\/marts\/finance\/fct\_shipment\_billing\.sql b\/models\/marts\/finance\/fct\_shipment\_billing\.sql index f82c390\.\.a4b9112 100644 \-\-\- a\/models\/marts\/finance\/fct\_shipment\_billing\.sql \+\+\+ b\/models\/marts\/finance\/fct\_shipment\_billing\.sql \@\@ \-24\,4 \+24\,5 \@\@ SELECT s\.billed\_amount \+ COALESCE\(sur\.surcharge\_amount\, 0\) AS total\_billed FROM \{\{ ref\(\'stg\_shipments\'\) \}\} s LEFT JOIN \{\{ ref\(\'stg\_carrier\_surcharges\'\) \}\} sur \- ON s\.carrier\_id \= sur\.carrier\_id \+ ON s\.carrier\_id \= sur\.carrier\_id \+ AND s\.created\_at BETWEEN sur\.effective\_start AND sur\.effective\_end

Risks:
- Re\-introducing the date constraint might drop records if surcharge effective dates do not perfectly cover shipment creation timestamps\.

Validation:
- Run dbt test \-\-select fct\_shipment\_billing to verify uniqueness and non\-null constraints pass\.
- Re\-run the financial audit DAG and verify the variance ratio is within acceptable limits\.

Rollback:
- Revert the git commit if downstream models depend on the simplified join output for other reasons\.


## Timeline
- 2026-12-20T06:45:00+00:00 · infrastructure\-terraform · change record from infrastructure\-terraform ([134dbd78-b399-5dea-a436-3b0124802490](#evidence-134dbd78-b399-5dea-a436-3b0124802490))
- 2026-12-20T07:12:00+00:00 · models\/marts\/finance\/fct\_shipment\_billing\.sql · code record from models\/marts\/finance\/fct\_shipment\_billing\.sql ([f6d2241b-e1ae-5817-bc3b-19a32faef1a8](#evidence-f6d2241b-e1ae-5817-bc3b-19a32faef1a8))
- 2026-12-20T07:15:33+00:00 · gke\-data\-platform\-pool\-2 · log record from gke\-data\-platform\-pool\-2 ([1b257e99-0e0a-5f09-862b-f44a824e1cc3](#evidence-1b257e99-0e0a-5f09-862b-f44a824e1cc3))
- 2026-12-20T07:34:01+00:00 · dag\_dbt\_hourly · log record from dag\_dbt\_hourly ([4db46c42-99df-5263-8180-4212f2bce823](#evidence-4db46c42-99df-5263-8180-4212f2bce823))
- 2026-12-20T07:35:12+00:00 · models\/marts\/finance\/fct\_shipment\_billing\.sql · execution record from models\/marts\/finance\/fct\_shipment\_billing\.sql ([9dbd7ab6-5180-56d0-8291-a80da26be194](#evidence-9dbd7ab6-5180-56d0-8291-a80da26be194))
- 2026-12-20T07:40:00+00:00 · fct\_shipment\_billing · metric record from fct\_shipment\_billing ([a7157167-3b0a-522c-afb1-7d8608ce2560](#evidence-a7157167-3b0a-522c-afb1-7d8608ce2560))
- 2026-12-20T08:00:00+00:00 · kafka\-cluster\-prod\-1 · metric record from kafka\-cluster\-prod\-1 ([6e0544be-8a1f-58e8-9998-4393b1acc9d6](#evidence-6e0544be-8a1f-58e8-9998-4393b1acc9d6))
- 2026-12-20T08:10:00+00:00 · dataflow\-package\-ingest\-pipeline · execution record from dataflow\-package\-ingest\-pipeline ([442a4796-fb3e-5bda-94d2-567699609195](#evidence-442a4796-fb3e-5bda-94d2-567699609195))
- 2026-12-20T08:12:00+00:00 · pubsub\.googleapis\.com · metric record from pubsub\.googleapis\.com ([e4da3868-7a98-5022-9f52-8702990d1350](#evidence-e4da3868-7a98-5022-9f52-8702990d1350))
- 2026-12-20T08:15:02+00:00 · dag\_finance\_nightly\_audit · log record from dag\_finance\_nightly\_audit ([1444e04f-a10e-5cf0-a368-4e3450801ad9](#evidence-1444e04f-a10e-5cf0-a368-4e3450801ad9))

## Declared dependencies

## Tool events
- 2f9798b6-f8ef-5080-927f-e3bf64d07406 · list\_records · success · [134dbd78-b399-5dea-a436-3b0124802490](#evidence-134dbd78-b399-5dea-a436-3b0124802490), [f6d2241b-e1ae-5817-bc3b-19a32faef1a8](#evidence-f6d2241b-e1ae-5817-bc3b-19a32faef1a8), [1b257e99-0e0a-5f09-862b-f44a824e1cc3](#evidence-1b257e99-0e0a-5f09-862b-f44a824e1cc3), [4db46c42-99df-5263-8180-4212f2bce823](#evidence-4db46c42-99df-5263-8180-4212f2bce823), [9dbd7ab6-5180-56d0-8291-a80da26be194](#evidence-9dbd7ab6-5180-56d0-8291-a80da26be194), [a7157167-3b0a-522c-afb1-7d8608ce2560](#evidence-a7157167-3b0a-522c-afb1-7d8608ce2560), [6e0544be-8a1f-58e8-9998-4393b1acc9d6](#evidence-6e0544be-8a1f-58e8-9998-4393b1acc9d6), [442a4796-fb3e-5bda-94d2-567699609195](#evidence-442a4796-fb3e-5bda-94d2-567699609195), [e4da3868-7a98-5022-9f52-8702990d1350](#evidence-e4da3868-7a98-5022-9f52-8702990d1350), [1444e04f-a10e-5cf0-a368-4e3450801ad9](#evidence-1444e04f-a10e-5cf0-a368-4e3450801ad9)
- 30792b92-53a7-50e5-b643-5e9396985d3f · search · success · None recorded
- 0d63f76c-6c52-57fd-b530-da3cda6c2bba · search · success · None recorded
- 0c62a62e-20a7-577e-b860-17331d68037e · search · success · None recorded
- 3a98d119-0caf-5c3d-99db-8fc57eda586b · search · success · [293989bc-0a68-5c15-a9cf-7bf38335053c](#evidence-293989bc-0a68-5c15-a9cf-7bf38335053c), [f67a0613-6744-50d4-9e48-a7ce8a7a8eb0](#evidence-f67a0613-6744-50d4-9e48-a7ce8a7a8eb0)
- 6c5071d1-eebb-5606-b0a6-7f1aa84b55bf · search · success · [f2cc7dde-7e37-5ea7-b6d0-f68a823d0dbe](#evidence-f2cc7dde-7e37-5ea7-b6d0-f68a823d0dbe)
- ae8d3954-b742-542d-95b4-b290d5964831 · search · success · [b9d949ed-7830-5049-8596-e64b34c3987c](#evidence-b9d949ed-7830-5049-8596-e64b34c3987c)
- fdc53434-5d5b-5455-ba20-facb77f37043 · search · success · [58ac012a-a6b8-5837-9ad0-cd971d453c8f](#evidence-58ac012a-a6b8-5837-9ad0-cd971d453c8f)
- df285a4c-3772-5039-985c-cb052be00588 · search · success · [f39a4d10-67d1-5200-937e-b8fcd7105932](#evidence-f39a4d10-67d1-5200-937e-b8fcd7105932)
## Missing evidence

- Business impact was not available\; severity is unknown

## Evidence index

### Evidence 134dbd78-b399-5dea-a436-3b0124802490
- change · infrastructure\-terraform · digest dc4476781ee641b2c572869e1ed58b557b784f7ea2975c13e3338de616416153
- Content: Apply complete\! Resources\: 0 added\, 1 changed\, 0 destroyed\. Modified bigquery\_dataset\_iam\_member\.compliance\_auditor\_role labels\.
### Evidence f6d2241b-e1ae-5817-bc3b-19a32faef1a8
- code · models\/marts\/finance\/fct\_shipment\_billing\.sql · digest 8d44f0d876f4e0e980a43382b42bf973044431ea49e878fa1852467b8c65b75e
- Content: commit bd8a3f1b4029a1e892cfa711 Author\: dev\-user\-42 \<\[REDACTED\]\> Date\: Sun Dec 20 07\:12\:00 2026 \+0000 refactor\(dbt\)\: simplify carrier surcharge join logic diff \-\-git a\/models\/marts\/finance\/fct\_shipment\_billing\.sql b\/models\/marts\/finance\/fct\_shipment\_billing\.sql index a4b9112\.\.f82c390 100644 \-\-\- a\/models\/marts\/finance\/fct\_shipment\_billing\.sql \+\+\+ b\/models\/marts\/finance\/fct\_shipment\_billing\.sql \@\@ \-24\,5 \+24\,4 \@\@ SELECT s\.billed\_amount \+ COALESCE\(sur\.surcharge\_amount\, 0\) AS total\_billed FROM \{\{ ref\(\'stg\_shipments\'\) \}\} s LEFT JOIN \{\{ ref\(\'stg\_carrier\_surcharges\'\) \}\} sur \- ON s\.carrier\_id \= sur\.carrier\_id \- AND s\.created\_at BETWEEN sur\.effective\_start AND sur\.effective\_end \+ ON s\.carrier\_id \= sur\.carrier\_id
### Evidence 1b257e99-0e0a-5f09-862b-f44a824e1cc3
- log · gke\-data\-platform\-pool\-2 · digest 3a502ef90c501352f40c92821d1daa6d9fd1608de7dc182c92ef3287690c1cda
- Content: 2026\-12\-20T07\:15\:33\.102Z cluster\-autoscaler ScaleUp\: Node group gke\-pool\-2\-autoscaled scaled up from 4 to 5 nodes due to CPU requests\.
### Evidence 4db46c42-99df-5263-8180-4212f2bce823
- log · dag\_dbt\_hourly · digest aa0bb00358c0b609b984cbd18e74cbfbf7127102302c3b6706036d58814cb0cb
- Content: \[2026\-12\-20T07\:34\:01\.892Z\] \{bash\.py\:102\} INFO \- 07\:34\:01 Completed model models\/marts\/finance\/fct\_shipment\_billing\.sql in 18\.42s \(1241408 rows affected\)
### Evidence 9dbd7ab6-5180-56d0-8291-a80da26be194
- execution · models\/marts\/finance\/fct\_shipment\_billing\.sql · digest 27b9a4345601a4e25f5b1c313c70707b8013f3fb1e41c1db7a8231db7957aaa5
- Content: 2026\-12\-20 07\:35\:12 UTC \[INFO\] Running dbt test \-\-select fct\_shipment\_billing 2026\-12\-20 07\:35\:18 UTC \[FAIL 1\] unique\_fct\_shipment\_billing\_shipment\_id \.\.\.\.\. \[FAIL 341208 in 5\.82s\] 2026\-12\-20 07\:35\:18 UTC \[ERROR\] Finished running 1 test\. Found 1 failure\. 2026\-12\-20 07\:35\:18 UTC \[ERROR\] Compiled test SQL\: SELECT shipment\_id\, count\(\*\) as num\_records FROM \`logistics\-prod\-data\.prod\_analytics\_finance\.fct\_shipment\_billing\` GROUP BY shipment\_id HAVING count\(\*\) \> 1
### Evidence a7157167-3b0a-522c-afb1-7d8608ce2560
- metric · fct\_shipment\_billing · digest 30bc3bf6dc03fbeec11ace0f2dbf7270ad1996916542c03c6e1204d99f28c552
- Content: \{\"metric\"\: \"bigquery\.googleapis\.com\/storage\/table\/row\_count\"\, \"resource\"\: \{\"dataset\_id\"\: \"prod\_analytics\_finance\"\, \"table\_id\"\: \"fct\_shipment\_billing\"\}\, \"points\"\: \[\[\"2026\-12\-20T06\:30\:00Z\"\, 410200\]\, \[\"2026\-12\-20T07\:35\:00Z\"\, 1241408\]\]\}
### Evidence 6e0544be-8a1f-58e8-9998-4393b1acc9d6
- metric · kafka\-cluster\-prod\-1 · digest 35a81e9d9a282cea7f2c117aa59f0fdde41745164a7670edcb2532fbc7db9363
- Content: \{\"metric\"\: \"kafka\.consumer\.lag\"\, \"topic\"\: \"telemetry\.scans\.v1\"\, \"consumer\_group\"\: \"bq\-ingest\-group\"\, \"value\"\: 14\}
### Evidence 442a4796-fb3e-5bda-94d2-567699609195
- execution · dataflow\-package\-ingest\-pipeline · digest 0f58ac915bf8ba701d8ea101db8f31f7894dda943c57b93f68897a5d226e1cd5
- Content: \{\"job\_id\"\: \"2026\-12\-20\_00\_00\_01\-18239018239\"\, \"job\_name\"\: \"dataflow\-package\-ingest\-pipeline\"\, \"state\"\: \"JOB\_STATE\_RUNNING\"\, \"system\_lag\_seconds\"\: 1\.4\, \"elements\_processed\_per\_sec\"\: 4180\}
### Evidence e4da3868-7a98-5022-9f52-8702990d1350
- metric · pubsub\.googleapis\.com · digest 0ee2929ccd96ecd95885b2ba9bc98c717be2d7f0676d1219e40e40793f08f711
- Content: \{\"subscription\_id\"\: \"sub\-fleet\-telemetry\-bq\"\, \"num\_undelivered\_messages\"\: 38\, \"oldest\_unacked\_message\_age\_seconds\"\: 2\}
### Evidence 1444e04f-a10e-5cf0-a368-4e3450801ad9
- log · dag\_finance\_nightly\_audit · digest dd04993605f68c0bc26304578322cea7fa1d2e235c857ea185bf0a8e47c0dae1
- Content: \[2026\-12\-20T08\:15\:02\.148Z\] \{taskinstance\.py\:1150\} ERROR \- Task failed with exception\: AirflowException\(\'Audit failure\: BigQuery query returned total\_billed\=\$482\,190\.50 vs telemetry\_expected\=\$310\,040\.00\. Variance delta of \$172\,150\.50 exceeds tolerance of \$500\.00\. Query executed\: SELECT SUM\(billed\_amount\)\, SUM\(expected\_amount\) FROM \`logistics\-prod\-data\.prod\_analytics\_finance\.fct\_shipment\_billing\` WHERE process\_date \= \"2026\-12\-19\"\'\)
### Evidence 293989bc-0a68-5c15-a9cf-7bf38335053c
- code · models\/marts\/finance\/fct\_shipment\_billing\.sql · digest 8d44f0d876f4e0e980a43382b42bf973044431ea49e878fa1852467b8c65b75e
- Content: commit bd8a3f1b4029a1e892cfa711 Author\: dev\-user\-42 \<\[REDACTED\]\> Date\: Sun Dec 20 07\:12\:00 2026 \+0000 refactor\(dbt\)\: simplify carrier surcharge join logic diff \-\-git a\/models\/marts\/finance\/fct\_shipment\_billing\.sql b\/models\/marts\/finance\/fct\_shipment\_billing\.sql index a4b9112\.\.f82c390 100644 \-\-\- a\/models\/marts\/finance\/fct\_shipment\_billing\.sql \+\+\+ b\/models\/marts\/finance\/fct\_shipment\_billing\.sql \@\@ \-24\,5 \+24\,4 \@\@ SELECT s\.billed\_amount \+ COALESCE\(sur\.surcharge\_amount\, 0\) AS total\_billed FROM \{\{ ref\(\'stg\_shipments\'\) \}\} s LEFT JOIN \{\{ ref\(\'stg\_carrier\_surcharges\'\) \}\} sur \- ON s\.carrier\_id \= sur\.carrier\_id \- AND s\.created\_at BETWEEN sur\.effective\_start AND sur\.effective\_end \+ ON s\.carrier\_id \= sur\.carrier\_id
### Evidence f67a0613-6744-50d4-9e48-a7ce8a7a8eb0
- log · dag\_dbt\_hourly · digest aa0bb00358c0b609b984cbd18e74cbfbf7127102302c3b6706036d58814cb0cb
- Content: \[2026\-12\-20T07\:34\:01\.892Z\] \{bash\.py\:102\} INFO \- 07\:34\:01 Completed model models\/marts\/finance\/fct\_shipment\_billing\.sql in 18\.42s \(1241408 rows affected\)
### Evidence f2cc7dde-7e37-5ea7-b6d0-f68a823d0dbe
- execution · models\/marts\/finance\/fct\_shipment\_billing\.sql · digest 27b9a4345601a4e25f5b1c313c70707b8013f3fb1e41c1db7a8231db7957aaa5
- Content: 2026\-12\-20 07\:35\:12 UTC \[INFO\] Running dbt test \-\-select fct\_shipment\_billing 2026\-12\-20 07\:35\:18 UTC \[FAIL 1\] unique\_fct\_shipment\_billing\_shipment\_id \.\.\.\.\. \[FAIL 341208 in 5\.82s\] 2026\-12\-20 07\:35\:18 UTC \[ERROR\] Finished running 1 test\. Found 1 failure\. 2026\-12\-20 07\:35\:18 UTC \[ERROR\] Compiled test SQL\: SELECT shipment\_id\, count\(\*\) as num\_records FROM \`logistics\-prod\-data\.prod\_analytics\_finance\.fct\_shipment\_billing\` GROUP BY shipment\_id HAVING count\(\*\) \> 1
### Evidence b9d949ed-7830-5049-8596-e64b34c3987c
- code · models\/marts\/finance\/fct\_shipment\_billing\.sql · digest 8d44f0d876f4e0e980a43382b42bf973044431ea49e878fa1852467b8c65b75e
- Content: commit bd8a3f1b4029a1e892cfa711 Author\: dev\-user\-42 \<\[REDACTED\]\> Date\: Sun Dec 20 07\:12\:00 2026 \+0000 refactor\(dbt\)\: simplify carrier surcharge join logic diff \-\-git a\/models\/marts\/finance\/fct\_shipment\_billing\.sql b\/models\/marts\/finance\/fct\_shipment\_billing\.sql index a4b9112\.\.f82c390 100644 \-\-\- a\/models\/marts\/finance\/fct\_shipment\_billing\.sql \+\+\+ b\/models\/marts\/finance\/fct\_shipment\_billing\.sql \@\@ \-24\,5 \+24\,4 \@\@ SELECT s\.billed\_amount \+ COALESCE\(sur\.surcharge\_amount\, 0\) AS total\_billed FROM \{\{ ref\(\'stg\_shipments\'\) \}\} s LEFT JOIN \{\{ ref\(\'stg\_carrier\_surcharges\'\) \}\} sur \- ON s\.carrier\_id \= sur\.carrier\_id \- AND s\.created\_at BETWEEN sur\.effective\_start AND sur\.effective\_end \+ ON s\.carrier\_id \= sur\.carrier\_id
### Evidence 58ac012a-a6b8-5837-9ad0-cd971d453c8f
- code · models\/marts\/finance\/fct\_shipment\_billing\.sql · digest 8d44f0d876f4e0e980a43382b42bf973044431ea49e878fa1852467b8c65b75e
- Content: commit bd8a3f1b4029a1e892cfa711 Author\: dev\-user\-42 \<\[REDACTED\]\> Date\: Sun Dec 20 07\:12\:00 2026 \+0000 refactor\(dbt\)\: simplify carrier surcharge join logic diff \-\-git a\/models\/marts\/finance\/fct\_shipment\_billing\.sql b\/models\/marts\/finance\/fct\_shipment\_billing\.sql index a4b9112\.\.f82c390 100644 \-\-\- a\/models\/marts\/finance\/fct\_shipment\_billing\.sql \+\+\+ b\/models\/marts\/finance\/fct\_shipment\_billing\.sql \@\@ \-24\,5 \+24\,4 \@\@ SELECT s\.billed\_amount \+ COALESCE\(sur\.surcharge\_amount\, 0\) AS total\_billed FROM \{\{ ref\(\'stg\_shipments\'\) \}\} s LEFT JOIN \{\{ ref\(\'stg\_carrier\_surcharges\'\) \}\} sur \- ON s\.carrier\_id \= sur\.carrier\_id \- AND s\.created\_at BETWEEN sur\.effective\_start AND sur\.effective\_end \+ ON s\.carrier\_id \= sur\.carrier\_id
### Evidence f39a4d10-67d1-5200-937e-b8fcd7105932
- change · infrastructure\-terraform · digest dc4476781ee641b2c572869e1ed58b557b784f7ea2975c13e3338de616416153
- Content: Apply complete\! Resources\: 0 added\, 1 changed\, 0 destroyed\. Modified bigquery\_dataset\_iam\_member\.compliance\_auditor\_role labels\.

## Usage

- Total model calls: 2
- Total tool calls: 9
- Provider: deterministic · model playbook\-v1
  - Prompt version: playbook\-1
  - Model calls: 0 · tool calls: 9
  - Elapsed: 7 ms
- Provider: gemini · model gemini\-3\.1\-flash\-lite
  - Prompt version: reason\-v2
  - Model calls: 1 · tool calls: 0
  - Elapsed: 1669 ms
- Provider: gemini · model gemini\-3\.5\-flash\-lite
  - Prompt version: reason\-v2
  - Model calls: 1 · tool calls: 0
  - Elapsed: 11657 ms
