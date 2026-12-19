"""训练数据预留测试：统一样本格式、JSONL 数据集记录器与模型接口。"""

from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from ai_photography import (
    SCHEMA_VERSION,
    AdjustmentError,
    AdjustmentProposal,
    AdjustmentRecommender,
    ArtifactRef,
    Editor,
    ExposureAdjustment,
    Feedback,
    GoldenHourEffect,
    ImageAnalyzer,
    Mask,
    MaskAsset,
    MaskManager,
    SaturationAdjustment,
    TrainingDataError,
    TrainingDataset,
    TrainingNode,
    TrainingSample,
    __version__,
    analyze_image,
    load_image,
    save_image,
)
from ai_photography.tests._helpers import make_image

HASH_A = "a" * 64
HASH_B = "b" * 64
HASH_C = "c" * 64


def _valid_sample(**overrides) -> TrainingSample:
    defaults = dict(
        sample_id="sample-1",
        created_at="2026-01-01T00:00:00+00:00",
        app_version="0.3.0",
        source=ArtifactRef("originals/sample-1.png", HASH_A, 16, 12, "png"),
        result=ArtifactRef("results/sample-1.png", HASH_B, 16, 12, "png"),
        nodes=(
            TrainingNode("exposure", {"exposure_ev": 0.4}),
            TrainingNode("saturation", {"amount": 0.2}, enabled=False, mask="masks/sample-1__00.png"),
        ),
        masks=(MaskAsset("masks/sample-1__00.png", HASH_C, "左侧", 16, 12, 0.5),),
        analysis={"tone": {"mean_luminance": 0.5}},
        feedback=Feedback(rating=4, tags=("warm", "sky"), notes="不错"),
        split="train",
    )
    defaults.update(overrides)
    return TrainingSample(**defaults)


