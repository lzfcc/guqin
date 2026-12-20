# 天闻阁琴谱 · 谱字校对

这是一个离线校对原型，邀请熟悉减字谱的朋友核对四曲各 5 个谱字。原标注来自数据集，不是 AI 预测。整页识别尚未实现。

## 给校对人

1. [下载校对工具](https://github.com/lzfcc/guqin/archive/refs/heads/main.zip)并解压。无需安装编程工具或下载完整数据集。
2. 保持 `index.html` 和 `samples.js` 在同一目录，用 Edge 或 Chrome 打开 `index.html`。
3. 可先勾选“隐藏标注”，填写“我的释读”，再显示原标注。逐字选择“相符”“修订”或“存疑”。
4. 有异议时请在“校记”中说明是切图不完整、构件误认、遗漏、异体，还是需要上下文。只凭单字无法判断时不必猜。
5. 点“导出 JSON → 下载 JSON”，将结果私下发回项目联系人。下载受限时可全选复制预览文本。草稿仅保存在当前浏览器本地，不会自动发送到 GitHub。

另请反馈：只看原标注，能否还原谱字的构件布局？有没有写法不同但演奏意义相同的例子？

## 数据与开发

节选自 Liu, yingkai 的 [Jianzipu-13k v1.0](https://doi.org/10.5281/zenodo.24437901)，[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。保留原始 JPEG 和标签，按曲和标签长度选样，排除官方保留集。曲内页码可能为估算值，20 字不代表总体准确率。

仅重新生成样本时需要 PowerShell 7 和原始数据包：`pwsh -File scripts/sample.ps1 -Archive <压缩包路径>`。完整数据集和本地参考谱页不随仓库分发。

[讨论与调研](docs/guqin.md) · [整页录入计划](docs/superpowers/plans/2026-12-20-guqin.md)