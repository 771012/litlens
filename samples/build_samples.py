# -*- coding: utf-8 -*-
"""生成仓库自带的示例 PDF（纯标准库，无需任何依赖）。

用途：让用户 clone 之后能立刻拿两篇「论文」跑通 上传 → 抽取 → 对比，
而不必先在本地找 PDF。内容为**合成的演示文本**，不是真实论文，
页眉明确标注 DEMO，避免被误当成真实文献引用。

    python samples/build_samples.py

产物写入 samples/，可重复生成（内容确定，不随日期变化）。
"""
from __future__ import annotations

from pathlib import Path

HERE = Path(__file__).resolve().parent

LINE_HEIGHT = 15
FONT_SIZE = 11
LEFT = 56
TOP = 780

SAMPLES = [
    {
        "file": "demo-01-efficient-attention.pdf",
        "title": "Efficient Attention for Long-Context Language Models",
        "authors": "A. Demo, B. Sample",
        "year": "2025",
        "abstract": (
            "We study the quadratic cost of self-attention and propose a windowed "
            "attention variant that keeps global tokens. On long-document benchmarks "
            "the method reduces training time while preserving accuracy."
        ),
        "sections": [
            ("1 Introduction", [
                "Long-context modeling is limited by the quadratic cost of attention.",
                "Prior work reduces cost by sparsity or low-rank approximation, but",
                "often degrades retrieval of distant evidence.",
            ]),
            ("2 Method", [
                "We combine sliding-window attention with a small set of global tokens.",
                "Window size is 1024 tokens; global tokens are selected by frequency.",
                "The architecture keeps standard multi-head attention in each window.",
            ]),
            ("3 Experiments", [
                "Datasets: LongBench and PG-19. Metrics: accuracy and perplexity.",
                "Baselines: full attention and block-sparse attention.",
                "Training uses 8 A100 GPUs and PyTorch.",
            ]),
            ("4 Results", [
                "Our method matches full attention accuracy on LongBench while",
                "reducing training time by 38%. Ablation shows global tokens are",
                "responsible for most of the gain; removing them costs 4.1 points.",
            ]),
            ("5 Limitations", [
                "We evaluate only English corpora. Very long inputs beyond 64k tokens",
                "remain untested, and memory savings are modest at short lengths.",
            ]),
        ],
    },
    {
        "file": "demo-02-low-rank-adaptation.pdf",
        "title": "Low-Rank Adaptation for Cross-Domain Transfer",
        "authors": "C. Demo, D. Sample",
        "year": "2024",
        "abstract": (
            "We compare full fine-tuning with low-rank adaptation when transferring "
            "a pretrained model to a new domain. Low-rank adaptation reaches similar "
            "quality with far fewer trainable parameters."
        ),
        "sections": [
            ("1 Introduction", [
                "Adapting large pretrained models to new domains is expensive.",
                "Parameter-efficient methods promise comparable quality at lower cost.",
            ]),
            ("2 Method", [
                "We inject trainable low-rank matrices into each attention projection.",
                "Rank is set to 8 and 16. The base model is frozen during training.",
                "The improvement is a reduced parameter budget with stable optimization.",
            ]),
            ("3 Experiments", [
                "Datasets: a legal corpus and a biomedical corpus.",
                "Metrics: F1 and exact match. Baselines: full fine-tuning and adapters.",
                "Experiment environment: PyTorch with a single V100 GPU.",
            ]),
            ("4 Results", [
                "Rank 16 matches full fine-tuning within 0.4 F1 while training only",
                "0.5% of parameters. Rank 8 loses 1.8 F1 on the biomedical corpus.",
            ]),
            ("5 Limitations", [
                "The study covers two domains only. The unsolved problem is choosing",
                "rank automatically; we leave adaptive rank selection to future work.",
            ]),
        ],
    },
]


def _escape(text: str) -> str:
    return text.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")


def _content_stream(title: str, authors: str, year: str, abstract: str, sections) -> str:
    ops = ["BT", f"/F1 {FONT_SIZE} Tf", f"{LEFT} {TOP} Td"]
    lines: list[tuple[int, str]] = []

    lines.append((15, "DEMO SAMPLE - synthetic text for testing, not a real paper"))
    lines.append((13, f"{title}"))
    lines.append((11, f"{authors} ({year})"))
    lines.append((11, ""))
    lines.append((11, "Abstract"))
    for chunk in _wrap(abstract, 88):
        lines.append((11, chunk))
    for heading, body in sections:
        lines.append((11, ""))
        lines.append((12, heading))
        for paragraph in body:
            for chunk in _wrap(paragraph, 88):
                lines.append((11, chunk))
    lines.append((11, ""))
    lines.append((9, "Synthetic sample shipped with the repository for demo purposes."))

    first = True
    for size, text in lines:
        if not first:
            ops.append(f"0 -{LINE_HEIGHT} Td")
        first = False
        ops.append(f"/F1 {size} Tf")
        ops.append(f"({_escape(text)}) Tj")
    ops.append("ET")
    return "\n".join(ops)


def _wrap(text: str, width: int) -> list[str]:
    words = text.split()
    out, cur = [], ""
    for word in words:
        candidate = f"{cur} {word}".strip()
        if len(candidate) <= width:
            cur = candidate
        else:
            if cur:
                out.append(cur)
            cur = word
    if cur:
        out.append(cur)
    return out or [""]


def build_pdf(stream: str) -> bytes:
    objects: list[bytes] = []

    def obj(body: str) -> None:
        objects.append(body.encode("latin-1"))

    obj("<< /Type /Catalog /Pages 2 0 R >>")
    obj("<< /Type /Pages /Kids [3 0 R] /Count 1 >>")
    obj(
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
        "/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>"
    )
    obj("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    stream_bytes = stream.encode("latin-1", errors="replace")
    objects.append(
        b"<< /Length " + str(len(stream_bytes)).encode() + b" >>\nstream\n"
        + stream_bytes + b"\nendstream"
    )

    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for i, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"

    xref_pos = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for offset in offsets[1:]:
        out += f"{offset:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref_pos}\n%%EOF\n"
    ).encode()
    return bytes(out)


def main() -> None:
    for sample in SAMPLES:
        stream = _content_stream(
            sample["title"], sample["authors"], sample["year"],
            sample["abstract"], sample["sections"],
        )
        data = build_pdf(stream)
        path = HERE / sample["file"]
        path.write_bytes(data)
        print(f"  wrote {path.name}  ({len(data)} bytes)")


if __name__ == "__main__":
    main()
