# Guards: a solved incident should not happen twice (#134)

An investigation explains the last failure. A guard stops the next one. After the cause is proven and the fix is written, Causivern writes one small check for the place that failed. The check is plain code. It never asks a model, costs nothing to run and answers in milliseconds.

## See it work

```bash
uv run python -m demo.platform break wrong-join      # the daily table is wrong, an alert fires
uv run python -m demo.platform investigate           # cause, fix and guard (needs free models)
uv run python -m demo.platform install-guard         # a person installs it
uv run python -m demo.platform break wrong-join      # stopped before anything is loaded
```

The last command prints which guard stopped the run. Edit `data/demo-platform/export/code/parcel-daily.sql` by hand and use `run` to try another way to break it.

Outside the demo, run the guard on a new version of a file before it goes live, for example in a deploy job. Exit code 1 means stopped, 0 means it passes, and 2 means it could not be judged:

```bash
uv run python -m causivern_agent.guard package.json models/orders.sql
uv run python -m causivern_agent.guard package.json models/orders.sql --value "12.5 kg"
```

## How a guard is proven

1. A model picks one of seven general kinds and fills in its parts from the records.
2. Code runs the check on every version that the incident's own records show: the version before the change, the version that failed, and the whole file with the proposed fix applied.
3. It must stop the version that failed and must let the other two through. If not, the model gets the reason and tries again, at most three times.
4. If no guard passes, none is shown, and the package says so. The diagnosis and the fix are never lost.

| Status | Meaning |
|---|---|
| `proven` | Shown on all three versions |
| `partly_proven` | Stops the failure and lets at least one working version through. The package says which version no record shows |
| none | Nothing could be proven, so nothing is proposed |

A broken value, an allowed value or an account in a guard must appear in a retrieved record. The contract itself refuses a guard that stops a working version.

| Kind | What it checks | Example |
|---|---|---|
| `value_fits` | The code can read every value that arrives in a field | A weight that arrives as `12.5 kg` |
| `limit` | A setting stays between bounds | A memory limit |
| `one_of` | A setting has a known good value | A delivery mode |
| `not_expired` | A date has not passed | A key's expiry date |
| `keep` | Lines that must stay are there | Each condition of a join |
| `forbid` | Lines that must not appear are absent | A call that was removed on purpose |
| `access` | An account keeps a role that is enough | A decryption role |

For `value_fits`, a small reader follows how SQL or Python code reads the value (casts, JSON paths, text replacement, date formats). When the code uses something the reader does not know, the answer is "cannot be judged", never "safe".

## Who decides

The reviewer accepts or declines the guard apart from the fix, and both exports record it. Causivern installs nothing and stays read-only. In the demo, a person runs `install-guard`.

## Approaches we considered

| Approach | Why not, or why |
|---|---|
| Replay the failure and test the fix on the copy | It explains the same incident again, and needs a copy of the system to run in |
| Remove records one by one to see which ones the diagnosis needs | It tests the diagnosis, and does nothing for the next incident |
| **Leave a proven check behind** | It lowers the number of incidents, needs no copy of the system, and its proof is already in the records |

## Limits

- A guard watches one place for one kind of failure. The same mistake in another file is not stopped.
- `keep`, `forbid` and `access` compare text. They do not understand every way to write the same thing.
- Many records hold no version from before the change, so many guards are only partly proven.
- The proof shows how a guard behaves on this incident. How guards do on versions they have never seen is measured in the [evaluation report](evaluation-report.md#guards).
