# -*- coding: utf-8 -*-
"""评测 CLI 入口 —— AI 生成内容可信度评估"""
import argparse
import json
import sys
from pathlib import Path
from datetime import datetime

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.services.database import (
    get_paper_by_id,
    get_extraction,
    get_chat_history,
    get_all_papers,
    get_comparison_by_id,
)
from eval.judges import (
    judge_extraction,
    judge_comparison,
    judge_chat,
    judge_consistency,
    judge_hallucination,
)
from eval.prompts import get_trustworthiness_level
from eval.grounding import verify_extraction_grounding
from eval.crosscheck import cross_check_extraction
from src.services.pdf_parser import extract_text_from_pdf


# ── 格式化输出工具 ─────────────────────────────────────────────
def _print_score(label: str, value, max_score: int = 5):
    """打印单行评分"""
    if isinstance(value, (int, float)):
        bar = "█" * int(value) + "░" * (max_score - int(value))
        print(f"  {label:<20s} {value}/{max_score}  {bar}")
    else:
        print(f"  {label:<20s} {value}")


def _print_trustworthiness(result: dict):
    """打印可信度等级"""
    tw = result.get("trustworthiness")
    if tw:
        print(f"\n  可信度等级: {tw.get('emoji', '')} {tw.get('label', '未知')} "
              f"({tw.get('description', '')})")


def _print_eval_result(result: dict):
    """通用评测结果打印"""
    if "error" in result:
        print(f"  ❌ 错误: {result['error']}")
        if "raw" in result:
            print(f"  原始响应: {result['raw'][:200]}")
        return

    # 打印各维度分数
    score_keys = [
        "completeness", "accuracy", "professionalism",
        "coverage", "depth", "structure", "actionability",
        "relevance", "format", "academic",
        "consistency", "hallucination_score",
    ]
    for key in score_keys:
        if key in result:
            label = key.replace("_", " ").title()
            _print_score(label, result[key])

    if "overall" in result:
        _print_score("Overall", result["overall"])

    _print_trustworthiness(result)

    if result.get("strengths"):
        print(f"\n  ✅ 优点: {result['strengths']}")
    if result.get("weaknesses"):
        print(f"  ⚠️  不足: {result['weaknesses']}")
    if result.get("details"):
        print(f"  📋 详情: {result['details']}")
    if result.get("verdict"):
        print(f"  📋 判定: {result['verdict']}")
    if result.get("confidence") is not None:
        print(f"  🎯 评审置信度: {result.get('confidence')}")


# ── 评测函数 ──────────────────────────────────────────────────
def evaluate_extraction(paper_id: str, output_json: bool = False) -> dict:
    """评测单篇论文的结构化抽取"""
    paper = get_paper_by_id(paper_id)
    if not paper:
        print(f"错误: 论文 {paper_id} 不存在")
        return None

    extraction = get_extraction(paper_id)
    if not extraction:
        print(f"错误: 论文 {paper_id} 尚未完成结构化抽取")
        return None

    print(f"\n📄 评测抽取质量: {paper['title']}")
    print("─" * 60)

    result = judge_extraction(paper["title"], extraction)
    result["paper_id"] = paper_id
    result["paper_title"] = paper["title"]
    result["evaluated_at"] = datetime.now().isoformat()

    if output_json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        _print_eval_result(result)

    return result


def evaluate_all_extractions(output_json: bool = False) -> list:
    """批量评测所有论文的抽取质量"""
    papers = get_all_papers()
    if not papers:
        print("数据库中无论文记录")
        return []

    results = []
    total = 0
    for paper in papers:
        extraction = get_extraction(paper["id"])
        if not extraction:
            continue

        total += 1
        print(f"\n[{total}] 评测: {paper['title'][:60]}...")
        result = judge_extraction(paper["title"], extraction)
        result["paper_id"] = paper["id"]
        result["paper_title"] = paper["title"]
        result["evaluated_at"] = datetime.now().isoformat()
        results.append(result)

        if not output_json:
            if "error" in result:
                print(f"  ❌ {result['error']}")
            else:
                overall = result.get("overall", "N/A")
                tw = result.get("trustworthiness", {})
                emoji = tw.get("emoji", "")
                print(f"  总分: {overall}/5 {emoji}")

    if output_json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
    else:
        valid = [r for r in results if "overall" in r and isinstance(r["overall"], (int, float))]
        if valid:
            avg = sum(r["overall"] for r in valid) / len(valid)
            print(f"\n{'═' * 60}")
            print(f"共评测 {len(valid)} 篇论文")
            print(f"平均总分: {avg:.2f}/5")
            level = get_trustworthiness_level(avg)
            print(f"整体可信度: {level['emoji']} {level['label']} — {level['description']}")
            print(f"\n分数分布:")
            for score in [5, 4, 3, 2, 1]:
                count = sum(1 for r in valid if int(r["overall"]) == score)
                print(f"  {score}/5: {'█' * count}{'░' * (len(valid) - count)} ({count} 篇)")

    return results


