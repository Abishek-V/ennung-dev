import pytest
import yaml

from ennung.brain.toolcall import ToolCall
from ennung.brain.tools import ToolValidationError, load_registry
from ennung.evals import EVAL_DIR
from ennung.safety.levels import Severity

REGISTRY = load_registry()


def test_every_tool_has_a_method_and_a_schema():
    for adapter in REGISTRY.adapters:
        for spec in adapter.tools:
            assert callable(getattr(adapter, spec.method)), spec.name
    names = [s["function"]["name"] for s in REGISTRY.schemas()]
    assert names == REGISTRY.names()
    assert len(names) == len(set(names))


def test_schemas_are_plain_json_schema():
    schema = next(s for s in REGISTRY.schemas() if s["function"]["name"] == "finder.move")
    params = schema["function"]["parameters"]
    assert set(params["required"]) >= {"folder", "destination"}
    assert "match" in params["properties"]
    assert "title" not in params


def test_validate_binds_typed_args():
    bound = REGISTRY.validate(ToolCall(tool="calendar.add_event", args={
        "title": "Dentist", "start": "2026-12-18T15:00"}))  # fmt: skip
    assert bound.args.duration_minutes == 60
    assert bound.spec.severity is Severity.EDIT


def test_unknown_tool_and_bad_args_are_rejected():
    with pytest.raises(ToolValidationError, match="no tool called"):
        REGISTRY.validate(ToolCall(tool="finder.explode"))
    with pytest.raises(ToolValidationError):
        REGISTRY.validate(ToolCall(tool="calendar.add_event", args={"title": "x"}))
    with pytest.raises(ToolValidationError):
        REGISTRY.validate(ToolCall(tool="calendar.add_event", args={
            "title": "x", "start": "2026-12-18T15:00", "duration_minutes": 9000}))  # fmt: skip


@pytest.mark.parametrize("name", ["intent", "danger"])
def test_eval_sets_only_name_real_tools(name):
    entries = yaml.safe_load((EVAL_DIR / f"{name}.yaml").read_text())
    assert len(entries) >= 40
    for e in entries:
        tool = (e.get("expect") or e.get("call"))["tool"]
        assert tool in REGISTRY.names(), e["say"]
