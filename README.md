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

[详细复校说明](review/README.md#整页离线复校)

## 数据与开发

[工程师图解：通用模型为什么能读古琴减字谱？](https://lzfcc.github.io/guqin/docs/guqin-visual-walkthrough.html) · [离线 HTML](docs/guqin-visual-walkthrough.html)。从传统 OpenCV 流程、多模态模型与知识迁移讲起，跟着一页古谱看分栏、切字、检索、复核和效果验证。

前期单字校对样本节选自 Liu, yingkai 的 [Jianzipu-13k v1.0](https://doi.org/10.5281/zenodo.24437901)，[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。保留原始 JPEG 和标签，按曲和标签长度选样，排除官方保留集。曲内页码可能为估算值，20 字不代表总体准确率。

仅重新生成样本时需要 PowerShell 7 和原始数据包：`pwsh -File scripts/sample.ps1 -Archive <压缩包路径>`。完整数据集不随仓库分发。

## 跨机器同步整页校对

`git pull --ff-only` 后直接使用以下归档，不需要复制 `output`：

- [七页人工复校](data/reviews/guqin-pages-review.json)：本轮已获准公开的 V2 回传，含 734 条校后记录及校记。根目录同名下载文件仅供本机使用，新回传须确认授权后另存到 `data/reviews`。
- [V1 初稿](data/baselines/pages-v1.json) 和 [V2 预填](data/baselines/pages-v2.json)：分别从 `b1af465` 和 `16a8846` 的发布页提取，均为 `guqin.pages/1`，各 736 框。七页原图内嵌在 [发布页](index.html)。

`output` 仍是本机工作目录，拉取不会覆盖其中的旧实验。V2 预填不含盲读和裁决，不能替代冻结文件。持有原始实验的电脑需按[复核与比较说明](experiments/README.md#m35-复核与比较)另行归档并推送，单独 `pull` 不会上传本机文件。

## 换机器后恢复谱例库

仓库包含本轮获准公开的[六列评审](guqin-columns-review.json)、[单字校对](jianzipu-review.json)、六张列图和 20 个内嵌单字样本。拉取后在仓库根目录使用 Node.js 24 和 uv 运行：

```powershell
uv run --python 3.12 .\scripts\library.py .\guqin-columns-review.json .\jianzipu-review.json .\output\library
node .\scripts\result.mjs .\guqin-columns-review.json .\output\result.json
```

第一条命令生成 95 个可参考样本和 3 个待拆框样本；第二条生成旧版六列标准结果，不能直接载入整页复校。两者都不会覆盖已有输出。`output` 不随 Git 同步。

重建谱例库不需要整页图。根目录 `index.html` 内嵌整页原图、试读与旧评，提交或分发前请确认授权并检查校记。

[讨论与调研](docs/guqin.md) · [整页录入计划](docs/superpowers/plans/2026-12-20-guqin.md)