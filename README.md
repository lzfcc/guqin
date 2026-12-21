# 天闻阁琴谱 · 谱字校对

**[直接打开在线校对页](https://lzfcc.github.io/guqin/)**，无需登录或安装。请熟悉减字谱的朋友核对四曲各 5 个谱字。原标注来自数据集，不是 AI 预测。整页识别尚未实现。

**[打开分框评审](https://lzfcc.github.io/guqin/review/)**：双列版包含三张谱页各两列，共 78 框，其中 56 个谱字提供构件候选。与上面的 20 字校对是两个独立任务。[评审说明](review/README.md)

当前网页展示预先生成的结果，不会自动识别上传的新图。[实验报告](experiments/README.md) · [一键识谱路线图 M1–M7](docs/superpowers/plans/2026-12-20-guqin.md#一键识谱路线图)

## 给校对人

1. 直接使用上面的在线页面。如需离线使用，可[下载校对工具](https://github.com/lzfcc/guqin/archive/refs/heads/main.zip)并解压，保持 `index.html` 和 `samples.js` 在同一目录，打开 `index.html`。
2. 请固定使用同一浏览器和入口。草稿存放在浏览器的 `localStorage`，在线版与本地文件不互通，换设备或清除网站数据前请先导出。
3. 可先勾选“隐藏标注”，填写“我的释读”，再显示原标注。逐字选择“相符”“修订”或“存疑”。
4. 有异议时请在“校记”中说明是切图不完整、构件误认、遗漏、异体，还是需要上下文。只凭单字无法判断时不必猜。
5. 点“导出 JSON → 下载 JSON”，将结果私下发回项目联系人。下载受限时可全选复制预览文本。草稿仅保存在当前浏览器本地，不会自动发送到 GitHub。

另请反馈：只看原标注，能否还原谱字的构件布局？有没有写法不同但演奏意义相同的例子？

## 数据与开发

节选自 Liu, yingkai 的 [Jianzipu-13k v1.0](https://doi.org/10.5281/zenodo.24437901)，[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。保留原始 JPEG 和标签，按曲和标签长度选样，排除官方保留集。曲内页码可能为估算值，20 字不代表总体准确率。

仅重新生成样本时需要 PowerShell 7 和原始数据包：`pwsh -File scripts/sample.ps1 -Archive <压缩包路径>`。完整数据集不随仓库分发。

## 换机器后恢复谱例库

仓库包含本轮获准公开的[六列评审](guqin-columns-review.json)、[单字校对](jianzipu-review.json)、六张列图和 20 个内嵌单字样本。拉取后在仓库根目录使用 Node.js 24 和 uv 运行：

```powershell
uv run --python 3.12 .\scripts\library.py .\guqin-columns-review.json .\jianzipu-review.json .\output\library
node .\scripts\result.mjs .\guqin-columns-review.json .\output\result.json
```

第一条命令生成 95 个可参考样本和 3 个待拆框样本；第二条生成可在分框评审页载入的标准结果。两者都不会覆盖已有输出。`output` 不随 Git 同步。

重建不需要整页图。下一步 [M2.6 整页复校](docs/superpowers/plans/2026-12-20-guqin.md) 等待补齐原图，先试一页再扩至其余页。仓库公开，后续提交图片或评审文件前请确认发布授权并检查校记内容。

[讨论与调研](docs/guqin.md) · [整页录入计划](docs/superpowers/plans/2026-12-20-guqin.md)