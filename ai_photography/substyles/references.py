"""摄影师 / 平台参考库（视觉参考来源，不是预设或参数标签）。

这些条目对应第九阶段用户提供的参考方向：

* Rui Palha（黑白里斯本街头，安静孤独）；
* Dimpy Bhalotia（黑白街头、光与瞬间；Pure Street Photography 创始人）；
* Saul Leiter（彩色层次、反射与柔和色块；纪念页面与官方基金会）；
* Dario Bonetto（Urban Dissociation；清晰度不对称分配）；
* Todd Hido（Homes at Night；冷暖分离与暗部层次）；
* Lasse Erkola（日本街头夜景、青橙色调与低饱和暗调）；
* Alex Webb（高复杂度撞色与硬边分层）。

设计边界：

* 这里只保存参考来源与“看什么 / 怎么用 / 注意什么”，不下载、不转载、不
  缓存任何作品图像，也不把摄影师名字做成风格预设；
* 账号类型必须区分“本人运营 / 联合运营 / 纪念页面 / 官方基金会 / 平台”，
  避免把纪念页面误当成本人实时动态；
* 链接按用户提供与公开页面整理；Instagram 未在登录态核验，链接可能随账号
  调整而变化。公开文字来源仅作为背景，不是对作品的自动分析结论；
* 真正可用的训练约束应通过 ``ai_photography.substyles.profile`` 在本地参考集
  上测量，再由 ``calibration`` 校准；参考作品本身的版权仍归原作者 / 机构。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .errors import SubstyleError

ACCOUNT_TYPES: tuple[str, ...] = (
    "personal",
    "joint",
    "memorial",
    "foundation",
    "platform",
)
ACCOUNT_TYPE_LABELS: dict[str, str] = {
    "personal": "本人运营（个人作品流）",
    "joint": "联合运营（两位摄影师共同账号）",
    "memorial": "纪念 / 分享页面（非本人运营）",
    "foundation": "官方基金会 / 档案机构",
    "platform": "平台 / 策展账号",
}


def _require_http_url(value: str, context: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise SubstyleError(f"{context} 必须是非空 URL 字符串。")
    value = value.strip()
    if not (value.startswith("https://") or value.startswith("http://")):
        raise SubstyleError(f"{context} 必须是 http(s) URL，实际得到 {value!r}。")
    return value


def _validate_url_tuple(values: tuple[str, ...], context: str) -> tuple[str, ...]:
    if isinstance(values, (str, bytes)):
        raise SubstyleError(f"{context} 必须是 URL 序列，不能是单个字符串。")
    return tuple(_require_http_url(value, context) for value in values)


@dataclass(frozen=True)
class ReferenceEntry:
    """一个视觉参考来源（账号 / 网站 / 平台）。

    Attributes:
        id: 稳定的小写下划线 ID（供子风格与文档引用）。
        person: 摄影师 / 机构名称。
        display_name: 中文展示名。
        account_type: 账号类型，取值见 :data:`ACCOUNT_TYPES`。
        instagram_url: Instagram 链接；没有则为 None。
        website_urls: 个人网站 / 官方档案 / 平台站点。
        focus: 这个来源主要看什么。
        use_for: 适合的用途（如“视觉样本收集”“操作逻辑观察”）。
        cautions: 使用注意（是否本人运营、版权、是否需要登录等）。
        context_urls: 公开的背景 / 访谈 / 项目介绍链接（非作品下载源）。
        notes: 补充说明。
    """

    id: str
    person: str
    display_name: str
    account_type: str
    instagram_url: str | None
    website_urls: tuple[str, ...]
    focus: str
    use_for: tuple[str, ...]
    cautions: tuple[str, ...]
    context_urls: tuple[str, ...] = ()
    notes: str = ""

    def __post_init__(self) -> None:
        if (
            not isinstance(self.id, str)
            or not self.id
            or not all(ch.islower() or ch.isdigit() or ch == "_" for ch in self.id)
            or not self.id[0].isalpha()
        ):
            raise SubstyleError(
                "ReferenceEntry.id 必须以小写字母开头，只能包含小写字母、数字和下划线。"
            )
        for name in ("person", "display_name", "focus"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise SubstyleError(f"ReferenceEntry.{name} 必须是非空字符串。")
        if self.account_type not in ACCOUNT_TYPES:
            raise SubstyleError(
                f"ReferenceEntry.account_type 必须是 {ACCOUNT_TYPES!r} 之一，"
                f"实际得到 {self.account_type!r}。"
            )
        if self.instagram_url is not None:
            object.__setattr__(
                self,
                "instagram_url",
                _require_http_url(self.instagram_url, "ReferenceEntry.instagram_url"),
            )
        for name in ("website_urls", "context_urls"):
            value = getattr(self, name)
            if not isinstance(value, tuple):
                raise SubstyleError(f"ReferenceEntry.{name} 必须是 tuple。")
            object.__setattr__(self, name, _validate_url_tuple(value, f"ReferenceEntry.{name}"))
        for name in ("use_for", "cautions"):
            value = getattr(self, name)
            if not isinstance(value, tuple):
                raise SubstyleError(f"ReferenceEntry.{name} 必须是 tuple。")
            if any(not isinstance(item, str) or not item.strip() for item in value):
                raise SubstyleError(f"ReferenceEntry.{name} 的每一项都必须是非空字符串。")
        if not isinstance(self.notes, str):
            raise SubstyleError("ReferenceEntry.notes 必须是字符串。")

    def to_dict(self) -> dict[str, Any]:
        """转换为可严格 JSON 序列化的字典。"""
        return {
            "id": self.id,
            "person": self.person,
            "display_name": self.display_name,
            "account_type": self.account_type,
            "account_type_label": ACCOUNT_TYPE_LABELS[self.account_type],
            "instagram_url": self.instagram_url,
            "website_urls": list(self.website_urls),
            "focus": self.focus,
            "use_for": list(self.use_for),
            "cautions": list(self.cautions),
            "context_urls": list(self.context_urls),
            "notes": self.notes,
        }


_REFERENCES: tuple[ReferenceEntry, ...] = (
    ReferenceEntry(
        id="dimpy_bhalotia",
        person="Dimpy Bhalotia",
        display_name="Dimpy Bhalotia（黑白街头 · 光与瞬间）",
        account_type="personal",
        instagram_url="https://www.instagram.com/dimpy.bhalotia/",
        website_urls=("https://www.purestreetphotography.com/",),
        focus=(
            "黑白街头中的强光、硬边、几何与瞬间动作；人物常以剪影 / 小比例出现，"
            "亮部有空气感。Pure Street Photography 由她参与创立，平台可作为街头摄影"
            "策展与风格一致性的补充观察来源。"
        ),
        use_for=(
            "观察同一摄影师长期作品中的光感 / 反差 / 几何是否稳定；",
            "收集非生成式的黑白街头视觉样本（本地、个人研究用）；",
            "为 mono_light_street 子风格提供“光区形状、亮部余量与硬边”假设。",
        ),
        cautions=(
            "个人作品流；商业转载与作品使用需遵守其版权与平台条款；",
            "Instagram 需登录且内容可能变化，本项目不抓取、不转载作品；",
            "Pure Street Photography 是平台账号，不是她本人的作品流，需分开观察。",
        ),
        context_urls=(
            "https://amateurphotographer.com/latest/photo-news/three-leading-street-photographers-share-their-best-shots-how-they-took-them-and-why/",
            "https://www.purestreetphotography.com/about",
        ),
    ),
    ReferenceEntry(
        id="pure_street_photography",
        person="Dimpy Bhalotia / Kamal Kumaar Rao（创立者）",
        display_name="Pure Street Photography（街头摄影平台）",
        account_type="platform",
        instagram_url="https://www.instagram.com/pure.street.photography/",
        website_urls=(
            "https://www.purestreetphotography.com/",
            "https://www.purestreetphotography.com/about",
        ),
        focus=(
            "街头摄影策展、奖项与社群；可作为观察“黑白 / 彩色街头、光线与瞬间”"
            "在大量不同摄影师作品中如何稳定出现的补充来源，而非单一作者的风格。"
        ),
        use_for=(
            "扩展参考样本的多样性，判断某些操作逻辑是否是街头摄影的共性；",
            "为 mono_light_street / mono_quiet 的边界与常见反例提供对照。",
        ),
        cautions=(
            "平台 / 策展账号，非单一摄影师；不同作品风格差异大；",
            "不要把平台合集当成某一个子风格的训练集；需按作者 / 场景分组后再看稳定性。",
        ),
        context_urls=("https://www.purestreetphotography.com/",),
    ),
    ReferenceEntry(
        id="rui_palha",
        person="Rui Palha",
        display_name="Rui Palha（黑白里斯本 · 安静孤独）",
        account_type="personal",
        instagram_url="https://www.instagram.com/rui_palha/",
        website_urls=("https://www.ruipalha.com/",),
        focus=(
            "黑白里斯本街头，以几何、光影与人的小比例 / 剪影构成安静、孤独的街头"
            "瞬间；人物常在空旷或强反差的空间里出现。"
        ),
        use_for=(
            "观察“安静孤独”子风格中的暗部层次、负空间与亮部面积；",
            "为 mono_quiet 提供暗部过渡、清晰度分配与高光克制的假设；",
            "检查同一作者在街景 / 人物 / 阴影场景下的风格一致性。",
        ),
        cautions=(
            "个人作品流（粉丝量不大但作品集中）；作品版权归作者；",
            "风格描述基于公开资料与用户方向，具体数值必须由本地参考集校准；",
            "不要仅凭“黑白 + 高反差”就把它等同于安静孤独，需观察暗部与留白关系。",
        ),
        context_urls=(
            "https://photo-monster.ru/lessons/read/rui-palha-geometriya-i-ulichnaya-fotografiya.html",
            "https://www.akkasee.com/photographer-intro/1395/32448/",
        ),
    ),
    ReferenceEntry(
        id="saul_leiter_instagram",
        person="Saul Leiter（纪念 / 分享页面）",
        display_name="Saul Leiter · 纪念 / 分享页面",
        account_type="memorial",
        instagram_url="https://www.instagram.com/saulleiterpage/",
        website_urls=("https://www.saulleiterfoundation.org/",),
        focus=(
            "持续分享 Saul Leiter 的彩色与黑白作品，适合作为“彩色层次与反射”"
            "的视觉档案来观察；不是本人实时创作动态。"
        ),
        use_for=(
            "收集彩色反射、玻璃、雨雪、前景遮挡与柔和色块的视觉样本；",
            "观察同一作品在彩色与黑白之间的取舍，避免把 Leiter 简化成“低饱和”。",
        ),
        cautions=(
            "纪念 / 分享页面，非 Leiter 本人在世时运营，也非官方基金会账号；",
            "内容由第三方整理，版权归原作者 / 基金会；仅作观看与研究，不下载 / 不转载；",
            "需要更权威的作品信息时优先查官方基金会。",
        ),
        context_urls=("https://www.saulleiterfoundation.org/",),
        notes="用户说明：该账号是纪念性质的，不代表本人实时创作动态；适合收集视觉样本。",
    ),
    ReferenceEntry(
        id="saul_leiter_foundation",
        person="Saul Leiter Foundation",
        display_name="Saul Leiter Foundation（官方基金会）",
        account_type="foundation",
        instagram_url=None,
        website_urls=(
            "https://www.saulleiterfoundation.org/",
            "https://www.saulleiterfoundation.org/color",
            "https://www.saulleiterfoundation.org/black-and-white",
        ),
        focus=(
            "官方作品档案：彩色与黑白分区、绘画、 painted photos、展览与出版物；"
            "适合作为权威的视觉档案与“彩色层次与反射”研究入口。"
        ),
        use_for=(
            "核对作品归属、年代与彩色 / 黑白分区；",
            "观察反射、层叠色块、柔焦 / 前景遮挡与中低彩度色彩关系；",
            "为 color_reflective_layers 提供操作逻辑假设与反例。",
        ),
        cautions=(
            "官方档案，但作品仍受版权与授权限制；不批量下载 / 不用于再分发；",
            "不得把具体构图 / 反射效果当作模板复制；算法只能强化已有色彩与层次；",
            "“Leiter 风格”不是单一滤镜，柔和、低彩、反射与色块关系需要分开校准。",
        ),
        context_urls=(
            "https://www.saulleiterfoundation.org/color",
            "https://www.saulleiterfoundation.org/black-and-white",
        ),
    ),
    ReferenceEntry(
        id="dario_bonetto",
        person="Dario Bonetto",
        display_name="Dario Bonetto（Urban Dissociation · 清晰度不对称）",
        account_type="personal",
        instagram_url="https://www.instagram.com/dario_bonetto_clickalps_photo/",
        website_urls=("https://www.all-about-photo.com/photographer/2200/dario-bonetto",),
        focus=(
            "Urban Dissociation 系列：黑白城市街头，聚焦“永久连接中的孤独”；"
            "公开介绍指出反射与屏幕光往往比人物本身更清晰——清晰度不是均匀分布，"
            "而是被有选择地分配给承载情绪的动机。"
        ),
        use_for=(
            "为 clarity_asymmetry 定义“清晰度分配”的操作逻辑与度量；",
            "观察同一画面里高清晰区（屏幕 / 反射 / 光斑 / 人物）与低清晰区的面积、"
            "边缘与暗部关系；",
            "提醒不要把“主体锐、背景糊”的假景深当成该系列的全部。",
        ),
        cautions=(
            "个人作品流；项目文字来自 All About Photo / Edge of Humanity 等公开介绍；",
            "本项目未下载 / 分析具体作品；清晰度不对称的具体数值需用本地参考集校准；",
            "该子风格需要“应更清晰区域”的蒙版；ClarityEffect 原语已实现，但子风格"
            "配方与真实参考集校准仍未实现，仍为 constraints_only，不能用全局清晰度"
            "冒充该配方，也不能伪造背景虚化 / 重绘。",
        ),
        context_urls=(
            "https://www.all-about-photo.com/all-about-photo-contest/230/photographer-of-the-week-29-2026",
            "https://edgeofhumanity.com/portfolio/edge-of-humanity-magazine-features-dario-bonetto-urban-dissociation/",
        ),
    ),
    ReferenceEntry(
        id="todd_hido",
        person="Todd Hido",
        display_name="Todd Hido（Homes at Night · 冷暖分离与暗部层次）",
        account_type="personal",
        instagram_url="https://www.instagram.com/toddhido_/",
        website_urls=(
            "http://www.toddhido.com/",
            "http://www.toddhido.com/homes",
            "http://www.toddhido.com/interiors",
            "http://www.toddhido.com/landscapes",
        ),
        focus=(
            "Homes at Night / Interiors / Landscapes：夜间郊区住宅，室外大面积深色与"
            "冷调环境，窗内少量暖光成为情绪焦点；画面同时保留深色纹理与丰厚的暗部"
            "色彩（而非单纯压黑）。"
        ),
        use_for=(
            "为 night_cold_warm 定义“暖色面积小但亮、冷色面积大而暗”的冷暖面积逻辑；",
            "观察暗部纹理、窗光高光余量与冷暖分离如何共存；",
            "为 night_cold_warm 的 shadow_transition / clarity_allocation 提供假设。",
        ),
        cautions=(
            "个人作品流 + 个人网站；作品版权归作者；",
            "Hido 的暖窗光来自现场已有光源（公开评论指出未额外布光）；本项目不得"
            "凭空添加光源或替换窗户，只能强化已有光影；",
            "“夜景”不是统一加蓝 / 加橙；不同作品冷暖比例受场景影响，需分层校准。",
        ),
        context_urls=(
            "https://huxleyparlour.com/critical-texts/todd-hidos-homes-at-night/",
            "http://www.toddhido.com/homes",
        ),
    ),
    ReferenceEntry(
        id="lasse_erkola",
        person="Lasse Erkola",
        display_name="Lasse Erkola（日本街头夜景 · 青橙低饱和暗调）",
        account_type="personal",
        instagram_url="https://www.instagram.com/laserkola/",
        website_urls=(),
        focus=(
            "日本街头夜景、电车、便利店、雨夜与灯箱：整体低饱和、偏暗，青蓝阴影"
            "与橙黄灯光形成辨识度；湿地面 / 雨雾 / 反光提供层次，而不是高彩度撞色。"
        ),
        use_for=(
            "为 night_cyan_orange 定义低饱和暗调、青橙面积关系与高光层次；",
            "观察已有灯光 / 反射 / 雨雾如何被保留与强化；",
            "区分“青橙调色”与“高饱和撞色”——前者依赖暗部与低彩关系。",
        ),
        cautions=(
            "主要发布平台为 Instagram；本项目不抓取作品，具体样本需用户在本地收集；",
            "“青橙”不是把全图染成青蓝 + 橙黄；需保留中性 / 其他颜色与自然光源；",
            "雨夜反光、雾与霓虹是拍摄现场内容；算法不能生成雨 / 雾 / 霓虹，"
            "只能调整已有光色与氛围。",
        ),
        context_urls=(
            "https://mp.weixin.qq.com/s/1SQvy5U5YqiZBpojQGKdlg",
        ),
    ),
    ReferenceEntry(
        id="alex_webb",
        person="Alex Webb / Rebecca Norris Webb",
        display_name="Alex Webb & Rebecca Norris Webb（复杂彩色街头）",
        account_type="joint",
        instagram_url="https://www.instagram.com/webb_norriswebb/",
        website_urls=("https://webbnorriswebb.co/",),
        focus=(
            "复杂彩色街头：多色相、高彩度色块与多层空间同时出现；边界硬、明暗"
            "层次复杂，深阴影中仍保有色彩；账号由 Alex Webb 与 Rebecca Norris Webb"
            "共同运营，包含展览与出版信息。"
        ),
        use_for=(
            "为 complex_color_layers 定义高色相多样性、色块与硬边分层的操作假设；",
            "观察深阴影保色、高光降彩、复杂冷暖共存；",
            "区分“高饱和土味”与有结构的多色层次。",
        ),
        cautions=(
            "联合账号，内容包含两位摄影师与展览 / 出版信息，不全是 Alex Webb 街头作品；",
            "复杂撞色与硬边分层很大程度来自现场构图与光线；调色不能生成遮挡或色块；",
            "参考的“高彩”不等于全图加饱和；需结合 hue entropy、chroma 与暗部表现校准。",
        ),
        context_urls=(
            "https://www.chinaphoto.net.cn/html/industry/2014052949537.html",
            "https://webbnorriswebb.co/",
        ),
    ),
)

_REFERENCES_BY_ID: dict[str, ReferenceEntry] = {entry.id: entry for entry in _REFERENCES}
if len(_REFERENCES_BY_ID) != len(_REFERENCES):  # pragma: no cover - 开发期保护
    raise SubstyleError("参考库 ID 重复。")


def list_references() -> tuple[ReferenceEntry, ...]:
    """按展示顺序返回全部视觉参考来源。"""
    return _REFERENCES


def get_reference(reference_id: str) -> ReferenceEntry:
    """按 ID 获取一个参考来源。

    Raises:
        SubstyleError: ID 未知或不是字符串。
    """
    if not isinstance(reference_id, str):
        raise SubstyleError("reference_id 必须是字符串。")
    entry = _REFERENCES_BY_ID.get(reference_id.strip())
    if entry is None:
        raise SubstyleError(
            f"未知的参考来源 {reference_id!r}；可用：{', '.join(_REFERENCES_BY_ID)}。"
        )
    return entry


def reference_names() -> tuple[str, ...]:
    """全部参考来源 ID（按展示顺序）。"""
    return tuple(entry.id for entry in _REFERENCES)


__all__ = [
    "ACCOUNT_TYPES",
    "ACCOUNT_TYPE_LABELS",
    "ReferenceEntry",
    "get_reference",
    "list_references",
    "reference_names",
]
