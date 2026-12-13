"""JSON Schema for the BIR, generated from the Pydantic models."""

from __future__ import annotations

from typing import Any

from gitscenario.bir.models import BIR_VERSION, Atlas

SCHEMA_ID = f"https://github.com/mqfarooqi1/gitscenario/schemas/bir-{BIR_VERSION}.json"


def json_schema() -> dict[str, Any]:
    schema = Atlas.model_json_schema(mode="serialization")
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["$id"] = SCHEMA_ID
    schema["title"] = f"GitScenario Behavioural Intermediate Representation {BIR_VERSION}"
    return schema
