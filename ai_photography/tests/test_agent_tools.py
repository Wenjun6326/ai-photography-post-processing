"""第五阶段 AI 工具调用接口测试：Schema 校验、工具协议、参数目录、蒙版与工具箱。"""

from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from ai_photography import (
    AerialPerspectiveEffect,
    AgentToolbox,
    ClarityEffect,
    ContentGuard,
    ContentPolicyError,
    ContrastAdjustment,
    CurvesAdjustment,
    Editor,
    ExposureAdjustment,
    FilmicToneEffect,
    FoliageEffect,
    GoldenHourEffect,
    HighlightsShadowsAdjustment,
    HSLAdjustment,
    ImageAnalyzer,
    MistEffect,
    SkyToneEffect,
    ProjectManager,
    SaturationAdjustment,
    SoftGlowEffect,
    SplitToneEffect,
    SunlightEffect,
    ToolCall,
    ToolCallError,
    ToolConfirmationRequiredError,
    ToolDefinitionError,
    ToolExecutionError,
    ToolNotFoundError,
    ToolRegistry,
    ToolResult,
    ToolSpec,
    ToolValidationError,
    TrainingDataset,
    VibranceAdjustment,
    WhiteBalanceAdjustment,
    available_adjustments,
    build_adjustment,
    build_mask_spec,
    load_image,
    mask_kinds_catalog,
    operation_catalog,
    parse_tool_calls,
    save_image,
    validate_instance,
    validate_schema_definition,
)
from ai_photography.agent import MASK_SPEC_SCHEMA, ToolErrorInfo
from ai_photography.tests._helpers import make_image


def _echo_handler(text: str = "hi", note: str | None = None):
    return {"text": text, "note": note}


def _make_echo_registry(
    *, requires_confirmation: bool = False, read_only: bool = False
) -> tuple[ToolRegistry, list[dict]]:
    calls: list[dict] = []

    def handler(text: str = "hi", note: str | None = None):
        calls.append({"text": text, "note": note})
        return {"text": text, "note": note}

    registry = ToolRegistry()
    registry.register_tool(
        "echo",
        "回显测试工具",
        {
            "type": "object",
            "properties": {
                "text": {"type": "string", "minLength": 1, "default": "hi"},
                "note": {"type": "string"},
            },
            "additionalProperties": False,
        },
        handler,
        read_only=read_only,
        requires_confirmation=requires_confirmation,
        category="test",
    )
    return registry, calls


class ValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.schema = {
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "minLength": 2,
                    "maxLength": 5,
                    "pattern": "^[a-z]+$",
                },
                "count": {"type": "integer", "minimum": 1, "maximum": 3},
                "ratio": {
                    "type": "number",
                    "exclusiveMinimum": 0,
                    "exclusiveMaximum": 1,
                    "default": 0.5,
                },
                "flag": {"type": "boolean"},
                "mode": {"type": "string", "enum": ["a", "b"]},
                "items": {
                    "type": "array",
                    "items": {"type": "integer", "minimum": 0},
                    "minItems": 1,
                    "maxItems": 2,
                },
                "nested": {
                    "type": "object",
                    "properties": {"value": {"type": "number", "minimum": 0}},
                    "required": ["value"],
                    "additionalProperties": False,
                },
                "nothing": {"type": "null"},
            },
            "required": ["name", "count"],
            "additionalProperties": False,
        }

    def test_valid_and_invalid_instances(self) -> None:
        validate_schema_definition(self.schema)
        valid = {
            "name": "abc",
            "count": 2,
            "ratio": 0.5,
            "flag": True,
            "mode": "a",
            "items": [0, 2],
            "nested": {"value": 1.5},
            "nothing": None,
        }
        validate_instance(valid, self.schema)

        invalid_cases = [
            ({"count": 2}, "name", "缺少必填字段"),
            ({"name": "AB", "count": 2}, "name", "必须匹配模式"),
            ({"name": "a", "count": 2}, "name", "长度不能小于"),
            ({"name": "abcdef", "count": 2}, "name", "长度不能大于"),
            ({"name": "abc", "count": 4}, "count", "不能大于"),
            ({"name": "abc", "count": 0}, "count", "不能小于"),
            ({"name": "abc", "count": 2.0}, "count", "类型应为 integer"),
            ({"name": "abc", "count": True}, "count", "类型应为 integer"),
            ({"name": "abc", "count": 2, "ratio": 0}, "ratio", "必须大于"),
            ({"name": "abc", "count": 2, "ratio": 1}, "ratio", "必须小于"),
            ({"name": "abc", "count": 2, "ratio": float("nan")}, "ratio", "有限数值"),
            ({"name": "abc", "count": 2, "flag": 1}, "flag", "类型应为 boolean"),
            ({"name": "abc", "count": 2, "mode": "c"}, "mode", "必须是"),
            ({"name": "abc", "count": 2, "items": []}, "items", "至少需要"),
            ({"name": "abc", "count": 2, "items": [1, 2, 3]}, "items", "最多允许"),
            ({"name": "abc", "count": 2, "items": ["x"]}, "items[0]", "类型应为 integer"),
            ({"name": "abc", "count": 2, "nested": {}}, "nested", "缺少必填字段"),
            ({"name": "abc", "count": 2, "nested": {"value": 1, "x": 2}}, "nested", "额外字段"),
            ({"name": "abc", "count": 2, "extra": 1}, "arguments", "额外字段"),
            ({"name": "abc", "count": 2, "nothing": "x"}, "nothing", "类型应为 null"),
        ]
        for value, path_text, message_text in invalid_cases:
            with self.subTest(path=path_text, message=message_text):
                with self.assertRaises(ToolValidationError) as caught:
                    validate_instance(value, self.schema)
                self.assertIn(path_text, str(caught.exception))
                self.assertIn(message_text, str(caught.exception))

    def test_schema_definition_validation(self) -> None:
        invalid_schemas = [
            "not-a-schema",
            {"properties": {}},
            {"type": "unknown"},
            {"type": "object", "anyOf": []},
            {"type": "object", "properties": "x"},
            {"type": "object", "properties": {"a": {"type": "string"}}, "required": ["b"]},
            {"type": "object", "properties": {"a": {"type": "string"}}, "required": ["a", "a"]},
            {"type": "object", "additionalProperties": {"type": "string"}},
            {"type": "array"},
            {"type": "array", "items": {"type": "string"}, "minItems": 3, "maxItems": 2},
            {"type": "array", "items": {"type": "string"}, "minItems": -1},
            {"type": "string", "minLength": 3, "maxLength": 2},
            {"type": "string", "pattern": "["},
            {"type": "string", "minimum": 1},
            {"type": "number", "minimum": 3, "maximum": 2},
            {"type": "number", "minimum": float("nan")},
            {"type": "integer", "minimum": 1.5},
            {"type": "object", "properties": {"a": {"type": "string"}}, "required": "a"},
            {"type": "string", "default": 5},
            {"type": "string", "enum": [object()]},
            {"type": "object", "properties": {"a": {"type": "object", "required": ["b"]}}},
        ]
        for schema in invalid_schemas:
            with self.subTest(schema=schema):
                with self.assertRaises(ToolDefinitionError):
                    validate_schema_definition(schema)  # type: ignore[arg-type]

        validate_schema_definition({"type": "object", "properties": {}, "additionalProperties": False})
        validate_schema_definition({"type": "array", "items": {"type": "string"}})
        validate_schema_definition({"type": "number", "minimum": 0, "maximum": 1, "default": 0.5})
        validate_schema_definition({"type": "string", "minLength": 1, "maxLength": 1, "pattern": "."})


