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

## 整书复核

准备批次时生成 `criteria.json`，含[本谱规则库](../data/knowledge/sqmp-rules.json)全部通用判据，不按题筛选。独读者只看无答案原图、必要位置和全量判据，不看候选、门禁清单或按旧读筛选的题图。锁卷后才查同版例图与门禁。除 `gate` 标记的首选规则，另查首选或备读有「涓七／蠲七」的谱字，以及「至、勾、历、蠲＋五」后另格六的组合。后者与至涓一样须附相邻框 `context`，对比 54-48 与 44-202，不因后续六直接定蠲。词表、低置信与抽查仍独立执行。

**仅实验，锁读后**显式执行 `--hints` 才按基线首选和备读匹配最新规则、生成 `hints.json` 并显示指定框的提示和异页例图。下例用旧稿复现「散涓七」的漏六风险。例字排除整批页，框号是定位，不是标准答案；若全部被排除会明确提示。未命中不能视为已通过识读。

```powershell
uv run --python 3.12 .\scripts\book_review.py .\data\baselines\sqmp-v23.json .\output\runs\提示示例 --pages 50
uv run --python 3.12 .\scripts\book_review.py .\data\baselines\sqmp-v23.json .\output\runs\提示示例 --hints p050-159 p050-173
```

单拨勾／打不靠抽样。先在无标签裁图上独立写 `hook`（`丁`、`勹`、`未辨`），再对照读法。`reason` 记录左撇、顶横和右竖的关系，不能由候选拼出笔形理由。`未辨` 只可保留低置信；已判笔形与单拨动作冲突须重新看图。程序只能检查字段一致性，不能证明独立看图。

「就与指徽」同样不靠抽样。先遮住动作和弦号，记录 `head`（`独体`、`分列`、`未辨`）。独体查就，分列须另找大指的捺和右列独立徽数；未辨保留低。对照 69-74 与 69-102、69-31 与 69-117。原读和新读任一命中都需提交，程序不自动改字。

谱字中「按／案／白」紧接拨弦动作、历或轮时，另列「绰按」检查；徽数后又写「上／卜／十」接动作时查「绰位」。两项都不依赖抽样。复核理由须说明与绰的区别：对照 59-49、59-69 省日，35-125 带日，59-130 指旁十无绰。筛查不自动替换。旧清单若因此变化，请在新目录重建并核对新增项。

第 20 页起整批复审，先独读并锁稿。按原 ID 合并整页读稿与匿名卷到 `readings.json`，覆盖指定页所有谱字和小字，不含正文与圈记。例如 `"p020-94":{"first":"大七勾五","reading":"大七勾五","grade":"中","reason":"勹撇接横，内五","blind":"大七勾五","alternatives":[]}`。小字不要求 `blind`；独读未辨填「待辨」，不要用基线补空。未传 `--readings` 仍可生成看图材料或运行提示实验，但不能提交裁决。

```powershell
uv run --python 3.12 .\scripts\book_review.py .\data\baselines\sqmp-v35.json .\output\runs\复核01 --pages 20 21 --readings .\output\runs\readings.json
uv run --python 3.12 .\scripts\book_review.py .\data\baselines\sqmp-v35.json .\output\runs\复核01 --pages 20 21 --readings .\output\runs\readings.json --decisions .\output\runs\复核01\decisions.json
```

清单合并原门禁、每页固定抽查、基线与各路异读、任一路存疑以及新出现的风险。保留旧读也必须裁决，争议项不能照搬原依据或整页二读理由。推翻一致项另填 `contrast`（不同的同类对照框 ID）。按框号提交，例如 `"p154-234": {"seen":true,"reading":"大九历六","grade":"中","reason":"左大与右九分列，厂头无回折，六另有点横两脚","head":"分列","li":"p010-92","bo":"p010-157"}`。`seen` 仅在实际看过原字后填写。历擘须给非自身、非低的同版历和擘例；至涓须附 `context` 数组，填实际核对过的相邻框号（按 `adjacent` 顺序）；词表外若判中须写 `source` 出处。改读与撤疑分别决定。

