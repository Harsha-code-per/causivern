# Product: who it is for and how it sustains itself

## The customer

**User: the data engineer on call.** An alert wakes them at night. It names a stale table or a failed task, several steps away from what broke. They search logs, recent deployments and old incidents by hand until they find the change that caused it.

**Buyer: the head of the data platform team**, at a company whose operations run on its tables. Logistics is the first market. A parcel network depends on carrier rates, tracking events and shipment data being fresh, so an hour of not knowing is an hour of wrong prices and late answers.

We start with teams that run a shared data platform (Airflow, dbt, BigQuery, Pub/Sub and similar) and have an on-call rota.

## The problem in numbers

A 2023 survey of 200 data professionals found an average of [67 data incidents a month, each taking 15 hours to resolve](https://tdwi.org/articles/2023/05/04/data-downtime-nearly-doubled-survey.aspx). It was commissioned by Monte Carlo, which sells data monitoring, so read it as an indication.

## The outcome

The on-call engineer opens one page that says what broke first, shows the record behind each step, and proposes the smallest fix. They approve it, reject it or ask for more. In our [last two live runs](evaluation-report.md), 18 synthetic incidents took a median of 11 and 24 seconds each.

Causivern saves the search. It does not make the decision and never touches the system.

## Why a team would choose it

| What they worry about | What Causivern does |
|---|---|
| A confident wrong answer | Code checks every quote. An unproven cause is withheld, with a list of what is missing. |
| An agent with write access | It has no tool that can write, before or after approval. |
| Incident data leaving the company | It runs on their own machines, with the models they choose. Secrets are masked first. |
| Another monitoring platform | It reads exports from the tools they already have. |

## Business model

Open core. Nothing below is sold today, and there is no payment code in the product.

| Plan | For | What they get | Price |
|---|---|---|---|
| Open source | Anyone | The whole agent, run on their own machines, with their own models | Free |
| Hosted | One engineer, or a judge | A private workspace and 30 investigations a day | Free |
| Team (planned) | A data platform team | Shared workspaces, single sign-on, alerts that start investigations, longer history | Per investigation |
| Enterprise (planned) | Regulated companies | Private deployment, audit export, support | Yearly contract |

Pricing per investigation follows the value: a team pays when an incident is explained. Buyers already know this model. AWS charges [$0.0083 per agent-second](https://aws.amazon.com/devops-agent/pricing), and its own example of an 8-minute investigation comes to about $4. Our latest live run averaged 3 model calls per incident, so small models are enough and the cost of serving one stays low.

## Two ways in

| | Demo | Account |
|---|---|---|
| For | Seeing how it works in a minute | Using it on a real incident |
| Needs | Nothing | An email and a password |
| Data | Nine recorded agent runs and three small samples | Your own private workspace, with samples to start from |
| Investigations | Replayed | Live |
| Decisions | Read-only | Recorded |

## What comes next

1. Start an investigation from an alert, so it is finished before the engineer has opened a laptop.
2. Read-only connectors for Airflow, BigQuery and GitHub, in place of an upload.
3. Learn from decisions: past incidents a team approved become evidence for the next one.