class ToolProtocolTests(unittest.TestCase):
    def test_tool_spec_validation_and_serialization(self) -> None:
        spec = ToolSpec(
            name="echo",
            description="回显",
            parameters={
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "additionalProperties": False,
            },
            handler=_echo_handler,
            read_only=True,
            category="test",
        )
        schema = spec.to_schema()
        self.assertEqual(schema["name"], "echo")
        self.assertTrue(schema["read_only"])
        self.assertFalse(schema["requires_confirmation"])
        self.assertEqual(schema["category"], "test")
        schema["parameters"]["properties"]["text"]["type"] = "integer"
        self.assertEqual(spec.parameters["properties"]["text"]["type"], "string")
        openai_tool = spec.to_openai_tool()
        self.assertEqual(openai_tool["type"], "function")
        self.assertEqual(openai_tool["function"]["name"], "echo")
        self.assertIn("parameters", openai_tool["function"])

        base = dict(
            name="echo",
            description="回显",
            parameters={"type": "object", "properties": {}, "additionalProperties": False},
            handler=_echo_handler,
        )
        invalid_specs = [
            {"name": "BadName"},
            {"name": "a"},
            {"name": "1abc"},
            {"name": "x" * 65},
            {"description": "  "},
            {"category": ""},
            {"read_only": "yes"},
            {"requires_confirmation": 1},
            {"read_only": True, "requires_confirmation": True},
            {"handler": 42},
            {"parameters": {"type": "array", "items": {"type": "string"}}},
            {"parameters": {"type": "object", "properties": {}, "bogus": 1}},
            {"parameters": {"type": "object", "properties": {"x": {"type": "string", "pattern": "["}}}},
        ]
        for overrides in invalid_specs:
            with self.subTest(overrides=overrides):
                with self.assertRaises(ToolDefinitionError):
                    ToolSpec(**{**base, **overrides})  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            ToolRegistry().register("not-a-spec")  # type: ignore[arg-type]

    def test_registry_registration_and_lists(self) -> None:
        registry = ToolRegistry()
        self.assertEqual(registry.names(), ())
        spec = registry.register_tool(
            "echo",
            "回显",
            {"type": "object", "properties": {}, "additionalProperties": False},
            lambda: {"ok": True},
            read_only=True,
            category="test",
        )
        self.assertIsInstance(spec, ToolSpec)
        self.assertIn("echo", registry)
        self.assertNotIn("missing", registry)
        self.assertEqual(registry.names(), ("echo",))
        self.assertEqual(registry.get("echo"), spec)
        self.assertEqual(registry.specs, (spec,))
        self.assertEqual(len(registry.schemas()), 1)
        self.assertEqual(registry.openai_tools()[0]["function"]["name"], "echo")
        with self.assertRaises(ToolDefinitionError):
            registry.register(spec)
        with self.assertRaises(ToolNotFoundError):
            registry.get("missing")

    def test_tool_call_parsing(self) -> None:
        openai_calls = [
            {
                "id": "call_1",
                "type": "function",
                "function": {"name": "get_editor_state", "arguments": "{}"},
            },
            {
                "id": "call_2",
                "type": "function",
                "function": {"name": "add_adjustment", "arguments": json.dumps({"type": "exposure"})},
            },
        ]
        calls = parse_tool_calls(openai_calls)
        self.assertEqual([call.id for call in calls], ["call_1", "call_2"])
        self.assertEqual(calls[1].name, "add_adjustment")
        self.assertEqual(calls[1].arguments, {"type": "exposure"})
        self.assertEqual(parse_tool_calls({"tool_calls": openai_calls}), calls)
        self.assertEqual(parse_tool_calls({"tool_calls": []}), ())
        self.assertEqual(parse_tool_calls([]), ())

        simple = parse_tool_calls({"name": "echo", "arguments": {"text": "hi"}})
        self.assertEqual(simple[0].name, "echo")
        self.assertEqual(simple[0].arguments, {"text": "hi"})
        self.assertIsNone(simple[0].id)

        object_args = parse_tool_calls(
            {"id": "c", "type": "function", "function": {"name": "echo", "arguments": {"a": 1}}}
        )
        self.assertEqual(object_args[0].arguments, {"a": 1})
        empty_args = parse_tool_calls({"name": "echo", "arguments": ""})
        self.assertEqual(empty_args[0].arguments, {})
        normalized = ToolCall(name="echo", arguments={"tuple": (1, 2)})
        self.assertEqual(normalized.arguments, {"tuple": [1, 2]})

        bad_payloads = [
            "not a payload",
            None,
            {"tool_calls": None},
            {"foo": "bar"},
            {"tool_calls": "bad"},
            [1, 2],
            [{"function": {"name": "echo", "arguments": "not-json"}}],
            [{"function": {"name": "echo", "arguments": "[1, 2]"}}],
            [{"function": {"name": "echo", "arguments": 3}}],
            [{"id": "x", "type": "other", "function": {"name": "echo", "arguments": "{}"}}],
            [{"function": {"arguments": "{}"}}],
            [{"function": "bad"}],
            [{"name": ""}],
            [{"name": "echo", "arguments": {"bad": float("nan")}}],
            [{"id": 3, "name": "echo", "arguments": {}}],
            [
                {"id": "dup", "name": "echo", "arguments": {}},
                {"id": "dup", "name": "echo", "arguments": {}},
            ],
        ]
        for payload in bad_payloads:
            with self.subTest(payload=payload):
                with self.assertRaises(ToolCallError):
                    parse_tool_calls(payload)
        with self.assertRaises(ToolCallError):
            ToolCall(name="echo", arguments=[1, 2])  # type: ignore[arg-type]
        with self.assertRaises(ToolCallError):
            ToolCall(name="echo", arguments={"x": object()})
        with self.assertRaises(ToolCallError):
            ToolCall(name="", arguments={})
        with self.assertRaises(ToolCallError):
            ToolCall(name="echo", arguments={}, id="")

    def test_execute_success_errors_and_result_format(self) -> None:
        registry, calls = _make_echo_registry()
        result = registry.execute("echo", {"text": "hello", "note": None}, call_id="c1")
        self.assertIsInstance(result, ToolResult)
        self.assertTrue(result.ok)
        self.assertEqual(result.call_id, "c1")
        self.assertEqual(result.tool, "echo")
        self.assertEqual(result.result, {"text": "hello", "note": None})
        self.assertEqual(calls, [{"text": "hello", "note": None}])
        self.assertEqual(result.to_dict()["ok"], True)
        self.assertEqual(result.to_dict()["error"], None)
        content = json.loads(result.to_content())
        self.assertEqual(content["result"], {"text": "hello", "note": None})
        message = result.to_openai_tool_message()
        self.assertEqual(message["role"], "tool")
        self.assertEqual(message["tool_call_id"], "c1")
        self.assertEqual(json.loads(message["content"])["tool"], "echo")
        self.assertEqual(result.to_openai_tool_message(call_id="override")["tool_call_id"], "override")

        # 可选字段 null 视为省略；必填 / 未知字段仍拒绝
        self.assertTrue(registry.execute("echo", {"text": "x", "note": None}).ok)
        registry.register_tool(
            "needs_value",
            "需要必填值",
            {
                "type": "object",
                "properties": {"value": {"type": "string"}},
                "required": ["value"],
                "additionalProperties": False,
            },
            lambda value: {"value": value},
        )
        required_none = registry.execute("needs_value", {"value": None})
        self.assertFalse(required_none.ok)
        self.assertEqual(required_none.error.code, ToolValidationError.code)
        unknown_field = registry.execute("needs_value", {"value": "x", "extra": 1})
        self.assertEqual(unknown_field.error.code, ToolValidationError.code)
        unknown = registry.execute("does_not_exist", {})
        self.assertFalse(unknown.ok)
        self.assertEqual(unknown.error.code, ToolNotFoundError.code)
        self.assertIn("does_not_exist", unknown.error.message)

        registry.register_tool(
            "raise_domain",
            "领域校验失败",
            {"type": "object", "properties": {}, "additionalProperties": False},
            lambda: (_ for _ in ()).throw(ToolValidationError("值不合法")),
        )
        domain = registry.execute("raise_domain", {})
        self.assertFalse(domain.ok)
        self.assertEqual(domain.error.code, ToolValidationError.code)
        self.assertEqual(domain.error.type, "ToolValidationError")

        registry.register_tool(
            "raise_value",
            "执行失败",
            {"type": "object", "properties": {}, "additionalProperties": False},
            lambda: (_ for _ in ()).throw(ValueError("boom")),
        )
        failed = registry.execute("raise_value", {})
        self.assertEqual(failed.error.code, ToolExecutionError.code)
        self.assertEqual(failed.error.type, "ValueError")
        self.assertIn("boom", failed.error.message)

        registry.register_tool(
            "raise_policy",
            "内容策略拒绝",
            {"type": "object", "properties": {}, "additionalProperties": False},
            lambda: (_ for _ in ()).throw(ContentPolicyError("禁止生成式操作")),
        )
        denied = registry.execute("raise_policy", {})
        self.assertEqual(denied.error.code, "content_policy_denied")
        self.assertEqual(denied.error.type, "ContentPolicyError")

        registry.register_tool(
            "bad_return",
            "返回不可序列化值",
            {"type": "object", "properties": {}, "additionalProperties": False},
            lambda: {"bad": object()},
        )
        bad_return = registry.execute("bad_return", {})
        self.assertEqual(bad_return.error.code, ToolExecutionError.code)
        self.assertIn("JSON", bad_return.error.message)

    def test_execute_confirmation_and_batch(self) -> None:
        registry, calls = _make_echo_registry(requires_confirmation=True, read_only=False)
        blocked = registry.execute("echo", {"text": "secret"})
        self.assertFalse(blocked.ok)
        self.assertEqual(blocked.error.code, ToolConfirmationRequiredError.code)
        self.assertEqual(calls, [])
        allowed = registry.execute("echo", {"text": "secret"}, confirmed=True)
        self.assertTrue(allowed.ok)
        self.assertEqual(calls, [{"text": "secret", "note": None}])

        results = registry.execute_many(
            [
                ToolCall(name="echo", arguments={"text": "a"}),
                ToolCall(name="missing", arguments={}),
                ToolCall(name="echo", arguments={"text": "b"}),
            ],
            confirmed=True,
        )
        self.assertEqual([result.ok for result in results], [True, False, True])
        self.assertEqual([result.tool for result in results], ["echo", "missing", "echo"])

        with self.assertRaises(TypeError):
            registry.execute("echo", [1, 2])  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            registry.execute(1, {})  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            registry.execute("echo", {}, confirmed=1)  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            registry.execute("echo", {}, call_id="")  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            registry.execute_many("bad")  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            registry.execute_many([object()])  # type: ignore[list-item]

    def test_tool_result_consistency(self) -> None:
        error = ToolErrorInfo(code="invalid_arguments", type="ToolValidationError", message="bad")
        valid = ToolResult(call_id="c1", tool="echo", ok=True, result={"x": 1})
        self.assertEqual(valid.to_dict()["result"], {"x": 1})
        self.assertEqual(error.to_dict()["code"], "invalid_arguments")
        with self.assertRaises(ValueError):
            ToolResult(call_id=None, tool="x", ok=True, error=error)
        with self.assertRaises(ValueError):
            ToolResult(call_id=None, tool="x", ok=False, error=None)
        with self.assertRaises(TypeError):
            ToolResult(call_id=None, tool="x", ok=1)  # type: ignore[arg-type]


