"""Generate the versioned schema catalog from the Python contract source."""

import argparse
import json
from pathlib import Path
from typing import Any

from causivern_contracts import models
from pydantic.json_schema import models_json_schema

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "packages/contracts/schema/v1.json"
OPENAPI = ROOT / "packages/contracts/schema/openapi.v1.json"
MODELS = (
    models.Signal,
    models.Evidence,
    models.Claim,
    models.Classification,
    models.Hypothesis,
    models.TimelineEvent,
    models.DependencyEdge,
    models.BlastRadius,
    models.CausalLink,
    models.Diagnosis,
    models.PatchCheck,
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


def openapi_text() -> str:
    _, definitions = models_json_schema(
        [(model, "validation") for model in MODELS],
        ref_template="#/components/schemas/{model}",
    )

    def ref(name: str) -> dict[str, str]:
        return {"$ref": "#/components/schemas/" + name}

    def operation(
        response: str,
        status: str,
        *,
        request: str | None = None,
        path_key: str | None = None,
        stream: bool = False,
    ) -> dict[str, Any]:
        result: dict[str, Any] = {
            "responses": {
                status: {
                    "description": "Successful response",
                    "content": (
                        {
                            "text/event-stream": {
                                "schema": {"type": "string"},
                                "x-event-data-schema": ref(response),
                            }
                        }
                        if stream
                        else {"application/json": {"schema": ref(response)}}
                    ),
                },
                **{
                    code: {"description": description}
                    for code, description in (
                        ("401", "Authentication required"),
                        ("403", "Access denied"),
                        ("404", "Resource not found"),
                        ("409", "State or idempotency conflict"),
                        ("422", "Invalid request"),
                    )
                },
            }
        }
        if request:
            result["requestBody"] = {
                "required": True,
                "content": {"application/json": {"schema": ref(request)}},
            }
        params = []
        if path_key:
            params.append(
                {
                    "name": path_key,
                    "in": "path",
                    "required": True,
                    "schema": {"type": "string", "format": "uuid"},
                }
            )
        if stream:
            params.append(
                {
                    "name": "after",
                    "in": "query",
                    "required": False,
                    "schema": {"type": "integer", "minimum": 0},
                }
            )
        if params:
            result["parameters"] = params
        return result

    paths = {
        "/incidents": {
            "post": operation("Incident", "201", request="CreateIncidentRequest")
        },
        "/incidents/{id}/runs": {
            "post": operation("Run", "202", request="StartRunRequest", path_key="id")
        },
        "/runs/{id}": {"get": operation("Run", "200", path_key="id")},
        "/runs/{id}/events": {
            "get": operation("RunEvent", "200", path_key="id", stream=True)
        },
        "/runs/{id}/package": {
            "get": operation("ApprovalPackage", "200", path_key="id")
        },
        "/runs/{id}/trace": {"get": operation("RunTrace", "200", path_key="id")},
        "/runs/{id}/review": {
            "post": operation(
                "ReviewRecord", "201", request="ReviewRequest", path_key="id"
            )
        },
    }
    spec = {
        "openapi": "3.1.0",
        "info": {
            "title": "Causivern API contract",
            "version": "1.0.0",
            "description": "Design contract for API implementation issues #13 and #19; not the currently deployed API.",
        },
        "security": [{"BearerAuth": []}],
        "paths": paths,
        "components": {
            "securitySchemes": {"BearerAuth": {"type": "http", "scheme": "bearer"}},
            "schemas": definitions["$defs"],
        },
    }
    return json.dumps(spec, indent=2, ensure_ascii=False) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    for path, expected in ((OUTPUT, schema_text()), (OPENAPI, openapi_text())):
        if args.check:
            if not path.exists() or path.read_text() != expected:
                raise SystemExit(
                    f"Contract {path.name} is stale. Run pnpm contracts:generate."
                )
        else:
            path.write_text(expected)


if __name__ == "__main__":
    main()
