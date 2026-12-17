"""内容守卫、审计日志与 Editor 集成测试。"""

from __future__ import annotations

import json
import unittest
from datetime import datetime, timezone

import numpy as np

from ai_photography import (
    AerialPerspectiveEffect,
    AuditEntry,
    AuditLog,
    ContrastAdjustment,
    ContentGuard,
    ContentPolicyError,
    CurvesAdjustment,
    Editor,
    ExposureAdjustment,
    GoldenHourEffect,
    GuardDecision,
    HighlightsShadowsAdjustment,
    HistoryEntry,
    HSLAdjustment,
    MaskManager,
    MistEffect,
    SaturationAdjustment,
    SoftGlowEffect,
    WhiteBalanceAdjustment,
)
from ai_photography.adjustments.base import Adjustment
from ai_photography.core.pipeline import AdjustmentNode
from ai_photography.tests._helpers import make_image


class _GenerativeRepaint(Adjustment):
    """测试用非法操作：生成式重绘（未注册）。"""

    type_name = "test_generative_repaint"
    display_name = "测试生成重绘"
    effect_family = "generative"

    def apply(self, pixels: np.ndarray) -> np.ndarray:
        return np.array(pixels, dtype=np.float32, copy=True)


class _StructuralWarp(Adjustment):
    """测试用非法操作：结构变形（未注册）。"""

    type_name = "test_structural_warp"
    display_name = "测试结构变形"
    effect_family = "structural"

    def apply(self, pixels: np.ndarray) -> np.ndarray:
        return np.array(pixels, dtype=np.float32, copy=True)


class _UnregisteredTone(Adjustment):
    """测试用未注册的普通色调操作。"""

    type_name = "test_unregistered_tone"
    display_name = "测试未注册调整"
    effect_family = "tone"

    def apply(self, pixels: np.ndarray) -> np.ndarray:
        return np.array(pixels, dtype=np.float32, copy=True)


class _FlaggedGenerative(Adjustment):
    """伪装成 tone 类别但声明 generative 标志的操作。"""

    type_name = "test_flagged_generative"
    display_name = "测试伪装生成"
    effect_family = "tone"
    generative = True

    def apply(self, pixels: np.ndarray) -> np.ndarray:
        return np.array(pixels, dtype=np.float32, copy=True)


class _FlaggedStructural(Adjustment):
    """声明 modifies_structure 标志的操作。"""

    type_name = "test_flagged_structural"
    display_name = "测试伪装结构"
    effect_family = "tone"
    modifies_structure = True

    def apply(self, pixels: np.ndarray) -> np.ndarray:
        return np.array(pixels, dtype=np.float32, copy=True)