class CatalogAndMaskTests(unittest.TestCase):
    def test_operation_catalog_matches_registered_operations(self) -> None:
        catalog = operation_catalog()
        by_type = {spec.type_name: spec for spec in catalog}
        self.assertEqual(set(by_type), set(available_adjustments()))
        self.assertEqual(len(catalog), 18)
        self.assertEqual(len(by_type), len(catalog))

        instances = [
            ExposureAdjustment(),
            ContrastAdjustment(),
            HighlightsShadowsAdjustment(),
            WhiteBalanceAdjustment(),
            SaturationAdjustment(),
            VibranceAdjustment(),
            CurvesAdjustment(),
            HSLAdjustment(),
            AerialPerspectiveEffect(),
            MistEffect(),
            SoftGlowEffect(),
            GoldenHourEffect(),
            SunlightEffect(),
            SkyToneEffect(),
            FoliageEffect(),
            FilmicToneEffect(),
            ClarityEffect(),
            SplitToneEffect(),
        ]
        for instance in instances:
            with self.subTest(type_name=instance.type_name):
                spec = by_type[instance.type_name]
                self.assertEqual(spec.display_name, instance.display_name)
                self.assertEqual(spec.category, instance.category)
                self.assertEqual(spec.effect_family, instance.effect_family)
                self.assertTrue(spec.summary)
                self.assertEqual(
                    spec.defaults,
                    json.loads(json.dumps(instance.to_dict()["params"])),
                )
                self.assertEqual(spec.params_schema["additionalProperties"], False)
                validate_schema_definition(spec.params_schema)
                self.assertEqual(build_adjustment(instance.type_name), instance)

        kinds = {item["kind"] for item in mask_kinds_catalog()}
        self.assertEqual(
            kinds, {"rectangular", "linear_gradient", "radial_gradient", "polygon", "brush"}
        )
        self.assertIn("start", MASK_SPEC_SCHEMA["properties"])

    def test_build_adjustment_partial_update_and_errors(self) -> None:
        self.assertEqual(build_adjustment("exposure", {"exposure_ev": 0.4}), ExposureAdjustment(0.4))
        self.assertEqual(build_adjustment("exposure"), ExposureAdjustment())
        hsl = build_adjustment("hsl", {"saturation": 0.2, "color_range": "blue"})
        self.assertEqual(hsl, HSLAdjustment(saturation=0.2, color_range="blue"))
        self.assertEqual(build_adjustment("mist", {"intensity": 0.3, "seed": 7}), MistEffect(intensity=0.3, seed=7))
        self.assertEqual(
            build_adjustment("clarity", {"strength": 0.5, "radius": 0.03}),
            ClarityEffect(strength=0.5, radius=0.03),
        )
        self.assertEqual(
            build_adjustment("split_tone", {"shadow_hue": 30.0, "balance": 0.2}),
            SplitToneEffect(shadow_hue=30.0, balance=0.2),
        )
        split_updated = build_adjustment(
            "split_tone",
            {"shadow_tint": 0.6},
            base_params={
                "strength": 0.8,
                "shadow_hue": 220.0,
                "shadow_tint": 0.35,
                "highlight_hue": 45.0,
                "highlight_tint": 0.35,
                "balance": 0.0,
            },
        )
        self.assertEqual(split_updated, SplitToneEffect(strength=0.8, shadow_tint=0.6))
        updated = build_adjustment(
            "hsl",
            {"saturation": 0.4},
            base_params={"hue_shift": 10.0, "saturation": 0.2, "lightness": 0.0, "color_range": "blue"},
        )
        self.assertEqual(
            updated,
            HSLAdjustment(hue_shift=10.0, saturation=0.4, lightness=0.0, color_range="blue"),
        )
        curve = build_adjustment("curves", {"master": [[0.0, 0.0], [0.5, 0.6], [1.0, 1.0]]})
        self.assertEqual(len(curve.master), 3)
        curve_updated = build_adjustment(
            "curves", {"master": [[0.0, 0.0], [0.5, 0.4], [1.0, 1.0]]}, base_params=curve.to_dict()["params"]
        )
        self.assertEqual(len(curve_updated.master), 3)
        self.assertEqual(curve_updated.master[1], (0.5, 0.4))

        for type_name, params in (
            ("missing", {}),
            ("", {}),
            ("exposure", {"exposure_ev": 99}),
            ("exposure", {"unknown": 1}),
            ("exposure", {"exposure_ev": True}),
            ("exposure", {"exposure_ev": float("nan")}),
            ("exposure", "not-object"),
            ("mist", {"seed": 1.5}),
            ("mist", {"seed": -1}),
            ("hsl", {"color_range": "pink"}),
            ("soft_glow", {"radius": 0.0}),
            ("golden_hour", {"strength": -0.1}),
            ("curves", {"master": [[0.5, 0.5], [0.5, 0.6]]}),
            ("clarity", {"strength": 1.5}),
            ("clarity", {"radius": 0.001}),
            ("split_tone", {"shadow_hue": 361}),
            ("split_tone", {"highlight_tint": -0.1}),
            ("split_tone", {"balance": 1.5}),
        ):
            with self.subTest(type_name=type_name, params=params):
                with self.assertRaises(ToolValidationError):
                    build_adjustment(type_name, params)  # type: ignore[arg-type]

    def test_build_mask_specs_all_kinds(self) -> None:
        width, height = 16, 12
        rectangular = build_mask_spec(
            {
                "kind": "rectangular",
                "left": 0,
                "top": 0,
                "right": 8,
                "bottom": 12,
                "feather": 0.0,
                "name": "左侧",
            },
            width=width,
            height=height,
        )
        self.assertEqual((rectangular.width, rectangular.height, rectangular.name), (16, 12, "左侧"))
        self.assertAlmostEqual(float(rectangular.weights.mean()), 0.5, places=6)

        linear = build_mask_spec(
            {"kind": "linear_gradient", "start": [8, 12], "end": [8, 0], "name": "天空渐变"},
            width=width,
            height=height,
        )
        self.assertEqual(linear.name, "天空渐变")
        self.assertGreater(float(linear.weights[0].mean()), float(linear.weights[-1].mean()))
        self.assertAlmostEqual(float(linear.weights[0].mean()), 1.0, places=5)
        self.assertGreaterEqual(float(linear.weights.min()), 0.0)

        radial = build_mask_spec(
            {"kind": "radial_gradient", "center": [8, 6], "radius": 6, "name": "中心"},
            width=width,
            height=height,
        )
        self.assertEqual(radial.name, "中心")
        self.assertGreater(float(radial.weights[6, 8]), 0.99)
        self.assertLess(float(radial.weights[0, 0]), 0.1)

        polygon = build_mask_spec(
            {
                "kind": "polygon",
                "points": [[0, 0], [8, 0], [8, 12], [0, 12]],
                "feather": 0.0,
                "name": "多边形",
            },
            width=width,
            height=height,
        )
        self.assertGreater(float(polygon.weights.mean()), 0.4)
        self.assertEqual(polygon.name, "多边形")

        brush = build_mask_spec(
            {
                "kind": "brush",
                "strokes": [
                    {"points": [[4, 4], [8, 4]], "radius": 2},
                    {"points": [[12, 8]], "radius": 1.5},
                ],
                "feather": 0.5,
                "name": "笔触",
            },
            width=width,
            height=height,
        )
        self.assertEqual(brush.name, "笔触")
        self.assertGreater(float(brush.weights[4, 6]), 0.8)
        self.assertEqual(float(brush.weights[0, 0]), 0.0)

        invalid_specs = [
            {"kind": "unknown"},
            {"kind": "rectangular", "left": 0, "top": 0, "right": 8},
            {"kind": "rectangular", "left": 8, "top": 0, "right": 8, "bottom": 12},
            {"kind": "rectangular", "left": 0, "top": 0, "right": 99, "bottom": 12},
            {"kind": "linear_gradient", "start": [8, 8], "end": [8, 8]},
            {"kind": "linear_gradient", "start": [8, 8], "end": [8, 0], "feather": 2},
            {"kind": "radial_gradient", "center": [8, 6], "radius": 0},
            {"kind": "radial_gradient", "center": [8, 6]},
            {"kind": "polygon", "points": [[0, 0], [8, 0]]},
            {"kind": "polygon", "points": [[0, 0], [8, 0], [99, 12]]},
            {"kind": "brush", "strokes": []},
            {"kind": "brush", "strokes": [{"points": [[99, 4]], "radius": 2}]},
            {"kind": "brush", "strokes": [{"points": [[4, 4]], "radius": 0}]},
            {"kind": "rectangular", "left": 0, "top": 0, "right": 8, "bottom": 12, "feather": -1},
            {"kind": "rectangular", "left": 0, "top": 0, "right": 8, "bottom": 12, "extra": 1},
            "not-a-mask",
            {},
        ]
        for spec in invalid_specs:
            with self.subTest(spec=spec):
                with self.assertRaises(ToolValidationError):
                    build_mask_spec(spec, width=width, height=height)  # type: ignore[arg-type]


