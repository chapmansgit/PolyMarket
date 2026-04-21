#!/usr/bin/env python3
"""
Step 2: Claude classifies each dispute in batches of 20.
Reads disputes_raw.json → saves disputes_classified.json.

Uses prompt caching on the system prompt to reduce API cost across batches.
"""

import json
from datetime import datetime
from pathlib import Path
import anthropic

INPUT = Path("disputes_raw.json")
OUTPUT = Path("disputes_classified.json")
BATCH_SIZE = 20
MODEL = "claude-sonnet-4-6"  # swap to claude-haiku-4-5-20251001 to cut cost ~5x

SYSTEM_PROMPT = """\
You classify Polymarket prediction market disputes. Output ONLY a JSON array — no prose, no markdown.

Reason categories (pick one):
- too-early        Market resolved before the underlying event had clearly concluded
- wrong-source     Proposer used the wrong or inaccessible resolution source
- ambiguous-rules  Resolution criteria were genuinely ambiguous
- factual-error    A factual claim in the question or rules was incorrect
- bad-faith        Proposer acted manipulatively or in obvious bad faith

For each dispute in the input, output one object:
{
  "id": "<dispute id>",
  "reason": "<category>",
  "who_won": "disputer" | "proposer" | "unknown",
  "market_category": "crypto" | "politics" | "sports" | "finance" | "science" | "other",
  "confidence": <1-5>,
  "rationale": "<one sentence>"
}

Return a JSON array with exactly one object per input dispute, in order.\
"""


def format_batch(disputes: list[dict]) -> str:
    lines = []
    for i, d in enumerate(disputes):
        question = _extract_question(d)
        source = d.get("resolutionSource") or d.get("identifier") or d.get("_question_decoded") or ""
        outcome = _infer_outcome(d)
        lines.append(
            f"[{i}] id={d.get('id', i)}\n"
            f"    question: {question[:300]}\n"
            f"    resolution_source: {source[:150]}\n"
            f"    outcome: {outcome}"
        )
    return "\n\n".join(lines)


def _extract_question(d: dict) -> str:
    direct = d.get("question") or d.get("title")
    if direct:
        return direct
    decoded = d.get("_question_decoded", "")
    if "q:" in decoded:
        # ancillaryData format: q: "..." ,p1: ...
        part = decoded.split("q:")[1].split(",p1:")[0].strip().strip('"')
        if part:
            return part
    return decoded[:200] or d.get("id", "Unknown")


def _infer_outcome(d: dict) -> str:
    proposed = d.get("proposedPrice")
    resolved = d.get("resolvedPrice")
    if proposed is not None and resolved is not None and proposed != resolved:
        return f"disputer won (proposed={proposed}, resolved={resolved})"
    if resolved is not None:
        return f"proposer held (resolved={resolved})"
    # Gamma API format
    prices = d.get("outcomePrices") or []
    if prices:
        return f"resolved prices={prices}"
    return "outcome unknown"


def classify_batch(client: anthropic.Anthropic, disputes: list[dict]) -> list[dict]:
    msg = client.messages.create(
        model=MODEL,
        max_tokens=4096,
        system=[
            {
                "type": "text",
                "text": SYSTEM_PROMPT,
                "cache_control": {"type": "ephemeral"},  # cached across batches
            }
        ],
        messages=[
            {
                "role": "user",
                "content": f"Classify these {len(disputes)} disputes:\n\n{format_batch(disputes)}",
            }
        ],
    )

    raw = msg.content[0].text.strip()
    # Strip markdown code fences if present
    if "```" in raw:
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]
        raw = raw.split("```")[0].strip()

    results = json.loads(raw)
    if isinstance(results, dict):
        results = [results]
    return results


if __name__ == "__main__":
    disputes = json.loads(INPUT.read_text())
    print(f"Loaded {len(disputes)} disputes from {INPUT}")

    client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY from env

    classified = []
    total_batches = (len(disputes) + BATCH_SIZE - 1) // BATCH_SIZE

    for i in range(0, len(disputes), BATCH_SIZE):
        batch = disputes[i : i + BATCH_SIZE]
        batch_num = i // BATCH_SIZE + 1
        print(f"Batch {batch_num}/{total_batches} ({len(batch)} disputes)...", end=" ", flush=True)

        try:
            results = classify_batch(client, batch)
            for dispute, cls in zip(batch, results):
                classified.append({**dispute, "_classification": cls})
            print("done")
        except Exception as e:
            print(f"FAILED: {e}")
            for dispute in batch:
                classified.append({**dispute, "_classification": {"error": str(e)}})

    OUTPUT.write_text(json.dumps(classified, indent=2))
    print(f"\nSaved {len(classified)} classified disputes → {OUTPUT}")

    # Summary
    reasons: dict[str, int] = {}
    winners: dict[str, int] = {}
    for d in classified:
        cls = d.get("_classification", {})
        reasons[cls.get("reason", "error")] = reasons.get(cls.get("reason", "error"), 0) + 1
        winners[cls.get("who_won", "unknown")] = winners.get(cls.get("who_won", "unknown"), 0) + 1

    print("\nReason breakdown:")
    for r, n in sorted(reasons.items(), key=lambda x: -x[1]):
        print(f"  {r:<20} {n}")
    print("\nOutcome breakdown:")
    for w, n in sorted(winners.items(), key=lambda x: -x[1]):
        print(f"  {w:<20} {n}")