第二条命令复算基线与锁稿摘要、清单和记录。缺裁决不生成 `reviewed.json`。默认只写草稿和 `report.json`；正式整批交付须在第二条命令追加 `--publish`，从当前基线另存下一版和历史映射（目标须不存在），不切换首页。每轮用新目录。程序不能证明实际看图、出处有效或判读正确；直接写 JSON 不经过门禁，不能算通过。参见[配对回归与原图检索](../experiments/README.md#配对回归与原图检索)。

## 换机自检

使用 Node.js 24、uv 和 Python 3.12。在仓库根目录启动支持看图的 CLI，按[识谱使用说明](../README.md#在-cli-里试读新谱m5)操作。自动模式从 `data` 重建缺失的小库和双索引，不需要原始 ZIP、旧 `output` 或实验目录。提交前可运行：

```powershell
uv run --python 3.12 --with numpy==2.4.2 --with pillow==12.1.1 python -m unittest discover -s tests
node --test .\tests\result.test.mjs
```

命令名不变；旧命令引用根目录两个评审 JSON 时，若旧文件不存在，会读取 `data/reviews` 中的对应文件。新命令请明确使用新路径。旧的六列、整页、天闻阁疑字回传格式不同，不可混用。

## 批次归档与清理

每批在 `output/runs/<任务名>` 下独立保存初读、复读和终稿。把临时放大图、调试拼图放在 `output/temp/<任务名>`；如果某张图被用作判读证据，归档前移入批次并更新引用。不要用新一轮结果覆盖旧批次。

`pages.py --cli` 生成的 `crops` 可按同级 `result.json` 重建。先核对每页 `sha256`，再用原图及 `regions[].box` 按[原裁片逻辑](../src/guqin/pages.py#L224)生成 PNG；只移除与重建结果逐字节一致的裁片。缺原图、缺清单或有差异的文件原样保留。历史脚本若直接读取 `crops`，先恢复对应批次。例如在仓库根目录用装有 Pillow 的 Python 恢复一批：

```python
import hashlib
import json
from pathlib import Path
from PIL import Image

batch = Path(r"output\runs\full13\103\初读")
for page in json.loads((batch / "result.json").read_bytes())["pages"]:
    source = Path(r"output\sqmp") / page["source"]
    if hashlib.sha256(source.read_bytes()).hexdigest() != page["sha256"]:
        raise ValueError(source)
    (batch / "crops").mkdir(exist_ok=True)
    with Image.open(source) as image:
        for region in page["regions"]:
            path = batch / "crops" / f"{region['id']}.png"
            if not path.exists():
                image.crop(region["box"]).save(path)
```

## 哪些文件不能只放在本机

- `output/library`、`output/indexes` 是可重建缓存。手工指定的旧索引保留原路径，不移除，不作为跨机依赖。
- 新任务使用 `output/runs/<独立名称>`，临时诊断放 `output/temp`。**不能把整个 `output` 当缓存删除**。整理前的运行目录仍可能含唯一的校记或图像。
- 一次模型运行结束后，保留初读、终稿、判读依据、当次检索证据、模型及输入来源。固定输入按 SHA-256 去重，归入[实验归档](../experiments/README.md#实验归档)。未获公开授权的原图、回传或判读仅做私人备份。
- 琴人回传原件及修正表属于数据，不是实验输出。按[回传流程](superpowers/plans/2026-12-20-guqin.md#当前流程与交接2026-12-22)核对。另一台电脑独有的 M3.5 盲读、裁决及冻结文件仍需从原机单独取回，不能从预填版替代恢复。

早期讨论与实验路线分别见[调研记录](guqin.md)和[历史计划](superpowers/plans/2026-12-20-guqin.md)。这些文件保留当时的阶段性判断。