class ContentGuardTests(unittest.TestCase):
    def setUp(self) -> None:
        self.guard = ContentGuard()
        self.builtin_operations = [
            ExposureAdjustment(0.3),
            ContrastAdjustment(0.2),
            HighlightsShadowsAdjustment(0.1, -0.1),
            WhiteBalanceAdjustment(0.1, 0.1),
            SaturationAdjustment(0.2),
            CurvesAdjustment(master=((0.0, 0.0), (1.0, 1.0))),
            HSLAdjustment(saturation=0.2, color_range="blue"),
            AerialPerspectiveEffect(0.2),
            MistEffect(0.2),
            SoftGlowEffect(0.2),
            GoldenHourEffect(0.2),
        ]

    def test_default_guard_allows_all_registered_non_generative_operations(self) -> None:
        self.assertEqual(self.guard.name, "non-generative-photo-editing")
        for operation in self.builtin_operations:
            with self.subTest(type_name=operation.type_name):
                decision = self.guard.evaluate(operation)
                self.assertIsInstance(decision, GuardDecision)
                self.assertTrue(decision.allowed, msg=decision.reason)
                self.assertEqual(decision.policy_name, self.guard.name)
                self.assertIn(operation.type_name, decision.reason)
                self.assertEqual(
                    decision.to_dict(),
                    {"allowed": True, "reason": decision.reason, "policy": self.guard.name},
                )

    def test_default_guard_rejects_generative_structural_and_unregistered_operations(self) -> None:
        cases = [
            (_GenerativeRepaint(), "生成"),
            (_StructuralWarp(), "结构"),
            (_UnregisteredTone(), "注册表"),
            (_FlaggedGenerative(), "生成"),
            (_FlaggedStructural(), "结构"),
            ("not-an-adjustment", "Adjustment"),
        ]
        for operation, expected_text in cases:
            with self.subTest(operation=operation):
                decision = self.guard.evaluate(operation)
                self.assertFalse(decision.allowed)
                self.assertIn(expected_text, decision.reason)
                self.assertEqual(decision.policy_name, self.guard.name)

    def test_family_and_category_policies_are_configurable(self) -> None:
        tone_only = ContentGuard(allowed_effect_families=("tone",))
        self.assertTrue(tone_only.evaluate(ExposureAdjustment(0.2)).allowed)
        for operation in (SaturationAdjustment(0.2), GoldenHourEffect(0.2), MistEffect(0.2)):
            with self.subTest(operation=operation.type_name):
                decision = tone_only.evaluate(operation)
                self.assertFalse(decision.allowed)
                self.assertIn("效果类别", decision.reason)

        adjustments_only = ContentGuard(allowed_categories=("adjustment",))
        self.assertTrue(adjustments_only.evaluate(HSLAdjustment(saturation=0.1)).allowed)
        for effect in (GoldenHourEffect(0.2), SoftGlowEffect(0.2)):
            with self.subTest(effect=effect.type_name):
                decision = adjustments_only.evaluate(effect)
                self.assertFalse(decision.allowed)
                self.assertIn("操作类别", decision.reason)

        # 即便显式允许生成式开关，未登记 / 未在 allowed_effect_families 中的操作仍被拒绝
        permissive = ContentGuard(
            allowed_effect_families=("tone", "generative"),
            allow_generative_edits=True,
        )
        decision = permissive.evaluate(_GenerativeRepaint())
        self.assertFalse(decision.allowed)
        self.assertIn("注册表", decision.reason)

    def test_guard_configuration_validation(self) -> None:
        with self.assertRaises(ValueError):
            ContentGuard(name="  ")
        with self.assertRaises(TypeError):
            ContentGuard(allowed_categories="adjustment")  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            ContentGuard(allowed_effect_families=123)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            ContentGuard(allowed_effect_families=("tone", ""))
        with self.assertRaises(TypeError):
            ContentGuard(allow_generative_edits=1)  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            ContentGuard(allow_structural_changes="no")  # type: ignore[arg-type]

    def test_describe_region(self) -> None:
        self.assertEqual(self.guard.describe_region(None), {"scope": "full_image", "mask": None})
        mask = MaskManager.create_rectangular(16, 12, 0, 0, 8, 12, name="左侧")
        self.assertEqual(
            self.guard.describe_region(mask),
            {
                "scope": "mask",
                "mask": {"name": "左侧", "width": 16, "height": 12, "coverage": 0.5},
            },
        )
        with self.assertRaises(TypeError):
            self.guard.describe_region("mask")  # type: ignore[arg-type]