def evaluate_comparison(comparison_id: str, output_json: bool = False) -> dict:
    """评测对比报告质量"""
    from src.services.database import get_connection

    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM comparison_history WHERE id = ?", (comparison_id,)
        ).fetchone()

    if not row:
        print(f"错误: 对比记录 {comparison_id} 不存在")
        return None

    record = dict(row)
    comp_result = json.loads(record["comparison_result"]) if isinstance(record["comparison_result"], str) else record["comparison_result"]
    report = comp_result.get("report", "") if isinstance(comp_result, dict) else str(comp_result)
    paper_ids = json.loads(record["paper_ids"]) if isinstance(record["paper_ids"], str) else record["paper_ids"]

    print(f"\n📊 评测对比报告 (ID: {comparison_id})")
    print("─" * 60)

    result = judge_comparison(len(paper_ids), report)
    result["comparison_id"] = comparison_id
    result["evaluated_at"] = datetime.now().isoformat()

    if output_json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        _print_eval_result(result)

    return result


def evaluate_consistency(paper_id: str, runs: int = 3, output_json: bool = False) -> list:
    """评测抽取一致性（多次执行同一论文的抽取并对比）"""
    paper = get_paper_by_id(paper_id)
    if not paper:
        print(f"错误: 论文 {paper_id} 不存在")
        return []

    print(f"\n🔄 评测一致性: {paper['title'][:60]}")
    print(f"执行 {runs} 次抽取...")
    print("─" * 60)

    from src.services.extraction import extract_paper_structure

    extractions = []
    for i in range(runs):
        print(f"  抽取 {i + 1}/{runs}...")
        ext = extract_paper_structure(paper["filepath"], paper_id=None)
        extractions.append(ext)

    # 对比相邻两次抽取
    consistency_scores = []
    for i in range(len(extractions) - 1):
        print(f"\n  比较第 {i + 1} 次 vs 第 {i + 2} 次...")
        result = judge_consistency(extractions[i], extractions[i + 1])
        consistency_scores.append(result)

        if not output_json:
            if "error" in result:
                print(f"    ❌ {result['error']}")
            else:
                score = result.get("consistency", "N/A")
                print(f"    一致性: {score}/5")

    if output_json:
        output = {
            "paper_id": paper_id,
            "paper_title": paper["title"],
            "runs": runs,
            "consistency_scores": consistency_scores,
            "evaluated_at": datetime.now().isoformat(),
        }
        print(json.dumps(output, ensure_ascii=False, indent=2))
    else:
        valid = [s for s in consistency_scores if "consistency" in s and isinstance(s["consistency"], (int, float))]
        if valid:
            avg = sum(s["consistency"] for s in valid) / len(valid)
            print(f"\n{'═' * 60}")
            print(f"平均一致性: {avg:.2f}/5")
            level = get_trustworthiness_level(avg)
            print(f"可信度: {level['emoji']} {level['label']}")

    return consistency_scores


