# Titan Outpost 汉化项目

## 游戏信息
- 原名：Titan Outpost
- 中文名：泰坦前哨站（暂译）
- 开发与发行：The Boar Studio
- 发行平台：Steam，2019 年 8 月 9 日发行
- 引擎：Unity 2017.4.40f1 / Mono（本机资源及托管程序集）
- 本机 Steam Build ID：20290022
- 原语言：英语（界面、语音、字幕）

## 游戏简介

2077 年，地球的能源危机将人类推向富含碳氢化合物的土卫六。玩家受国际自治太空协会派遣，在这款硬科幻角色扮演游戏中建设基地、管理队员、培养角色能力，并探索卫星、收集资源。 [Steam 商店](https://store.steampowered.com/app/944180/)

## 汉化目标
- 范围：界面、剧情与可辨认的图片文字
- 目标语言：简体中文
- 图片文字翻译：启用

## 图片文字流程
- 选择记录：`localization_project.json`
- 启用时：常规解包 → `game-image-extract` → `game-translate`（常规/图片数据集独立）→ `game-image-repack` → 引擎回填。

## 技术栈
| 环节 | 工具 | 版本 |
|------|------|------|
| 提取 | UnityPy、dnSpy.Console、Mono.Cecil | UnityPy 1.25.4 |
| 翻译 | 共用 `translation_workflow.py` | custom / API |
| 回填 | UnityPy、Mono.Cecil、Noto Sans SC | UnityPy 1.25.4 |

## 文本提取
- `TitanOutpost_Data/sharedassets1.assets` 中 PathID 4026 是 Pixel Crushers 对话库，含 64 个对话。资源还包括场景和预制件的 uGUI、邮件、谈判、物品、研究、教程和任务文本。
- 从工作区运行 `pwsh -File Projects/titan-outpost/extract_managed.ps1` 和 `python Projects/titan-outpost/extract_text.py`。Mono.Cecil 按方法令牌与 IL 偏移记录写入已确认界面接口的字面量。UnityPy 按资源文件、PathID 和字段提取，修正了旧版托管 `string[]` 生成的类型树。
- 初次验收共 12,204 条，选定显示字段全部解析成功。单列 CSV、源文哈希、每个出现位置的哈希以及逐条上下文均已校验。相同字面在不同资源位置保留各自记录。
- 角色、任务、地点、物品的查找键须保留英文，译名在展示入口应用。跳过确认属于编辑器占位的日志及字幕空壳文案。调用其他接口、跨语句拼接或从 Lua 拼接的动态文本仍可能存在英文。

## 图片文字提取

- UnityPy 从已枚举的 Unity 资源导出 2,371 张候选 `Texture2D`，无导出失败。排除了 954 张按尺寸或命名可识别的生成贴图与极小纹理，逐个资源身份和排除理由保存在工作目录。
- GPU PP-OCRv6 medium 扫描了去重后的全部 2,278 张。524 张进入本地 Qwen3-VL，2 张因极小字直接进入对话视觉复核。另有 1,752 张排除于当前复核队列，抽查之外的纹理未逐图确认。策略见 `image-ocr-policy.json`。
- 导出来源保留文件名与 PathID。附加 Sprite 关系清单记录 699 张候选贴图上的 852 个 Sprite 引用，用于回填时核对图集和动画帧。
- 对话视觉复核覆盖全部 526 张入队图。导出 391 条去重原文和 833 处画面位置，包含教程截图、招牌、终端状态、物品标签和动画帧。107 张图片含未能可靠转写的区域，映射保留其 ID 和已确认部分。滚动动画的共同区域逐像素核对后复用原文。

## 翻译
- 配置与文体见 `TranslateFiles/config/project.json`。正文术语已完成 22 批提取、31 批四维审校并冻结于 `TranslateFiles/glossary/r3/freeze_e15897a9/built/`。已核对设备文本及状态面板，Polymer Cracker 单复数统一译为「聚合物裂解器」。
- 150 条试译已完成校准。12,204 条正文草稿已全量通过程序校验。草稿返修后仍失败的 32 条已依据绑定原文恢复换行，其中 2 条定位到句间，另有 1 条代码示例恢复了被误写为字面转义的回车。
- 保留邮件的 `NEWLINE`、Unity 富文本标记及 Pixel Crushers 的 Lua、变量和强调标记。作为对白和判定选项显示的方括号文字按语境处理。
- 常规文本经独立润色、逐条六维审校和 28 项标准档裁决后正式导出。`TranslateFiles/reports/final_validation.json` 绑定 12,204 条原文和译文，结构及术语校验通过。语境有意保留的英文标识与混合语言字段仍需结合界面核对。
- 391 条图片译文在隔离子工程中完成独立润色、六维审校及标准档裁决，正式导出至 `titan-outpost_images_text_translated.csv`。术语与结构验收见子工程的 `TranslateFiles/reports/final_validation.json`。

## 回填
- `repack_text.py` 已通过 62 个 Unity 资源文件内 5,191 个目标对象的无修改序列化校验。含中文样例的暂存资源再次读回，目标文字与其他资源对象均一致。
- `repack_managed.ps1` 按方法令牌和指令位置核对 1,232 个字面量。暂存程序集写出后逐处读回，包含中文样例。
- 任务与角色使用独立展示名。地点及物品的原键保留，暂存程序集已验证 5 个地图或地点展示入口及 7 个物品名展示入口的注入。
- `repack_fonts.py` 使用 Noto Sans SC 的简体字形补足 15 个嵌入字体，TrueType 字体保留原字形及映射。CFF 格式的 Hack 字体以静态字体补足，等宽显示仍需实机核对。
- `repack_text.py --out <新工作目录> --textures <通过复核的图片清单>` 把常规文本、字体和通过成图复核的贴图合入 Unity。`repack_managed.ps1 -Staging <同一工作目录>` 回填托管程序集。两个入口分别写出原件与载荷的 SHA-256。
- 正式本机版对 65 个 Unity 资源文件中的 4,914 个对象和 `Assembly-CSharp.dll` 的 1,232 个字面量完成写出读回。已再次从 Steam 安装目录读回主菜单「新游戏」、开场对白及 29 张贴图。贴图保留原尺寸、原压缩格式与 mipmap 层数，Sprite 引用未改动。
- `install_local.py --stage Work/local-test-build` 已同步到本机 Steam Build 20290022。66 个安装文件和各自原件备份的 SHA-256 均通过核对。载荷、原件备份和清单位于 `Work/local-test-build/`，安装记录为 `local-install.json`。只同步资源与程序集，存档和设置保留在原位置。
- 从 Steam 原有入口启动即可测试。实机检查待用户执行，建议依次查看主菜单、新游戏开场对白、任务与地图、教程说明和终端面板的字体及排版。

### 2026-12-05 本机反馈修正

- 根据实机截图，调整 `level1` 和 `level6` 中 18 个特质说明框，关闭自动缩字并统一为 20 个 Unity 字号单位，扩展文字区。用内嵌 Jupiter 字体逐条测量，最长说明在预留余量的宽度内为两行。
- `feedback_ui.json` 记录捏脸的动态分类、滑块及颜色标签和 2 条场景门禁提示。Cecil 只在 15 个文字显示调用处接入 63 项标签。Unity 提示修改绑定 `ShowLine` 回调和原文。Jupiter 已补足这批中文需要的字形。
- 运行 `python repack_feedback.py --out Work/feedback-2026-12-05` 构建在 v1.0 上的本机增量，再运行 `install_local.py --stage Work/feedback-2026-12-05`。已验证 6 个更新文件、对应 v1.0 备份及其余 60 个安装文件哈希，静态读回通过。本次实机复测待进行。

### 2026-12-05 游戏内动态文字补译

- 补译底栏 14 个快捷键提示、任务日志空列表与 10 条抵达或疲劳记录、前哨站库存与产量、甲烷储存、时间面板的工作选项和预计事件。将任务日志的「启用」页签改为「进行中」。旧档记录在呈现时按原文补译，保留时间戳与颜色。
- `runtime_feedback.json` 记录场景绑定及受影响的托管方法。运行 `python repack_runtime_feedback.py --baseline Work/feedback-2026-12-05/local-install.json --out Work/runtime-feedback-2026-12-05` 构建增量，再运行 `python install_local.py --stage Work/runtime-feedback-2026-12-05` 同步。已安装到本机，读回验证 87 处托管字符串、4 个旧档日志显示路径和 24 个 Unity 对象，实机画面待复测。

### 2026-12-05 游戏界面漏翻排查

- 从已安装的程序集筛查 480 个含英文候选项的界面、提示和日志方法，沿显示链补译轨道、无人机、地图、建造、研究、资源、谈判、交易、存档等界面。保留卫星、货船、地点和物品的内部键，只在已核对的显示位置转换名称。货船编号与玩家选择的存档名继续由游戏提供。
- `gameplay_ui_sweep.json` 记录文字和显示位置。执行 `python repack_runtime_feedback.py --spec gameplay_ui_sweep.json --baseline Work/feedback-2026-12-05/local-install.json --baseline Work/runtime-feedback-2026-12-05/local-install.json --out Work/gameplay-ui-sweep-final` 构建，再运行 `python install_local.py --stage Work/gameplay-ui-sweep-final`。本机回填已读回 144 个方法内的 456 处文字、29 个名称显示位置及两份资源内的 6 个字体。独立调用验证卫星名、带编号的货船、未知轨道名及上一轮旧档日志显示。游戏画面的排版和触发状态仍待复测。

### 2026-12-05 研究说明字号

- 研究面板共用的正文固定为 26 个 Unity 字号单位并关闭自动缩小。正文框保留原顶部位置，下边缘移到统计项上方。以游戏内嵌 Jupiter 字体测量 24 个研究条目的未完成和已完成说明，并计入「研究完成」尾注。48 种状态均通过离线排版估算，游戏画面待复测。
- 运行 `python repack_research_font.py --out Work/research-font-2026-12-05` 构建，再运行 `python install_local.py --stage Work/research-font-2026-12-05` 同步。已安装并读回校验 `level1` 内的正文样式与矩形。

## 图片文字合入

- `prepare_texture_layout.py` 按 `texture_selection.json` 和已校验译文准备区域。由 `staged_patch.py` 分别生成清字底图和中文成图，两轮实际视觉复核，使用 `collect_verified_patch.py` 收集通过项。字体为 Noto Sans SC。图像绑定、出图哈希、复核理由与源文疑点见 `ImagePatch/static-qa.json`。
- 本机版合入 29 张贴图及 86 处图片文字，包括教程示意、操作面板、舰船和空间站终端。五对颜色层和发光层使用相同绘字区域与字号，并核对字形起始像素。

## 已知问题

- 仍有贴图使用原图，包括滚动动画、复杂场景标牌及有残字或字太小的候选。谈判示意图的 IPMS 数值实际显示为问号，该图保留原样。未确认的小字、原配音和部分运行时拼接的英文也可能出现。
- 资源与文件校验通过，实际显示、字体与存档兼容性待用户测试。不同场景的「Load Game」仍有「读取游戏」「载入游戏」「加载游戏」几种译法。

## 版本记录
- 2026-11-28 - 初始化汉化项目工作区（start-translate skill）
- 2026-11-28 - 完成常规文字和已确认图片文字的独立审校。构建并同步本机测试版。

## 对外发布

- [v1.1](https://github.com/zfyu222/titan-outpost-hanhua/releases/tag/v1.1) 的补丁包为 `泰坦前哨站_子非鱼汉化1.1.zip`，支持 Windows Steam Build 20290022。放大特质和研究说明，补译角色外观、任务日志、时间面板、轨道、无人机、建造与交易等界面的文字。完整安装载荷、校验表与玩家说明见 [v1.1 发布资料](Dispatch/v1.1/)。
- 补丁下载及玩家安装说明见 [GitHub Releases](https://github.com/zfyu222/titan-outpost-hanhua/releases/)。首发载荷对应 Windows Steam Build 20290022，继续通过原版 `TitanOutpost.exe` 启动。
- 首发补丁为 `泰坦前哨站_子非鱼汉化1.0.zip`，日期 2026-12-01。载荷包含 65 个 Unity 资源文件和 1 个托管程序集。ZIP 校验、安装、重复安装、卸载和损坏载荷拒绝已通过隔离回放。补丁覆盖 12,204 条常规文本及 29 张贴图，其他贴图见「已知问题」。
- ZIP 的 SHA-256 为 `a4bff9576800fa1ec61c6987b05450fb9856ef7a1433face4873950031bfd0d3`。GitHub 附件显示中文名，浏览器保存名为 `Titan-Outpost-Zifeiyu-Hanhua-1.0.zip`。反馈使用 [GitHub Issues](https://github.com/zfyu222/titan-outpost-hanhua/issues)。
- [发布封面](Dispatch/Artwork/title.png)根据 Steam 官方横幅制作，标题与署名已目视检查。素材来源和制作记录见 [来源记录](Dispatch/Artwork/source.json)。

## 开发与构建

- 可编辑译文见[常规译文](titan-outpost_text_translated.csv)和[图片译文](titan-outpost_images_text_translated.csv)。资源定位见[常规映射](titan-outpost_text.mapping.json)、[图片映射](titan-outpost_images_text.mapping.json)及[图片静态复核](ImagePatch/static-qa.json)。
- 克隆 [StaticHanHua](https://github.com/zfyu222/StaticHanHua)，将本工程放在其 `Projects/titan-outpost/` 下。为本工程建立 `Game/` 目录联接，指向本人拥有的未修改 Windows 版 Steam Build 20290022。构建依赖 Python 3.12、UnityPy 1.25.4、UnityPy 类型树生成依赖、fontTools、Pillow 和 Noto Sans SC。将 Mono.Cecil 0.11.4 的 DLL 放在脚本指定的 `Tools/BepInEx/BepInEx.Core/bin/Release/netstandard2.0/` 位置。
- 在工程目录创建 `Work/`，运行 [extract_managed.ps1](extract_managed.ps1) 和 [extract_text.py](extract_text.py) 生成本地原文。确保原文 SHA-256 与常规映射中的 `source_sha256` 一致。随后按前文命令运行 [repack_text.py](repack_text.py) 和 [repack_managed.ps1](repack_managed.ps1)。构建脚本会按资源身份核对原文并回读验证载荷。工作目录需使用未修改的游戏资源。
- 贴图可用 [survey_assets.py](survey_assets.py) 的 `images` 模式导出。图片处理使用 [prepare_texture_layout.py](prepare_texture_layout.py)、[选图规则](texture_selection.json) 和工作区 `Tools/image_text/`。完整重建还需要本地图片原文、图片快照、清字与绘字配置、正式图片译文验收报告和成图视觉复核。公开的静态复核记录可用于核对选图、区域和成图哈希。
- v1.1 从 `Dispatch/PATCH_MANIFEST.json` 对应的 v1.0 载荷依次应用[角色特质和门禁修复](repack_feedback.py)、[动态界面修复](repack_runtime_feedback.py)及[研究字号修复](repack_research_font.py)。命令见「回填」。[第一轮文字配置](runtime_feedback.json)与[界面排查配置](gameplay_ui_sweep.json)分别记录动态文字绑定。各阶段的本机安装回执由 [install_local.py](install_local.py) 生成，后续阶段用回执验证上一轮安装文件。
