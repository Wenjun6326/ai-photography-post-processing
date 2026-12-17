"""无第三方依赖的 JSON Schema 子集校验器。

工具调用接口不引入 ``jsonschema`` 运行依赖，因此这里实现一个受控子集，供
``ToolRegistry`` 在注册工具时校验 schema 本身、在调用工具时校验参数；也供
操作参数 / 蒙版描述校验使用。支持的约束：

* ``type``: object / array / string / number / integer / boolean / null；
* object: ``properties``、``required``、``additionalProperties``（仅 bool）；
* array: ``items``、``minItems``、``maxItems``；
* string: ``minLength``、``maxLength``、``pattern``（Python 正则）；
* number / integer: ``minimum``、``maximum``、``exclusiveMinimum``、``exclusiveMaximum``；
* ``enum``、``default``、``description`` / ``title``。

不支持 ``$ref``、``anyOf``、``oneOf``、``allOf``、``patternProperties``、schema 形式的
``additionalProperties`` 等高级特性；出现未知关键字会在工具注册阶段被拒绝，避免
"写了约束但运行时被静默忽略"。
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from typing import Any

from .errors import ToolDefinitionError, ToolValidationError

_ALLOWED_TYPES = frozenset({"object", "array", "string", "number", "integer", "boolean", "null"})
_ALLOWED_KEYWORDS = frozenset(
    {
        "type",
        "description",
        "title",
        "properties",
        "required",
        "additionalProperties",
        "items",
        "enum",
        "minimum",
        "maximum",
        "exclusiveMinimum",
        "exclusiveMaximum",
        "minLength",
        "maxLength",
        "minItems",
        "maxItems",
        "pattern",
        "default",
    }
)
_NUMERIC_KEYWORDS = frozenset({"minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum"})
_STRING_KEYWORDS = frozenset({"minLength", "maxLength", "pattern"})
_ARRAY_KEYWORDS = frozenset({"items", "minItems", "maxItems"})
_OBJECT_KEYWORDS = frozenset({"properties", "required", "additionalProperties"})


def _format_path(path: tuple[str | int, ...]) -> str:
    if not path:
        return "参数"
    rendered = str(path[0])
    for part in path[1:]:
        if isinstance(part, int):
            rendered += f"[{part}]"
        else:
            rendered += f".{part}"
    return rendered


def _type_name(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, Mapping):
        return "object"
    if isinstance(value, (list, tuple)):
        return "array"
    return type(value).__name__


def _matches_type(value: Any, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, Mapping)
    if expected == "array":
        return isinstance(value, (list, tuple))
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "null":
        return value is None
    return False


def validate_schema_definition(schema: Any, *, path: str = "schema") -> None:
    """校验工具 / 参数 schema 本身是否属于受支持子集。

    Raises:
        ToolDefinitionError: schema 结构不受支持或关键字使用不合法。
    """
    if not isinstance(schema, Mapping):
        raise ToolDefinitionError(f"{path} 必须是 JSON Schema 对象。")
    unknown = set(schema) - _ALLOWED_KEYWORDS
    if unknown:
        raise ToolDefinitionError(
            f"{path} 使用了不受支持的 JSON Schema 关键字：{sorted(unknown)!r}。"
        )
    schema_type = schema.get("type")
    if not isinstance(schema_type, str) or schema_type not in _ALLOWED_TYPES:
        raise ToolDefinitionError(
            f"{path} 必须声明受支持的 type（{sorted(_ALLOWED_TYPES)!r}）。"
        )
    for keyword in ("description", "title"):
        if keyword in schema and not isinstance(schema[keyword], str):
            raise ToolDefinitionError(f"{path}.{keyword} 必须是字符串。")
    if schema_type != "object":
        for keyword in _OBJECT_KEYWORDS & set(schema):
            raise ToolDefinitionError(f"{path} 的 {keyword} 只能用于 object 类型。")
    if schema_type != "array":
        for keyword in _ARRAY_KEYWORDS & set(schema):
            raise ToolDefinitionError(f"{path} 的 {keyword} 只能用于 array 类型。")
    if schema_type != "string":
        for keyword in _STRING_KEYWORDS & set(schema):
            raise ToolDefinitionError(f"{path} 的 {keyword} 只能用于 string 类型。")
    if schema_type not in ("number", "integer"):
        for keyword in _NUMERIC_KEYWORDS & set(schema):
            raise ToolDefinitionError(f"{path} 的 {keyword} 只能用于 number / integer 类型。")

    if "enum" in schema:
        enum_values = schema["enum"]
        if not isinstance(enum_values, (list, tuple)) or not enum_values:
            raise ToolDefinitionError(f"{path}.enum 必须是非空数组。")
        for value in enum_values:
            try:
                _validate_serializable(value, path=f"{path}.enum")
            except ToolDefinitionError:
                raise

    if schema_type == "object":
        properties = schema.get("properties", {})
        if not isinstance(properties, Mapping):
            raise ToolDefinitionError(f"{path}.properties 必须是对象。")
        for key, child in properties.items():
            if not isinstance(key, str) or not key:
                raise ToolDefinitionError(f"{path}.properties 的属性名必须是非空字符串。")
            validate_schema_definition(child, path=f"{path}.properties.{key}")
        required = schema.get("required", [])
        if not isinstance(required, (list, tuple)) or any(
            not isinstance(item, str) or not item for item in required
        ):
            raise ToolDefinitionError(f"{path}.required 必须是字符串数组（每项非空）。")
        if len(set(required)) != len(required):
            raise ToolDefinitionError(f"{path}.required 不能包含重复项。")
        missing = [item for item in required if item not in properties]
        if missing:
            raise ToolDefinitionError(f"{path}.required 引用了未声明的属性：{missing!r}。")
        if "additionalProperties" in schema and not isinstance(
            schema["additionalProperties"], bool
        ):
            raise ToolDefinitionError(
                f"{path}.additionalProperties 只支持 bool（不支持子 schema）。"
            )

    if schema_type == "array":
        if "items" not in schema:
            raise ToolDefinitionError(f"{path} 是 array，必须提供 items schema。")
        validate_schema_definition(schema["items"], path=f"{path}.items")
        for keyword in ("minItems", "maxItems"):
            if keyword in schema:
                value = schema[keyword]
                if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                    raise ToolDefinitionError(f"{path}.{keyword} 必须是非负整数。")
        if "minItems" in schema and "maxItems" in schema and schema["minItems"] > schema["maxItems"]:
            raise ToolDefinitionError(f"{path} 的 minItems 不能大于 maxItems。")

    if schema_type == "string":
        for keyword in ("minLength", "maxLength"):
            if keyword in schema:
                value = schema[keyword]
                if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                    raise ToolDefinitionError(f"{path}.{keyword} 必须是非负整数。")
        if "minLength" in schema and "maxLength" in schema and schema["minLength"] > schema["maxLength"]:
            raise ToolDefinitionError(f"{path} 的 minLength 不能大于 maxLength。")
        if "pattern" in schema:
            pattern = schema["pattern"]
            if not isinstance(pattern, str):
                raise ToolDefinitionError(f"{path}.pattern 必须是字符串。")
            try:
                re.compile(pattern)
            except re.error as exc:
                raise ToolDefinitionError(f"{path}.pattern 不是合法正则：{exc}") from exc

    if schema_type in ("number", "integer"):
        for keyword in ("minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum"):
            if keyword in schema:
                value = schema[keyword]
                if (
                    isinstance(value, bool)
                    or not isinstance(value, (int, float))
                    or not math.isfinite(float(value))
                ):
                    raise ToolDefinitionError(f"{path}.{keyword} 必须是有限数值。")
            if schema_type == "integer" and keyword in schema and not isinstance(schema[keyword], int):
                raise ToolDefinitionError(f"{path}.{keyword} 在 integer 类型上必须是整数。")
        if "minimum" in schema and "maximum" in schema and schema["minimum"] > schema["maximum"]:
            raise ToolDefinitionError(f"{path} 的 minimum 不能大于 maximum。")
        if (
            "exclusiveMinimum" in schema
            and "exclusiveMaximum" in schema
            and schema["exclusiveMinimum"] >= schema["exclusiveMaximum"]
        ):
            raise ToolDefinitionError(f"{path} 的 exclusiveMinimum 必须小于 exclusiveMaximum。")

    if "default" in schema:
        try:
            validate_instance(schema["default"], schema, path=f"{path}.default")
        except ToolValidationError as exc:
            raise ToolDefinitionError(f"{path}.default 不符合自身 schema：{exc}") from exc


def _validate_serializable(value: Any, *, path: str) -> None:
    if value is None or isinstance(value, (str, bool, int)):
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ToolDefinitionError(f"{path} 不能包含 NaN / 无穷大。")
        return
    if isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            _validate_serializable(item, path=f"{path}[{index}]")
        return
    if isinstance(value, Mapping):
        for key, item in value.items():
            if not isinstance(key, str):
                raise ToolDefinitionError(f"{path} 的键必须是字符串。")
            _validate_serializable(item, path=f"{path}.{key}")
        return
    raise ToolDefinitionError(f"{path} 包含不可 JSON 序列化的值：{type(value).__name__}。")


def validate_instance(value: Any, schema: Mapping[str, Any], *, path: str = "arguments") -> None:
    """按受支持的 JSON Schema 子集校验一个值。

    Args:
        value: 待校验的 JSON 兼容值。
        schema: 已通过 :func:`validate_schema_definition` 的 schema。
        path: 出错时用于定位的路径前缀。

    Raises:
        ToolValidationError: 类型、范围、枚举、必填项或附加属性不合法。
    """
    path_tuple: tuple[str | int, ...] = (path,)
    _validate_value(value, schema, path_tuple)


def _validate_value(value: Any, schema: Mapping[str, Any], path: tuple[str | int, ...]) -> None:
    expected_type = schema.get("type")
    if expected_type is not None and not _matches_type(value, expected_type):
        raise ToolValidationError(
            f"{_format_path(path)} 类型应为 {expected_type}，实际为 {_type_name(value)}。"
        )

    if "enum" in schema and value not in schema["enum"]:
        raise ToolValidationError(
            f"{_format_path(path)} 必须是 {schema['enum']!r} 之一，实际为 {value!r}。"
        )

    if isinstance(value, bool) or value is None:
        return

    if isinstance(value, (int, float)):
        if not math.isfinite(float(value)):
            raise ToolValidationError(f"{_format_path(path)} 必须是有限数值。")
        if "minimum" in schema and value < schema["minimum"]:
            raise ToolValidationError(
                f"{_format_path(path)} 不能小于 {schema['minimum']}，实际为 {value}。"
            )
        if "maximum" in schema and value > schema["maximum"]:
            raise ToolValidationError(
                f"{_format_path(path)} 不能大于 {schema['maximum']}，实际为 {value}。"
            )
        if "exclusiveMinimum" in schema and value <= schema["exclusiveMinimum"]:
            raise ToolValidationError(
                f"{_format_path(path)} 必须大于 {schema['exclusiveMinimum']}，实际为 {value}。"
            )
        if "exclusiveMaximum" in schema and value >= schema["exclusiveMaximum"]:
            raise ToolValidationError(
                f"{_format_path(path)} 必须小于 {schema['exclusiveMaximum']}，实际为 {value}。"
            )
        return

    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            raise ToolValidationError(
                f"{_format_path(path)} 长度不能小于 {schema['minLength']}，实际为 {len(value)}。"
            )
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            raise ToolValidationError(
                f"{_format_path(path)} 长度不能大于 {schema['maxLength']}，实际为 {len(value)}。"
            )
        if "pattern" in schema and re.search(schema["pattern"], value) is None:
            raise ToolValidationError(
                f"{_format_path(path)} 必须匹配模式 {schema['pattern']!r}，实际为 {value!r}。"
            )
        return

    if isinstance(value, Mapping):
        required = schema.get("required", [])
        for key in required:
            if key not in value:
                raise ToolValidationError(f"{_format_path(path)} 缺少必填字段 {key!r}。")
        properties = schema.get("properties", {})
        extra_allowed = schema.get("additionalProperties", True)
        for key, item in value.items():
            if not isinstance(key, str):
                raise ToolValidationError(f"{_format_path(path)} 的键必须是字符串。")
            if key in properties:
                _validate_value(item, properties[key], path + (key,))
            elif not extra_allowed:
                raise ToolValidationError(
                    f"{_format_path(path)} 包含不允许的额外字段 {key!r}。"
                )
        return

    if isinstance(value, (list, tuple)):
        if "minItems" in schema and len(value) < schema["minItems"]:
            raise ToolValidationError(
                f"{_format_path(path)} 至少需要 {schema['minItems']} 项，实际为 {len(value)}。"
            )
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            raise ToolValidationError(
                f"{_format_path(path)} 最多允许 {schema['maxItems']} 项，实际为 {len(value)}。"
            )
        if "items" in schema:
            for index, item in enumerate(value):
                _validate_value(item, schema["items"], path + (index,))
        return


__all__ = ["validate_instance", "validate_schema_definition"]