class TrainingSchemaTests(unittest.TestCase):
    def test_sample_round_trip_and_strict_json(self) -> None:
        sample = _valid_sample(
            nodes=(
                TrainingNode("exposure", {"exposure_ev": 0.4}),
                TrainingNode(
                    "curves",
                    {"master": [(0.0, 0.0), (0.5, 0.6), (1.0, 1.0)]},
                    mask="masks/sample-1__00.png",
                ),
            )
        )
        self.assertEqual(sample.schema_version, SCHEMA_VERSION)
        payload = sample.to_dict()
        self.assertEqual(
            set(payload.keys()),
            {
                "schema_version",
                "sample_id",
                "created_at",
                "app_version",
                "split",
                "substyle_id",
                "comparison_group_id",
                "candidate_rank",
                "source",
                "result",
                "analysis",
                "style_profile",
                "masks",
                "nodes",
                "feedback",
            },
        )
        text = json.dumps(payload, ensure_ascii=False, allow_nan=False)
        restored = TrainingSample.from_dict(json.loads(text))
        self.assertEqual(restored, sample)
        # 曲线参数中的元组经过 JSON 规范化后变为列表，但仍相等
        self.assertEqual(restored.nodes[1].params["master"][1], [0.5, 0.6])
        self.assertEqual(restored.nodes[0].to_dict()["adjustment"]["params"], {"exposure_ev": 0.4})
        self.assertEqual(restored.feedback.to_dict(), {"rating": 4, "tags": ["warm", "sky"], "notes": "不错"})

        # to_dict 返回深拷贝，修改它不会影响不可变样本
        payload["analysis"]["tone"]["mean_luminance"] = 0.0
        payload["nodes"][0]["adjustment"]["params"]["exposure_ev"] = 9.0
        self.assertEqual(sample.analysis["tone"]["mean_luminance"], 0.5)
        self.assertEqual(sample.nodes[0].params["exposure_ev"], 0.4)

    def test_defaults(self) -> None:
        sample = _valid_sample(nodes=(), masks=(), analysis=None, feedback=Feedback(), split="unspecified")
        self.assertEqual(sample.schema_version, SCHEMA_VERSION)
        self.assertEqual(sample.split, "unspecified")
        self.assertIsNone(sample.analysis)
        self.assertEqual(Feedback().to_dict(), {"rating": None, "tags": [], "notes": ""})
        self.assertEqual(TrainingNode("exposure").to_dict(), {
            "adjustment": {"type": "exposure", "params": {}},
            "enabled": True,
            "mask": None,
        })

    def test_artifact_ref_validation(self) -> None:
        ArtifactRef("originals/a.png", HASH_A, 4, 5, "png")
        invalid_cases = [
            dict(path="/abs/a.png", sha256=HASH_A, width=4, height=5, format="png"),
            dict(path="../a.png", sha256=HASH_A, width=4, height=5, format="png"),
            dict(path="a\\b.png", sha256=HASH_A, width=4, height=5, format="png"),
            dict(path="", sha256=HASH_A, width=4, height=5, format="png"),
            dict(path="a.png", sha256="A" * 64, width=4, height=5, format="png"),
            dict(path="a.png", sha256="abc", width=4, height=5, format="png"),
            dict(path="a.png", sha256=HASH_A, width=0, height=5, format="png"),
            dict(path="a.png", sha256=HASH_A, width=4, height=True, format="png"),
            dict(path="a.png", sha256=HASH_A, width=4, height=5, format=""),
        ]
        for kwargs in invalid_cases:
            with self.subTest(**kwargs):
                with self.assertRaises(TrainingDataError):
                    ArtifactRef(**kwargs)  # type: ignore[arg-type]
        with self.assertRaises(TrainingDataError):
            ArtifactRef.from_dict({"path": "a.png"})

    def test_mask_asset_validation(self) -> None:
        MaskAsset("masks/a.png", HASH_C, "", 4, 4, 0.0)
        MaskAsset("masks/a.png", HASH_C, "满蒙版", 4, 4, 1)
        for kwargs in (
            dict(path="masks/a.png", sha256=HASH_C, name=1, width=4, height=4, coverage=0.5),
            dict(path="masks/a.png", sha256=HASH_C, name="a", width=4, height=4, coverage=-0.1),
            dict(path="masks/a.png", sha256=HASH_C, name="a", width=4, height=4, coverage=1.1),
            dict(path="masks/a.png", sha256=HASH_C, name="a", width=4, height=4, coverage=float("nan")),
            dict(path="masks/a.png", sha256=HASH_C, name="a", width=4, height=4, coverage=True),
        ):
            with self.subTest(**kwargs):
                with self.assertRaises(TrainingDataError):
                    MaskAsset(**kwargs)  # type: ignore[arg-type]

    def test_feedback_validation(self) -> None:
        self.assertEqual(Feedback(rating=1, tags=["a"], notes="x").to_dict(), {"rating": 1, "tags": ["a"], "notes": "x"})
        Feedback(rating=None)
        Feedback(rating=5)
        for kwargs in (
            {"rating": 0},
            {"rating": 6},
            {"rating": True},
            {"rating": "4"},
            {"rating": 4.0},
            {"tags": "not-a-list"},
            {"tags": [1]},
            {"tags": [""]},
            {"notes": 123},
        ):
            with self.subTest(**kwargs):
                with self.assertRaises(TrainingDataError):
                    Feedback(**kwargs)  # type: ignore[arg-type]
        with self.assertRaises(TrainingDataError):
            Feedback.from_dict({"tags": "bad"})
        with self.assertRaises(TrainingDataError):
            Feedback.from_dict("bad")  # type: ignore[arg-type]

    def test_training_node_validation(self) -> None:
        self.assertEqual(TrainingNode("curves", {"master": ((0, 0), (1, 1))}).params, {"master": [[0, 0], [1, 1]]})
        for kwargs in (
            {"type": ""},
            {"type": 1},
            {"type": "exposure", "enabled": 1},
            {"type": "exposure", "params": "x"},
            {"type": "exposure", "params": {"bad": object()}},
            {"type": "exposure", "params": {"bad": float("nan")}},
            {"type": "exposure", "mask": "/abs.png"},
            {"type": "exposure", "mask": 3},
        ):
            with self.subTest(**kwargs):
                with self.assertRaises(TrainingDataError):
                    TrainingNode(**kwargs)  # type: ignore[arg-type]
        with self.assertRaises(TrainingDataError):
            TrainingNode.from_dict({"adjustment": {"type": "exposure"}})
        with self.assertRaises(TrainingDataError):
            TrainingNode.from_dict("bad")  # type: ignore[arg-type]
        node = TrainingNode.from_dict(
            {"adjustment": {"type": "saturation", "params": {"amount": 0.2}}, "enabled": False, "mask": "masks/a.png"}
        )
        self.assertEqual(node.type, "saturation")
        self.assertFalse(node.enabled)
        self.assertEqual(node.mask, "masks/a.png")

    def test_training_sample_validation(self) -> None:
        for overrides in (
            {"sample_id": ""},
            {"sample_id": "../evil"},
            {"sample_id": "a/b"},
            {"sample_id": "x" * 65},
            {"sample_id": 123},
            {"schema_version": "2.0"},
            {"split": "dev"},
            {"split": None},
            {"created_at": ""},
            {"app_version": ""},
            {"source": {"not": "artifact"}},
            {"result": None},
            {"feedback": None},
            {"analysis": {"bad": object()}},
            {"analysis": {"score": float("nan")}},
            {"analysis": [1, 2]},
        ):
            with self.subTest(**overrides):
                with self.assertRaises(TrainingDataError):
                    _valid_sample(**overrides)  # type: ignore[arg-type]

        # 节点引用不存在于 masks 列表的蒙版文件
        with self.assertRaises(TrainingDataError):
            _valid_sample(nodes=(TrainingNode("exposure", mask="masks/missing.png"),), masks=())
        # 重复的蒙版路径
        mask_asset = MaskAsset("masks/sample-1__00.png", HASH_C, "a", 16, 12, 0.5)
        with self.assertRaises(TrainingDataError):
            _valid_sample(masks=(mask_asset, mask_asset))
        with self.assertRaises(TrainingDataError):
            _valid_sample(nodes=("not-a-node",))  # type: ignore[arg-type]
        with self.assertRaises(TrainingDataError):
            _valid_sample(masks=("not-a-mask",))  # type: ignore[arg-type]
        with self.assertRaises(TrainingDataError):
            _valid_sample(nodes="bad")  # type: ignore[arg-type]

    def test_training_sample_from_dict_errors(self) -> None:
        base = _valid_sample().to_dict()
        for mutation in (
            lambda d: d.pop("source"),
            lambda d: d.pop("nodes"),
            lambda d: d.pop("masks"),
            lambda d: d.pop("feedback"),
            lambda d: d.update(nodes="bad"),
            lambda d: d.update(masks="bad"),
            lambda d: d.update(schema_version="9.9"),
            lambda d: d["source"].update(sha256="bad"),
        ):
            payload = json.loads(json.dumps(base))
            mutation(payload)
            with self.assertRaises(TrainingDataError):
                TrainingSample.from_dict(payload)
        with self.assertRaises(TrainingDataError):
            TrainingSample.from_dict("not a mapping")  # type: ignore[arg-type]

    def test_reserved_adjustment_recommender_interface(self) -> None:
        proposal = AdjustmentProposal(
            adjustment=ExposureAdjustment(0.3),
            mask=Mask(weights=np.ones((4, 4), dtype=np.float32)),
            confidence=0.8,
            reason="示例",
        )
        self.assertEqual(proposal.confidence, 0.8)
        for kwargs in (
            {"adjustment": "exposure"},
            {"adjustment": ExposureAdjustment(0.2), "mask": "mask"},
            {"adjustment": ExposureAdjustment(0.2), "confidence": -0.1},
            {"adjustment": ExposureAdjustment(0.2), "confidence": 1.1},
            {"adjustment": ExposureAdjustment(0.2), "confidence": float("nan")},
            {"adjustment": ExposureAdjustment(0.2), "reason": 3},
        ):
            with self.subTest(**kwargs):
                with self.assertRaises(AdjustmentError):
                    AdjustmentProposal(**kwargs)  # type: ignore[arg-type]

        class _StubRecommender:
            name = "stub-recommender"

            def recommend(self, image, analysis=None):
                return [AdjustmentProposal(ExposureAdjustment(0.2), confidence=0.5, reason="stub")]

        stub = _StubRecommender()
        self.assertIsInstance(stub, AdjustmentRecommender)
        self.assertEqual(len(stub.recommend(make_image(), None)), 1)


