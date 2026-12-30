# 开发与交接

## 按页定向复核

校正图单页默认使用 [selective_review.py](../scripts/selective_review.py)。A 是已验框的冻结基线。以下示例用 V7 回放；新批替换路径和页码。每轮用新目录，不能把旧答案套到新顺序上。先按下节做叠框检查。外谱须经用户选择，`none` 不用外谱；分类器仅在获准时于冻结前附加提示。

```powershell
$r = '.\output\runs\selective144'
$batch = @('.\data\baselines\wzz-v7.json','144',$r,'--root','.\output\wzz')
python .\scripts\selective_review.py blind @batch
# 只发 B\blind*.png；按序回收连续汉字（可带末尾问号），空白分隔存为 $r\blind.txt
python .\scripts\selective_review.py contrast @batch --style twg
# 只发 C 中的分库图，按目标编号每题一个答案，存为 $r\contrast.txt
python .\scripts\selective_review.py judge @batch
# 按 tasks.json 回原栏裁决，写 $r\rulings.json
python .\scripts\selective_review.py finish @batch
```

`contrast` 可追加 `--focus p144-1148 p144-1133` 等重点框，不向盲读者透露。`judge` 对齐已锁定的读法、例图和检查项。D 由视觉读者逐框填写，例如 `{"p144-1154":{"reading":"大五七剔五","reason":"七折脚不兼作盖，斜穿单口，内五","checks":{"actionShape":"单口穿撇"},"status":"改判"}}`。未解决须写待核。`finish` 仅在确有人工确认时追加 `--confirmations 文件`，格式为框号到确认全文的映射，不允许用模型投票自动填入。未送审的框原样保留，定向审计不代替全量门禁。按下节绑定输出摘要并运行打包检查。

同版检索只使用冻结基线的前页校例。使用当前版本时自动读取同版确认快照；重放历史版本不加载新版快照，若当时使用过快照，须在 `contrast` 阶段用 `--references` 指定对应旧版快照。复算按实际目标与各库参考编号、标签和顺序核对，不把后续档案升版计为结果变化。

## 谱字复核门禁

先执行 `python .\scripts\review_sheets.py $base $images $overlay --overlay-only`，`$overlay` 为新目录。框由视觉读者在原栏指定，脚本不切字或挪框。红色为谱字，蓝色为小字，紫色为圈记，绿色为其他文字。逐页查看实际交付图的叠框，确认无漏栏、连字腰斩、夹注混入。空框或越界直接拦截；谱字任一侧两像素带的深墨占比超过 22% 时提示，单页至少三框且超过 15% 时停止制卷。阈值是批量错位预警，不是分框准确率。

试读只需锁定原栏首读，结合获准参考与 `local_audit.py` 复看冲突和疑项。重框试读用 `guqin.recut-draft/1` 记录上版摘要与重框页号；只允许同图、全新框号、未手校的页面，其他页保持不变，不得沿用复核标志。正式复核按以下流程另行执行。

下列路径示范单个已分框版本批次。`$base` 是冻结首读 JSON，`$images` 是对应校正 WebP 目录，`$run`、`$draft` 为不同的新目录。先给独立读者 `blind*.png`，不提供题号映射、校文和参考。回收按序匿名答案，每字一个连续串，疑项末尾加 `？`，用空白分隔。以下命令使用现有 Python 环境（NumPy、Pillow、微软雅黑）：

```powershell
python .\scripts\review_sheets.py $base $images $run
python .\scripts\review_sheets.py lock $run $run\blind.txt
python .\scripts\review_sheets.py $base $images $run\sheets --near
python .\scripts\review_sheets.py disagreements $base $images $run $run\disagreements $run\contrast.txt
python .\scripts\glyph_review.py $base $images $run $draft $run\rulings.json $run\contrast.txt
node .\scripts\book_gate.mjs
node .\scripts\book_offline.mjs
```

