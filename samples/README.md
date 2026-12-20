# 示例 PDF（演示用）

两篇**合成的**示例论文，用来让 clone 之后立刻跑通「上传 → 结构化抽取 → 多篇对比」，
不必先自己在本地找 PDF。

| 文件 | 主题 |
|---|---|
| `demo-01-efficient-attention.pdf` | 长上下文的高效注意力（窗口 + 全局 token） |
| `demo-02-low-rank-adaptation.pdf` | 低秩适配做跨领域迁移 |

> ⚠️ 内容是为测试合成为文本，**不是真实论文**，页眉也标注了 `DEMO SAMPLE`。
> 请不要把它们当作真实文献引用。

## 使用

1. 启动服务并配好你的 API Key（见仓库 README 的「模型配置」）
2. 文献库 → 上传这两个 PDF
3. 对两篇各做一次「结构化抽取」
4. 选中两篇 → 「多篇对比」

## 重新生成 / 校验

```bash
python samples/build_samples.py    # 纯标准库，重新生成（内容确定）
pip install pypdf                  # 仅校验需要
python samples/verify_samples.py   # 确认 PDF 真实可解析
```

改 `build_samples.py` 里的 `SAMPLES` 就能加新的示例（例如给某个新领域包配套的数据）。
