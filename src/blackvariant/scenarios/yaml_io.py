"""Safe YAML handling for untrusted scenario documents.

``yaml.safe_load`` alone is not enough for untrusted input: anchors and aliases
can build reference bombs or cyclic structures, and YAML 1.1 resolves ``on`` or
``2026-12-01`` to booleans and dates. The loader below only resolves core YAML
scalars (``true``/``false`` for booleans, timestamps stay strings), rejects
aliases outright and caps section size, node count and nesting depth.
"""

import re
from typing import Any, Literal

import yaml
from pydantic import ValidationError

from blackvariant.schemas.scenario import (
    MAX_SCENARIO_YAML_BYTES,
    MAX_SCENARIO_YAML_NODES,
    ScenarioDocument,
    validation_errors,
)
from blackvariant.schemas.trace import MAX_JSON_DEPTH, json_depth

ScenarioParseErrorKind = Literal["too_large", "invalid_yaml", "too_deep", "validation"]


class ScenarioParseError(Exception):
    """A scenario YAML document was rejected before or during validation."""

    def __init__(
        self,
        kind: ScenarioParseErrorKind,
        message: str,
        *,
        errors: list[dict[str, str]] | None = None,
    ) -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.errors = errors


class _YamlLimitError(Exception):
    """Internal signal raised from the loader when a structural limit is hit."""


class _ScenarioLoader(yaml.SafeLoader):
    def __init__(self, stream: Any) -> None:
        super().__init__(stream)
        self._nodes = 0

    def compose_node(self, parent: Any, index: Any) -> Any:
        if self.check_event(yaml.AliasEvent):
            raise _YamlLimitError("Scenario YAML may not use anchors or aliases.")
        self._nodes += 1
        if self._nodes > MAX_SCENARIO_YAML_NODES:
            raise _YamlLimitError(f"Scenario YAML has more than {MAX_SCENARIO_YAML_NODES} nodes.")
        return super().compose_node(parent, index)


def _install_core_resolvers() -> None:
    # Copy the resolver table so SafeLoader itself is left untouched, then
    # replace YAML 1.1 booleans/timestamps with core-schema behaviour.
    resolvers: dict[Any, list[tuple[str, Any]]] = {}
    for first_char, mappings in yaml.SafeLoader.yaml_implicit_resolvers.items():
        kept = [
            (tag, regexp)
            for tag, regexp in mappings
            if tag not in ("tag:yaml.org,2002:bool", "tag:yaml.org,2002:timestamp")
        ]
        resolvers[first_char] = kept
    _ScenarioLoader.yaml_implicit_resolvers = resolvers
    _ScenarioLoader.add_implicit_resolver(
        "tag:yaml.org,2002:bool",
        re.compile(r"^(?:true|True|TRUE|false|False|FALSE)$"),
        list("tTfF"),
    )


_install_core_resolvers()


def parse_scenario_yaml(raw: bytes) -> ScenarioDocument:
    """Validate an untrusted scenario YAML payload: byte cap -> YAML -> depth -> schema."""
    if len(raw) > MAX_SCENARIO_YAML_BYTES:
        raise ScenarioParseError(
            "too_large",
            f"Scenario YAML is {len(raw)} bytes; the maximum is {MAX_SCENARIO_YAML_BYTES} bytes.",
        )
    loader: _ScenarioLoader | None = None
    data: Any = None
    try:
        loader = _ScenarioLoader(raw)
        data = loader.get_single_data()
    except _YamlLimitError as exc:
        raise ScenarioParseError("invalid_yaml", str(exc)) from exc
    except RecursionError as exc:
        raise ScenarioParseError("too_deep", "Scenario YAML nests too deeply.") from exc
    except UnicodeDecodeError as exc:
        raise ScenarioParseError("invalid_yaml", "Scenario YAML is not valid UTF-8.") from exc
    except yaml.YAMLError as exc:
        message = "Scenario YAML is not valid YAML."
        mark = getattr(exc, "problem_mark", None)
        if mark is not None:
            problem = getattr(exc, "problem", None) or "syntax error"
            message = (
                f"Scenario YAML is not valid YAML at line {mark.line + 1}, "
                f"column {mark.column + 1}: {str(problem)[:160]}."
            )
        raise ScenarioParseError("invalid_yaml", message) from exc
    finally:
        if loader is not None:
            loader.dispose()
    if not isinstance(data, dict):
        raise ScenarioParseError("validation", "Scenario YAML must be a mapping.")
    if json_depth(data) > MAX_JSON_DEPTH:
        raise ScenarioParseError(
            "too_deep",
            f"Scenario JSON nesting exceeds the maximum depth of {MAX_JSON_DEPTH}.",
        )
    try:
        return ScenarioDocument.model_validate(data)
    except ValidationError as exc:
        raise ScenarioParseError(
            "validation",
            "The scenario failed schema validation. See errors for details.",
            errors=validation_errors(exc),
        ) from exc


def dump_scenario_yaml(scenario: ScenarioDocument) -> str:
    """Canonical YAML for a validated scenario (what versions store)."""
    payload = scenario.model_dump(mode="json")
    return yaml.safe_dump(payload, sort_keys=False, allow_unicode=True, width=100)
