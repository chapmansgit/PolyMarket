#!/usr/bin/env python3
"""
Analyze resolution rules across disputed markets to find common language patterns.
Groups by dispute reason, sends descriptions to Claude, saves pattern notes to Obsidian.
"""

import json
from pathlib import Path
from datetime import datetime
import anthropic

INPUT = Path("disputes_classified.json")
VAULT = Path("/Users/christianchapman/Library/Mobile Documents/iCloud~md~obsidian/Documents/Work")
PATTERNS_DIR = VAULT / "patterns"
TODAY = datetime.now().strftime("%Y-%m-%d")
MODEL = "claude-sonnet-4-6"

REASONS = ["ambiguous-rules", "too-early", "wrong-source", "factual-error", "bad-faith"]

SYSTEM_PROMPT = """\
You are analyzing Polymarket prediction market resolution rules to find linguistic patterns \
that correlate with disputes. You will receive 50-100 market descriptions from disputes all \
sharing the same dispute reason. Your job is to identify the specific language, phrases, and \
structural patterns that made these rules prone to dispute.

Output a structured markdown analysis with these sections:
## Most Common Phrases
Exact phrases or near-exact phrases that recur (quote them).

## Structural Patterns
Describe the structural issues (e.g. "relies on a single tweet", "uses relative time like 'by end of'").

## Red Flag Language
Specific words or constructions that signal risk. Be precise — quote examples.

## What Good Rules Avoid
Based on these failures, what should well-written rules do differently?

Be concrete and specific. Quote from the actual examples wherever possible.\
"""


def load_by_reason(data: list[dict]) -> dict[str, list[str]]:
    grouped: dict[str, list[str]] = {r: [] for r in REASONS}
    for d in data:
        cls = d.get("_classification", {})
        reason = cls.get("reason")
        if reason not in grouped:
            continue
        desc = d.get("description") or d.get("resolutionSource") or ""
        question = d.get("question", "")
        if desc or question:
            grouped[reason].append(f"Q: {question}\nRules: {desc[:600]}")
    return grouped


def analyze_reason(client: anthropic.Anthropic, reason: str, samples: list[str]) -> str:
    # Use up to 80 samples to stay within context
    subset = samples[:80]
    joined = "\n\n---\n\n".join(subset)

    print(f"  Sending {len(subset)} descriptions to Claude...")
    msg = client.messages.create(
        model=MODEL,
        max_tokens=2048,
        system=[{"type": "text", "text": SYSTEM_PROMPT, "cache_control": {"type": "ephemeral"}}],
        messages=[{
            "role": "user",
            "content": f"Dispute reason: {reason}\nTotal disputes in this category: {len(samples)}\n\n{joined}"
        }],
    )
    return msg.content[0].text.strip()


def save_pattern_note(reason: str, count: int, analysis: str):
    path = PATTERNS_DIR / f"{reason}.md"
    content = f"""---
reason: {reason}
dispute_count: {count}
updated: {TODAY}
tags:
  - patterns
  - reason/{reason}
---

# Pattern Analysis: {reason.replace("-", " ").title()}

**{count} disputes in this category**

{analysis}

---
*Generated {TODAY} from {count} disputed market rules*
"""
    path.write_text(content)
    print(f"  Saved → {path.name}")


if __name__ == "__main__":
    data = json.loads(INPUT.read_text())
    print(f"Loaded {len(data)} classified disputes\n")

    grouped = load_by_reason(data)
    for reason, samples in grouped.items():
        print(f"[{reason}] {len(samples)} disputes")

    client = anthropic.Anthropic()
    PATTERNS_DIR.mkdir(parents=True, exist_ok=True)

    for reason in REASONS:
        samples = grouped[reason]
        if not samples:
            print(f"\nSkipping {reason} — no samples")
            continue

        print(f"\nAnalyzing {reason} ({len(samples)} disputes)...")
        try:
            analysis = analyze_reason(client, reason, samples)
            save_pattern_note(reason, len(samples), analysis)
        except Exception as e:
            print(f"  Failed: {e}")

    print("\nDone. Open patterns/ in Obsidian to see findings.")
