# AI Literature Compare Agent — Showcase 🚀

> **An all-in-one paper reading, comparison & dialogue platform for AI/ML students & researchers**
> Others hand you a pile of AI-generated words; we hand you an **evidence chain you can trace back to the source**.

---

## The Pitch in One Line

**Anti-hallucination extraction + RAG citation tracing + Research Gap mining + multi-paper Agent chat + bilingual UI — read papers, find the gaps, and trace every claim, all in one platform.**

---

## ✨ Five Things We're Most Proud Of

### 1. Anti-Hallucination Extraction Engine: "Not mentioned" over fabrication

Structured extraction isn't just throwing a paper at an LLM. It runs a **multi-stage LangGraph pipeline**:

```
chunk parsing → parallel extraction (8 key chunks) → cross-chunk dedup & merge → anti-hallucination validation
```

- 4-thread parallel extraction, fast results even for long papers
- The prompt enforces three hard rules: **extract only what is explicitly stated; mark anything absent as "not mentioned"; never infer, embellish, or fabricate**
- A built-in **hallucination filter** detects and strips the AI-ethics boilerplate LLMs love to invent ("gender bias", "responsible AI use"… the "correct-sounding filler")
- A field found in only one chunk → **conservatively kept**, then filtered again — better to under-fill than to make things up

> Result: every field you see can, in principle, be located in the original text.

### 2. RAG-Driven Multi-Paper Comparison: Every Claim Has a Citation

Comparison doesn't mean stitching several papers together and reading them aloud. We **retrieve each paper's source excerpts** and generate a standardized Markdown comparison table:

- Each paper is searched with 5 semantic queries: task / model architecture / experimental data / baseline comparison / limitations
- Every retrieved excerpt is auto-numbered: `[A1]`, `[B3]`… structured fields carry a `-S` suffix: `[A-S1]`
- **Every key conclusion in the report is followed by a source number you can look up**

> Who said it, where they said it, and what the original text says — all clear at a glance.

### 3. Research Gap Mining: Not Just "Compare", But "Where's the Hole"

The comparison table is only the first step. The system then generates an in-depth analysis based on the consensus and differences across papers:

- **Consensus / Approach Differences / Performance Trade-offs / Applicable Scenarios**
- **Unresolved Problems / Potential Innovation Directions** — pointing straight at "what's missing in this field", ammunition for your next topic

### 4. Multi-Paper Agent Chat: Keep Questioning Across Papers

Drop several papers into a conversation and keep asking follow-ups in natural language:

- Answers are strictly grounded in retrieved source text, with **specific chunk citations for traceability**
- Conversation context is preserved — ask about paper A's method, then drill into how it differs from B
- When retrieval is insufficient, the assistant **explicitly tells you which parts lack paper evidence** instead of bluffing

### 5. Bilingual UI: One-Click Switch, from Interface to Conclusions

A single toggle in the top-right corner switches 中文 / EN:

- UI copy, components, and page titles all follow
- **Backend error messages** are returned in the matching language
- **Newly generated LLM output** — extractions, comparison reports, and chat replies — follows the current language
- Your choice is persisted across refreshes

---

## The Tech Underneath

| Layer | Stack |
|---|---|
| Frontend | Vue 3 + Element Plus + Vite, `vue-i18n` bilingual |
| Backend | FastAPI, rate limiting + quotas + usage dashboard + upgrade requests |
| Extraction / Comparison / Chat | LangGraph workflows + anti-hallucination prompt engineering |
| Retrieval | ChromaDB vector store (local & private) |
| Evaluation | 5-dimension AI trustworthiness scoring: extraction / comparison / chat / consistency / hallucination |
| Deployment | Single-port hosting of frontend & backend, Docker-ready, data stays local |

**LLM-agnostic**: Qwen, DeepSeek, Kimi, OpenAI, and Doubao (for the comparison pipeline) are all supported.

---

## Who It's For

- **Undergraduate & graduate students**: literature reviews, thesis topic selection, lab meetings — batch-read papers, compare methods, and mine research gaps
- **Researchers & ML engineers**: align with field baselines and trace how models evolved
- **Before writing a paper**: use citation-backed comparison reports as draft material
