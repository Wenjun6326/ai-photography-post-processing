"""Agent 工具中的工程持久化与训练数据记录部分。

这些工具只有在 :class:`~ai_photography.agent.toolbox.AgentToolbox` 配置了对应的
``ProjectManager`` / ``TrainingDataset`` 时才会注册：

* 工程：列表 / 创建 / 保存 / 导出并记录 / 导出列表 / 删除（删除需显式确认）；
* 训练数据：``record_training_sample`` 只把当前编辑与反馈记录为训练样本，
  **不做训练、不做审美学习**；训练由使用者自行实施。

导出与删除会写 / 删外部文件，因此标记 ``requires_confirmation=True``；工程创建 /
保存 / 训练样本记录为追加或更新工程数据，不要求确认（但会在结果中明确返回写入位置）。
"""

from __future__ import annotations

from typing import Any

from ..core.editor import Editor
from ..storage.project_manager import ProjectManager
from ..training.dataset import TrainingDataset
from ..training.schema import Feedback
from .registry import ToolRegistry

_EMPTY_PARAMETERS: dict[str, Any] = {
    "type": "object",
    "properties": {},
    "additionalProperties": False,
}
_PROJECT_ID_SCHEMA: dict[str, Any] = {
    "type": "string",
    "minLength": 1,
    "description": "工程 id（形如 prj_...）；来自 create_project 或 list_projects",
}
_PROJECT_ID_ARGUMENTS: dict[str, Any] = {
    "type": "object",
    "properties": {"project_id": _PROJECT_ID_SCHEMA},
    "required": ["project_id"],
    "additionalProperties": False,
}


def register_project_tools(
    registry: ToolRegistry, editor: Editor, manager: ProjectManager
) -> None:
    """注册工程相关工具（绑定到 ``manager`` 与当前 ``editor``）。"""

    def list_projects() -> dict[str, Any]:
        projects = [project.to_dict() for project in manager.list_projects()]
        return {"count": len(projects), "projects": projects}

    registry.register_tool(
        "list_projects",
        "列出当前工程存储中的全部工程（最近更新在前），包含 id、名称、原图来源、历史长度与导出次数。只读。",
        _EMPTY_PARAMETERS,
        list_projects,
        read_only=True,
        category="project",
    )

    def create_project(name: str) -> dict[str, Any]:
        return manager.create_project(name, editor).to_dict()

    registry.register_tool(
        "create_project",
        "把当前编辑器状态（原图副本、节点、完整历史、蒙版、审计）保存为一个新的 SQLite 工程。"
        "返回工程信息（含 project_id）；之后可用 project_id 调用 save_project / export_project。",
        {
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 200,
                    "description": "工程名称（去除首尾空白后不能为空）",
                }
            },
            "required": ["name"],
            "additionalProperties": False,
        },
        create_project,
        read_only=False,
        category="project",
    )

    def save_project(project_id: str) -> dict[str, Any]:
        return manager.save_editor(project_id, editor).to_dict()

    registry.register_tool(
        "save_project",
        "把当前编辑器状态（节点、完整撤销/重做历史、蒙版、审计）保存进已有工程。"
        "要求编辑器原图与工程原图是同一张；返回更新后的工程信息。",
        _PROJECT_ID_ARGUMENTS,
        save_project,
        read_only=False,
        category="project",
    )

    def export_project(
        project_id: str, output_path: str, quality: int = 95, save_state: bool = True
    ) -> dict[str, Any]:
        record = manager.export_project(
            project_id, editor, output_path, quality=quality, save_state=save_state
        )
        return {
            "export": record.to_dict(),
            "project": manager.get_project(project_id).to_dict(),
        }

    registry.register_tool(
        "export_project",
        "从工程导出成片并把导出结果记录进 SQLite（路径、SHA-256、尺寸、质量、时间）。"
        "有写文件副作用，必须由宿主显式 confirmed=True 才执行；默认先保存当前编辑状态。",
        {
            "type": "object",
            "properties": {
                "project_id": _PROJECT_ID_SCHEMA,
                "output_path": {
                    "type": "string",
                    "minLength": 1,
                    "description": "成片输出路径（不能覆盖工程原图 / 原始源文件）",
                },
                "quality": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 100,
                    "default": 95,
                    "description": "JPEG / WebP 质量 1-100，默认 95",
                },
                "save_state": {
                    "type": "boolean",
                    "default": True,
                    "description": "导出前是否保存当前工程状态，默认 true",
                },
            },
            "required": ["project_id", "output_path"],
            "additionalProperties": False,
        },
        export_project,
        read_only=False,
        requires_confirmation=True,
        category="project",
    )

    def list_exports(project_id: str) -> dict[str, Any]:
        records = [record.to_dict() for record in manager.list_exports(project_id)]
        return {"project_id": project_id, "count": len(records), "exports": records}

    registry.register_tool(
        "list_exports",
        "列出工程的成片导出记录（按导出顺序），包含输出路径、SHA-256、尺寸、质量与时间。只读。",
        _PROJECT_ID_ARGUMENTS,
        list_exports,
        read_only=True,
        category="project",
    )

    def delete_project(project_id: str, delete_files: bool = True) -> dict[str, Any]:
        manager.delete_project(project_id, delete_files=delete_files)
        return {"deleted": project_id, "delete_files": delete_files}

    registry.register_tool(
        "delete_project",
        "删除工程记录；delete_files=True（默认）时同时删除工程目录（原图副本与蒙版），不可恢复。"
        "用户导出的成片与训练数据集文件不会被删除。破坏性操作，必须显式 confirmed=True。",
        {
            "type": "object",
            "properties": {
                "project_id": _PROJECT_ID_SCHEMA,
                "delete_files": {
                    "type": "boolean",
                    "default": True,
                    "description": "是否同时删除工程工作目录，默认 true",
                },
            },
            "required": ["project_id"],
            "additionalProperties": False,
        },
        delete_project,
        read_only=False,
        requires_confirmation=True,
        category="project",
    )