只有允许天闻阁时用 `--near`，可附锁定的同批近邻 JSON 路径（框号 → 读法 → `[编号字符串, 分数]`）。同一版图像的重新压缩也会改变排名；以当时实际展示的例号为准。`compare*.jpg` 只印框号不印旧读，避免锚定偏见；按图从左到右逐行对照。`contrast.txt` 每行 `框号 读法 两个图例数字编号用英文逗号分隔 可见笔画和差异理由`，禁止按标签机械填写。`disagreements` 会导出全部未解决分歧的高清单字放大卷及必填字段清单；`rulings.json` 必须覆盖全部分歧框（禁止跳过），并在命中经典易混项时提供 `checks`（`innerStrokes`、`topMark`、`actionShape`），否则 `glyph_review.py` 与 `book_gate.mjs` 均直接报错。仅显式填写 `status: "待核"` 且有笔画理由才保留低档待核，三路相符且无备读只到中档；分数仍是档内排序。用户交互后的冻结首选不是全新盲测。

生成的是候选稿。将 `review.json` 按新基线同名保存至 `data/audits/`，候选 JSON 放入 `data/baselines/`；将档案 `baseline` 和首页版本一起切换，档案设 `requireReview: true`，`review` 和 `baselineHash` 分别填审计文件及基线文件的 SHA-256 小写十六进制值。最后两条命令检验当前绑定，不能跳过。`glyphsReviewed` 只覆盖谱字，不得把小字、题署、正文也标成已审。已有整书专门门禁的谱本仍按原程序复核。图例源：Liu, yingkai [Jianzipu-13k](https://doi.org/10.5281/zenodo.24437901)，[CC BY 4.0](../data/jianzipu13k/LICENSE.txt)，仅本地裁图及编号对照。

本地打包及 GitHub Actions `Book review / evidence` 校验覆盖、同源图像、锁卷摘要、图例编号、改判及置信度等；后者需在仓库规则中设为必需检查并保护默认分支，才能阻止带失败结果合并。摘要用于检测漂移，不证明人看过图；人工裁决和审查仍不可少。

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

同读与全书索引每次打开时取当前校文，不维护读法映射。仅改读、置信度或备读不重算图像。改框、增删谱字、换图或修改视觉特征后，在仓库根目录运行 `uv run --with pillow --with numpy python .\scripts\book_neighbors.py`，同步发布 `web/neighbors.js`。脚本只读取首页基线的图源标识、框和网页 WebP，去栏线后以整字 65%、上部 35% 分块计算近邻。表内下标指向表自身的稳定 ID，不是基线数组位置。网页按需加载并校验图源标识、谱字 ID 和坐标，失配时停用形近检索，不影响同读或手校。

## 琴人回传

根目录 `sqmp-review*.json` 是本地差异表，不入 Git。用 `python .\scripts\book_manual.py .\data\baselines\sqmp-v69.json .\sqmp-review-009-030-v68.json --pages 9 30 --output .\output\runs\v70\manual.json` 生成独立手校稿，输出目录需已存在。校验回传来源版本、谱本摘要、页码、唯一框号、框界、类别及旧读，遇冲突整批停止。只对明列的框逐字写入校文、`confirmedReading` 和 `confidenceScore: 1.0`；保留复奏记、间隔点及琴人说明。旧基线及 `previousV…` 用于追溯。

同版推广另列原框、原读、新读、校例与理由，逐框核图，不覆盖保护框，不批量替换多义字。类推谱字和小字用 `rescore` 限定目标重评，无独立读票不计读票分；圈记保留原分级。核对手校稿及推广明细后另存新基线、切换首页、重建离线包。

## 跨档重评

独读和裁决的低、中是当时的判断，不是最终等级。评分不参与盲读。`book_review.py --publish` 在裁决通过后、写入新基线前自动校准，直接使用本批锁稿、裁决和补切后的框。以已二读页及本批的同类异页字为参考，只更新本批谱字、小字（定向模式仅指定框），包括两路一致未入裁决清单的框。`confirmedReading` 或框级 `reviewed` 原样保留。需备齐参考页原图，评分失败不发布。运行目录的 `scores.tsv` 列出逐框分数、保留原因及近邻；「原级」是校准前的裁决或原档。无需再发一个评分版本。

以下独立命令仅用于历史回查重评，不是每批必跑步骤：

```powershell
uv run --python 3.12 .\scripts\book_scores.py .\data\baselines\sqmp-v52.json .\output\rescored.json --root .\output\sqmp --through 120 --evidence .\output\runs\v51\evidence52.json --audit .\output\audit.tsv
```

证据文件按原 ID 组织，保留锁稿 `first`、`reading`、完整独立整字 `blind` 和最终 `decision`。缺项省略，全缺显式填 `{}`；局部题和占位符不是整字盲读。只认 `seen` 为真、读法及理由与当前基线一致的裁决。批次材料存于本机运行目录；没有证据文件时不要用首选反填。

按同类异页整字与上部各找最近三例。整字按完全相同的读法累计视觉支持，上部允许同指徽异动作弦号，均除以三。基础分 0.32，加整字支持 × 0.29、上部支持 × 0.10，初读、二读、盲读一致及有裁决分别加 0.05、0.10、0.14、0.09。分歧、备读、校本异读和残损减分；未决、疑漏件优先待核。缺关键笔画证明、近形不足或裁决存疑等不得进高档。按保存的五位小数以 1/3、2/3 分档，不用网页显示的三位小数反推。分值是复核排序启发式，不是正确率。规则命中列包含备读，不能当成逐框看图记录。

## 整书复核

第 1–19 页可用 `--frames` 复核已二读页面的指定框，仍须提供相应独读、盲读锁稿与裁决。整批模式的起始页仍为第 20 页。

「爪」只作构形描述，不作为谱字首选或备读。对照[《古琴教程》双手配合指法](https://guoxue.dadaojiayuan.com/guqinjiaocheng/8580.html)及同版复句：120-137、186 掐拂历五与 134、183 散拂分辨；114-27、128 掐撮三声中的声记可左右互换。实写弦号的 119-105 另格注三声，不复计。教程只能证指法，不替代原谱定弦和声数。

整批 `--readings` 锁稿后自动生成 `peers.json` 和 `peers-*.png`。每组 Q 为本字，W、H 为同类整字、上部像素近邻（优先批内异页，无异页才用同页；单例无邻字）。不按读法筛题，不展示候选。按原 ID 覆盖所有谱字、小字，含一致且未抽查项，使用补切后坐标。上部窗口仅供检索，显示完整字。发布前逐组看图，核实多余、缺失及借用笔画；近邻不是校本。新发现的清单外问题须补独立复读、保留旧稿、重建清单再裁决。

大、中旁的九或八九须单独检查九上两斜，不以 `head` 分列代替。在裁决中填 `aboveNine`（`两斜`、`无`、`未辨`），未辨只能低；对照 120-268 与 120-269、120-254 与 120-250。改判其他指徽时按实见构件记录。

「跪旁徽位」「抹绰叠写」即使两路一致、保留原读或存低，也必须在裁决中给出另一同版谱字 `contrast`。先看邻句和跨页同形，逐框说明足右的徽数与上下记号、日上外钩和卓头、抹的两斜分别占哪些笔画。参 120-16 与 72-121、119-240 与 120-122。程序只检查对照框存在且不是本字，不代替看图。

撮字按早的长竖分支，左右各查散记或指徽、附笔、动作、弦号。首选形如「撮名六散三」时触发「撮支漏动作」复核。放大并排看同曲撮字，核夕右贴中竖的徽数、尸的回横与挑底，勹顶横不计弦数。对照 104-84、104-103 和反向分支 98-30。仅列疑，不自动补字。

已二读页的定向补校：在下面两次命令中都追加相同的 `--frames p094-244 p098-30` 等原 ID，`--pages` 仅列涉及页，`--readings` 提供目标框已有的两路锁稿（不再传已经落地的重切坐标）。所有目标都要独立看图裁决，照常用 `--decisions`、`--publish` 另存版本。报告单列框号，不计作整页复读。未二读页不得使用此选项。

每批默认做单框补切和锁稿后首选复核，不另等专项请求。用原栏检查四边，疑似切笔先看扩大范围，沿局部留白收紧，不能直接把带邻字的预览框当作新框。保留原 ID、读序、原图和旧锁稿。仅对实际重切的框，在新 `readings.json` 对应记录增加 `recutBox: [左, 上, 右, 下]`（原图像素、右下不含）。例如 72-121 从 `[1838,1906,1961,2054]` 调到 `[1870,1906,1982,2060]`，不动同栏上方各字。单框重切不能跨离原中心，任何重切都不能覆盖手校；合并、拆框另审。

连续错框须单独并排审核原栏、旧框与新框。仅整批锁稿可逐框另写 `recutGroup`，值为同组首框 ID。同页同栏至少三格，除圈记外不得跳格，首尾保留原中心且外沿最多外扩各自半格，内部仅允许纵向移至相邻格范围内，所有框保留原横向中心、依读序不重叠。每格均须用新框重新独读、按类型盲读并逐项裁决，不以组首代审。

组内夹有错位圈记时，在紧随其后的重切框记录 `precedingCircleBox`。新圈框须完全落在同组前后两格之间，原圈记单独进入裁决，只改坐标，不改释读、置信度或手校。

圈记贴右角、与邻字纵向交错时，核对原图后才可加 `cornerCircle: true`：圈中心仍须在间隙，限同栏右半、宽高不超过较窄格宽的三分之一。

末格误收题署首字时，仅在同栏紧接固定圈记和未手校题署的情况下，可在重切组末格指定 `followingTitleBox`。题署只允许上扩到圈后，须收回误入末格中心的文字，单独裁决；末格底边不得侵入圈记。

题署后的段首圈误收下一谱字时，可在组首用 `sectionCircleBox` 收紧圈底，保留原圈心，谱字从新圈底起。仅当原首格中心实际落入复核后的次格时适用，圈记须单独裁决。

未审页的完整谱字若误标小字，在原 ID 锁稿中标 `notationInstead: true`。须补匿名整字盲读、按谱字比较近邻并独立裁决，不能仅替换文字。

未审页将一个谱字误拆成相邻两格时，前格锁稿用 `mergeNext` 指定后一旧号，重切覆盖两中心，两路从整字重读。误标空白小字时，在紧接的下一格用 `blankBefore` 指定空框旧号。均须写 `layoutReason`，停用号不进入读卷，原记录和合并去向保存在该页 `retiredFrames`。网页报告涉及停用号的历史校订，不自动覆盖合并后的整字。

原栏漏掉独立谱字时，核对整段后在锁稿中按递增新号追加记录，`insertBefore` 指向同组紧随其后的旧框。整组在原首尾范围内按真实读序重新分配，不重排旧 ID，不伪造旧读；新增谱字也要独读、盲读、裁决和评分。只用于未发布页的显式整批，不与跳版合用。

先按新框生成两路无答案裁片并重读，小字不要求匿名卷。重切后清单和上下文用新框，即使同读也进入「重切」裁决；在理由中写明补出的笔画，重新核实邻格。改坐标须换目录重建清单。只有通过裁决才写入输出，不能手改历史基线。锁稿后对照页内相似字和异页已校例，分构件仲裁，备读不是穷举。以有独立反馈的样本评估首选，分开统计谱字、小字，保留固定种子未改抽查。

准备批次时生成 `criteria.json`，含[本谱规则库](../data/knowledge/sqmp-rules.json)全部通用判据，不按题筛选。独读者只看无答案原图、必要位置和全量判据，不看候选、门禁清单或按旧读筛选的题图。锁卷后才查同版例图与门禁。除 `gate` 标记的首选规则，另查首选或备读有「涓七／蠲七」的谱字，以及「至、勾、历、蠲＋五」后另格六的组合。后者与至涓一样须附相邻框 `context`，对比 54-48 与 44-202，不因后续六直接定蠲。词表、低置信与抽查仍独立执行。

**仅实验，锁读后**显式执行 `--hints` 才按基线首选和备读匹配最新规则、生成 `hints.json` 并显示指定框的提示和异页例图。下例用旧稿复现「散涓七」的漏六风险。例字排除整批页，框号是定位，不是标准答案；若全部被排除会明确提示。未命中不能视为已通过识读。

```powershell
uv run --python 3.12 .\scripts\book_review.py .\data\baselines\sqmp-v23.json .\output\runs\提示示例 --pages 50
uv run --python 3.12 .\scripts\book_review.py .\data\baselines\sqmp-v23.json .\output\runs\提示示例 --hints p050-159 p050-173
```

单拨勾／打不靠抽样。先在无标签裁图上独立写 `hook`（`丁`、`勹`、`未辨`），再对照读法。`reason` 记录左撇、顶横和右竖的关系，不能由候选拼出笔形理由。`未辨` 只可保留低置信；已判笔形与单拨动作冲突须重新看图。旧假设命中勾打、终读已排除单拨时可明确记录 `非单拨`，不能用于终读仍命中勾打的字。程序只能检查字段一致性，不能证明独立看图。

「就与指徽」同样不靠抽样。先遮住动作和弦号，记录 `head`（`独体`、`分列`、`未辨`）。独体查就，分列须另找大指的捺和右列独立徽数；未辨保留低。对照 69-74 与 69-102、69-31 与 69-117。原读和新读任一命中都需提交，程序不自动改字。

谱字中「按／案／白」紧接拨弦动作、历或轮时，另列「绰按」检查；徽数后又写「上／卜／十」接动作时查「绰位」。两项都不依赖抽样。复核理由须说明与绰的区别：对照 59-49、59-69 省日，35-125 带日，59-130 指旁十无绰。筛查不自动替换。旧清单若因此变化，请在新目录重建并核对新增项。

第 20 页起整批复审，先独读并锁稿。按原 ID 合并整页读稿与匿名卷到 `readings.json`，覆盖指定页所有谱字和小字，不含正文与圈记。整页仅有题署（如第 108–110 页）时，逐框提交题署初读、二读和看图裁决，不计入谱字盲卷。混排页仍只收谱字和小字。例如 `"p020-94":{"first":"大七勾五","reading":"大七勾五","grade":"中","reason":"勹撇接横，内五","blind":"大七勾五","alternatives":[]}`。小字和题署不要求 `blind`；独读未辨填「待辨」，不要用基线补空。未传 `--readings` 仍可生成看图材料或运行提示实验，但不能提交裁决。

```powershell
uv run --python 3.12 .\scripts\book_review.py .\data\baselines\sqmp-v35.json .\output\runs\复核01 --pages 20 21 --readings .\output\runs\readings.json
uv run --python 3.12 .\scripts\book_review.py .\data\baselines\sqmp-v35.json .\output\runs\复核01 --pages 20 21 --readings .\output\runs\readings.json --decisions .\output\runs\复核01\decisions.json
```

清单合并原门禁、每页固定抽查、基线与各路异读、任一路存疑以及新出现的风险。保留旧读也必须裁决，争议项不能照搬原依据或整页二读理由。推翻一致项另填 `contrast`（不同的同类对照框 ID）。按框号提交，例如 `"p154-234": {"seen":true,"reading":"大九历六","grade":"中","reason":"左大与右九分列，厂头无回折，六另有点横两脚","head":"分列","li":"p010-92","bo":"p010-157"}`。`seen` 仅在实际看过原字后填写。历擘须给非自身、非低的同版历和擘例；至涓须附 `context` 数组，填实际核对过的相邻框号（按 `adjacent` 顺序）；词表外若判中须写 `source` 出处。改读与撤疑分别决定。

第二条命令复算基线与锁稿摘要、清单和记录。缺裁决不生成 `reviewed.json`。默认只写草稿和 `report.json`；正式整批交付须在第二条命令追加 `--publish`，从当前基线另存下一版和历史映射（目标须不存在），不切换首页。每轮用新目录。程序不能证明实际看图、出处有效或判读正确；直接写 JSON 不经过门禁，不能算通过。参见[配对回归与原图检索](../experiments/README.md#配对回归与原图检索)。

`--publish` 通过后，显式指定的页面写入页级 `reviewed: true`，供首页页码列表显示「已二读」。这不改变单框的手校保护状态。

若首页为 V35、V36 是未上线草稿，两步仍以 V35 为输入，发布时用 `--publish --skip-draft 36` 另存 V37。仅允许跳过紧邻且已有的同谱同框草稿，按原 ID 保留 V36、V35 两步恢复映射，不导入草稿校文。切换首页前分别逐框验证两版原读。裁决中可用 `alternatives` 数组指定网页备读，不得包含首选；省略时保留原备读并移除新首选。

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
