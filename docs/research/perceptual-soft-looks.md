# 感知友好的柔和写实调色：调研与设计记录

> 阶段：第七阶段（0.7.0）· 实验/实现分支 `feat/stage-7-perceptual-soft`
> 触发：用户反馈第六阶段的“大胆版”花照 **“不够柔和，有太多死黑，画面过于油腻”**，要求算法“理解怎样让人类大脑接受”，并参考论文、艺术家与摄影师的实践。
> 日期：2026-12-17
> 范围：只改**非生成式**影调 / 色彩与风格预设；不改内容原则、不替换天空、不凭空添加物体、不训练审美模型。

---

## 1. 问题拆解

第六阶段的“大胆版”主要靠：

- 硬 `ContrastAdjustment` + 负 `shadows`（尤其 `rich` / `dramatic`）；
- 普通全局 `SaturationAdjustment` + 暖白平衡 + 黄金时刻 + 阳光 + 柔光叠加。

结果在花照上出现三类问题：

1. **死黑**：背景与暗部被压到接近 0，纹理和空气感消失；橙红通道又先撞到 1，亮部生硬；
2. **油腻 / 过火**：全局饱和度让本就高彩的橙红继续加码，暖色 + 高光泛光叠加成“发黄发亮”的塑料感；
3. **不够柔和**：硬对比、单调的 S 曲线、高光没有肩部过渡；亮暗边界太“冲”。

因此，本轮不是再调一版更狠的参数，而是从**影调曲线、色度控制、记忆色和人类感知**重新设计底层效果与预设。

---

## 2. 调研摘要（论文、艺术家、摄影师实践）

### 2.1 暗部不是越黑越有“质感”：保留纹理与空气感

