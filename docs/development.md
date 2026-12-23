# 开发与交接

## 哪些目录是日常运行所需的

| 目录 | 职责 |
|---|---|
| [src/guqin](../src/guqin/) | 数据读取、特征、语法、视觉与角色索引、图例、复读、校对数据转换 |
| [scripts](../scripts/) | 保留原有命令和 uv 依赖声明，另含数据打包与维护工具 |
| [data](../data/) | `reviews` 已授权回传，`baselines` 冻结预填，`samples` 建库输入，`knowledge` 构形知识，`jianzipu13k` 精简包及修正表 |
| [web](../web/) | 神奇秘谱首页交互、历史网页模板与复校说明 |
| [仓库技能](../.github/skills/jianzipu-recognize/SKILL.md) | 视觉会话工作流及判读图鉴 |
| [experiments](../experiments/README.md) | 实验脚本、固定试卷、历史结果；不作为日常建库输入 |
| [tests](../tests/) | Python 和 Node.js 回归测试 |

日常依赖方向：Skill → CLI → 识谱引擎 → 数据。网页打包还需要 `web`。实验可以调用引擎，反过来不允许。六列证据的正式副本为 [refs.json](../data/samples/columns/refs.json)，旧实验重跑产物不自动替换它。

批量识谱默认每个子助手负责相邻两页；谱字密集或夹注复杂时可单页处理。每组使用独立运行目录，按页交付识读和疑点。主会话核对页序、框号和跨页承前，统一生成基线，不让多个子助手同时写整书文件。

发现新的谱本异写后，按原图回查同谱已识别页，不能只搜旧标签或只看发现页。对照同形字和反例，区分单独动作与复合写法，交付时列明实际覆盖范围及未决项。

校对页只维护 `data/baselines` 中的版本化 JSON。HTTP 直接读取；[离线生成命令](../scripts/book_offline.mjs)按首页版本生成 `output/sqmp/` 下的 JS，仅用于双击打开，不入 Git。

## 换机自检

使用 Node.js 24、uv 和 Python 3.12。在仓库根目录启动支持看图的 CLI，按[识谱使用说明](../README.md#在-cli-里试读新谱m5)操作。自动模式从 `data` 重建缺失的小库和双索引，不需要原始 ZIP、旧 `output` 或实验目录。提交前可运行：

```powershell
uv run --python 3.12 --with numpy==2.4.2 --with pillow==12.1.1 python -m unittest discover -s tests
node --test .\tests\result.test.mjs
```

命令名不变；旧命令引用根目录两个评审 JSON 时，若旧文件不存在，会读取 `data/reviews` 中的对应文件。新命令请明确使用新路径。旧的六列、整页、天闻阁疑字回传格式不同，不可混用。

## 哪些文件不能只放在本机

- `output/library`、`output/indexes` 是可重建缓存。手工指定的旧索引保留原路径，不移除，不作为跨机依赖。
- 新任务使用 `output/runs/<独立名称>`，临时诊断放 `output/temp`。**不能把整个 `output` 当缓存删除**。整理前的运行目录仍可能含唯一的校记或图像。
- 一次模型运行结束后，保留初读、终稿、判读依据、当次检索证据、模型及输入来源。固定输入按 SHA-256 去重，归入[实验归档](../experiments/README.md#实验归档)。未获公开授权的原图、回传或判读仅做私人备份。
- 琴人回传原件及修正表属于数据，不是实验输出。按[回传流程](superpowers/plans/2026-12-20-guqin.md#当前流程与交接2026-12-22)核对。另一台电脑独有的 M3.5 盲读、裁决及冻结文件仍需从原机单独取回，不能从预填版替代恢复。

早期讨论与实验路线分别见[调研记录](guqin.md)和[历史计划](superpowers/plans/2026-12-20-guqin.md)。这些文件保留当时的阶段性判断。
