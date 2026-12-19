# 参考驱动的子风格、操作逻辑与训练约束（第九阶段）

> 本文档记录第九阶段的设计、参考库、可测指标、校准方法和边界。
> 关联文件：[`NEXT_STEPS.md`](../NEXT_STEPS.md)、[`HANDOFF.md`](../HANDOFF.md)、[`PROGRESS.md`](../PROGRESS.md)、
> [`CLAUDE.md`](../CLAUDE.md)、`ai_photography/substyles/`、`examples/substyle_workflow.py`。
>
> 当前版本：`0.10.0`；当前工作区测试：**414 个全部通过**（本阶段新增 15 个；
> 另有 Stage 10 原语测试与 Stage 11 Studio 功能 / 安全测试；Stage 10 / Stage 11
> 均在工作区完成、尚未提交；Studio 详见 [`docs/studio.md`](studio.md)）。
> 第九阶段本身**没有**新增风格预设、图像效果或训练代码；`looks/` 仍为 8 个预设。
> Stage 10 已新增 `ClarityEffect`（清晰度 / 局部微对比）与 `SplitToneEffect`
> （冷暖分离）两个非生成式原语，但本层 7 个子风格仍全部为 `constraints_only`，
> 没有执行配方 / 子风格预设；原语文档见 [`docs/primitives.md`](primitives.md)。

## 1. 为什么做这一层

用户提供了一批摄影师 / 平台参考（Rui Palha、Dimpy Bhalotia、Saul Leiter、
Dario Bonetto、Todd Hido、Lasse Erkola、Alex Webb / Rebecca Norris Webb），并明确
指出：

> 这些账号更适合作为“视觉参考库”，而非“参数标签源”。你在训练算法时真正需要的，
> 仍然是从这些作品中提取出的操作逻辑（暗部过渡策略、清晰度分配方式、冷暖面积
> 比例）。社交媒体账号的价值在于：你可以快速浏览大量同风格作品，判断某种
> “层次丰富”的效果在不同场景下是否稳定出现，从而决定是否将其纳入某个子风格 ID
> 的训练约束。

因此第九阶段**没有**做“Rui Palha 风格”之类的预设，也没有把参考作品的参数抄进
代码或训练模型；它先做三件可验证的事：

1. 把参考来源整理成**参考库**：区分本人运营、联合账号、纪念页面、官方基金会与
   平台，记录看什么、怎么用、注意什么；
2. 把参考方向落成 **7 个运营意义上的子风格 ID** 及四类**操作逻辑假设**：暗部过渡
   策略、清晰度分配方式、冷暖面积比例、色彩层次 / 硬边 / 反射；
3. 提供**可解释的度量 + 本地参考集校准 + 候选检查**：在用户自己收集的参考图上
   计算描述统计，得到观测包络（calibration JSON），再检查候选成片；明确区分
   通过 / 未通过 / 部分评估 / 无法判断，不把“参考集里出现过”说成“审美正确”。

### 1.1 与“训练”的关系

本仓库仍**不训练模型、不提供权重、不写训练循环**。本阶段提供的是训练前的
**参考集度量与约束工件**：

- 校准 JSON（`substyle-calibration/1`）可以被外部训练 / 数据筛选脚本读取；
- 它描述的是参考集的描述统计，不是分类器，也不是损失函数；是否将其用作样本
  筛选、数据配比、辅助损失或人工审阅门槛，由使用者决定；
- `TrainingSample` 的 `schema_version` 仍为 `1.0`，本阶段**没有改 schema**；
  需要给训练样本打子风格标签时，可沿用 `Feedback.tags`（例如
  `substyle:mono_quiet`）或外部 manifest，并在你的训练脚本里解析；如需把
  `substyle_id` 变成 `TrainingSample` 的一等字段，需要单独立项、升级 schema 并
  保持向后兼容；
- **不要**把“通过检查”自动当作训练样本的 ground truth；参考图集和约束都是
  人工选择的结果，必须先看稳定性、场景覆盖和失败案例。

### 1.2 本阶段明确没有做的

- 没有新增 `mono` / 摄影师风格预设；第九阶段本身没有新增 `clarity` / split-tone
  效果（Stage 10 后来单独实现了 `ClarityEffect` 与 `SplitToneEffect` 两个非生成式
  原语，但不等于子风格配方），也没有自动套用子风格的配方；7 个子风格仍全部为
  `constraints_only`；
- 没有下载、抓取、转载任何 Instagram 或网站作品图像；参考图集由使用者自行在
  本地收集；校准文件不记录图片路径或像素；
- 没有 LLM、Agent 工具或自动审美评分；没有改变 `ContentGuard`、`Editor`、
  `Pipeline` 的行为；没有新增运行依赖；
- 没有在 Jetson / 树莓派或真实参考作品上做大规模校准；本文中的数值阈值都还
  只是**待校准假设**，不是艺术标准。

## 2. 参考库（视觉参考，不是参数标签）

### 2.1 账号 / 页面一览