class _StubAnalysisProvider:
    def __init__(self) -> None:
        self.name = "stub-aesthetic"
        self.calls: list[tuple[int, int]] = []

    def analyze(self, image):
        self.calls.append((image.width, image.height))
        return {"aesthetic_score": 0.8, "scene": "synthetic-test"}


class TrainingDatasetTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temporary = tempfile.TemporaryDirectory()
        self.root = Path(self._temporary.name)
        self.addCleanup(self._temporary.cleanup)
        self.source = self.root / "input.png"
        save_image(make_image(), self.source)
        self.original_bytes = self.source.read_bytes()
        self.editor = Editor(load_image(self.source))
        self.exposure_id = self.editor.add_adjustment(ExposureAdjustment(0.4))
        self.mask = MaskManager.create_rectangular(16, 12, 0, 0, 8, 12, name="左侧")
        self.saturation_id = self.editor.add_adjustment(SaturationAdjustment(0.3), mask=self.mask)
        self.editor.add_adjustment(GoldenHourEffect(0.3), mask=self.mask)
        self.editor.set_enabled(self.saturation_id, False)
        self.provider = _StubAnalysisProvider()
        self.analyzer = ImageAnalyzer([self.provider])
        self.dataset_root = self.root / "dataset"
        self.dataset = TrainingDataset(self.dataset_root, analyzer=self.analyzer)

    def test_add_sample_writes_all_artifacts_and_index(self) -> None:
        history_length = len(self.editor.history_entries)
        feedback = Feedback(rating=4, tags=("warm", "sky"), notes="不错")

        sample = self.dataset.add_sample(
            self.editor, feedback=feedback, split="train", sample_id="sample-001"
        )

        self.assertEqual(sample.sample_id, "sample-001")
        self.assertEqual(sample.split, "train")
        self.assertEqual(sample.schema_version, SCHEMA_VERSION)
        self.assertEqual(sample.app_version, __version__)
        self.assertTrue(sample.created_at.endswith("+00:00"))
        self.assertEqual(sample.feedback, feedback)
        self.assertEqual(self.provider.calls, [(16, 12)], msg="应默认用配置的分析器分析原图")
        self.assertEqual(len(self.editor.history_entries), history_length, msg="记录样本不应修改编辑历史")
        self.assertEqual(self.source.read_bytes(), self.original_bytes)

        # 原图：存在源文件时按原字节复制
        self.assertEqual(sample.source.path, "originals/sample-001.png")
        self.assertEqual(sample.source.sha256, hashlib.sha256(self.original_bytes).hexdigest())
        self.assertEqual((sample.source.width, sample.source.height, sample.source.format), (16, 12, "png"))
        self.assertEqual((self.dataset_root / sample.source.path).read_bytes(), self.original_bytes)

        # 成片：无损 PNG，等于当前编辑器渲染结果（8 位量化）
        self.assertEqual(sample.result.path, "results/sample-001.png")
        result_file = self.dataset_root / sample.result.path
        self.assertTrue(result_file.is_file())
        self.assertEqual(sample.result.sha256, hashlib.sha256(result_file.read_bytes()).hexdigest())
        self.assertEqual((sample.result.width, sample.result.height, sample.result.format), (16, 12, "png"))
        rendered = load_image(result_file)
        expected = np.rint(self.editor.render().pixels * 255.0) / 255.0
        np.testing.assert_allclose(rendered.pixels, expected, atol=1e-6)

        # 蒙版：两个节点使用同一蒙版时只存一份 16 位 PNG
        self.assertEqual(len(sample.masks), 1)
        mask_asset = sample.masks[0]
        self.assertEqual(mask_asset.path, "masks/sample-001__00.png")
        self.assertEqual(mask_asset.name, "左侧")
        self.assertEqual((mask_asset.width, mask_asset.height), (16, 12))
        self.assertAlmostEqual(mask_asset.coverage, 0.5, places=6)
        mask_file = self.dataset_root / mask_asset.path
        self.assertEqual(mask_asset.sha256, hashlib.sha256(mask_file.read_bytes()).hexdigest())
        saved_mask = MaskManager.load(mask_file)
        np.testing.assert_allclose(saved_mask.weights, self.mask.weights, atol=1e-4)

        # 节点顺序、类型、参数、启停和蒙版引用
        self.assertEqual([node.type for node in sample.nodes], ["exposure", "saturation", "golden_hour"])
        self.assertEqual([node.enabled for node in sample.nodes], [True, False, True])
        self.assertIsNone(sample.nodes[0].mask)
        self.assertEqual(sample.nodes[1].mask, mask_asset.path)
        self.assertEqual(sample.nodes[2].mask, mask_asset.path)
        self.assertEqual(sample.nodes[0].params, {"exposure_ev": 0.4})
        self.assertEqual(sample.nodes[1].params, {"amount": 0.3})
        self.assertEqual(sample.nodes[2].params, {"strength": 0.3})
        self.assertEqual(self.editor.history_entries[1].nodes[0].adjustment, ExposureAdjustment(0.4))

        # 分析快照：包含提供器输出和基础统计
        assert sample.analysis is not None
        self.assertEqual(
            sample.analysis["providers"],
            [{"provider": "stub-aesthetic", "data": {"aesthetic_score": 0.8, "scene": "synthetic-test"}}],
        )
        self.assertEqual(sample.analysis["basic"]["width"], 16)
        self.assertIn("tone", sample.analysis)
        self.assertIn("histograms", sample.analysis)

        # JSONL 索引与读取
        lines = (self.dataset_root / "samples.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 1)
        self.assertEqual(json.loads(lines[0]), sample.to_dict())
        self.assertEqual(list(self.dataset.iter_samples()), [sample])
        self.assertEqual(
            sorted(path.relative_to(self.dataset_root).as_posix() for path in self.dataset_root.rglob("*") if path.is_file()),
            [
                "masks/sample-001__00.png",
                "originals/sample-001.png",
                "results/sample-001.png",
                "samples.jsonl",
            ],
        )

    def test_auto_sample_id_and_in_memory_source_fallback(self) -> None:
        first = self.dataset.add_sample(self.editor)
        self.assertRegex(first.sample_id, r"^[0-9a-f]{16}$")
        self.assertEqual(first.split, "unspecified")
        self.assertEqual(first.feedback, Feedback())
        self.assertEqual(first.source.path, f"originals/{first.sample_id}.png")

        memory_editor = Editor(make_image())
        memory_editor.add_adjustment(ExposureAdjustment(-0.2))
        second = self.dataset.add_sample(memory_editor, split="test")
        self.assertNotEqual(first.sample_id, second.sample_id)
        self.assertEqual(second.source.path, f"originals/{second.sample_id}.png")
        self.assertEqual(second.source.format, "png")
        self.assertEqual(second.masks, ())
        self.assertEqual([node.type for node in second.nodes], ["exposure"])
        # 没有源文件路径时把内存原图保存为 PNG，仍可作为自包含训练样本
        saved_original = load_image(self.dataset_root / second.source.path)
        np.testing.assert_allclose(saved_original.pixels, make_image().pixels, atol=1 / 255 + 1e-6)
        self.assertEqual(
            second.source.sha256,
            hashlib.sha256((self.dataset_root / second.source.path).read_bytes()).hexdigest(),
        )

        samples = list(self.dataset.iter_samples())
        self.assertEqual(len(samples), 2)
        self.assertEqual([item.sample_id for item in samples], [first.sample_id, second.sample_id])
        self.assertEqual((self.dataset_root / "samples.jsonl").read_text(encoding="utf-8").count("\n"), 2)

    def test_duplicate_ids_and_invalid_arguments_are_rejected(self) -> None:
        self.dataset.add_sample(self.editor, sample_id="dup")
        index_path = self.dataset_root / "samples.jsonl"
        before = index_path.read_bytes()
        result_file = self.dataset_root / "results" / "dup.png"
        result_hash = hashlib.sha256(result_file.read_bytes()).hexdigest()

        with self.assertRaises(TrainingDataError):
            self.dataset.add_sample(self.editor, sample_id="dup")
        self.assertEqual(index_path.read_bytes(), before)
        self.assertEqual(hashlib.sha256(result_file.read_bytes()).hexdigest(), result_hash)

        for bad_id in ("", "../evil", "a/b", "中文id", "x" * 65, "-start", "has space", 123):
            with self.subTest(sample_id=bad_id):
                with self.assertRaises(TrainingDataError):
                    self.dataset.add_sample(self.editor, sample_id=bad_id)  # type: ignore[arg-type]
        self.assertEqual(index_path.read_bytes(), before)
        self.assertEqual(list(self.dataset.iter_samples())[0].sample_id, "dup")

        with self.assertRaises(TypeError):
            self.dataset.add_sample("not editor")  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            self.dataset.add_sample(self.editor, feedback={"rating": 5})  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            self.dataset.add_sample(self.editor, analysis=123)  # type: ignore[arg-type]
        with self.assertRaises(TrainingDataError):
            self.dataset.add_sample(self.editor, analysis={"bad": float("nan")})
        with self.assertRaises(TrainingDataError):
            self.dataset.add_sample(self.editor, analysis={"bad": object()})
        with self.assertRaises(TrainingDataError):
            self.dataset.add_sample(self.editor, split="dev")
        self.assertEqual(index_path.read_bytes(), before)

        # 重新打开数据集时会加载现有 id，仍拒绝重复
        reopened = TrainingDataset(self.dataset_root)
        with self.assertRaises(TrainingDataError):
            reopened.add_sample(self.editor, sample_id="dup")
        self.assertEqual(len(list(reopened.iter_samples())), 1)

    def test_explicit_analysis_snapshot_and_analyzer_override(self) -> None:
        report = analyze_image(self.editor.original, include_histograms=False)
        first = self.dataset.add_sample(self.editor, analysis=report, sample_id="with-report")
        self.assertEqual(first.analysis, report.to_dict())
        assert first.analysis is not None
        self.assertIsNone(first.analysis["histograms"])

        second = self.dataset.add_sample(
            self.editor, analysis={"custom": [1, 2, {"x": "中文"}]}, sample_id="with-mapping"
        )
        self.assertEqual(second.analysis, {"custom": [1, 2, {"x": "中文"}]})
        # 使用显式 analysis 时不应调用默认分析器
        self.assertEqual(len(self.provider.calls), 0)

        third = self.dataset.add_sample(self.editor, sample_id="auto-analyzed")
        assert third.analysis is not None
        self.assertEqual(third.analysis["providers"][0]["provider"], "stub-aesthetic")
        self.assertEqual(len(self.provider.calls), 1)

    def test_iter_samples_reports_malformed_lines(self) -> None:
        self.dataset.add_sample(self.editor, sample_id="ok-1")
        with self.dataset.samples_path.open("a", encoding="utf-8") as handle:
            handle.write("\n")
            handle.write("{not valid json}\n")
        with self.assertRaisesRegex(TrainingDataError, "第 3 行"):
            list(self.dataset.iter_samples())

        broken_root = self.root / "broken"
        broken_root.mkdir()
        (broken_root / "samples.jsonl").write_text(
            json.dumps({"schema_version": "1.0", "sample_id": "x"}) + "\n", encoding="utf-8"
        )
        with self.assertRaises(TrainingDataError):
            TrainingDataset(broken_root)

    def test_construction_validation(self) -> None:
        file_root = self.root / "not-a-directory"
        file_root.write_text("x", encoding="utf-8")
        with self.assertRaises(TrainingDataError):
            TrainingDataset(file_root)
        with self.assertRaises(TypeError):
            TrainingDataset(self.root / "d2", analyzer="not analyzer")  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
