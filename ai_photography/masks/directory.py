"""外部蒙版目录提供器：把训练好的分割模型输出接入自动蒙版规划。

用途：你在 Jetson / 其他机器上训练或运行天空、植被、建筑、前景等分割模型后，
把每张照片的蒙版保存为位图（推荐 16 位 PNG / TIFF；灰度图按亮度作为权重），放到
一个目录，例如::

    masks/
      sky.png
      plant.png
      foreground.png
      building.png

然后在自动规划时传入::

    provider = DirectoryMaskProvider("masks")
    plan = auto_plan(image, provider=provider)

``AutoMaskPlanner`` 会优先使用这里的外部蒙版；缺失的类别可按配置回退到启发式
（天空 / 植被 / 前景）或跳过（建筑 / 人物等无启发式的类别）。本模块不执行模型、
不下载权重、不修改原图；只把磁盘上的权重图读成 :class:`Mask`。

安全与校验：

* 蒙版尺寸必须与原图一致，否则抛 :class:`MaskDimensionError`；
* 仅接受蒙版文件；找不到文件时抛 :class:`MaskError`；
* 蒙版只是权重，最终仍经 Editor 的守卫、历史、审计与训练样本；
* 不读取模型输出以外的任何可执行内容，不执行文件中的内容。
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from ..core.image import ImageData
from .base import Mask, MaskDimensionError, MaskError
from .mask_manager import MaskManager
from .providers import MaskSubject

# 默认文件名（不带后缀）；会依次尝试以下后缀
_DEFAULT_BASE_NAMES: dict[MaskSubject, str] = {
    MaskSubject.SKY: "sky",
    MaskSubject.PLANT: "plant",
    MaskSubject.FOREGROUND: "foreground",
    MaskSubject.BUILDING: "building",
    MaskSubject.PERSON: "person",
    MaskSubject.BACKGROUND: "background",
    MaskSubject.SUBJECT: "subject",
    MaskSubject.DEFINED_REGION: "defined_region",
}
_SUPPORTED_SUFFIXES: tuple[str, ...] = (
    ".png",
    ".tif",
    ".tiff",
    ".webp",
    ".jpg",
    ".jpeg",
    ".bmp",
)


def _normalize_subject(key: MaskSubject | str) -> MaskSubject:
    if isinstance(key, MaskSubject):
        return key
    if isinstance(key, str):
        try:
            return MaskSubject[key.strip().upper()]
        except KeyError as exc:
            raise MaskError(f"未知的蒙版主体名称：{key!r}。") from exc
    raise TypeError("files 的键必须是 MaskSubject 或主体名称字符串。")


class DirectoryMaskProvider:
    """从目录读取外部模型 / 手工生成的蒙版，实现 ``MaskProvider`` 协议。

    Args:
        directory: 存放蒙版文件的目录（必须存在）。
        files: 可选映射，覆盖默认文件名。键为 ``MaskSubject`` 或主体名称（如
            ``"sky"``），值为目录内文件名（可带后缀，如 ``"my_sky_mask.png"``）
            或相对路径；省略时使用 ``sky.png`` / ``plant.png`` /
            ``foreground.png`` / ``building.png`` 等默认名，并自动尝试常见图像
            后缀。

    Attributes:
        name: 提供器名称（自动规划记录为 ``provider:directory``）。

    Raises:
        MaskError: 目录不存在或不是目录，或自定义文件名映射非法。
    """

    name = "directory"

    def __init__(
        self,
        directory: str | Path,
        *,
        files: Mapping[MaskSubject | str, str] | None = None,
    ) -> None:
        self.directory = Path(directory)
        if not self.directory.exists():
            raise MaskError(f"外部蒙版目录不存在：{self.directory}")
        if not self.directory.is_dir():
            raise MaskError(f"外部蒙版路径不是目录：{self.directory}")
        mapping = dict(_DEFAULT_BASE_NAMES)
        if files is not None:
            if not isinstance(files, Mapping):
                raise TypeError("files 必须是映射或 None。")
            for key, value in files.items():
                subject = _normalize_subject(key)
                if not isinstance(value, str) or not value.strip():
                    raise MaskError("files 的文件名必须是非空字符串。")
                mapping[subject] = value.strip()
        self._files: dict[MaskSubject, str] = mapping

    def _resolve_path(self, subject: MaskSubject) -> Path:
        base = self._files.get(subject)
        if base is None:
            raise MaskError(f"没有为 {subject.name} 配置蒙版文件名。")
        candidate = Path(base)
        if not candidate.is_absolute():
            candidate = self.directory / candidate
        if candidate.suffix:
            candidates = [candidate]
        else:
            candidates = [candidate.with_name(candidate.name + suffix) for suffix in _SUPPORTED_SUFFIXES]
        for path in candidates:
            if path.is_file():
                return path
        tried = ", ".join(path.name for path in candidates)
        raise MaskError(
            f"找不到 {subject.name} 的外部蒙版文件（尝试：{tried}）；"
            f"目录：{self.directory}。"
        )

    def predict(self, image: ImageData, subject: MaskSubject) -> Mask:
        """读取并校验指定主体的外部蒙版。

        Args:
            image: 只读输入图像，用于校验蒙版尺寸。
            subject: 请求的主体类别。

        Returns:
            与图像等宽高的 :class:`Mask`（权重取自磁盘图像；灰度图按亮度）。

        Raises:
            TypeError: 输入类型错误。
            MaskError: 找不到蒙版、读取失败或类别未配置。
            MaskDimensionError: 蒙版尺寸与图像不一致。
        """
        if not isinstance(image, ImageData):
            raise TypeError("image 必须是 ImageData。")
        if not isinstance(subject, MaskSubject):
            raise TypeError("subject 必须是 MaskSubject。")
        path = self._resolve_path(subject)
        try:
            loaded = MaskManager.load(path)
        except MaskError as exc:
            raise MaskError(f"读取外部蒙版失败（{path}）：{exc}") from exc
        if loaded.width != image.width or loaded.height != image.height:
            raise MaskDimensionError(
                f"外部蒙版尺寸 {loaded.width}×{loaded.height} 与原图 "
                f"{image.width}×{image.height} 不一致：{path}"
            )
        return Mask(loaded.weights, name=f"external_{subject.name.lower()}")


__all__ = ["DirectoryMaskProvider"]
