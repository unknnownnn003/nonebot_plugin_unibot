# 随机段位与过段预测

## 指令与群功能

| 指令 | 段位 |
| --- | --- |
| `/随机一段`、`/随机1段` | CLASS Ⅰ Random |
| `/随机二段`、`/随机2段` | CLASS Ⅱ Random |
| `/随机三段`、`/随机3段` | CLASS Ⅲ Random |
| `/随机四段`、`/随机4段` | CLASS Ⅳ Random |
| `/随机五段`、`/随机5段` | CLASS Ⅴ Random |
| `/随机无限`、`/随机无限段`、`/随机∞` | CLASS ∞ Random |

以上指令支持带 `/` 或直接输入。随机段位使用综合插件登记的独立群功能键 `random_course`，准入、执行和通知均读取同一份群策略。`_plugins.unibot` 与 `_unibot.random_course` 都显式为 `true` 时才开放。新群和旧 v2 配置缺少单项键时均关闭。

- 本群群主、群管理员可用 `/开启功能 随机段位` 和 `/关闭功能 随机段位`。
- 若 UniBot 总开关未开启，由超级用户在目标群使用 `/插件开关 UniBot 开启`。
- 超级用户可在日志群使用 `/设置面板`，选择目标群后进入第 6 项「UniBot 随机段位」，回复 `开` 或 `关`，再回复 `确认`。

未绑定落雪时返回纯组曲。已绑定但接口异常时，组曲下显示一次「个人成绩暂不可用」。只有成功读取个人快照时才显示玩家、已有成绩及过段预测。部分谱面未游玩的行单独显示「未游玩」，其他已有记录照常显示。个人成绩按 `(歌曲 ID, level_index)` 匹配。

## 已核实规则

国服机台使用 X-VERSE-X `24500` 段位规则，落雪当前发布的国服曲库资源版本为 `24000`。随机段位以落雪原始曲库构造曲池，使用独立的机台规则版本和视觉资源。`services/random_course.py` 明确登记落雪 `24000` 和后续 `24500` 曲库均适用这套规则，其余版本须重新核实后登记。此映射不影响普通查询或 B50 分区。

| 段位 | 第一曲 | 第二曲 | 第三曲 | 初始 LIFE | 扣血条件 | 曲间恢复 |
| --- | --- | --- | --- | ---: | --- | ---: |
| CLASS Ⅰ | 10 | 10+ | 11 | 50 | MISS 每个扣 1 | +10 |
| CLASS Ⅱ | 11+ | 12 | 12+ | 50 | MISS 每个扣 1 | 无 |
| CLASS Ⅲ | 12+ | 13 | 13+ | 30 | MISS 每个扣 1 | 无 |
| CLASS Ⅳ | 13+ | 14 | 14+ | 500 | JUSTICE 及以下每个扣 1 | 无 |
| CLASS Ⅴ | 14 | 14+ | 15 | 300 | JUSTICE 及以下每个扣 1 | 无 |
| CLASS ∞ | 14+ | 15 | 15+ | 200 | JUSTICE 及以下每个扣 1 | 无 |

来源：