def evaluate_chat_session(session_id: str, output_json: bool = False) -> list:
    """评测对话会话中的 AI 回答质量"""
    history = get_chat_history(session_id)
    if not history:
        print(f"错误: 对话会话 {session_id} 不存在")
        return []

    print(f"\n💬 评测对话质量 (Session: {session_id[:8]}...)")
    print("─" * 60)

    # 找到 user-assistant 对
    pairs = []
    for i in range(len(history) - 1):
        if history[i]["role"] == "user" and history[i + 1]["role"] == "assistant":
            pairs.append((history[i]["content"], history[i + 1]["content"]))

    if not pairs:
        print("未找到有效的问答对")
        return []

    results = []
    for idx, (query, response) in enumerate(pairs, 1):
        print(f"\n  [{idx}/{len(pairs)}] Q: {query[:80]}...")
        result = judge_chat(query, response)
        result["query"] = query[:200]
        result["evaluated_at"] = datetime.now().isoformat()
        results.append(result)

        if not output_json:
            if "error" in result:
                print(f"    ❌ {result['error']}")
            else:
                overall = result.get("overall", "N/A")
                tw = result.get("trustworthiness", {})
                print(f"    总分: {overall}/5 {tw.get('emoji', '')}")

    if output_json:
        output = {
            "session_id": session_id,
            "pairs_evaluated": len(pairs),
            "results": results,
            "evaluated_at": datetime.now().isoformat(),
        }
        print(json.dumps(output, ensure_ascii=False, indent=2))
    else:
        valid = [r for r in results if "overall" in r and isinstance(r["overall"], (int, float))]
        if valid:
            avg = sum(r["overall"] for r in valid) / len(valid)
            print(f"\n{'═' * 60}")
            print(f"共评测 {len(valid)} 个问答对")
            print(f"平均总分: {avg:.2f}/5")
            level = get_trustworthiness_level(avg)
            print(f"可信度: {level['emoji']} {level['label']} — {level['description']}")

    return results


def evaluate_hallucination(paper_id: str, session_id: str = None, output_json: bool = False) -> dict:
    """幻觉检测：检查 AI 生成内容是否与抽取数据一致"""
    paper = get_paper_by_id(paper_id)
    if not paper:
        print(f"错误: 论文 {paper_id} 不存在")
        return None

    extraction = get_extraction(paper_id)
    if not extraction:
        print(f"错误: 论文 {paper_id} 尚未完成结构化抽取")
        return None

    # 获取待检查的 AI 内容
    ai_content = ""
    if session_id:
        history = get_chat_history(session_id)
        if history:
            ai_content = "\n".join(
                msg["content"] for msg in history if msg["role"] == "assistant"
            )
    if not ai_content:
        # 如果没有对话，则使用抽取结果自身进行自检
        ai_content = json.dumps(extraction, ensure_ascii=False, indent=2)

    print(f"\n🔍 幻觉检测: {paper['title'][:60]}")
    print("─" * 60)

    result = judge_hallucination(paper["title"], extraction, ai_content)
    result["paper_id"] = paper_id
    result["evaluated_at"] = datetime.now().isoformat()

    if output_json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        _print_eval_result(result)

    return result


def evaluate_grounding(paper_id: str, use_llm: bool = True, output_json: bool = False) -> dict:
    """可溯源校验：验证抽取字段是否在原文中有文本依据（不依赖人工标注）"""
    paper = get_paper_by_id(paper_id)
    if not paper:
        print(f"错误: 论文 {paper_id} 不存在")
        return None

    extraction = get_extraction(paper_id)
    if not extraction:
        print(f"错误: 论文 {paper_id} 尚未完成结构化抽取")
        return None

    paper_text = extract_text_from_pdf(paper["filepath"])
    result = verify_extraction_grounding(extraction, paper_text, use_llm=use_llm)
    result["paper_id"] = paper_id
    result["paper_title"] = paper["title"]
    result["evaluated_at"] = datetime.now().isoformat()

    print(f"\n📋 可溯源校验: {paper['title'][:60]}")
    print("─" * 60)
    print(f"  已提取字段: {result['total_fields']}   未提及: {result['not_mentioned']}")
    print(
        f"  有原文依据: {result['supported']}/{result['total_fields']}  "
        f"(支持率 {result['support_rate'] * 100:.1f}%)   ❌ 无依据: {result['unsupported']}"
    )

    off_section = result.get("off_section_fields", [])
    if off_section:
        print(f"  ⚠️  原文找到但章节不符（弱支持）: {len(off_section)}")
        for row in off_section:
            print(
                f"    - {row['category']}.{row['field']}: 实际[{row.get('source_section')}] "
                f"期望[{', '.join(row.get('expected_section') or [])}]"
            )

    if result["unsupported_fields"]:
        print("\n  ⚠️  无原文依据字段:")
        for row in result["unsupported_fields"]:
            print(f"    - {row['category']}.{row['field']}: {str(row['value'])[:80]}")
            if row.get("reason"):
                print(f"        理由: {row['reason'][:120]}")

    if output_json:
        print("\n" + json.dumps(result, ensure_ascii=False, indent=2))
    return result