class AuditLogTests(unittest.TestCase):
    def test_record_round_trip_and_sequence_continuation(self) -> None:
        log = AuditLog()
        first = log.record(
            action="add_adjustment",
            allowed=True,
            policy="non-generative-photo-editing",
            node_id="adj-1",
            operation_type="exposure",
            display_name="曝光",
            category="adjustment",
            effect_family="tone",
            params={"exposure_ev": (0.3,)},
            region={"scope": "full_image", "mask": None},
            detail="添加 曝光 [adj-1]",
        )
        second = log.record(
            action="add_adjustment",
            allowed=False,
            policy="non-generative-photo-editing",
            operation_type="repaint",
            category="adjustment",
            effect_family="generative",
            region={"scope": "mask", "mask": {"name": "左侧", "coverage": 0.5}},
            detail="禁止生成式重绘",
        )
        self.assertEqual(first.sequence, 1)
        self.assertEqual(second.sequence, 2)
        self.assertEqual(first.timestamp.tzinfo, timezone.utc)
        self.assertEqual(first.params, {"exposure_ev": [0.3]})  # JSON 规范化
        self.assertEqual(len(log), 2)

        payload = log.to_dicts()
        self.assertEqual(json.loads(json.dumps(payload, allow_nan=False)), payload)
        restored = AuditLog.from_dicts(payload)
        self.assertEqual(restored.entries, log.entries)
        third = restored.record(
            action="undo", allowed=True, policy="non-generative-photo-editing",
            region={"scope": "history", "mask": None}, detail="撤销",
        )
        self.assertEqual(third.sequence, 3)

    def test_entry_and_log_validation(self) -> None:
        timestamp = datetime.now(timezone.utc)
        base = dict(timestamp=timestamp, action="undo", allowed=True, policy="p", region={"scope": "history"})
        for overrides in (
            {"sequence": 0},
            {"sequence": True},
            {"timestamp": "now"},
            {"action": ""},
            {"allowed": 1},
            {"policy": ""},
            {"node_id": 3},
            {"params": "bad"},
            {"params": {"bad": object()}},
            {"region": "bad"},
            {"detail": 5},
        ):
            kwargs = {"sequence": 1, **base, **overrides}
            with self.subTest(**overrides):
                with self.assertRaises((TypeError, ValueError)):
                    AuditEntry(**kwargs)  # type: ignore[arg-type]

        payload = AuditEntry(sequence=1, **base).to_dict()  # type: ignore[arg-type]
        for mutation in (
            lambda d: d.pop("sequence"),
            lambda d: d.update(timestamp="not-a-time"),
            lambda d: d.update(sequence=0),
            lambda d: d.update(region="bad"),
        ):
            broken = json.loads(json.dumps(payload))
            mutation(broken)
            with self.assertRaises((TypeError, ValueError)):
                AuditEntry.from_dict(broken)
        with self.assertRaises((TypeError, ValueError)):
            AuditEntry.from_dict("bad")  # type: ignore[arg-type]

        with self.assertRaises(TypeError):
            AuditLog("bad")  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            AuditLog([object()])  # type: ignore[list-item]
        entry_one = AuditEntry(sequence=1, **base)  # type: ignore[arg-type]
        entry_two = AuditEntry(sequence=2, **base)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            AuditLog([entry_two, entry_one])
        with self.assertRaises(ValueError):
            AuditLog([entry_one, entry_one])
        with self.assertRaises(TypeError):
            AuditLog.from_dicts("bad")  # type: ignore[arg-type]