- **Ansel Adams 的分区系统（Zone System）** 把影调从 0（纸黑）到 X（纯白）分成区域：I–IX 是动态范围，**II–VIII 是纹理范围**；Zone II 是“最深的、仍可分辨的纹理”，Zone III 是平均暗部材质。摄影师追求的是可控制的纹理与层次，而不是把暗部压成无差别死黑。[Basic Photographic Materials and Processes（Zone System 节选）](https://www.archive.org/download/photography_and_filmmaking_ebooks/Basic_Photographic_Materials_and_Processes.pdf)
- 电影摄影与胶片调色中，胶片有 **toe（趾部）/ linear / shoulder（肩部）**：趾部与底灰让黑位有轻微抬升，肩部让高光柔和滚降；Houdini 的 filmic tone map 文档明确指出 toe 参数用于“lift the dark parts … makes them more visible”，shoulder 控制高光逐渐衰减。[Houdini Tone Map](https://www.sidefx.com/docs/houdini/nodes/cop/tonemap.md)、[colour-hdri: Hable filmic（2010）](https://colour-hdri.readthedocs.io/en/v0.1.8/generated/colour_hdri.tonemapping_operator_filmic.html)
- 自然感研究同样把 **阴影细节再现** 作为关键因素：Cho 等人的自然感特征包括记忆色（肤色 / 草地 / 天空）、锐度、色彩丰富度与**阴影细节再现**；Choi、Luo、Pointer 的「Modelling Image Naturalness」在心理物理实验基础上，将记忆色、阴影细节再现、图像色彩丰富度与锐度纳入自然感模型。[Cho+09 综述（HAL 论文）](https://theses.hal.science/tel-03167442v1/file/LE_2020_archivage.pdf)、[Choi, Luo & Pointer, Modelling Image Naturalness (CGIV 2007)](https://library.imaging.org/cgiv/articles/4/1/art00029)

**对算法的含义**：需要抬黑位、托阴影、柔化高光肩部；预设不能再用“负阴影 + 高对比”来制造戏剧性，黑位应是一个可见但克制的暗灰地板，暗部纹理应保持分离。

### 2.2 “柔和”不是“发灰”：自然感是平衡，不是极简

- 自然感研究并不是说“越平越自然”。Choi 等的模型把**阴影细节、色彩丰富度、锐度**作为正向因素（同时存在最佳区间）；Cho 等也把锐度、色彩丰富度列为自然感特征。[Choi et al.](https://library.imaging.org/cgiv/articles/4/1/art00029)、[Cho+09](https://theses.hal.science/tel-03167442v1/file/LE_2020_archivage.pdf)
- HDR 色彩渲染研究指出：严格“忠实”的场景再现往往看起来比现场**更不鲜艳、对比更低**，因为人眼有适应 / 对比机制；相机和胶片本身会补偿这些效果；tone mapping 若处理不好，画面会显得**发灰、发雾**。[Color rendering in high dynamic range images (IEEE 6703710)](https://ieeexplore.ieee.org/document/6703710)
- 电影摄影师 **Vilmos Zsigmond** 谈《The Long Goodbye》的调色时说，Eastman 5254 彩色负片“太好、太饱和、太完美……蓝天从来不会那么蓝，黄花从来不会那么黄”，他们追求的是“眼睛看到的、甚至更柔和的粉彩”，而不是把自然颜色推到极致。[The Long Goodbye booklet（archive.org）](https://archive.org/download/arrow_films_booklets/The%20Long%20Goodbye.pdf)

**对算法的含义**：柔和的目标是“高光有肩部、暗部有空气、色彩有层次”，**不能**简单地把全图压平、去饱和或整体加灰。中段仍要有温和的对比，色彩仍要保留（我们的指标显示平均彩度基本不变，但死黑归零、高光裁切下降）。

### 2.3 为什么高饱和 + 硬对比会“油腻”：色彩不是统一乘系数

- 普通饱和度对全图所有颜色一视同仁地乘系数；**Vibrance（自然饱和度）** 的通用思路是“低 / 中彩度提升最多，已经强烈的颜色与肤色基本不动”，并在单通道撞墙前收手。[Saturation vs Vibrance（img.ly glossary）](https://img.ly/glossary/saturation-vs-vibrance/)
- 影像软件中的 vibrancy 实现通常会**生成肤色掩码 / 保护暖色**，避免皮肤与暖色被推成荧光色；Apple 的自动增强专利里给出了类似的 vibrancy 伪代码与肤色保护思路。[US20130329995](https://patents.google.com/patent/US20130329995)
- 在 RGB / HLS 中直接放大饱和系数，容易同时改变感知亮度与色相；**OKLab** 是 Ottosson 设计的感知颜色空间，能较好预测感知亮度、彩度和色相，适合做“提高彩度但保持感知亮度 / 色相”的调整。[A perceptual color space for image processing (OKLab)](https://bottosson.github.io/posts/oklab/)
- 自然感研究强调**记忆色**（肤色、草地 / 植被、天空）在判断“像不像真实”时作用很大；这些颜色不适合被无差别推高。[Choi et al.](https://library.imaging.org/cgiv/articles/4/1/art00029)、[Cho+09](https://theses.hal.science/tel-03167442v1/file/LE_2020_archivage.pdf)

**对算法的含义**：用 OKLab 的 **Vibrance** 替代预设里的普通饱和度；低彩度适度提升，高彩度克制；保护暖色 / 肤色（也顺便保护橙色花木）；色域用柔和压缩，不逐通道硬裁剪。

### 2.4 为什么不用“局部对比 / 强清晰度”来提质感：光晕风险

- 实时 tone mapping 综述指出，局部 tone mapping 算子（双边滤波、局部拉普拉斯等）在压缩动态范围时可能在高反差边缘产生**halo（光晕）**，并让低对比区域**发灰**；全局逐像素曲线虽然保守，但不产生空间光晕。[Real-Time Tone Mapping: A Survey and Cross-Implementation Hardware Benchmark (IEEE 9356757)](https://ieeexplore.ieee.org/abstract/document/9356757/)
- 摄影上的“清晰度 / 局部对比”和高半径锐化也会在树枝、山脊、发丝边缘产生同样性质的光晕；对白底、亮天空和深色背景交界处尤其明显。

**对算法的含义**：本轮 **FilmicToneEffect 完全是逐像素的**：只做亮度曲线 + 色度压缩，不使用模糊、局部对比或锐化；测试里也用“邻域变化不影响中心像素”验证了这一点。柔和不来自模糊，而来自曲线形状与色度控制。

### 2.5 摄影师 / 胶片调色的可操作经验

- 胶片感 / 柔和调色的常见配方是：**柔和对比、克制的色彩、暖调偏移与抬升的黑位（faded blacks）**；它不是靠把每张图都推成 HDR，而是保留“人味”和空气感。[How to Make Photos Look Like Film（Darkroom）](https://darkroom.co/help/guide/vintage-film)
- 胶片调色常把人像放在柔和对比与暖调里，因为“gentle contrast and warm bias do genuinely kind things to skin”；说明**柔和的对比与暖调**和**保留肤色 / 暖色**同样重要。[Darkroom](https://darkroom.co/help/guide/vintage-film)
- 伽马曲线经典权衡：高伽马会“crisp and harsh”，压缩高光、拉伸暗部、让色彩更饱和；低伽马会“flat and muted”，保留高光渐变但压缩阴影、降低饱和度。合适的中间值才是柔而不平。[The Filmmaker's Handbook（archive.org）](https://archive.org/stream/the-filmmakers-handbook/the-filmmakers-handbook_djvu.txt)

**对算法的含义**：重建预设的“影调基底”为胶片柔调，而不是硬对比；保留适度中段对比与自然饱和度，降低黄金时刻 / 阳光 / 柔光的强度，避免“暖黄 + 泛光 + 高饱和”的叠加油腻；同时新增 `filmic`（胶片柔调）预设，给用户一个明确的“柔和”档位。

---

## 3. 从研究到实现

| 研究发现 | 算法 / 预设决策 | 代码位置 |
| --- | --- | --- |
| 分区系统：纹理范围 II–VIII；暗部需要可辨细节 | 新预设统一加入 **抬黑位 + 托阴影**；不再使用负 `shadows` 和硬 `contrast` | `effects/filmic.py`、`looks/presets.py` |
| 胶片 toe / shoulder；高光应柔和滚降 | `FilmicToneEffect`：pivot=0.75 以上的柔和高光肩部；`black_lift`、`shadow_lift`、温和 S 中段对比 | `effects/filmic.py` |
| 局部 tone mapping 会产生光晕；自然感包含细节与锐度 | 影调映射**逐像素**、无模糊 / 无局部对比；不额外锐化；测试验证邻域无关 | `effects/filmic.py`、`test_perceptual_stage7.py` |
| 普通饱和度让高彩过火；vibrance 优先低彩、保护肤色 / 高彩 | 新 `VibranceAdjustment`：OKLab 彩度、低彩权重、暖色保护、柔和色域压缩；预设中的 `saturation` 改为映射到它 | `core/oklab.py`、`adjustments/vibrance.py`、`looks/applier.py` |
| 高光过饱和显得“荧光 / 油腻” | 高光区按 `highlight_desaturation` 渐进降彩度；色域不足时只收彩度、不改色相 / 亮度 | `effects/filmic.py` |
| 暖色 / 肤色是记忆色；胶片适合柔暖 | 保留暖白平衡与黄金时刻，但显著降低强度；vibrance 默认暖色保护 0.65 | `looks/applier.py`、`looks/presets.py` |
| 自然感 = 平衡，不是压平 / 去色 | 保留中段对比（film contrast 0.06–0.62）和自然饱和度；花照平均彩度基本不变（0.1155 → 0.1172） | `looks/presets.py`、下节指标 |
| 摄影师 / 胶片调色：柔和对比、克制色彩、抬黑、暖调 | 重写 7 个预设，新增 `filmic`（胶片柔调）；降低旧版 golden/dramatic 的阳光 / 暖调 / 保饱和强度 | `looks/presets.py` |

### 3.1 `FilmicToneEffect` 具体算法

逐像素处理 sRGB 编码亮度 `L`：

1. 高光肩部：`L > 0.75` 时 `L' = 0.75 + (L-0.75)/(1 + 3.5·rolloff·strength·(L-0.75))`；
2. 温和中段对比：`L' += contrast·strength·L'(1-L')(L'-0.5)`（端点不变）；
3. 阴影托举：`L' = L'^(1 - 0.42·shadow_lift·strength)`；
4. 黑位抬升：`L'' = floor + (1-floor)·L'`，`floor = black_lift·strength`；
5. 以亮度比例映射回 RGB（保持色相 / 彩度比例）；高光按 `highlight_desaturation` 逐渐降彩度；
6. 超 sRGB 色域时，把彩度向当前亮度柔和收缩，避免单通道先撞墙。

纯黑会落到 `black_lift·strength`（例如 0.018），纯白会落到约 0.92–0.95 的柔白，而不是 0 / 1 两端硬截断。

### 3.2 `VibranceAdjustment` 具体算法

1. sRGB → 线性 RGB → OKLab；得到 `L`、`C=√(a²+b²)`、`h`；
2. 彩度饱和权重 `sat_weight = 1 - 0.70·smoothstep(C / 0.20)`：低彩多提、高彩少提；
3. 暖色保护 `warm_weight = 1 - warm_protection·exp(-(Δh/32°)²)`，中心约 55°（OKLab 色相，橙红 / 肤色带）；
4. `factor = 1 + amount·0.60·sat_weight·warm_weight`；只改 `C`，保持 `L` 与 `h`；
5. OKLab → 线性 RGB；越界时保持亮度 / 色相，只收缩彩度；再转回 sRGB。高光余量按原有机制保留。

### 3.3 风格预设重构（8 个）

| 预设 | 定位 | 主要变化 |
| --- | --- | --- |
| `natural` 自然 | 克制基础优化 | filmic 0.8 + vibrance 0.12 + soft glow 0.035；不用硬对比 |
| `vivid` 鲜明 | 明快但不油腻 | filmic + vibrance 0.34 + foliage 0.28；高光肩部、抬黑 |
| `rich` 浓郁 | 有层次、偏深 | filmic contrast 0.44、vibrance 0.42、foliage 0.36；不再压死阴影 |
| `golden` 暖阳 | 柔和暖阳 | 温度 0.12（旧 0.18）、sunlight 0.26（旧 0.36）、golden 0.22（旧 0.28）、glow 0.10（旧 0.16） |
| `cinematic` 电影 | 偏冷阴影、柔和电影感 | 低彩 vibrance 0.16、filmic contrast 0.26、轻微暖光 |
| `airy` 通透 | 明亮空气感 | 抬黑 0.025、shadow_lift 0.32、低对比 filmic、vibrance 0.18 |
| `dramatic` 戏剧 | 大胆但柔和的戏剧感 | filmic contrast 0.62、rolloff 0.58、抬黑 0.014、shadow_lift 0.18；不再用负阴影 / 硬对比 |
| `filmic` 胶片柔调（新） | 柔和 / 哑光 | 抬黑 0.030、shadow_lift 0.30、rolloff 0.55、contrast 0.14、高光降彩度 0.26、暖调 0.04 |

`StylePreference` 的字段保持兼容（saturation / contrast / warmth / glow / foliage / sunlight，各 [-0.5, 0.5]），但语义升级：

- `saturation` → OKLab 自然饱和度（不再是无差别全局饱和）；
- `contrast` → 胶片柔调中段对比（不再直接乘硬对比，不会压低黑位 / 抬爆高光）；
- `warmth` → 白平衡暖度；
- `glow` / `foliage` / `sunlight` → 对应效果强度；阳光半径更大（0.55）、默认更柔和。

---

## 4. 验证：新旧对比

对照对象：

- 旧版：第六阶段 `golden 1.0 + saturation 0.12 + contrast 0.10`（用户反馈“偏硬 / 死黑 / 油腻”的版本之一）；
- 新版：第七阶段 `golden 1.0 + Preference(saturation=0.12, contrast=0.10)`（同样“更饱和 / 更高对比”的偏好，但走 filmic + vibrance）；
- 花照：用户提供的真实花照（不提交仓库）；合成风景：`examples/output/demo_synthetic_source.jpg`（程序绘制，非真实照片）。

### 4.1 指标（本地实测）

花照（2508×1672）：

| 指标 | 第六阶段偏硬版 | 第七阶段柔和版 | 变化 |
| --- | --- | --- | --- |
| 平均亮度 | 0.333 | 0.374 | 更通透 |
| 亮度 P05 | 0.012 | 0.043 | 暗部显著抬升 |
| 亮度 < 0.02 的像素 | **13.79%** | **0.00%** | 死黑消失 |
| 三通道均 < 0.02 的像素 | **13.29%** | **0.00%** | 死黑消失 |
| 任一通道 ≥ 0.995 的像素 | 33.99% | 30.84% | 高光更柔和 |
| 平均 OKLab 彩度 | 0.1155 | 0.1172 | 色彩基本保留（没有洗白） |

合成风景（1200×800）：

| 指标 | 第六阶段偏硬版 | 第七阶段柔和版 | 变化 |
| --- | --- | --- | --- |
| 平均亮度 | 0.277 | 0.326 | 更通透 |
| 亮度 P05 | 0.090 | 0.138 | 暗部抬升 |
| 亮度 < 0.02 的像素 | 0.03% | 0.00% | 死黑消除 |
| 任一通道 ≥ 0.995 的像素 | 0.81% | 0.64% | 高光更柔和 |
| 平均 OKLab 彩度 | 0.0573 | 0.0571 | 色彩基本保留 |

> 指标只是代理：`bright_any_ge_0.995` 统计的是任一通道接近满值，花照的橙红通道本身就很浓；新版没有靠整体去饱和来“降油腻”，平均彩度基本不变，同时死黑归零、高光裁切下降。

### 4.2 图像对照

![合成风景：原图 / 第六阶段偏硬 / 第七阶段柔和 + 天空调色](images/demo_old_vs_new.jpg)

> 合成风景对照图（可随代码复现：第六阶段偏硬版来自 `27710f3` 附近的 `golden + sky_tone`；第七阶段为当前 `apply_look("golden") + sky_tone`）。真实花照的新旧对照只在本地 `build/comparisons/flower_old_vs_new.jpg`，不提交用户照片。

肉眼观察：

- 花照旧版的背景接近纯黑、暗部绿丢失，花瓣高光发亮发黄；新版背景重新有绿色与层次，橙红仍饱满，但高光更柔、暗部有空气感。
- 风景旧版天空更深更硬、暗部更沉；新版整体更通透、天空仍保留蓝色与层次，暖光更柔。
- 新版并非“全图发灰”：中段对比仍存在，平均彩度保留，`dramatic` 的中段对比（filmic contrast 0.62）仍明显高于 `natural`（0.08）。

### 4.3 自动化测试

- `test_perceptual_stage7.py`（11 个新测试）：
  - OKLab 往返、中性轴、色域压缩保持亮度；
  - 胶片柔调恒等 / 参数校验 / 抬黑 / 托阴影 / 高光肩部 / 单调性 / 中段对比 / 高光降彩度 / 邻域无关（无光晕）；
  - 自然饱和度恒等 / 校验 / 低彩多提高彩少提 / 暖色保护 / 亮度与色相保持 / 负值降彩 / 色域安全；
  - 8 个预设全部使用 filmic + vibrance、无旧硬对比 / 负阴影 / 普通饱和度、合成测试图无死黑 / 极暗像素；`filmic` 比 `dramatic` 更柔、抬黑更多；
  - Agent 工具可添加 `filmic_tone` / `vibrance`；参数错误被拒。
- 更新后的 `test_style_stage6.py`、`test_cli.py`、`test_agent_tools.py`、`test_effects.py`、`test_adjustments.py` 覆盖新预设计算 / 历史 / 审计 / 守卫预检 / 训练样本 / CLI / 工具目录。
- 全套 **269 个测试通过**（第七阶段分支）。

---

## 5. 局限与未做

- 这是**基于文献与实践的工程先验**，不是对人类视觉系统的严格建模，也没有训练审美评分 / 偏好模型；自然感与“好看”仍受图片内容、观看设备、个人偏好影响。
- 参数通过少量测试图（用户花照 + 合成风景）人工调参；不同场景（人像肤色、雪景、夜景、霓虹）需要继续验证；`vibrance` 的暖色保护对橙色花木同样生效，若要让花更艳可降低 `warm_protection` 或提高 `saturation` 偏好（但可能回到更“油腻”的风险）。
- 指标（死黑比例、高光裁切、平均彩度、P05）只是代理；它们不能替代肉眼审美判断，也不构成“人类大脑接受”的证明。
- 没有真正的局部 tone mapping / 去雾 / 清晰度；我们刻意避免局部对比带来的光晕。未来如需局部光影，应使用蒙版与更温和的算子，并验证边缘光晕。
- 审美学习、自动选择预设、按用户画像自适应仍在后续（用户计划在 Jetson 上自行训练；当前只提供数据格式、模型接口与确定性算法）。
- 内容边界不变：仍然是**非生成式**后期，不替换天空 / 不凭空添加太阳实体 / 不增删物体；`experiment/content-edits` 分支仍只是设计稿。

---

## 6. 参考资料

1. *Basic Photographic Materials and Processes* — Zone System 节选（0–X 分区、I–IX 动态范围、II–VIII 纹理范围）。[archive.org PDF](https://www.archive.org/download/photography_and_filmmaking_ebooks/Basic_Photographic_Materials_and_Processes.pdf)
2. Ansel Adams / Zone System 背景与高光细节实践。[Photo Review PDF](https://www.photoreview.com.au/wp-content/uploads/2021/08/pr89_photo_review_sep-nov-2021_pdf_edition.pdf)
3. SideFX Houdini — Tone Map：filmic 曲线的 toe / linear / shoulder、Hable Filmic 高光滚降与 toe 抬暗部。[docs](https://www.sidefx.com/docs/houdini/nodes/cop/tonemap.md)
4. colour-hdri — Hable (2010) filmic tonemapping 参数（shoulder / toe）。[docs](https://colour-hdri.readthedocs.io/en/v0.1.8/generated/colour_hdri.tonemapping_operator_filmic.html)
5. S. Y. Choi, M. R. Luo, M. R. Pointer, “Modelling Image Naturalness”, CGIV 2007。[article](https://library.imaging.org/cgiv/articles/4/1/art00029)
6. Cho et al. (2009) 图像自然感研究综述（记忆色、锐度、色彩丰富度、阴影细节）。[HAL thesis PDF](https://theses.hal.science/tel-03167442v1/file/LE_2020_archivage.pdf)
7. B. Ottosson, “A perceptual color space for image processing”（OKLab）。[article](https://bottosson.github.io/posts/oklab/)
8. “Saturation vs Vibrance”（低彩多提、保护肤色 / 高彩、避免通道撞墙）。[img.ly glossary](https://img.ly/glossary/saturation-vs-vibrance/)
9. Apple 自动增强专利 US20130329995（vibrancy 伪代码、皮肤掩码保护）。[Google Patents](https://patents.google.com/patent/US20130329995)
10. Darkroom — How to Make Photos Look Like Film（柔和对比、克制色彩、暖调偏移、faded blacks）。[guide](https://darkroom.co/help/guide/vintage-film)
11. *The Long Goodbye* booklet（Vilmos Zsigmond 谈色彩“太饱和、太完美”，追求眼睛看到的柔和色彩）。[archive.org PDF](https://archive.org/download/arrow_films_booklets/The%20Long%20Goodbye.pdf)
12. “Real-Time Tone Mapping: A Survey and Cross-Implementation Hardware Benchmark”（局部 tone mapping 的光晕 / 发灰问题）。[IEEE 9356757](https://ieeexplore.ieee.org/abstract/document/9356757/)
13. “Color rendering in high dynamic range images”（人眼适应、忠实再现偏灰、自然感平衡）。[IEEE 6703710](https://ieeexplore.ieee.org/document/6703710)
14. *The Filmmaker's Handbook*（高伽马 harsh / 低伽马 flat 的权衡）。[archive.org full text](https://archive.org/stream/the-filmmakers-handbook/the-filmmakers-handbook_djvu.txt)

> 引用均为外部资料；本项目只借鉴其定性原则与经典曲线思路，算法实现为独立编写，未复制代码或受版权保护的素材。
