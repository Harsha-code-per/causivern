"""Generate the versioned schema catalog from the Python contract source."""

import argparse
import json
from pathlib import Path

from causivern_contracts import models
from pydantic.json_schema import models_json_schema

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "packages/contracts/schema/v1.json"
MODELS = (
    models.Signal,
    models.Evidence,
    models.Claim,
    models.Classification,
    models.Hypothesis,
    models.TimelineEvent,
    models.DependencyEdge,
    models.CausalLink,
    models.Diagnosis,
    models.Recommendation,
    models.ToolEvent,
    models.Usage,
    models.Incident,
    models.CreateIncidentRequest,
    models.StartRunRequest,
    models.Run,
    models.RunEvent,
    models.RunTrace,
    models.ReviewRequest,
    models.ReviewRecord,
    models.ApprovalPackage,
)


def schema_text() -> str:
    refs, schema = models_json_schema([(model, "validation") for model in MODELS])
    catalog = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "ContractCatalog",
        "description": "Catalog for code generation; each definition is an independent wire model.",
        "type": "object",
        "properties": {model.__name__: refs[(model, "validation")] for model in MODELS},
        "additionalProperties": False,
        **schema,
    }
    return json.dumps(catalog, indent=2, ensure_ascii=False) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    expected = schema_text()
    if args.check:
        if not OUTPUT.exists() or OUTPUT.read_text() != expected:
            raise SystemExit("Contract schema is stale. Run pnpm contracts:generate.")
    else:
        OUTPUT.write_text(expected)


if __name__ == "__main__":
    main()
