# -*- coding: utf-8 -*-
"""校验 samples/ 下的示例 PDF 真实可解析。

    python samples/verify_samples.py

依赖 pypdf（仅校验用，不在生产依赖里）：
    pip install pypdf
"""
import sys
from pathlib import Path

from pypdf import PdfReader

HERE = Path(__file__).resolve().parent

#: 每个示例必须包含的关键内容（确认文本被真实写入且可提取）
EXPECTED = {
    "demo-01-efficient-attention.pdf": [
        "DEMO SAMPLE",
        "Efficient Attention for Long-Context Language Models",
        "Abstract",
        "2 Method",
        "3 Experiments",
        "5 Limitations",
    ],
    "demo-02-low-rank-adaptation.pdf": [
        "DEMO SAMPLE",
        "Low-Rank Adaptation for Cross-Domain Transfer",
        "Datasets",
        "4 Results",
    ],
}


def main() -> int:
    failed = 0
    for name, needles in EXPECTED.items():
        path = HERE / name
        if not path.is_file():
            print(f"✗ {name}: 文件不存在（先运行 python samples/build_samples.py）")
            failed += 1
            continue
        try:
            reader = PdfReader(str(path))
            text = "\n".join(page.extract_text() or "" for page in reader.pages)
        except Exception as exc:  # noqa: BLE001
            print(f"✗ {name}: 解析失败 {exc}")
            failed += 1
            continue

        missing = [n for n in needles if n not in text]
        if missing:
            print(f"✗ {name}: 缺少内容 {missing}")
            failed += 1
        else:
            print(f"✓ {name}  页数={len(reader.pages)} 字符数={len(text)}")

    print()
    print("全部示例可用" if not failed else f"{failed} 个示例有问题")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