class EditorAuditTests(unittest.TestCase):
    def setUp(self) -> None:
        self.editor = Editor(make_image())
        self.left = MaskManager.create_rectangular(16, 12, 0, 0, 8, 12, name="左侧")
        self.right = MaskManager.create_rectangular(16, 12, 8, 0, 16, 12, name="右侧")

    def test_all_editor_operations_are_audited_with_params_and_regions(self) -> None:
        exposure_id = self.editor.add_adjustment(ExposureAdjustment(0.3))
        hsl_id = self.editor.add_adjustment(
            HSLAdjustment(saturation=0.2, color_range="blue"), mask=self.left
        )
        self.editor.set_adjustment(exposure_id, ExposureAdjustment(0.5))
        self.editor.set_enabled(hsl_id, False)
        self.editor.set_enabled(hsl_id, True)
        self.editor.set_mask(hsl_id, self.right)
        self.editor.clear_mask(hsl_id)
        self.editor.move_adjustment(hsl_id, 0)
        golden_id = self.editor.add_adjustment(GoldenHourEffect(0.2))
        self.editor.remove_adjustment(golden_id)
        self.editor.reset()
        self.editor.undo()
        self.editor.redo()

        entries = self.editor.audit_entries
        self.assertEqual(
            [entry.action for entry in entries],
            [
                "add_adjustment",
                "add_adjustment",
                "set_adjustment",
                "set_enabled",
                "set_enabled",
                "set_mask",
                "clear_mask",
                "move_adjustment",
                "add_adjustment",
                "remove_adjustment",
                "reset",
                "undo",
                "redo",
            ],
        )
        self.assertEqual([entry.sequence for entry in entries], list(range(1, 14)))
        self.assertTrue(all(entry.allowed for entry in entries))
        self.assertTrue(all(entry.policy == "non-generative-photo-editing" for entry in entries))
        self.assertEqual(entries[0].node_id, exposure_id)
        self.assertEqual(entries[0].operation_type, "exposure")
        self.assertEqual(entries[0].display_name, "曝光")
        self.assertEqual(entries[0].category, "adjustment")
        self.assertEqual(entries[0].effect_family, "tone")
        self.assertEqual(entries[0].params, {"exposure_ev": 0.3})
        self.assertEqual(entries[0].region, {"scope": "full_image", "mask": None})
        self.assertIn("添加 曝光", entries[0].detail)

        self.assertEqual(entries[1].node_id, hsl_id)
        self.assertEqual(entries[1].operation_type, "hsl")
        self.assertEqual(entries[1].category, "adjustment")
        self.assertEqual(entries[1].effect_family, "color")
        self.assertEqual(
            entries[1].params,
            {"hue_shift": 0.0, "saturation": 0.2, "lightness": 0.0, "color_range": "blue"},
        )
        self.assertEqual(
            entries[1].region,
            {
                "scope": "mask",
                "mask": {"name": "左侧", "width": 16, "height": 12, "coverage": 0.5},
            },
        )

        self.assertEqual(entries[2].params, {"exposure_ev": 0.5})
        self.assertEqual(entries[3].detail.split()[0], "停用")
        self.assertEqual(entries[4].detail.split()[0], "启用")
        self.assertEqual(entries[5].action, "set_mask")
        self.assertEqual(entries[5].region["mask"]["name"], "右侧")
        self.assertEqual(entries[6].action, "clear_mask")
        self.assertEqual(entries[6].region, {"scope": "full_image", "mask": None})
        self.assertEqual(entries[7].action, "move_adjustment")
        self.assertIn("到第 1 位", entries[7].detail)
        self.assertEqual(entries[8].operation_type, "golden_hour")
        self.assertEqual(entries[8].effect_family, "light")
        self.assertEqual(entries[10].action, "reset")
        self.assertIsNone(entries[10].operation_type)
        self.assertEqual(entries[10].region, {"scope": "full_image", "mask": None})
        self.assertIn("移除", entries[10].detail)
        self.assertEqual(entries[11].action, "undo")
        self.assertEqual(entries[11].region, {"scope": "history", "mask": None})
        self.assertEqual(entries[12].action, "redo")

        # 审计记录不会改变历史 / 状态，撤销不会回退审计
        self.assertEqual(self.editor.nodes, ())
        self.assertEqual(self.editor.history_index, len(self.editor.history_entries) - 1)
        description = self.editor.describe()
        self.assertEqual(description["policy"], "non-generative-photo-editing")
        self.assertEqual(description["audit_length"], len(entries))

    def test_denied_operation_is_audited_but_does_not_change_state(self) -> None:
        guard = ContentGuard(allowed_effect_families=("tone",))
        editor = Editor(make_image(), guard=guard)
        mask = MaskManager.create_rectangular(16, 12, 0, 0, 8, 12, name="左侧")
        with self.assertRaises(ContentPolicyError) as caught:
            editor.add_adjustment(HSLAdjustment(saturation=0.2), mask=mask)
        self.assertIsInstance(caught.exception.decision, GuardDecision)
        self.assertFalse(caught.exception.decision.allowed)
        self.assertEqual(editor.nodes, ())
        self.assertEqual(len(editor.history_entries), 1)
        self.assertFalse(editor.can_undo)
        self.assertEqual(len(editor.audit_entries), 1)
        denied = editor.audit_entries[0]
        self.assertFalse(denied.allowed)
        self.assertEqual(denied.action, "add_adjustment")
        self.assertIsNone(denied.node_id)
        self.assertEqual(denied.operation_type, "hsl")
        self.assertEqual(denied.category, "adjustment")
        self.assertEqual(denied.effect_family, "color")
        self.assertEqual(denied.params, {"hue_shift": 0.0, "saturation": 0.2, "lightness": 0.0, "color_range": "all"})
        self.assertEqual(
            denied.region,
            {"scope": "mask", "mask": {"name": "左侧", "width": 16, "height": 12, "coverage": 0.5}},
        )
        self.assertEqual(denied.detail, str(caught.exception))
        self.assertEqual(denied.policy, guard.name)

        editor.add_adjustment(ExposureAdjustment(0.2))
        self.assertEqual(len(editor.nodes), 1)
        self.assertEqual([entry.allowed for entry in editor.audit_entries], [False, True])
        self.assertEqual(editor.audit_entries[1].sequence, 2)

    def test_default_guard_denies_generative_adjustment_through_editor(self) -> None:
        editor = Editor(make_image())
        with self.assertRaisesRegex(ContentPolicyError, "生成式"):
            editor.add_adjustment(_GenerativeRepaint())
        self.assertEqual(editor.nodes, ())
        self.assertEqual(len(editor.history_entries), 1)
        entry = editor.audit_entries[-1]
        self.assertFalse(entry.allowed)
        self.assertEqual(entry.operation_type, "test_generative_repaint")
        self.assertEqual(entry.effect_family, "generative")
        self.assertIsNone(entry.params)  # 非 dataclass 自定义操作无法序列化参数，回退 None
        self.assertEqual(entry.region, {"scope": "full_image", "mask": None})
        self.assertIn("生成式", entry.detail)

    def test_restore_revalidates_history_and_preserves_audit(self) -> None:
        editor = Editor(make_image())
        editor.add_adjustment(ExposureAdjustment(0.2))
        editor.add_adjustment(SaturationAdjustment(0.2))
        editor.undo()
        self.assertEqual(len(editor.audit_entries), 3)

        restored = Editor.restore(
            editor.original,
            history_entries=editor.history_entries,
            history_index=editor.history_index,
            audit_entries=editor.audit_entries,
        )
        self.assertEqual(restored.nodes, editor.nodes)
        self.assertEqual(restored.history_entries, editor.history_entries)
        self.assertEqual(restored.history_index, editor.history_index)
        self.assertEqual(restored.audit_entries, editor.audit_entries)
        self.assertTrue(restored.can_redo)
        self.assertTrue(restored.redo())
        self.assertEqual(len(restored.nodes), 2)
        self.assertEqual(restored.audit_entries[-1].action, "redo")
        self.assertEqual(restored.audit_entries[-1].sequence, 4)

        # 加载时用当前守卫重新检查历史：只允许 tone 的策略拒绝包含 saturation 的历史
        restricted = ContentGuard(allowed_effect_families=("tone",))
        with self.assertRaises(ContentPolicyError):
            Editor.restore(
                editor.original,
                history_entries=editor.history_entries,
                history_index=editor.history_index,
                guard=restricted,
            )

        # 自定义生成式历史节点同样会被拒绝
        custom_entry = HistoryEntry(
            action="非法重绘",
            timestamp=datetime.now(timezone.utc),
            nodes=(AdjustmentNode(id="bad-1", adjustment=_GenerativeRepaint()),),
        )
        with self.assertRaises(ContentPolicyError):
            Editor.restore(
                editor.original,
                history_entries=(custom_entry,),
                history_index=0,
            )

        with self.assertRaises(ValueError):
            Editor.restore(
                editor.original,
                history_entries=editor.history_entries,
                history_index=99,
            )
        with self.assertRaises(TypeError):
            Editor.restore(
                editor.original,
                history_entries=editor.history_entries,
                history_index=0,
                audit_entries=["bad"],  # type: ignore[list-item]
            )
        with self.assertRaises(TypeError):
            Editor(make_image(), guard="guard")  # type: ignore[arg-type]

    def test_audit_fields_are_json_serializable(self) -> None:
        self.editor.add_adjustment(ExposureAdjustment(0.3))
        self.editor.add_adjustment(
            HSLAdjustment(saturation=0.2, color_range="blue"), mask=self.left
        )
        payload = [entry.to_dict() for entry in self.editor.audit_entries]
        text = json.dumps(payload, ensure_ascii=False, allow_nan=False)
        self.assertEqual(json.loads(text), payload)
        self.assertNotIn("NaN", text)


if __name__ == "__main__":
    unittest.main()