| 参考 ID | 人物 / 机构 | 类型 | 主要入口 | 主要看什么 |
| --- | --- | --- | --- | --- |
| `dimpy_bhalotia` | Dimpy Bhalotia | 本人运营（个人作品流） | [Instagram](https://www.instagram.com/dimpy.bhalotia/)；[Pure Street](https://www.purestreetphotography.com/) | 黑白街头的光、硬边、几何与瞬间；亮部空气感 |
| `pure_street_photography` | Pure Street Photography（Dimpy Bhalotia / Kamal Kumaar Rao 创立） | 平台 / 策展账号 | [Instagram](https://www.instagram.com/pure.street.photography/)；[官网](https://www.purestreetphotography.com/) | 街头摄影策展与跨作者样本；检查操作逻辑在多人作品里是否稳定出现 |
| `rui_palha` | Rui Palha | 本人运营 | [Instagram](https://www.instagram.com/rui_palha/)；[官网](https://www.ruipalha.com/) | 黑白里斯本街头；安静孤独、负空间、暗部与几何 |
| `saul_leiter_instagram` | Saul Leiter（纪念 / 分享页面） | 纪念 / 分享页面（非本人运营） | [Instagram](https://www.instagram.com/saulleiterpage/) | 彩色层次、反射、雨雪与柔和色块的视觉档案 |
| `saul_leiter_foundation` | Saul Leiter Foundation | 官方基金会 / 档案机构 | [官网](https://www.saulleiterfoundation.org/)；[彩色](https://www.saulleiterfoundation.org/color)；[黑白](https://www.saulleiterfoundation.org/black-and-white) | 更权威的彩色 / 黑白分区与作品背景 |
| `dario_bonetto` | Dario Bonetto | 本人运营 | [Instagram](https://www.instagram.com/dario_bonetto_clickalps_photo/)；[All About Photo](https://www.all-about-photo.com/photographer/2200/dario-bonetto)；[项目介绍](https://www.all-about-photo.com/all-about-photo-contest/230/photographer-of-the-week-29-2026) | Urban Dissociation；清晰度不对称分配、反射 / 屏幕比人物更清晰 |
| `todd_hido` | Todd Hido | 本人运营 | [Instagram](https://www.instagram.com/toddhido_/)；[官网](http://www.toddhido.com/)；[Homes at Night](http://www.toddhido.com/homes)；[Interiors](http://www.toddhido.com/interiors)；[Landscapes](http://www.toddhido.com/landscapes) | 夜间郊区住宅；暖窗光 vs 冷暗外部、暗部纹理与深色层次 |
| `lasse_erkola` | Lasse Erkola | 本人运营 | [Instagram](https://www.instagram.com/laserkola/) | 日本街头夜景、电车、便利店、雨夜；青橙低饱和暗调 |
| `alex_webb` | Alex Webb / Rebecca Norris Webb | 联合运营 | [Instagram](https://www.instagram.com/webb_norriswebb/)；[官网](https://webbnorriswebb.co/) | 复杂彩色街头；高复杂度撞色、硬边分层、深阴影保色 |

> **核对说明（2026-12-18）**：参考 ID、账号与链接按用户提供整理；部分官方站点 /
> 公开介绍页面（Pure Street、Rui Palha、Saul Leiter Foundation、Todd Hido、
> All About Photo、Edge of Humanity、Amateur Photographer 等）已核对可访问或
> 检索摘要；Instagram 未在登录态核验，内容和账号可能变化。本项目**没有**下载 /
> 转载任何作品图像，也没有用自动视觉模型分析这些作品；操作逻辑是基于用户方向、
> 公开文字描述与摄影常识的**待校准假设**。引用外部页面仅作来源说明：
>
> - Pure Street Photography 官网 / 成员页：<https://www.purestreetphotography.com/>
> - Saul Leiter Foundation 彩色与黑白档案：<https://www.saulleiterfoundation.org/color>、<https://www.saulleiterfoundation.org/black-and-white>
> - All About Photo 对 Dario Bonetto 的摄影师页与 Urban Dissociation 项目介绍：<https://www.all-about-photo.com/photographer/2200/dario-bonetto>、<https://www.all-about-photo.com/all-about-photo-contest/230/photographer-of-the-week-29-2026>
> - Edge of Humanity 对 Urban Dissociation 的介绍（“reflections and screen light often appear more defined than the people themselves”）：<https://edgeofhumanity.com/portfolio/edge-of-humanity-magazine-features-dario-bonetto-urban-dissociation/>
> - Huxley-Parlour 对 Todd Hido《Homes at Night》的评述（现场已有光源、未额外布光；暗部与深色层次）：<https://huxleyparlour.com/critical-texts/todd-hidos-homes-at-night/>
> - Amateur Photographer 对 Dimpy Bhalotia 的介绍：<https://amateurphotographer.com/latest/photo-news/three-leading-street-photographers-share-their-best-shots-how-they-took-them-and-why/>
> - 关于 Alex Webb 彩色街头的中文背景文章：<https://www.chinaphoto.net.cn/html/industry/2014052949537.html>
> - 关于 Lasse Erkola 夜景的第三方介绍：<https://mp.weixin.qq.com/s/1SQvy5U5YqiZBpojQGKdlg>

### 2.2 使用注意事项

1. **区分账号性质**：`saul_leiter_instagram` 是纪念 / 分享页面，不是 Leiter 本人
   运营，也不是官方基金会；`saul_leiter_foundation` 才是官方档案机构。
   `dimpy_bhalotia`、`rui_palha`、`dario_bonetto`、`todd_hido`、`lasse_erkola`
   是个人作品流；`webb_norriswebb` 是 Alex Webb 与 Rebecca Norris Webb 的联合
   账号，内容含展览 / 出版信息，不全是 Alex Webb 街头作品；`pure_street_photography`
   是平台，不是单一作者。
2. **参考库不是参数标签源**：不要按“某位摄影师 = 某组参数”写死；同一作者在不同
   场景下的暗部、色彩与清晰度差异可能很大。用参考集做稳定性观察，再决定是否
   纳入子风格约束。
3. **版权与平台条款**：参考作品版权归原作者 / 机构；只把本地收集的副本用于
   个人研究 / 训练准备，不要提交到仓库、不要转载或再分发；不要批量抓取；
   Instagram 登录、下载与使用须遵守其条款。`build/` 与本地参考图不入库。
4. **不要复制具体作品**：子风格 ID 是操作逻辑的聚合，不是让算法复刻某张照片的
   构图、反射、光束、人物或色块；算法只能调整已有像素，不能生成这些内容。

## 3. 子风格 ID 与操作逻辑

7 个子风格全部为 `constraints_only`：**有参考方向、操作逻辑与度量，没有执行配方 /
新效果**。`operation_logic` 的四个维度固定为：`shadow_transition`（暗部过渡策略）、
`clarity_allocation`（清晰度分配方式）、`warm_cool_area`（冷暖面积比例）、
`color_layering`（色彩层次 / 硬边 / 反射）。完整文字见 `substyle list --json`
或 `ai_photography/substyles/catalog.py`。

| 子风格 ID | 显示名 | 参考来源 | 关键操作逻辑（摘要） | 关键度量（摘要） |
| --- | --- | --- | --- | --- |
| `mono_quiet` | 黑白 · 安静孤独 | Rui Palha | 暗部可深但有层次与方向；清晰度留给人物 / 受光边缘；黑白保持中性，不自动上色 | 单色、P05 / P25、暗部跨度、死黑面积、暗部细节占比、高光跨度、色相熵 |
| `mono_light_street` | 黑白 · 光感街头 | Dimpy Bhalotia、Pure Street | 亮部有空气感、硬边与光区形状；暗部留细节；不走“全图硬对比”；黑白保持中性 | 单色、高光跨度 / 比例 / 裁切、暗部比例、细节占比、中央 / 外围细节比 |
| `color_reflective_layers` | 彩色 · 层次与反射 | Saul Leiter（纪念页 + 基金会） | 中低彩 + 灰区留白；暖 / 冷是局部锚点而非全局染色；反射 / 遮挡 / 色块靠已有关系；暗部柔和可略抬 | 平均 / P95 彩度、中性比例、暖 / 冷面积与平衡、暖高光 / 冷阴影比例、色相熵、暗部 / 高光细节占比 |
| `clarity_asymmetry` | 清晰度不对称 | Dario Bonetto | 用蒙版指定“应更清晰”的动机（人物 / 屏幕 / 反射等），让该区域细节比高于周围；**不得生成模糊 / 背景替换**；Stage 10 已有可配蒙版的 `ClarityEffect` 原语，但本子风格仍 `constraints_only`（需蒙版、校准与配方） | 蒙版内 / 外细节能量与比值、中央 / 外围比、细节占比、暗部跨度、单色 |
| `night_cold_warm` | 夜景 · 冷暖分离 | Todd Hido | 暖窗 / 灯面积小但亮；冷暗部面积大但有纹理；避免全局暖 / 全局蓝；不能凭空加光源 | 暗部开口 / 跨度 / 死黑、暖 / 冷面积、暖高光 / 冷阴影比例、平均彩度、暗部细节占比 |
| `night_cyan_orange` | 夜景 · 青橙低饱和 | Lasse Erkola | 低饱和暗调；青蓝阴影面积较大、橙黄暖光较小但亮；保留中性 / 其他色，不做全图染色；不能生成雨 / 霓虹 | 暗部开口 / 死黑、平均 / P95 彩度、暖 / 冷面积与平衡、暖高光 / 冷阴影、色相熵、高光细节占比 |
| `complex_color_layers` | 彩色 · 复杂撞色与硬边分层 | Alex Webb / Rebecca Norris Webb | 高色相多样性 + 受控高彩；深阴影保色、高光降彩；冷暖可同时大面积出现；硬边清晰但不产生白边 / 光晕；不能生成遮挡或色块 | 彩度均值 / P95、有色比例、色相熵、暖 / 冷面积与平衡、死黑 / 暗部面积、细节能量与中央 / 外围比 |

> `mono_quiet` 与 `mono_light_street` 的冷暖面积指标不进入 `key_metrics`：黑白
> 参考不适用，强制单色由 `color.monochrome` 约束；`warm_cool_area` 的操作逻辑
> 文本明确写“不适用 / 不自动上色”。`clarity_asymmetry` 的 `required_masks` 为
> `("defined_region",)`，即“应更清晰区域”的蒙版；校准缺蒙版时会标记 partial。

### 3.1 以 `clarity_asymmetry` 为例

这是最直接回应“清晰度分配方式”的子风格，也是当前最不完整的一个：

- 参考作品是 **Urban Dissociation** 系列；公开介绍指出“反射与屏幕光往往比人物
  本身更清晰”。因此这里的“清晰”不是“主体锐、背景糊”的假景深，而是**把细节 /
  微对比有选择地分配给画面里的某些动机**；
- Stage 10 已实现可配蒙版的 `ClarityEffect`（局部微对比 / 清晰度原语，见
  [`docs/primitives.md`](primitives.md)），但本子风格仍保持 `constraints_only`：
  **没有执行配方、自动蒙版或参考集校准**，也不能生成背景虚化；所以目前仍只能：
  1. 用 `--mask` 标出“应更清晰区域”，计算 `clarity.mask_detail_ratio`（蒙版内 /
     外细节能量比）、`center_periphery_detail_ratio` 等；
  2. 在本地参考集上校准这些比例；
  3. 用校准包络检查候选成片；
- 不能把现有全局预设（如 `natural` / `filmic`）冒充 `clarity_asymmetry` 配方；
  也不能用全局 clarity（无蒙版）冒充“清晰度不对称”；后续需要在已校准约束下用
  `ClarityEffect` + `defined_region` 蒙版设计配方，并验证不产生白边、光晕或脏噪。
  配方与验证完成前，`implementation_status` 保持 `constraints_only`。

### 3.2 其它子风格的“已有能力 / 缺口”

| 操作逻辑 | 已有原语 | 缺口（未实现） |
| --- | --- | --- |
| 暗部过渡 | `FilmicToneEffect`（抬黑 / 托阴影 / 高光肩部 / 柔和对比）、`HighlightsShadowsAdjustment`、`CurvesAdjustment` | 参考风格的精确暗部曲线尚未按校准结果标定；没有自动选参 |
| 清晰度分配 | Stage 10 `ClarityEffect`（亮度大半径局部微对比，支持蒙版）+ 蒙版可做局部化；`SoftGlowEffect` 是全图柔光，不是 clarity | **没有自动主体 / 屏幕 / 反射蒙版**（需模型 / 人工）；**没有已校准的 `clarity_asymmetry` 配方**（仍 `constraints_only`）；不能生成虚化；`ClarityEffect` 不是超分 / 失焦恢复 / 细节生成 |
| 冷暖面积 | Stage 10 `SplitToneEffect`（OKLab 加色式冷暖分离，支持蒙版；保持亮度、保护近黑近白；不生成光源）+ 全局 `WhiteBalanceAdjustment`、`GoldenHourEffect` 等；`SunlightEffect` 是程序化光照，不是冷暖分区 | **没有已校准的 `night_*` 配方**（仍 `constraints_only`）；不能凭空生成暖窗、霓虹或光源；黑白 / 单色图会被 split-tone 染色，**不要**把它与 mono 黑白基底组合；默认参数在色域边界可能推高暗部 R=0 / 降低暖高光彩度（见 `docs/primitives.md`） |
| 色彩层次 / 硬边 | `VibranceAdjustment`（自然饱和度）、`FilmicToneEffect`（高光降彩）、`ClarityEffect`（局部微对比 / 硬边增强原语）、`FoliageEffect`、`SkyToneEffect`（需天空蒙版） | 没有色块 / 图层生成（也不应生成）；反射 / 遮挡无法凭空产生；没有已校准的复杂层次配方 |
| 子风格配方 | 参考库 + 操作逻辑 + 度量 + 校准 / 检查 | **没有子风格预设 / 自动方案**；没有按校准约束自动选参或生成节点；需后续单独实现并验证 |

## 4. 风格度量：定义与口径

完整 52 个度量在 `ai_photography/substyles/profile.py` 的 `METRIC_INFO` 中（含中文
说明），可通过 `substyle profile --json` 查看。以下是与四类操作逻辑最相关的口径。

### 4.1 基本处理

- 输入只读 `ImageData` 与可选 `Mask`；**不改图、不写回、不联网、无模型**；
- 分析前把长边缩到 `max_side`（默认 **1024**，不放大），记录原始尺寸与实际分析
  尺寸；参考集与候选成片必须使用相同 `max_side`，否则清晰度代理不可比；
- 亮度：显示空间 sRGB 的 Rec.709 亮度 `Y = 0.2126R + 0.7152G + 0.0722B`；
  暗部 `< 0.25`、高光 `>= 0.75`、死黑 `< 0.02`；
- 色度 / 色相：OKLab；`C = hypot(a, b)`；彩色阈值 `C >= 0.03`；
- 标签：`ToneProfile`（19 项）、`ClarityProfile`（15 项）、`ColorProfile`（18 项）。

### 4.2 暗部过渡策略（`tone.*`）

| 度量 | 含义 |
| --- | --- |
| `tone.luminance_p01` / `p05` / `p25` / `p75` / `p95` / `p99` | 亮度分位；P05 是“暗部开口”，P95 是高光位置 |
| `tone.deep_shadow_fraction` | 死黑面积（Y < 0.02）；参考集的“允许有多黑” |
| `tone.shadow_fraction` / `midtone_fraction` / `highlight_fraction` | 暗部 / 中间调 / 高光面积（按 0.25 / 0.75 划分） |
| `tone.shadow_span` | `P25 - P05`；暗部内部可读层次的一个代理 |
| `tone.highlight_span` | `P95 - P75`；亮部内部层次的一个代理 |
| `tone.clipped_dark_fraction` / `clipped_bright_fraction` | 任一通道为 0 / 1 的裁切比例 |
| `tone.tonal_entropy_bits` | 256 桶亮度直方图熵；高不一定“好”，只是分布复杂度 |

> 注意：P05 / 死黑面积高度依赖拍摄场景。夜间街景的死黑面积通常高于白天街头；
> 不要拿一个子风格的整体最小 / 最大值直接跨场景硬套。校准警告会提醒小样本；
> 建议按场景 / 光线分组后观察稳定性。

### 4.3 清晰度分配方式（`clarity.*`）

清晰度不是“主体是否锐”的语义判断，而是**亮度高通残差的分布**：

- 细尺度：`|Y - GaussianBlur(Y, σ=1.2)|` 的均值 → `detail_energy_fine`；
- 粗尺度：`σ=6.0` → `detail_energy_coarse`（较大明暗块，不是清晰度本身）；
- 按明度带：`detail_energy_shadow/midtone/highlight` = 各带内平均细尺度细节；
  `detail_share_*` = 全图细节能量落在各带的比例（三者相加约 1）；
- 空间：中央 50% 区域与外围的细节能量比 `center_periphery_detail_ratio`；
- 蒙版：传入 `--mask`（“应更清晰区域”）后，`mask_coverage`、`mask_detail_energy`、
  `nonmask_detail_energy`、`mask_detail_ratio`；无蒙版或蒙版全 0 / 全 1 时相关项为
  null；`mask_detail_ratio > 1` 表示蒙版内细节能量高于蒙版外；
- 该口径对分辨率、压缩、锐化、噪声、纹理密度敏感；因此统一缩放到 1024、用
  同一管线（例如均从同一 JPEG 质量导出）比较；不要把绝对数值跨数据集比较。

### 4.4 冷暖面积比例与色彩复杂度（`color.*`）

在 OKLab 中按色相分类；只对彩度 `>= 0.03` 的有色像素计数：

- 暖色：OKLab 色相 `[330°, 360°) ∪ [0°, 110°)`（红 / 橙 / 琥珀 / 黄）；
- 冷色：`[170°, 290°)`（青 / 蓝 / 蓝绿）；
- 其余有色像素（绿色 / 紫红等）记为 `other`；低彩度记为 `neutral`；
- `warm_area_fraction` / `cool_area_fraction` / `neutral_area_fraction` /
  `other_hue_area_fraction` 之和约 1；
- `warm_cool_area_ratio = 暖面积 / 冷面积`（冷面积为 0 时 null）；
  `warm_cool_balance = (暖 - 冷) / (暖 + 冷)`（范围 [-1, 1]；均无时为 0）；
- `warm_highlight_fraction` / `cool_highlight_fraction`：高光像素中暖 / 冷占比；
  `warm_shadow_fraction` / `cool_shadow_fraction`：暗部像素中暖 / 冷占比；
- `mean_chroma` / `chroma_p95` / `chroma_std` / `colored_fraction`：彩度与有色面积；
- `hue_entropy_bits`：有色像素在 24 个 15° 色相桶上的香农熵（bits）；
  `hue_entropy_normalized = 熵 / log2(24)`；`dominant_hue_degrees` 为主色相桶中心；
- `color.monochrome`：OKLab 平均彩度 < 0.022（与第八阶段启发式单色判定同一口径，
  对抽样像素计算）。

> 这些分类是工程近似：例如黄色（OKLab 色相约 100°）归暖、绿色约 143° 归 other；
> 低饱和的暖 / 冷阴影（C < 0.03）记作中性；黑色 / 白色 / 灰色不会贡献冷暖面积。
> 因此 `warm_cool_area_ratio` 对低饱和调色不如对明显色块敏感；要与彩度、高光 /
> 阴影比例一起看。README 里第八阶段的 `warm_cool_balance` 是 RGB 均值差；本模块
> 的 `color.warm_cool_balance` 是**面积**口径，不要混用。

### 4.5 指标是代理，不是审美

- 通过约束 ≠ 好看，也不等于“像 Rui Palha / Leiter / Webb”；
- 高 `hue_entropy` 不等于“高级撞色”；高 `detail_energy` 不等于“清晰好看”；
- 低死黑不一定对：某些夜景 / 高反差参考可以保留较深黑位；`mono_quiet` 的
  “黑位可以较深，但暗部内部要有层次”不是“死黑越多越像”；
- 指标没有衡量构图、时机、人物关系、反射内容、器材、颗粒、色域管理、屏幕观看
  环境；这些必须由人判断。

## 5. 本地参考集校准与检查

### 5.1 收集参考图（由使用者完成）

1. 每个子风格先收集 **8–20 张**本地参考作品（小样本也可以试，但会收到提醒）；
2. 参考图应来自不同场景 / 光线 / 构图，并只包含**目标变体**：例如
   `color_reflective_layers` 不要混入 Leiter 的黑白或强抽象作品；`night_cold_warm`
   可先按“有窗光 / 少窗光 / 无窗光”分组；`mono_light_street` 不要把夜间硬光与
   正午硬光混成一个包络；
3. 统一分析尺度（默认 `max_side=1024`）与导出方式（JPEG 质量 / 是否锐化）；
4. 对 `clarity_asymmetry`，准备“应更清晰区域”的蒙版：`<图片 stem>.png` 放进
   `--mask-dir`，或使用 API 显式传入 `masks`；蒙版可以来自模型 / 人工 / 外部工具；
5. 参考图只放本地目录（如 `build/references/mono_quiet/`），**不要提交到仓库**。

### 5.2 校准命令

```bash
# 1) 列参考库 / 子风格 ID
python main.py substyle list
python main.py substyle list --json

# 2) 看单张图的度量（可选：应更清晰区域的蒙版）
python main.py substyle profile 候选成片.jpg
python main.py substyle profile 候选成片.jpg --mask 应更清晰区域.png --json

# 3) 在本地参考图目录上校准；输出观测包络 JSON
python main.py substyle calibrate mono_quiet build/references/mono_quiet \
    --output build/calibrations/mono_quiet.json \
    --source-note "本地参考集；仅个人研究，非官方数据"

# 带蒙版的清晰度不对称
python main.py substyle calibrate clarity_asymmetry build/references/clarity_asymmetry \
    --mask-dir build/references/clarity_asymmetry_masks \
    --output build/calibrations/clarity_asymmetry.json

# 4) 检查候选成片
python main.py substyle check mono_quiet build/calibrations/mono_quiet.json 候选成片.jpg
python main.py substyle check clarity_asymmetry build/calibrations/clarity_asymmetry.json 候选成片.jpg \
    --mask 应更清晰区域.png
```

等价的独立示例脚本（`examples/substyle_workflow.py`）与 `python main.py substyle`
共用同一套实现：

```bash
python -m examples.substyle_workflow list
python -m examples.substyle_workflow profile 候选成片.jpg --mask 应更清晰区域.png
python -m examples.substyle_workflow calibrate mono_quiet build/references/mono_quiet \
    --output build/calibrations/mono_quiet.json
python -m examples.substyle_workflow check mono_quiet build/calibrations/mono_quiet.json 候选成片.jpg
```

### 5.3 校准 JSON（`substyle-calibration/1`）

结构摘要：

```json
{
  "schema_version": "substyle-calibration/1",
  "substyle_id": "mono_quiet",
  "display_name": "黑白 · 安静孤独",
  "created_at": "2026-12-18T00:00:00+00:00",
  "app_version": "0.10.0",
  "source_count": 12,
  "source_note": "本地参考集；仅个人研究",
  "analyzer": {"max_side": 1024},
  "coverage": {
    "status": "complete",
    "expected_metrics": ["color.monochrome", "tone.luminance_p05", "..."],
    "calibrated_metrics": ["color.monochrome", "tone.luminance_p05", "..."],
    "missing_metrics": []
  },
  "metrics": {
    "color.monochrome": {
      "metric": "color.monochrome", "kind": "bool", "count": 12,
      "missing_count": 0, "required_value": true, "true_fraction": 1.0
    },
    "tone.luminance_p05": {
      "metric": "tone.luminance_p05", "kind": "numeric", "count": 12,
      "missing_count": 0, "minimum": 0.01, "maximum": 0.09,
      "mean": 0.045, "std": 0.021, "p25": 0.03, "median": 0.045, "p75": 0.06
    }
  },
  "warnings": ["..."]
}
```

- **数值度量**：`minimum` / `maximum` 是参考集观测包络，也是检查界限；同时保留
  均值、总体标准差（ddof=0）、P25 / 中位数 / P75；
- **布尔度量**：参考集全为 True → `required_value=true`；全为 False → false；
  混合 → `required_value=null`，并警告，检查时记 unknown；
- **缺失**：缺蒙版 / 无法计算时该度量不校准；全部关键度量中未校准的列入
  `missing_metrics`，`coverage.status` 为 `partial`；如果有参考图部分缺失，
  报告的 `count` / `missing_count` 会反映，并给出提醒；
- **不记录**文件路径、文件名、像素或图像哈希；`source_note` 是用户自愿填写的
  备注，不要写敏感信息；
- 保存采用临时文件 + 原子替换；读取时严格校验 schema、子风格、度量名、kind、
  边界、统计字段、计数等。

### 5.4 稳定性判断（决定是否纳入训练约束）

校准输出的是**观测包络**，不是显著性检验；建议至少看：

1. **样本量与场景覆盖**：少于 8 张会警告；同一个场景拍 20 张不如 8–20 个不同
   场景有参考价值；`mono_quiet` 的暗部 / `night_cold_warm` 的窗光尤其受场景影响；
2. **离散程度**：看 P25–P75 与标准差相对于中位数的比例；太宽可能说明该指标
   在这个子风格里不稳定，或参考集混入了不同变体；太窄可能只是样本单一；
3. **布尔一致性**：如 `color.monochrome` 出现混合 → 参考集不纯（比如混入彩色
   样本），先清理 / 分组，而不是强行约束；
4. **语义一致性**：数值包络合理不代表操作逻辑正确；例如“高 `hue_entropy` +
   高 `deep_shadow_fraction`”可能只是暗部色块多，也可能是调色脏；要人工看图；
5. **失败案例**：把明显“不像”的样本也放进来做对照，看约束能否把它们挡住；
   只有目标样本的包络很容易过拟合到拍摄场景；
6. **预留验证集**：若用于训练筛选，至少留一部分未参与校准的参考图 / 成片做
   检查；不要用校准集本身证明“稳定”。

只有在你确认某指标在参考集里**反复出现、场景变化下仍大致稳定、且与操作逻辑
一致**时，才建议把它写入训练约束。校准 JSON 中的 `minimum` / `maximum` 是观测
包络，不是建议直接作为损失边界；你可以收紧 / 放宽 / 只选部分指标。

### 5.5 检查语义与退出码

`substyle check` 对子风格的每个 `key_metrics` 逐项判断：

- `pass`：数值在 `[minimum, maximum]` 内（带 1e-9 容差），或布尔与参考值一致；
- `fail`：数值越界，或布尔与参考值不一致；
- `unknown`：未校准、缺少蒙版 / 无法计算、参考集布尔不一致、观测类型异常；
- 整体 `status`：有 fail → `fail`；无 fail 且无 unknown → `pass`；无 fail 但有
  unknown 且至少一项 pass → `partial`；全部 unknown → `unknown`。

退出码：**0 = pass；2 = fail；3 = partial 或 unknown；1 = 命令 / 输入错误**。
这保证“缺蒙版的 `clarity_asymmetry`”不会显示成通过，也不会被自动化当成 pass。

**解释边界**：

- `partial` 不是失败，也不是通过；它表示证据不完整（通常缺蒙版或参考集未校准
  该指标）；
- `pass` 只意味着候选落在参考观测包络内，不意味着审美正确 / 像某位摄影师；
- `fail` 是“偏离了参考包络”，可能是风格不合适，也可能是参考集太窄、场景不同
  或该指标本来就不稳定；不要盲目把 fail 当错误；
- 检查不会改图、不会给出修改建议、不会自动选参。

## 6. 本地验证（不提交用户照片）

第九阶段测试使用合成图验证公式 / 边界 / 校准 / CLI，不涉及真实参考作品。
在本地又对用户照片做了**工具可复现性检查**（不是子风格校准，也不把建筑照当作
`mono_quiet` 参考）：

| 指标 | 黑白建筑原图 | 自动方案（第八阶段） | 旧全局黑白柔调 |
| --- | --- | --- | --- |
| `tone.luminance_p05` | 0.0084 | 0.0783 | 0.0431 |
| `tone.luminance_p95` | 0.4911 | 0.5187 | 0.5725 |
| `tone.deep_shadow_fraction` | 0.3427 | 0.0 | 0.0 |
| `tone.shadow_span` | 0.0056 | 0.0051 | 0.0109 |
| `clarity.detail_share_shadow` | 0.402 | 0.352 | 0.284 |
| `clarity.center_periphery_detail_ratio` | 1.083 | 1.076 | 1.058 |
| `color.monochrome` | true | true | true |

- 分析长边 1024，因此 P95 等数值与第八阶段全分辨率统计略有差异（如自动方案
  P95 全分辨率约 0.5255，此处 0.5187）；趋势一致；
- 能看出自动方案确实把暗部开口抬高（P05 0.0084 → 0.0783）、死黑归零，且暗部
  细节占比下降、亮部更克制；旧全局版 P95 更高、暗部细节占比更低；
- 这只证明度量能反映已有方案的变化；**没有**校准 `mono_quiet`，也不能据此说
  “自动方案通过了 mono_quiet”。建筑照的题材与 Rui Palha 街头参考不同，需要
  用户自己的参考集校准。

## 7. 测试与复现

```bash
python -m unittest discover -s ai_photography/tests -t . -v   # 414 个通过（当前工作区）
python -m unittest ai_photography.tests.test_substyles_stage9 -v
python main.py substyle list --json
python main.py substyle profile examples/output/demo_synthetic_source.jpg --json
```

本阶段新增 `ai_photography/tests/test_substyles_stage9.py`（**15 个**），覆盖：

- 参考库 / 子风格目录结构、账号类型区分、链接与 ID 校验、非法定义拒绝；
- 影调 / 单色 / 冷暖面积 / 高光与暗部比例 / 色相熵 / 清晰度分配 / 蒙版内外比 /
  中央 / 外围比 / 细节占比；`max_side` 缩放与输入校验；JSON 严格序列化；
- 校准通过 / 失败 / 混合布尔 → unknown、缺蒙版 → partial、参考集缺蒙版 →
  coverage partial、目录读取与同名蒙版解析、校准文件保存 / 加载 / 篡改检测、
  错误输入；
- `substyle list/profile/calibrate/check` 的文本与 JSON 输出、退出码（0 / 2 / 3 /
  1）、错误输出。

本阶段（第九阶段）新增 15 个测试后，前序测试全部保持通过；Stage 10 又新增原语测试，
Stage 11 新增 Studio 功能 / 安全测试，当前工作区全套 414 个通过（Stage 10 / Stage 11
均在工作区完成、尚未提交，交付时按拆分分别提交）；未新增运行依赖（仍 NumPy + OpenCV + 标准库）。

## 8. 局限与下一步

### 8.1 已知局限

1. **没有执行配方**：本阶段只定义参考、逻辑、度量与约束；Stage 10 已提供
   `ClarityEffect` 与 `SplitToneEffect` 两个原语，但 `mono_quiet` / `clarity_asymmetry` /
   `night_*` 等仍不能一键套用，也没有自动选参或 `recipe_available`；
2. **没有真实参考集校准**：仓库不下载 / 不转载作品；所有子风格的操作逻辑是
   待校准假设；`constraints_only` 不是“已完成风格”；
3. **度量是代理**：清晰度、冷暖面积、色相熵都不能代表审美；分辨率、编码、锐化、
   压缩、构图都会影响；1024 长边归一化只能缓解一部分问题；
4. **暖 / 冷分类阈值是工程近似**：黄 / 绿 / 紫红边界、低饱和冷暖、肤色与棕色都
   可能被归到中性 / other / 暖；不要用单一 ratio 做跨场景硬判；
5. **`clarity_asymmetry` 依赖蒙版**：没有模型 / 人工蒙版时，`mask_*` 无法校准或
   检查；`center_periphery` 只是构图代理，不等于“清晰度分配给正确动机”；
6. **`mono_quiet` / `mono_light_street` 仍可能包含高光裁切 / 深黑**：约束只是
   参考集观测，不自动保证“柔和 / 不死黑”；不要把它们与阶段七的“避免死黑”
   默认混为一谈；
7. **训练约束尚未接入训练脚本**：本仓库没有训练代码；子风格标签 / 校准 JSON
   如何进入 Jetson 训练，需要用户侧实现；本阶段没有改 `TrainingSample` schema；
8. **没有 Agent 工具 / 子风格 UI 整合**：`AgentToolbox` 仍 18+7 个工具（操作目录
   18 种、预设仍 8），`looks/` / `auto/` 行为不变；Stage 11 本地浏览器调色台硬化已在
   工作区完成（仅本机 loopback、CPU 导出可能数秒至数十秒、预览降分辨率近似、自动蒙版
   启发式、无配方 / 校准 / `mono` / Agent），但尚未提交 / 交付；没有子风格配方 /
   校准 / 检查 UI；
9. **没有系统基准**：风格计算默认在长边 1024 上做 OKLab + 两次高斯模糊；4K 图
   会被缩小后再分析，耗时预计远小于全分辨率渲染，但未做系统基准或 Jetson 测试；
10. **参考来源的时效 / 账号性质**：Instagram 未登录核验；纪念页面、联合账号、
    平台的内容边界可能变化；使用前请自行核对。

### 8.2 下一步建议（按顺序）

> 完整执行计划、参数建议、验收标准与默认决策见 [`NEXT_STEPS.md`](../NEXT_STEPS.md)；
> 已拆分的计划（**Stage 11 起的编号为提议，待用户确认**）：Stage 10 原语与 Stage 11
> 本地浏览器调色台硬化均已在工作区完成（尚未 commit / push）→ （用户并行）参考集 →
> Stage 12 校准 / 子风格配方（原 Stage 11）→ Stage 13 Agent / UI 增强 /
> `mono`（原 Stage 12）。参考集未到不写配方、不伪造校准。

1. **Stage 10 非生成式原语已实现**：`ClarityEffect`（局部微对比 / 清晰度分配，支持
   蒙版；大半径降采样低通近似 + tanh 软限幅 + 影调保护 + 高光余量连续性修复）与
   `SplitToneEffect`（OKLab 加色式高光暖 / 阴影冷，支持蒙版；不生成光源 / 内容）；
   真实照片验证与限制见 [`docs/primitives.md`](primitives.md) /
   [`docs/primitives-validation.md`](primitives-validation.md)；**没有**子风格配方 / 预设；
   它们只是 Stage 12（原 Stage 11）配方的先决条件，不等于配方已实现；
2. **收集并校准参考集（用户并行）**：每个目标子风格 8–20 张本地参考图，按场景 /
   变体分组；`clarity_asymmetry` 准备“应更清晰区域”蒙版；用 `substyle calibrate`
   观察稳定性；只有稳定指标才进入训练约束；
3. **在已校准约束下设计子风格配方（原 Stage 11，现提议 Stage 12）**：用普通节点 +
   蒙版 + 上述原语，
   经 `substyle check`、真实照片与失败案例验证后再决定是否上预设；先做
   `clarity_asymmetry` / `night_*`；只有验证通过的才 `recipe_available`；不按摄影师
   名字命名预设，不复制具体作品，不生成反射 / 雨雾 / 光源 / 遮挡；
4. **训练衔接**：把校准 JSON 与子风格标签接入你的训练 / 筛选流程（可先用
   `Feedback.tags` 的 `substyle:<id>` 或外部 manifest）；如需 schema 字段，单独
   升级并保持兼容；
5. **UI / Agent（原 Stage 12，现提议 Stage 13，可并行 / 待确认）**：Stage 11 本地浏览器
   调色台硬化已在工作区完成（未提交 / 未交付；仅本机、预览降分辨率近似、CPU 导出可能
   数秒至数十秒、自动蒙版启发式、全部子风格仍 `constraints_only`、无配方 / 校准 / `mono` /
   Agent）；之后再把 `substyle list/profile/calibrate/check` 等接入；Agent 工具不接 LLM；
   `mono` 预设等用户确认；自动选子风格 / 自动审美仍是后续且需要用户明确要求；
6. **真实参考作品上的验证**：目前只有逻辑与工具验证；需要在真实本地参考集上记录
   `p25/p75`、场景分组、失败案例与稳定性，再决定约束。

---

*最后更新：2026-12-19（Asia/Shanghai；Stage 10 原语与 Stage 11 Studio 硬化在工作区
完成但未提交；子风格仍全部 `constraints_only`；Stage 11 起的拆分编号为提议，待用户确认）。*