def register_training_tools(
    registry: ToolRegistry, editor: Editor, dataset: TrainingDataset
) -> None:
    """注册训练样本记录工具（只记录数据，不训练模型、不做审美学习）。"""

    def record_training_sample(
        rating: int | None = None,
        tags: list[str] | None = None,
        notes: str = "",
        split: str = "unspecified",
        sample_id: str | None = None,
        substyle_id: str | None = None,
        include_style_profile: bool = False,
        comparison_group_id: str | None = None,
        candidate_rank: int | None = None,
    ) -> dict[str, Any]:
        feedback = Feedback(
            rating=rating,
            tags=tuple(tags) if tags is not None else (),
            notes=notes,
        )
        sample = dataset.add_sample(
            editor,
            feedback=feedback,
            split=split,
            sample_id=sample_id,
            substyle_id=substyle_id,
            include_style_profile=include_style_profile,
            comparison_group_id=comparison_group_id,
            candidate_rank=candidate_rank,
        )
        return {
            "schema_version": sample.schema_version,
            "sample_id": sample.sample_id,
            "split": sample.split,
            "substyle_id": sample.substyle_id,
            "comparison_group_id": sample.comparison_group_id,
            "candidate_rank": sample.candidate_rank,
            "has_style_profile": sample.style_profile is not None,
            "created_at": sample.created_at,
            "app_version": sample.app_version,
            "source": sample.source.to_dict(),
            "result": sample.result.to_dict(),
            "masks": [mask.to_dict() for mask in sample.masks],
            "node_count": len(sample.nodes),
            "node_types": [node.type for node in sample.nodes],
            "mask_count": len(sample.masks),
            "feedback": sample.feedback.to_dict(),
            "dataset_index": str(dataset.samples_path),
            "note": "只记录训练数据；训练脚本、模型与训练由使用者自行实施。",
        }

    registry.register_tool(
        "record_training_sample",
        "把当前编辑状态（原图、成片、节点、蒙版、分析快照）与可选反馈记录为一个训练样本"
        "（JSONL + 文件目录）。只记录数据，不做训练或审美学习；训练由使用者自行实施。"
        "可选反馈：rating 1-5、tags 标签、notes 备注、split 划分；sample_id 省略时自动生成。",
        {
            "type": "object",
            "properties": {
                "rating": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 5,
                    "description": "可选人工评分 1-5；省略表示未评分",
                },
                "tags": {
                    "type": "array",
                    "description": "可选反馈标签",
                    "items": {"type": "string", "minLength": 1, "maxLength": 64},
                    "maxItems": 20,
                    "default": [],
                },
                "notes": {
                    "type": "string",
                    "maxLength": 2000,
                    "default": "",
                    "description": "可选文字备注",
                },
                "split": {
                    "type": "string",
                    "enum": ["unspecified", "train", "validation", "test"],
                    "default": "unspecified",
                    "description": "数据集划分，默认 unspecified",
                },
                "sample_id": {
                    "type": "string",
                    "pattern": "^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$",
                    "description": "可选样本 id（字母数字开头，允许字母/数字/._-，长度 1-64）；省略自动生成",
                },
                "substyle_id": {
                    "type": "string",
                    "minLength": 1,
                    "description": "可选关联子风格 ID（Schema 1.1）",
                },
                "include_style_profile": {
                    "type": "boolean",
                    "default": False,
                    "description": "是否随样本记录成片的 52 项 StyleProfile 特征（Schema 1.1）",
                },
                "comparison_group_id": {
                    "type": "string",
                    "pattern": "^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$",
                    "description": "可选成对对比组 ID，用于关联同一原图的多个候选方案",
                },
                "candidate_rank": {
                    "type": "integer",
                    "minimum": 1,
                    "description": "可选候选排名（从 1 开始，1 为最佳）",
                },
            },
            "additionalProperties": False,
        },
        record_training_sample,
        read_only=False,
        category="training",
    )


__all__ = ["register_project_tools", "register_training_tools"]
