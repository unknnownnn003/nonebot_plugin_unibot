# UniBot 图片设计

UniBot 的图片采用 Native Arcade。保留 UniBot 标识、中文说明和查分布局。玩家资料、曲目与谱面、成绩与评级分别有固定区域。亮底承载数据，深色纹理边框、斜切面板和金色分隔线用于区分层级。

- B30、B50、旧框和日服历史榜使用固定五列。曲绘框按难度区分，成绩、状态和 Rating 都保留。chulist 固定十列，每页最多 500 张，并把外框计入高度限制。两类列表通过曲绘识别曲目，其他图保留曲名。
- 查歌、个人资料和单曲成绩共用页头和信息面板。推荐、查歌候选、猜曲和帮助沿用各自的内容布局，共用页头和外框。剧情继续使用 HTML 渲染，用同色系边框和标题分隔线保留长文阅读宽度。
- 公共渲染代码用 Pillow。静态资源通过 image_components 和 resources 读取。缺少额外资源时，页头使用纯色底，榜单使用普通曲绘。

## 版本与运行资源

Native Arcade 的额外资源来自本轮国服版本样本对应的 X-VERSE 2.40.00 A000，沿用先前私有 UI 包的部署方式。源文件位于 HDD 的 data/surfboard/texture。现有成绩和状态字形继续由原私有包提供。

| 文件 | 来源 |
|---|---|
| arcade/jacket-0.png 至 arcade/jacket-5.png | CHU_UI_Common_select_box_00.dds 上的六个难度窗，每个裁片 352 × 352 |
| arcade/header.png | 同图集裁切 [908,1240,1288,1508]，与白色混合亮化 |
| arcade/pattern.png | CHU_UI_Common_pattern_00.dds，96 × 96 原始纹理 |

资源安装在插件的 assets/ui 下，图片随私有发布包同步，Git 保留渲染代码与设计说明。运行时只读取小图。
