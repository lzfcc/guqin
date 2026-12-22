# 琴谱 · 整页复校

**[点这里开始复校](https://lzfcc.github.io/guqin/)** · [下载离线版（ZIP）](https://github.com/lzfcc/guqin/archive/refs/heads/main.zip)

这次有七张琴谱，共 736 框。请确认页头显示 **V2 预填**。谱字、小字、圈记、歌词和题署都已填入复核后的试读，**不用从头录入**。可以分几次校完。建议用电脑浏览器，方便对照原图和调整分框。

## 怎么校对

1. 打开上面的在线页面，无需登录。离线使用时，解压 ZIP，双击最外层的 `index.html`，不用另选图片。
2. 在左上角切换谱页，点原图上的框。红框是当前选中的字，右侧可看放大裁片和预填释读。
3. **读得对**，点“确认并下一框”；**读错了**，直接改释读，再点确认；**拿不准**，把状态改为“存疑”，可在“校记”里写下疑点，再点“下一框”。不用猜。
4. 点“下个未校”可继续本页未完成的部分。绿色表示已校，黄色表示存疑。“查看原判与旧评”可对照之前的读法。

### 框有问题怎么办

- **漏字或框偏了**：点“补框”或“重画”，在原图上拖出矩形。补框会插在当前框后；多余的框可点“删误框”。
- **一个框里有两个字**：点“上下拆”或“左右拆”，再点框内分界线。反过来，选中前一框，点“合并下一框”。拆合后请重新核对释读。
- **顺序不对**：“顺序提前／顺序延后”只改变校对和导出顺序，不移动图片上的框。操作失误可在切页前点“撤销”。

### 怎么保存和交回

**点“导出全部 JSON”，把下载的 `guqin-pages-review.json` 私下发给项目联系人。** 一份文件包含七页进度，不用逐页发送。网页不会自动上传校对结果。

草稿只保存在当前浏览器。中途休息建议先导出备份；换设备、换浏览器或从在线版切到离线版时，用同版网页的“载入复校”选择备份。载入会替换全部当前草稿，不会合并。

[详细复校说明](web/README.md#整页离线复校)

## 天闻阁疑字复核（独立任务）

**[打开天闻阁疑字复核](https://lzfcc.github.io/guqin/twg-review.html)**（约 1.6 MB），也可从首页顶部进入，或离线打开根目录的 `twg-review.html`。两组同时开放，**共 17 次判断**：

1. **错位段 5 段。** 每段只判断一次。按编号看连续图和原标，灰色为段外对照。选“有错位”可指定起止，点图可单独补改读。1049–1051 已给出读法，不必重填。不自动将整段平移。
2. **单字 12 个。** 只看中间一字，确认、改读或存疑。不会将重复近邻分歧逐个推给琴人。

点“导出两组进度”，私下发回 `twg-review.json`。旧版浏览器记录和旧 JSON 均可恢复，单字同编号延续旧评，其他旧记录随导出保留。不会自动上传，也不替换七页复校。

复核网页保留原始灰度和标注。重新生成时使用原始 JPEG 包及基于该包构建的整字索引，不要混用精简版缓存：

```powershell
uv run --python 3.12 .\scripts\visual_index.py --archive .\guqin-24437901-jianzipu13k_v1.0.zip --index .\output\original.npz build
uv run --python 3.12 .\scripts\twg_review.py .\output\twg-review.html --index .\output\original.npz
```

初筛按异曲整字近邻定位分歧，原 150 项及其他可选项不再作为待办。按连续五字中至少三张图更接近同方向邻位标签的线索查看原图，人工选定五段边界；段外单字按原标与近邻的分歧类型去重后看图选取。具体名单见[生成脚本](scripts/twg_review.py)。段落只表示疑点范围，各字不一定都错。导出保留 `holdout`，不要将官方留出字的复核结果加入参考库。

## 在 CLI 里试读新谱（M5）

在仓库根目录打开支持看图和本地工具的 Copilot CLI，附上正向 PNG、JPEG 或 WebP，输入「识别古琴谱」。也可明确说「用 jianzipu-recognize 识别古琴谱 `新谱.png`」。用 `copilot skill list` 确认发现[仓库技能](.github/skills/jianzipu-recognize/SKILL.md)。

当前模型读图、估框并写 TSV；`uv` 运行 Python 3.12、Pillow 和 NumPy，按[技能示例](.github/skills/jianzipu-recognize/SKILL.md#cli-交付)先用 `pages.py --cli` 导出 `result.json` 和 `crops`，再用 `guide.py` 拼出逐框对照图，供模型实际看图复读。终端按列列出结果，无需浏览器。没有 ZIP 也能使用下方 95 例小库；没有看过图例的输出只是初读。这些脚本不是独立识谱模型。见 [Luna 与 Astra 对照](experiments/README.md#luna-cli)。

技能附带[谱词相间](.github/skills/jianzipu-recognize/test04-layout.jpg)、[密排夹注](.github/skills/jianzipu-recognize/test02-layout.jpg)和[构件对照图](.github/skills/jianzipu-recognize/components.png)。`pages.py --cli` 还输出 `checks.json`，按框号列出需回看的结构。复读时追加 `--compare <初读结果路径>` 可检查同图同框的改判和撤疑；改框后需重新初读。这些提示不会改写候选，也不是正确性证明。

`context.json` 记录前字及跨栏提示；`guide.py` 同时生成整字图 `guide-*.png`、谱字局部对照 `parts-*.png` 和 `evidence.json`。图中 Q 下方是待核候选，不是原图的人工标签。当前[构形字典](data/knowledge/components.json)覆盖勾／挑、散／按、绰注、撮类、掐起和掩罨的部分写法。构件框是墨迹比例假设，并非琴人逐笔确认。默认小库另用[已校补充裁片](data/knowledge/examples)，按文件主干关联七页回传的框号；自定义库只用自身数据。完整 ZIP 只扩展整字检索。见[实现与验收](docs/superpowers/plans/2026-12-20-guqin.md#从图像到可解释候选)。

右手八法和复合指法的判读依据见[构形说明](docs/guqin.md#构形判读依据指法位置与省略)。有完整 ZIP 和索引时可复跑[角色分析与跨曲对照](experiments/README.md#天闻阁按角色挖掘与跨曲验证)，生成按指法、徽位和附笔分组的图例。语法支持不等于每种指法都有足量的参考图。

**单拨识别器**使用 CPU 笔画梯度和最近邻，不调用模型。默认 `guide.py --auto` 使用仓库内精简包，生成 `roles-*.png` 和逐字段证据，不覆盖初读。也可单独指定 `--index` 和 `--roles`。详见[命令、指标与适用范围](experiments/README.md#单拨角色分类与组合)。

启用角色索引时，另生成 `focus.json` 和按需生成的 `focus-*.png`。先看初读与局部识别有分歧的字段，再回看整字。旧索引加载时会排除[待核的天闻阁错位段](experiments/README.md#天闻阁错位排查与分歧复核)，不改写下载包。

## 数据与开发

[当前目录与换机自检](docs/development.md) · [历史试卷与实验记录](experiments/README.md#实验归档) · [校对页源码说明](web/README.md)

[工程师图解：通用模型为什么能读古琴减字谱？](https://lzfcc.github.io/guqin/docs/guqin-visual-walkthrough.html) · [离线 HTML](docs/guqin-visual-walkthrough.html)。从传统 OpenCV 流程、多模态模型与知识迁移讲起，跟着一页古谱看分栏、切字、检索、复核和效果验证。

### 天闻阁数据的授权与署名

Liu, yingkai 的 [Jianzipu-13k v1.0](https://doi.org/10.5281/zenodo.24437901) 采用 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/deed.zh-hans)，允许复制、修改和商业使用。对外分享数据、裁片或衍生图例时，请保留[署名与来源声明](data/jianzipu13k/LICENSE.txt)，附许可链接并说明所做修改。不得暗示原作者背书，也不得通过额外条款或技术措施限制接收者依许可享有的权利。该许可不自动适用于仓库代码或其他来源的琴谱。

本项目将全库图像二值化压缩，保留原始标签，人工修正另存。前期 20 个单字样本保留原始 JPEG 和标签，按曲和标签长度选样，排除官方保留集。曲内页码可能为估算值，20 字不代表总体准确率。

重新生成 20 张原始 JPEG 样本时需要 PowerShell 7 和原始包：`pwsh -File scripts/sample.ps1 -Archive <压缩包路径>`。

## 换机器使用天闻阁全库

项目交接、识谱流程图和朋友回传后的处理顺序见[当前流程与交接](docs/superpowers/plans/2026-12-20-guqin.md#当前流程与交接2026-12-22)。

`git pull --ff-only` 即可获取 [精简包](data/jianzipu13k/glyphs.zip)、[授权及原包地址](data/jianzipu13k/LICENSE.txt) 和[修正表](data/jianzipu13k/corrections.json)。初读后运行 [Skill](.github/skills/jianzipu-recognize/SKILL.md#构建本次图例) 中的 `guide.py --auto` 即可自动建库。需要 Node.js 和 uv，首次可能需要联网安装 Python 依赖，不需要下载 241 MB 原包。

精简包约 23 MB，保留 13,607 张 300×300 黑白笔画和未经修改的原始 CSV、保留集及 JPEG 清单。每张 `masks/twg-N.bin` 为每行 38 字节的 1 位位图（灰度 < 150 为黑），不能恢复灰度或原 JPEG。全库验证当前整字、顶部和五项局部检索特征逐值相同，不代表灰度显示、旧缩图实验或模型读图结果相同。核验命令：`uv run --python 3.12 .\scripts\compact.py --verify-only`；有原包时可用 `--output <新路径>` 重建。

确认的修订以原编号、原文和修正值单独提交，不修改压缩包。整字和角色索引加载时校验修正表，`--auto` 在 `output/indexes` 按指纹另建缓存，旧文件不删除。1051 仍属官方保留集，不因修订进入参考库。朋友的导出文件不会自动导入或发布。

## 跨机器同步整页校对

`git pull --ff-only` 后直接使用以下归档，不需要复制 `output`：

- [七页人工复校](data/reviews/guqin-pages-review.json)：本轮已获准公开的 V2 回传，含 734 条校后记录及校记。根目录同名下载文件仅供本机使用，新回传须确认授权后另存到 `data/reviews`。
- [V1 初稿](data/baselines/pages-v1.json) 和 [V2 预填](data/baselines/pages-v2.json)：分别从 `b1af465` 和 `16a8846` 的发布页提取，均为 `guqin.pages/1`，各 736 框。七页原图内嵌在 [发布页](index.html)。

`output` 仍是本机工作目录，拉取不会覆盖其中的旧实验。新任务放在 `output/runs/<任务名>`；人工校记和模型判读不能靠重建缓存恢复。V2 预填不含盲读和裁决，不能替代冻结文件。持有原始实验的电脑需按[复核与比较说明](experiments/README.md#m35-复核与比较)另行归档，单独 `pull` 不会上传本机文件。

## 换机器后恢复谱例库

仓库包含本轮获准公开的[六列评审](data/reviews/guqin-columns-review.json)、[单字校对](data/reviews/jianzipu-review.json)、六张列图和 20 个内嵌单字样本。拉取后在仓库根目录使用 Node.js 24 和 uv 运行：

```powershell
uv run --python 3.12 .\scripts\library.py .\data\reviews\guqin-columns-review.json .\data\reviews\jianzipu-review.json .\output\library
node .\scripts\result.mjs .\data\reviews\guqin-columns-review.json .\output\result.json
```

第一条命令生成 95 个可参考样本和 3 个待拆框样本；第二条生成旧版六列标准结果，不能直接载入整页复校。两者都不会覆盖已有输出。`output` 不随 Git 同步。

重建谱例库不需要整页图。根目录 `index.html` 内嵌整页原图、试读与旧评，提交或分发前请确认授权并检查校记。

[讨论与调研](docs/guqin.md) · [整页录入计划](docs/superpowers/plans/2026-12-20-guqin.md)