class AgentToolboxTests(unittest.TestCase):
    def setUp(self) -> None:
        self.editor = Editor(make_image())
        self.toolbox = AgentToolbox(self.editor)

    def test_tool_surface_and_schemas(self) -> None:
        expected = (
            "get_editor_state",
            "get_history",
            "get_audit_log",
            "list_operations",
            "list_looks",
            "analyze_image",
            "add_adjustment",
            "apply_look",
            "update_adjustment",
            "set_enabled",
            "remove_adjustment",
            "move_adjustment",
            "set_mask",
            "clear_mask",
            "reset_editor",
            "undo",
            "redo",
            "export_image",
        )
        self.assertEqual(self.toolbox.tool_names(), expected)
        schemas = {item["name"]: item for item in self.toolbox.tool_schemas()}
        self.assertEqual(set(schemas), set(expected))
        for name, schema in schemas.items():
            with self.subTest(name=name):
                self.assertEqual(schema["parameters"]["type"], "object")
                self.assertEqual(schema["parameters"]["additionalProperties"], False)
                self.assertTrue(schema["description"])
                self.assertIn(schema["category"], {"analysis", "editing", "history", "export"})
        read_only = {name for name, schema in schemas.items() if schema["read_only"]}
        self.assertEqual(
            read_only,
            {
                "get_editor_state",
                "get_history",
                "get_audit_log",
                "list_operations",
                "list_looks",
                "analyze_image",
            },
        )
        confirmation = {
            name for name, schema in schemas.items() if schema["requires_confirmation"]
        }
        self.assertEqual(confirmation, {"export_image"})
        openai_tools = self.toolbox.openai_tools()
        self.assertEqual(len(openai_tools), len(expected))
        self.assertEqual(openai_tools[0]["type"], "function")
        self.assertEqual(openai_tools[0]["function"]["name"], "get_editor_state")

    def test_read_tools_and_analyzer_provider_injection(self) -> None:
        state = self.toolbox.execute("get_editor_state")
        self.assertTrue(state.ok)
        self.assertEqual(state.result["policy"], "non-generative-photo-editing")
        self.assertEqual(state.result["nodes"], [])
        self.assertEqual(state.result["audit_length"], 0)

        ops = self.toolbox.execute("list_operations")
        self.assertTrue(ops.ok)
        self.assertEqual(len(ops.result["operations"]), 18)
        self.assertEqual(
            [item["kind"] for item in ops.result["mask_kinds"]],
            ["rectangular", "linear_gradient", "radial_gradient", "polygon", "brush"],
        )

        history = self.toolbox.execute("get_history")
        self.assertTrue(history.ok)
        self.assertEqual(history.result["history_length"], 1)
        self.assertEqual(history.result["entries"][0]["is_current"], True)
        self.assertEqual(history.result["entries"][0]["nodes"], [])
        self.assertEqual(self.toolbox.execute("get_history", {"limit": 0}).error.code, ToolValidationError.code)
        self.assertEqual(
            self.toolbox.execute("get_history", {"include_nodes": "yes"}).error.code,
            ToolValidationError.code,
        )

        audit = self.toolbox.execute("get_audit_log")
        self.assertTrue(audit.ok)
        self.assertEqual(audit.result["audit_total"], 0)
        self.assertEqual(audit.result["entries"], [])
        self.assertEqual(self.toolbox.execute("get_audit_log", {"limit": 999}).error.code, ToolValidationError.code)

        original = self.toolbox.execute("analyze_image", {"target": "original"})
        self.assertTrue(original.ok)
        self.assertEqual(original.result["target"], "original")
        self.assertEqual(original.result["analysis"]["basic"]["width"], 16)
        self.assertIsNone(original.result["analysis"]["histograms"])
        current = self.toolbox.execute("analyze_image", {"target": "current", "include_histograms": True})
        self.assertTrue(current.ok)
        self.assertEqual(current.result["analysis"]["histograms"]["bins"], 256)
        self.assertEqual(self.toolbox.execute("analyze_image", {"target": "other"}).error.code, ToolValidationError.code)

        class _StubProvider:
            name = "stub-aesthetic"

            def analyze(self, image):
                return {"aesthetic_score": 0.75}

        analyzer = ImageAnalyzer([_StubProvider()])
        toolbox = AgentToolbox(Editor(make_image()), analyzer=analyzer)
        result = toolbox.execute("analyze_image", {"target": "current"})
        self.assertTrue(result.ok)
        self.assertEqual(
            result.result["analysis"]["providers"],
            [{"provider": "stub-aesthetic", "data": {"aesthetic_score": 0.75}}],
        )
        no_providers = toolbox.execute("analyze_image", {"include_providers": False})
        self.assertTrue(no_providers.ok)
        self.assertEqual(no_providers.result["analysis"]["providers"], [])

    def test_edit_tool_workflow_and_history(self) -> None:
        exposure = self.toolbox.execute(
            "add_adjustment",
            {"type": "exposure", "params": {"exposure_ev": 0.3}},
            call_id="add-exp",
        )
        self.assertTrue(exposure.ok)
        exposure_id = exposure.result["node_id"]
        self.assertEqual(exposure.result["adjustment"]["params"], {"exposure_ev": 0.3})
        self.assertEqual(exposure.result["display_name"], "曝光")
        self.assertIsNone(exposure.result["mask"])

        hsl = self.toolbox.execute(
            "add_adjustment",
            {
                "type": "hsl",
                "params": {"saturation": 0.2, "color_range": "blue"},
                "mask": {"kind": "linear_gradient", "start": [8, 12], "end": [8, 0], "name": "天空渐变"},
            },
        )
        self.assertTrue(hsl.ok)
        hsl_id = hsl.result["node_id"]
        self.assertEqual(hsl.result["mask"]["name"], "天空渐变")
        self.assertEqual(hsl.result["mask"]["width"], 16)

        golden = self.toolbox.execute(
            "add_adjustment", {"type": "golden_hour", "params": {"strength": 0.2}, "enabled": False}
        )
        self.assertTrue(golden.ok)
        golden_id = golden.result["node_id"]
        self.assertFalse(golden.result["enabled"])
        self.assertEqual([node.enabled for node in self.editor.nodes], [True, True, False])

        # 部分更新：只改曝光，不重置其它参数；只改 HSL 饱和度，保留 color_range
        updated = self.toolbox.execute(
            "update_adjustment", {"node_id": exposure_id, "params": {"exposure_ev": 0.5}}
        )
        self.assertTrue(updated.ok)
        self.assertTrue(updated.result["changed"])
        self.assertEqual(updated.result["adjustment"]["params"], {"exposure_ev": 0.5})
        same = self.toolbox.execute(
            "update_adjustment", {"node_id": exposure_id, "params": {"exposure_ev": 0.5}}
        )
        self.assertTrue(same.ok)
        self.assertFalse(same.result["changed"])
        hsl_updated = self.toolbox.execute(
            "update_adjustment", {"node_id": hsl_id, "params": {"saturation": 0.35}}
        )
        self.assertTrue(hsl_updated.ok)
        self.assertEqual(
            hsl_updated.result["adjustment"]["params"],
            {"hue_shift": 0.0, "saturation": 0.35, "lightness": 0.0, "color_range": "blue"},
        )

        enabled = self.toolbox.execute("set_enabled", {"node_id": golden_id, "enabled": True})
        self.assertTrue(enabled.ok)
        self.assertTrue(enabled.result["changed"])
        moved = self.toolbox.execute("move_adjustment", {"node_id": golden_id, "new_index": 0})
        self.assertTrue(moved.ok)
        self.assertEqual(moved.result["order"], [golden_id, exposure_id, hsl_id])
        self.assertEqual([node.id for node in self.editor.nodes], [golden_id, exposure_id, hsl_id])

        new_mask = self.toolbox.execute(
            "set_mask",
            {"node_id": hsl_id, "mask": {"kind": "rectangular", "left": 0, "top": 0, "right": 8, "bottom": 12, "name": "左侧"}},
        )
        self.assertTrue(new_mask.ok)
        self.assertTrue(new_mask.result["changed"])
        self.assertEqual(new_mask.result["mask"]["name"], "左侧")
        self.assertAlmostEqual(new_mask.result["mask"]["coverage"], 0.5, places=6)
        cleared = self.toolbox.execute("clear_mask", {"node_id": hsl_id})
        self.assertTrue(cleared.ok)
        self.assertTrue(cleared.result["changed"])
        self.assertFalse(self.toolbox.execute("clear_mask", {"node_id": hsl_id}).result["changed"])

        history = self.toolbox.execute("get_history", {"limit": 3})
        self.assertTrue(history.ok)
        self.assertLessEqual(len(history.result["entries"]), 3)
        self.assertTrue(any(entry["is_current"] for entry in history.result["entries"]))
        self.assertEqual(history.result["history_index"], self.editor.history_index)
        no_nodes = self.toolbox.execute("get_history", {"limit": 2, "include_nodes": False})
        self.assertTrue(no_nodes.ok)
        self.assertTrue(all(entry["nodes"] is None for entry in no_nodes.result["entries"]))

        audit = self.toolbox.execute("get_audit_log", {"limit": 5})
        self.assertTrue(audit.ok)
        self.assertEqual(audit.result["returned"], 5)
        self.assertTrue(audit.result["truncated"])
        self.assertEqual(audit.result["entries"][-1]["action"], "clear_mask")
        self.assertEqual(self.toolbox.execute("get_audit_log", {"limit": 5, "only_denied": True}).result["matching_total"], 0)

        removed = self.toolbox.execute("remove_adjustment", {"node_id": golden_id})
        self.assertTrue(removed.ok)
        self.assertEqual(removed.result["removed"]["id"], golden_id)
        self.assertEqual(removed.result["remaining_nodes"], [exposure_id, hsl_id])

        undone = self.toolbox.execute("undo")
        self.assertTrue(undone.ok)
        self.assertTrue(undone.result["changed"])
        self.assertIn(golden_id, undone.result["node_ids"])
        redone = self.toolbox.execute("redo")
        self.assertTrue(redone.ok)
        self.assertTrue(redone.result["changed"])
        self.assertNotIn(golden_id, redone.result["node_ids"])
        self.assertFalse(self.toolbox.execute("redo").result["changed"])

        reset = self.toolbox.execute("reset_editor")
        self.assertTrue(reset.ok)
        self.assertTrue(reset.result["changed"])
        self.assertEqual(reset.result["removed_nodes"], 2)
        self.assertEqual(self.editor.nodes, ())
        undo_after_reset = self.toolbox.execute("undo")
        self.assertTrue(undo_after_reset.ok)
        self.assertTrue(undo_after_reset.result["changed"])
        self.assertEqual(len(self.editor.nodes), 2)

    def test_edit_and_guard_error_results(self) -> None:
        node_id = self.toolbox.execute("add_adjustment", {"type": "exposure"}).result["node_id"]
        cases = [
            ("update_adjustment", {"node_id": "missing", "params": {}}),
            ("set_enabled", {"node_id": "missing", "enabled": True}),
            ("remove_adjustment", {"node_id": "missing"}),
            ("move_adjustment", {"node_id": "missing", "new_index": 0}),
            ("set_mask", {"node_id": "missing", "mask": {"kind": "rectangular", "left": 0, "top": 0, "right": 8, "bottom": 12}}),
            ("clear_mask", {"node_id": "missing"}),
            ("add_adjustment", {"type": "exposure", "params": {"exposure_ev": 99}}),
            ("add_adjustment", {"type": "unknown"}),
            ("add_adjustment", {"type": "exposure", "mask": {"kind": "rectangular", "left": 0, "top": 0, "right": 99, "bottom": 12}}),
            ("move_adjustment", {"node_id": node_id, "new_index": 5}),
            ("update_adjustment", {"node_id": node_id, "params": {"unknown": 1}}),
            ("get_editor_state", {"extra": 1}),
        ]
        for name, arguments in cases:
            with self.subTest(name=name, arguments=arguments):
                result = self.toolbox.execute(name, arguments)
                self.assertFalse(result.ok)
                self.assertEqual(result.error.code, ToolValidationError.code)
                self.assertEqual(result.error.type, "ToolValidationError")
        self.assertEqual(len(self.editor.nodes), 1)

        restricted = Editor(make_image(), guard=ContentGuard(allowed_effect_families=("tone",)))
        toolbox = AgentToolbox(restricted)
        denied = toolbox.execute("add_adjustment", {"type": "saturation", "params": {"amount": 0.2}})
        self.assertFalse(denied.ok)
        self.assertEqual(denied.error.code, "content_policy_denied")
        self.assertEqual(denied.error.type, "ContentPolicyError")
        self.assertEqual(restricted.nodes, ())
        self.assertEqual(len(restricted.history_entries), 1)
        self.assertEqual(len(restricted.audit_entries), 1)
        self.assertFalse(restricted.audit_entries[0].allowed)
        denied_audit = toolbox.execute("get_audit_log", {"only_denied": True})
        self.assertTrue(denied_audit.ok)
        self.assertEqual(denied_audit.result["matching_total"], 1)
        self.assertEqual(denied_audit.result["entries"][0]["operation_type"], "saturation")
        allowed = toolbox.execute("add_adjustment", {"type": "exposure", "params": {"exposure_ev": 0.2}})
        self.assertTrue(allowed.ok)
        self.assertEqual([node.adjustment.type_name for node in restricted.nodes], ["exposure"])

    def test_export_confirmation_hash_and_source_protection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "input.png"
            save_image(make_image(), source)
            editor = Editor(load_image(source))
            original_bytes = source.read_bytes()
            toolbox = AgentToolbox(editor)
            toolbox.execute("add_adjustment", {"type": "exposure", "params": {"exposure_ev": 0.25}})
            output = root / "out.jpg"

            unconfirmed = toolbox.execute("export_image", {"output_path": str(output)})
            self.assertFalse(unconfirmed.ok)
            self.assertEqual(unconfirmed.error.code, ToolConfirmationRequiredError.code)
            self.assertFalse(output.exists())

            confirmed = toolbox.execute(
                "export_image", {"output_path": str(output), "quality": 90}, confirmed=True
            )
            self.assertTrue(confirmed.ok)
            self.assertTrue(output.is_file())
            self.assertEqual(confirmed.result["output_path"], str(output.resolve()))
            self.assertEqual((confirmed.result["width"], confirmed.result["height"]), (16, 12))
            self.assertEqual(confirmed.result["quality"], 90)
            self.assertEqual(confirmed.result["sha256"], hashlib.sha256(output.read_bytes()).hexdigest())

            overwrite = toolbox.execute(
                "export_image", {"output_path": str(source)}, confirmed=True
            )
            self.assertFalse(overwrite.ok)
            self.assertEqual(overwrite.error.code, ToolExecutionError.code)
            self.assertEqual(overwrite.error.type, "SourceOverwriteError")
            self.assertEqual(source.read_bytes(), original_bytes)

            invalid_quality = toolbox.execute(
                "export_image", {"output_path": str(output), "quality": 0}, confirmed=True
            )
            self.assertEqual(invalid_quality.error.code, ToolValidationError.code)

    def test_project_and_training_tools(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "input.png"
            save_image(make_image(), source)
            editor = Editor(load_image(source))
            editor.add_adjustment(ExposureAdjustment(0.2))
            with ProjectManager(root / "store") as manager:
                dataset = TrainingDataset(root / "dataset")
                toolbox = AgentToolbox(editor, project_manager=manager, dataset=dataset)
                expected_tail = (
                    "list_projects",
                    "create_project",
                    "save_project",
                    "export_project",
                    "list_exports",
                    "delete_project",
                    "record_training_sample",
                )
                self.assertEqual(toolbox.tool_names()[-7:], expected_tail)
                project_only = AgentToolbox(editor, project_manager=manager)
                self.assertEqual(project_only.tool_names()[-6:], expected_tail[:6])
                self.assertNotIn("record_training_sample", project_only.tool_names())
                dataset_only = AgentToolbox(editor, dataset=dataset)
                self.assertEqual(dataset_only.tool_names()[-1:], ("record_training_sample",))
                self.assertNotIn("create_project", dataset_only.tool_names())
                schemas = {item["name"]: item for item in toolbox.tool_schemas()}
                self.assertTrue(schemas["export_project"]["requires_confirmation"])
                self.assertTrue(schemas["delete_project"]["requires_confirmation"])
                self.assertFalse(schemas["record_training_sample"]["requires_confirmation"])

                created = toolbox.execute("create_project", {"name": "工具工程"})
                self.assertTrue(created.ok)
                project_id = created.result["id"]
                self.assertRegex(project_id, r"^prj_[0-9a-f]{16}$")
                self.assertEqual(created.result["name"], "工具工程")
                self.assertEqual(created.result["history_length"], 2)

                add = toolbox.execute("add_adjustment", {"type": "golden_hour", "params": {"strength": 0.2}})
                self.assertTrue(add.ok)
                saved = toolbox.execute("save_project", {"project_id": project_id})
                self.assertTrue(saved.ok)
                self.assertEqual(saved.result["history_length"], 3)
                self.assertEqual(saved.result["history_index"], 2)

                projects = toolbox.execute("list_projects")
                self.assertTrue(projects.ok)
                self.assertEqual(projects.result["count"], 1)
                self.assertEqual(projects.result["projects"][0]["id"], project_id)

                output = root / "project_out.jpg"
                blocked = toolbox.execute(
                    "export_project", {"project_id": project_id, "output_path": str(output)}
                )
                self.assertFalse(blocked.ok)
                self.assertEqual(blocked.error.code, ToolConfirmationRequiredError.code)
                self.assertFalse(output.exists())
                exported = toolbox.execute(
                    "export_project",
                    {"project_id": project_id, "output_path": str(output), "quality": 88},
                    confirmed=True,
                )
                self.assertTrue(exported.ok)
                self.assertTrue(output.is_file())
                self.assertEqual(exported.result["export"]["quality"], 88)
                self.assertEqual(exported.result["export"]["output_path"], str(output.resolve()))
                self.assertEqual(exported.result["project"]["export_count"], 1)
                exports = toolbox.execute("list_exports", {"project_id": project_id})
                self.assertTrue(exports.ok)
                self.assertEqual(exports.result["count"], 1)
                self.assertEqual(exports.result["exports"][0]["id"], exported.result["export"]["id"])

                recorded = toolbox.execute(
                    "record_training_sample",
                    {
                        "rating": 4,
                        "tags": ["warm", "glow"],
                        "notes": "工具记录",
                        "split": "train",
                        "sample_id": "agent-sample-1",
                    },
                )
                self.assertTrue(recorded.ok)
                self.assertEqual(recorded.result["sample_id"], "agent-sample-1")
                self.assertEqual(recorded.result["split"], "train")
                self.assertEqual(recorded.result["feedback"]["rating"], 4)
                self.assertEqual(recorded.result["node_types"], ["exposure", "golden_hour"])
                self.assertEqual(recorded.result["mask_count"], 0)
                samples = list(dataset.iter_samples())
                self.assertEqual(len(samples), 1)
                self.assertEqual(samples[0].sample_id, "agent-sample-1")
                self.assertEqual(samples[0].feedback.tags, ("warm", "glow"))
                self.assertTrue((root / "dataset" / "samples.jsonl").is_file())
                self.assertEqual(
                    toolbox.execute("record_training_sample", {"rating": 9}).error.code,
                    ToolValidationError.code,
                )

                # 恢复工程后节点 / 历史 / 审计完整
                loaded = manager.load_editor(project_id)
                self.assertEqual([node.adjustment.type_name for node in loaded.nodes], ["exposure", "golden_hour"])
                self.assertEqual(loaded.history_index, 2)
                self.assertEqual(len(loaded.history_entries), 3)

                blocked_delete = toolbox.execute("delete_project", {"project_id": project_id})
                self.assertFalse(blocked_delete.ok)
                self.assertEqual(blocked_delete.error.code, ToolConfirmationRequiredError.code)
                self.assertTrue((root / "store" / "projects" / project_id).is_dir())
                deleted = toolbox.execute(
                    "delete_project", {"project_id": project_id}, confirmed=True
                )
                self.assertTrue(deleted.ok)
                self.assertEqual(toolbox.execute("list_projects").result["count"], 0)
                self.assertFalse((root / "store" / "projects" / project_id).exists())
                self.assertTrue(output.is_file())
                self.assertTrue((root / "dataset" / "samples.jsonl").is_file())

                missing = toolbox.execute("save_project", {"project_id": "prj_0000000000000000"})
                self.assertFalse(missing.ok)
                self.assertEqual(missing.error.type, "ProjectNotFoundError")
                missing_exports = toolbox.execute(
                    "list_exports", {"project_id": "prj_0000000000000000"}
                )
                self.assertFalse(missing_exports.ok)

    def test_handle_tool_calls_and_openai_messages(self) -> None:
        payload = {
            "role": "assistant",
            "tool_calls": [
                {
                    "id": "call_a",
                    "type": "function",
                    "function": {
                        "name": "add_adjustment",
                        "arguments": json.dumps({"type": "exposure", "params": {"exposure_ev": 0.3}}),
                    },
                },
                {
                    "id": "call_b",
                    "type": "function",
                    "function": {"name": "missing_tool", "arguments": "{}"},
                },
                {
                    "id": "call_c",
                    "type": "function",
                    "function": {"name": "get_editor_state", "arguments": "{}"},
                },
            ],
        }
        results = self.toolbox.handle_tool_calls(payload)
        self.assertEqual([result.call_id for result in results], ["call_a", "call_b", "call_c"])
        self.assertEqual([result.ok for result in results], [True, False, True])
        messages = [result.to_openai_tool_message() for result in results]
        self.assertTrue(all(message["role"] == "tool" for message in messages))
        self.assertEqual([message["tool_call_id"] for message in messages], ["call_a", "call_b", "call_c"])
        first_content = json.loads(messages[0]["content"])
        self.assertTrue(first_content["ok"])
        self.assertEqual(first_content["tool"], "add_adjustment")
        self.assertEqual(messages[1]["content"].count("tool_not_found"), 1)
        state = json.loads(messages[2]["content"])["result"]
        self.assertEqual(len(state["nodes"]), 1)
        self.assertEqual(state["nodes"][0]["type"], "exposure")
        self.assertEqual(len(self.editor.audit_entries), 1)

        empty = self.toolbox.handle_tool_calls([])
        self.assertEqual(empty, ())
        with self.assertRaises(ToolCallError):
            self.toolbox.handle_tool_calls("not-a-payload")
        with self.assertRaises(ToolCallError):
            self.toolbox.handle_tool_calls(
                [{"id": "x", "type": "function", "function": {"name": "undo", "arguments": "bad"}}]
            )

    def test_custom_tool_registration_and_constructor_validation(self) -> None:
        self.toolbox.registry.register_tool(
            "ping",
            "测试自定义工具",
            {"type": "object", "properties": {"value": {"type": "string"}}, "additionalProperties": False},
            lambda value="pong": {"reply": value},
            read_only=True,
            category="test",
        )
        self.assertIn("ping", self.toolbox.tool_names())
        self.assertEqual(self.toolbox.openai_tools()[-1]["function"]["name"], "ping")
        result = self.toolbox.execute("ping", {"value": "hi"})
        self.assertTrue(result.ok)
        self.assertEqual(result.result, {"reply": "hi"})

        with self.assertRaises(TypeError):
            AgentToolbox("not-editor")  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            AgentToolbox(self.editor, analyzer="analyzer")  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            AgentToolbox(self.editor, project_manager="manager")  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            AgentToolbox(self.editor, dataset="dataset")  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