def evaluate_crosscheck(paper_id: str, output_json: bool = False) -> dict:
    """跨模型一致性：多个独立 LLM 抽取同一篇论文并比对（不依赖人工标注）"""
    paper = get_paper_by_id(paper_id)
    if not paper:
        print(f"错误: 论文 {paper_id} 不存在")
        return None

    paper_text = extract_text_from_pdf(paper["filepath"])
    result = cross_check_extraction(paper_text)
    result["paper_id"] = paper_id
    result["paper_title"] = paper["title"]
    result["evaluated_at"] = datetime.now().isoformat()

    print(f"\n🔄 跨模型一致性: {paper['title'][:60]}")
    print("─" * 60)
    print(f"  模型: {' vs '.join(result.get('providers', []))}")
    print(
        f"  一致: {result['match']}  部分一致: {result['partial']}  不一致: {result['mismatch']}  "
        f"(一致率 {result['agreement_rate'] * 100:.1f}%)"
    )

    if result["disagreements"]:
        print("\n  ⚠️  不一致/部分一致字段:")
        for row in result["disagreements"]:
            print(f"    - {row['category']}.{row['field']} [{row['status']}]")
            print(f"        {result['providers'][0]}: {str(row[result['providers'][0]])[:80]}")
            print(f"        {result['providers'][1]}: {str(row[result['providers'][1]])[:80]}")

    if output_json:
        print("\n" + json.dumps(result, ensure_ascii=False, indent=2))
    return result


# ── CLI 入口 ───────────────────────────────────────────────────
def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(
        description="AI 文献对比 Agent — 评测工具（AI 生成内容可信度评估）"
    )
    parser.add_argument(
        "--mode", required=True,
        choices=[
            "extraction", "all-extractions", "comparison", "consistency",
            "chat", "hallucination", "grounding", "crosscheck",
        ],
        help="评测模式",
    )
    parser.add_argument("--paper-id", help="论文 ID（extraction / consistency / hallucination / grounding / crosscheck 模式）")
    parser.add_argument("--comparison-id", help="对比记录 ID（comparison 模式）")
    parser.add_argument("--session-id", help="对话会话 ID（chat / hallucination 模式）")
    parser.add_argument("--runs", type=int, default=3, help="一致性测试抽取次数（默认 3）")
    parser.add_argument("--no-llm", action="store_true", help="grounding 模式：禁用 LLM 复核（仅确定性判定）")
    parser.add_argument("--json", action="store_true", help="以 JSON 格式输出")

    args = parser.parse_args()

    if args.mode == "extraction":
        if not args.paper_id:
            parser.error("--paper-id 参数在 extraction 模式下必须指定")
        evaluate_extraction(args.paper_id, output_json=args.json)

    elif args.mode == "all-extractions":
        evaluate_all_extractions(output_json=args.json)

    elif args.mode == "comparison":
        if not args.comparison_id:
            parser.error("--comparison-id 参数在 comparison 模式下必须指定")
        evaluate_comparison(args.comparison_id, output_json=args.json)

    elif args.mode == "consistency":
        if not args.paper_id:
            parser.error("--paper-id 参数在 consistency 模式下必须指定")
        evaluate_consistency(args.paper_id, runs=args.runs, output_json=args.json)

    elif args.mode == "chat":
        if not args.session_id:
            parser.error("--session-id 参数在 chat 模式下必须指定")
        evaluate_chat_session(args.session_id, output_json=args.json)

    elif args.mode == "hallucination":
        if not args.paper_id:
            parser.error("--paper-id 参数在 hallucination 模式下必须指定")
        evaluate_hallucination(args.paper_id, session_id=args.session_id, output_json=args.json)

    elif args.mode == "grounding":
        if not args.paper_id:
            parser.error("--paper-id 参数在 grounding 模式下必须指定")
        evaluate_grounding(args.paper_id, use_llm=not args.no_llm, output_json=args.json)

    elif args.mode == "crosscheck":
        if not args.paper_id:
            parser.error("--paper-id 参数在 crosscheck 模式下必须指定")
        evaluate_crosscheck(args.paper_id, output_json=args.json)


if __name__ == "__main__":
    main()
