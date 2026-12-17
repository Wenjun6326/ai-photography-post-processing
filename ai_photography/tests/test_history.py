"""历史时间线单元测试。"""

from __future__ import annotations

import unittest

from ai_photography import AdjustmentNode, ExposureAdjustment, History, SaturationAdjustment


class HistoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.node_a = AdjustmentNode("a", ExposureAdjustment(0.2))
        self.node_b = AdjustmentNode("b", SaturationAdjustment(0.3))

    def test_initial_state_has_nothing_to_undo_or_redo(self) -> None:
        history = History()
        self.assertEqual(history.index, 0)
        self.assertEqual(len(history.entries), 1)
        self.assertEqual(history.current.action, "原始状态")
        self.assertEqual(history.current.nodes, ())
        self.assertFalse(history.can_undo)
        self.assertFalse(history.can_redo)
        self.assertIsNone(history.undo_action)
        self.assertIsNone(history.redo_action)
        self.assertIsNone(history.undo())
        self.assertIsNone(history.redo())

    def test_record_undo_redo(self) -> None:
        history = History()
        first = history.record("添加曝光", [self.node_a])
        second = history.record("添加饱和度", [self.node_a, self.node_b])

        self.assertEqual(history.current, second)
        self.assertEqual(history.index, 2)
        self.assertEqual([entry.action for entry in history.entries], ["原始状态", "添加曝光", "添加饱和度"])
        self.assertTrue(history.can_undo)
        self.assertFalse(history.can_redo)
        self.assertEqual(history.undo_action, "添加饱和度")
        self.assertIsNone(history.redo_action)
        self.assertEqual(history.entries[1], first)
        self.assertIsNotNone(history.current.timestamp.tzinfo)
        self.assertIsInstance(history.current.nodes, tuple)

        restored = history.undo()
        self.assertEqual(restored, (self.node_a,))
        self.assertEqual(history.index, 1)
        self.assertTrue(history.can_redo)
        self.assertEqual(history.redo_action, "添加饱和度")

        restored = history.undo()
        self.assertEqual(restored, ())
        self.assertFalse(history.can_undo)
        self.assertIsNone(history.undo())

        restored = history.redo()
        self.assertEqual(restored, (self.node_a,))
        restored = history.redo()
        self.assertEqual(restored, (self.node_a, self.node_b))
        self.assertFalse(history.can_redo)
        self.assertIsNone(history.redo())

    def test_record_after_undo_discards_redo_branch(self) -> None:
        history = History()
        history.record("添加曝光", [self.node_a])
        history.record("添加饱和度", [self.node_a, self.node_b])
        history.undo()
        self.assertTrue(history.can_redo)

        replacement = history.record("回到原始", [])
        self.assertEqual(history.current, replacement)
        self.assertEqual([entry.action for entry in history.entries], ["原始状态", "添加曝光", "回到原始"])
        self.assertFalse(history.can_redo)
        self.assertIsNone(history.redo())
        self.assertEqual(history.index, 2)

    def test_record_validation(self) -> None:
        history = History()
        with self.assertRaises(ValueError):
            history.record("", [])
        with self.assertRaises(ValueError):
            history.record("   ", [])
        with self.assertRaises(TypeError):
            history.record("bad nodes", ["not a node"])  # type: ignore[list-item]
        with self.assertRaises(TypeError):
            History(["not a node"])  # type: ignore[list-item]
        # 失败的记录不应改变时间线
        self.assertEqual(len(history.entries), 1)
        self.assertEqual(history.index, 0)

    def test_returned_nodes_are_immutable_tuple(self) -> None:
        history = History()
        nodes = [self.node_a]
        history.record("添加曝光", nodes)
        nodes.append(self.node_b)
        self.assertEqual(history.current.nodes, (self.node_a,))
        self.assertIsInstance(history.current.nodes, tuple)


if __name__ == "__main__":
    unittest.main()