- [CHUNITHM Wiki：クラス認定(X-VERSE-X)](https://wikiwiki.jp/chunithmwiki/%E3%82%AF%E3%83%A9%E3%82%B9%E8%AA%8D%E5%AE%9A%28VERSE%29) 的 Random 行，最后核对于 2026-12-02。
- [SEGA X-VERSE-X 公告](https://info-chunithm.sega.jp/10804/) 用于版本时期交叉核对。
- 本地 `SDHD X-VERSE-X 2.45.00 A000` 的 `CourseDifSort.xml` 与 `CourseRule` 用于核对 CLASS 编号及 HDD 字段命名；Mate HDD 的 `SkillCategoryTableRecord.bin` 显示 GUARD/ABSOLUTE/CATASTROPHY 等是技能类别而非单一阈值。Random 选曲本身由机台按显示等级生成，因此运行时不依赖静态 HDD 歌曲名单；曲池始终来自当前落雪国服 Catalog。

Wiki 当前 Mate 页面把 CLASS Ⅳ Random 改为 LIFE 150，这是 Mate 的版本变更。机台升级时按对应版本重新核对段位规则。

## 曲池与随机

- 只接受当前落雪国服 Catalog 中 `eligible()` 为真、难度不是 WORLD'S END、且显示等级精确等于该轨要求的谱面。
- 不按定数自行划分显示等级；允许 BASIC、ADVANCED、EXPERT、MASTER、ULTIMA 中符合显示等级、配信日期和禁用状态者。
- 配信日期沿用项目规则：UTC+8 当天 07:00 生效；日期缺失或无效不额外限制。
- 三轨分别从各自等级池等概率抽取，使用独立随机选择；同一曲或同一谱面可以重复出现。HDD `isMusicDuplicateAllowed=true` 和 Wiki 的三连同一谱面记录均支持这一行为。
- 玩家 Rating、成绩、预测结果和是否游玩均不进入抽取权重。
- 每次使用随机段位时都读取当前共享曲库。管理员用 `/更新曲库` 同步落雪后，下次抽取会使用更新后的谱面，无需重启。

2026-12-02 对本地落雪国服公开曲库快照按上述规则复算：

| 段位 | 第一曲池 | 第二曲池 | 第三曲池 |
| --- | ---: | ---: | ---: |
| CLASS Ⅰ | 10: 207 | 10+: 131 | 11: 131 |
| CLASS Ⅱ | 11+: 163 | 12: 188 | 12+: 246 |
| CLASS Ⅲ | 12+: 246 | 13: 247 | 13+: 309 |
| CLASS Ⅳ | 13+: 309 | 14: 313 | 14+: 195 |
| CLASS Ⅴ | 14: 313 | 14+: 195 | 15: 137 |
| CLASS ∞ | 14+: 195 | 15: 137 | 15+: 24 |

这些数字只说明本地快照，不是静态规则；每次命令都从当前 Catalog 重新构造曲池。

## 分数反推与边界

国服普通谱面满分为 1,010,000。设总物量为 `N`，CRITICAL/JUSTICE/ATTACK/MISS 数为 `C/J/A/M`：

```text
score = floor(10000 × (101C + 100J + 50A) / N)
L = J + 51A + 101M
```

已知分数 `S`，令 `D = 1010000 - S`：

```text
D - 1 < 10000 × L / N <= D
floor(N × (D - 1) / 10000) + 1 <= L <= floor(N × D / 10000)
```

- 先限制 MISS 的候选闭区间 `max(0, ceil((Lmin − 51N)/50)) … floor(Lmax/101)`。固定 `M` 后，令 `n = N − M`，`lo = Lmin − 101M`，`hi = Lmax − 101M`。ATTACK 的可行区间为 `max(0, ceil((lo − n)/50)) … min(n, floor(hi/51))`。每个可行的 `A` 都有整数 `J` 落在 `[max(0, lo − 51A), min(n − A, hi − 51A)]`。
- 对每个可行的 MISS 值，用 ATTACK 区间两端和 `lo/51` 两侧的整数求极值。最后得到真实可行的 MISS、ATTACK、`J+A+M` 及损失上下界。若无可行解，则该分数与当前物量无法互证。
- 落雪个人 Score[] 当前无判定明细。若存在嵌套计数，四项须为非负整数、总和等于物量、回算分数等于最高分，才作为该分数的一个判定见证。
- 回归对 1 至 12 物量穷举四种判定，逐分数核对四组最小值与最大值，并核对不可达分数。计分定义也与结算实拍交叉核对。[计分参考](https://wikiwiki.jp/chunithmwiki/%E3%82%B2%E3%83%BC%E3%83%A0%E3%82%B7%E3%82%B9%E3%83%86%E3%83%A01) · [落雪 API](https://maimai.lxns.net/docs/api/chunithm) · [结算实拍](https://assets.st-note.com/img/1734935567-03qmBnNSUWJgiflFjQdXauED.png?width=1200)

## 技能标与历史字段边界

最高分、技能标和连击标各自证明一份历史表现。一轨能从多次表现中取最有利的已证明损失上限。两个字段的约束无需同时成立于同一局。较低分的 ABSOLUTE 局可以比高分 AJ 局有更少的非绝对正义，也可以出现少量 ATTACK 或 MISS。

| 国服技能时期 | 标记 | 已核对的强制结束条件 |
|---|---|---|
| 2024 / 2025 的 SUN PLUS、LUMINOUS 系技能 | HARD | MISS 20、MISS 10、JUSTICE 及以下 300、真・限界突破的証 MISS 10 |
| 同上 | ABSOLUTE / ABSOLUTE+ | 勇气之证及此前同类技能在 150 次结束，Joker 技能在 50 次结束 |
| 2026 / 2027 的 VERSE 系技能 | HARD / BRAVE | HARD 多来源同上，BRAVE 在 JUSTICE 及以下 150 次结束 |
| 同上 | ABSOLUTE / CATASTROPHY | JUSTICE 及以下达到 50 / 10 次结束 |
| 新旧已核实版本 | CATASTROPHY | 天地创造在 JUSTICE 及以下达到 10 次结束 |

达到阈值便失败，可靠 ABSOLUTE 完走的上限是 49 次。落雪没有技能 ID 和技能标获得日期。如果国服谱面的首次配信时间早于 2025-09-16 或缺失，则 `absolute` 同时考虑新版 50 与旧版 150，取共同成立的 149 上限。HARD 对低段 MISS 有保守上限 299，面对高段的 JUSTICE 及以下条件则无共同技能上限。来源无法识别的标记不进入数学推断。核对了 X-VERSE-X 2.45 A000 的 `103002–103007.txt`、SUN PLUS 2.16 的 `101004–101008.txt`、LUMINOUS PLUS 2.25 的 `101004–101008.txt` 与 `102004–102009.txt`。[国服 2026 更新](https://www.bilibili.com/video/BV1yseBzJEJX/) · [国服 2027 更新](https://www.bilibili.com/opus/1246701217918222337) · [SEGA 技能表](https://info-chunithm.sega.com/3299/) · [SEGA 继承说明](https://info-chunithm.sega.com/3937/) · [旧标对应关系](https://wikiwiki.jp/chunithmwiki/%E3%82%B2%E3%83%BC%E3%83%A0%E3%82%B7%E3%82%B9%E3%83%86%E3%83%A02)

- FC 保证零 MISS，AJ 保证零 MISS 和零 ATTACK，均可直接支撑一至三段。高段的普通 JUSTICE 仍扣损；AJ 保留独立证据，最高分可约束 AJ 局至少有多少普通 JUSTICE。AJC 和满分可直接证明高低段均零损失。
- 独立记录的分数也不能超过最高分。若最高分低于 FC 的 500,000、AJ 的 1,000,000 或 AJC 的 1,010,000，则相应标记不会提供数值证据。技能也按物量核对最低可能分数。这样拒绝的是不可共存的记录，合法的跨局记录仍有独立效力。
- 相近谱面从相同目录的有效普通谱面中，选定数差不超过 0.50 的最多 8 首不同歌曲。把其已证明上界按物量归一至目标，使用样本上四分位作为类比。至少 3 首才用于缺轨评估。Player Rating 仅在已有类比时提供整体成绩水平的弱支撑，既不反推目标分数，也不填补损失计数。

## 过段模拟

依次按轨扣除损失并应用前两曲的曲间恢复。回复上限为初始 LIFE，任一轨归零立即结束。以已知历史的上下界验证可支持的表现，区间中点没有统计意义。

| 结果 | 判定 |
| --- | --- |
| 过段希望很大 | 三轨均有直接历史证据支持过段，按已证明上界计算仍有至少 40% 余量 |
| 过段希望较大 | 三轨直接证据支持至少 15% 余量，或两轨有直接证据、另一轨类比支持且合计余量至少 40%，并由至少 5 首近谱样本或 Rating 佐证 |
| 有一定挑战 | 有可用证据但余量小、类比弱，或最高分区间横跨能过与不能过两种情况 |
| 过段难度较高 | 即使取每轨已有历史证据中最有利的下界，仍会耗尽 LIFE |
| 数据不足 | 至少一轨缺乏可用直接证据，且相近谱面少于 3 首。缺物量时可继续采用零 MISS 或明确技能等独立证据 |

这些阈值是面向历史证据的规则。快照没有逐局序列，无法测量复现率、耐力或尝试间波动。三轨分别曾经达到某个表现，与一次连续过段是两件事。群图只显示档位和简短免责声明。

## 资源与预览

正式采用选曲与结算布局。各轨左侧为曲目及谱面，右侧为个人最高分，三轨下方为过段预测。X-VERSE-X 2.45 A000 的实际版本背景按页头与正文裁切加色罩。大号 CLASS 徽章取自同一原盘图集，Ⅴ 与 ∞ 分别使用 162 × 116 和 184 × 138 原裁片。[SEGA 段位认定画面](https://chunithm.sega.com/play/coursemode.html) · [SEGA 结算画面](https://info-chunithm.sega.jp/8930/)

- 查询图片用 `image_components.player_images()` 取得名片、称号及角色等现有资源。页头直接缩放 `playerbar()` 的完整结果，保留 chulist 的名片比例、名称、等级、Rating、称号、角色和徽章。装备名片缺失时走共享组件原有回退。
- `song_images.chart_difficulty()` 将「是什么歌」原有的 `_difficulty()` 和 `_level()` 按原坐标关系封装。两处共用原生 LEVEL 底板、描边数字与小数位，显示等级为加号档时沿用原生右上角加号。
- 随机段位可传入 `course/difficulty-strip.png` 生成的高清难度条。五种难度共用一张 ImageGen 透明素材，利用现有难度色和字体着色排印。素材缺失时走原生横条。「是什么歌」仍使用原生难度字。

<details>
<summary>高清难度条的 ImageGen 提示词</summary>

> Create one reusable blank high-resolution difficulty nameplate skin for an arcade rhythm-game course card. Reference image is for visual context only: match the adjacent dark navy LEVEL plate, holographic pastel world background and angular selection/result panels. The generated image must be the single isolated horizontal badge only. Orthographic perfectly face-on vector-sharp silhouette, width about 5.2 times height, shallow clipped diagonal corners, compact satin dark graphite interior with no lettering, narrow cool-silver beveled rule and one restrained prismatic crystal slash near each short end. Keep the central 75% quiet, uniformly deep graphite, ready for white uppercase lettering applied later. Use almost neutral black, slate and pale silver so this one texture can be tinted for any difficulty. Arcadey, crisp, precise geometry readable at 250 × 50 pixels. Fill most of the canvas width, generous fully transparent space around the centered single bar. Text: none. No symbols, illegible lettering, logos, glow outside the silhouette, drop shadow, thick frame, tilted camera, grid, or additional UI. True alpha transparency around the one badge.

</details>

```powershell
python -X utf8 tools/preview_random_course.py
```

输出目录默认 `.tools/random-course-round3/`。一至五段及无限段都有全尺寸图，附未绑定、部分未游玩、接口异常、长曲名、五档预测及 QQ 会话缩略模拟。合成成绩由合法判定数生成，`predictions.json` 记录正式算法的输出。另有两张从实际渲染图裁出的组件对照，脚本检查组件不透明像素与共享渲染一致。第三轮验收以本地官方名片 `CHU_UI_NamePlate_00041009.dds` 作为示例，也可用 `--plate` 指定其他官方 PNG 或 DDS。

## 发布契约

- 依赖已正式登记 `random_course` 的综合插件版本。旧策略迁移保留原有选择，新键默认关闭。
- UniBot API v1 提供 4.7.0 的 27 项能力。UniBot 原生命令目录与 LLMChat 的公开快照各用所属仓库工具生成。LLMChat 运行时继续动态发现能力。
- 私有 UI 包包含 `assets/ui/course/` 的背景、六枚徽章和高清难度条。发布时使用 `tools/check_ui_assets.py` 校验整体资源清单。
