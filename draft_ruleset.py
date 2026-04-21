#!/usr/bin/env python3
"""
Ruleset drafting assistant.
Describe a market idea → get similar dispute cases + a dispute-proof draft ruleset.
Saves output to Obsidian drafts/ folder.
"""

import json
import re
from pathlib import Path
from datetime import datetime
import anthropic

CLASSIFIED = Path("disputes_classified.json")
VAULT = Path("/Users/christianchapman/Library/Mobile Documents/iCloud~md~obsidian/Documents/Work")
PATTERNS_DIR = VAULT / "patterns"
DRAFTS_DIR = VAULT / "drafts"
MODEL = "claude-sonnet-4-6"
TODAY = datetime.now().strftime("%Y-%m-%d")

SYSTEM_PROMPT = """\
You are a Polymarket market operations expert. Your job is to draft dispute-proof rulesets \
for prediction markets.

You will receive:
1. A new market idea
2. Similar historical disputes — what went wrong in comparable markets
3. Pattern analysis — the exact phrases and structures that caused those disputes

Your output must follow this format exactly:

## Draft Ruleset
[Complete, precise ruleset ready to publish. Address resolution source, \
what counts as a qualifying event, edge cases, and what happens if the source \
is unavailable. No wiggle room.]

## Risk Score: X/5
[One sentence justification]

## What I Protected Against
[Bullet list — each failure pattern from the similar disputes and how the draft avoids it]

## Remaining Risks
[Honest assessment of any residual ambiguity. If none, say so.]\
"""


# ── Retrieval ──────────────────────────────────────────────────────────────────

def find_similar(query: str, disputes: list[dict], top_n: int = 20) -> list[dict]:
    query_words = set(re.findall(r"\w+", query.lower())) - {
        "the", "a", "an", "is", "will", "by", "in", "of", "to", "and", "or", "for"
    }
    scored = []
    for d in disputes:
        text = ((d.get("question") or "") + " " + (d.get("description") or "")).lower()
        words = set(re.findall(r"\w+", text))
        score = len(query_words & words)
        if score > 0:
            scored.append((score, d))
    scored.sort(key=lambda x: -x[0])
    return [d for _, d in scored[:top_n]]


def load_patterns() -> str:
    """Load all pattern analysis files as reference context."""
    sections = []
    for reason in ["ambiguous-rules", "too-early", "wrong-source", "factual-error"]:
        path = PATTERNS_DIR / f"{reason}.md"
        if not path.exists():
            continue
        content = path.read_text()
        # Strip frontmatter
        if content.startswith("---"):
            parts = content.split("---", 2)
            content = parts[2].strip() if len(parts) >= 3 else content
        # Take the most useful sections (red flags + what good rules avoid)
        if "## Red Flag Language" in content:
            content = content[content.index("## Red Flag Language"):]
        sections.append(f"### {reason}\n{content[:2000]}")
    return "\n\n".join(sections)


def format_disputes(disputes: list[dict]) -> str:
    lines = []
    for d in disputes:
        cls = d.get("_classification", {})
        question = (d.get("question") or "")[:100]
        reason = cls.get("reason", "unknown")
        rationale = cls.get("rationale", "")
        rules = (d.get("description") or "")[:400]
        source = d.get("resolutionSource") or ""
        lines.append(
            f"- Question: {question}\n"
            f"  Dispute reason: {reason}\n"
            f"  What went wrong: {rationale}\n"
            f"  Resolution source used: {source}\n"
            f"  Rules excerpt: {rules}"
        )
    return "\n\n".join(lines)


# ── Drafting ───────────────────────────────────────────────────────────────────

def draft(client: anthropic.Anthropic, idea: str, category: str,
          source: str, end_date: str, similar: list[dict]) -> str:

    user_msg = f"""New market:
Question: {idea}
Category: {category}
Intended resolution source: {source or "not specified — suggest one"}
End date: {end_date or "not specified"}

Similar disputed markets ({len(similar)} found):
{format_disputes(similar)}

Pattern analysis (red-flag language from 906 real disputes):
{load_patterns()}

Draft a dispute-proof ruleset for this market."""

    msg = client.messages.create(
        model=MODEL,
        max_tokens=3000,
        system=[{"type": "text", "text": SYSTEM_PROMPT, "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": user_msg}],
    )
    return msg.content[0].text.strip()


# ── Save ───────────────────────────────────────────────────────────────────────

def save_to_obsidian(idea: str, category: str, source: str, result: str) -> Path:
    DRAFTS_DIR.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^\w\s-]", "", idea.lower().strip())
    slug = re.sub(r"[\s_-]+", "-", slug)[:55].strip("-")
    path = DRAFTS_DIR / f"{slug}.md"

    # Avoid overwriting — append a number if needed
    i = 1
    while path.exists():
        path = DRAFTS_DIR / f"{slug}-{i}.md"
        i += 1

    path.write_text(f"""---
title: "{idea[:80].replace('"', "'")}"
category: {category}
resolution_source: "{source}"
status: draft
date: {TODAY}
tags: [draft, category/{category}]
---

# {idea}

{result}
""")
    return path


# ── Main ───────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("=== Polymarket Ruleset Drafting Assistant ===\n")

    disputes = json.loads(CLASSIFIED.read_text())
    print(f"Loaded {len(disputes)} historical disputes\n")

    idea = input("Market question: ").strip()
    category = input("Category (crypto/politics/sports/finance/science/other): ").strip() or "other"
    source = input("Resolution source (press Enter to skip): ").strip()
    end_date = input("End date (press Enter to skip): ").strip()

    print("\nSearching for similar disputes...")
    similar = find_similar(idea, disputes)
    print(f"Found {len(similar)} relevant cases\n")

    if similar:
        print("Top matches:")
        for d in similar[:5]:
            cls = d.get("_classification", {})
            print(f"  [{cls.get('reason', '?')}] {(d.get('question') or '')[:70]}")

    print("\nDrafting ruleset...\n")
    client = anthropic.Anthropic()
    result = draft(client, idea, category, source, end_date, similar)

    print("=" * 60)
    print(result)
    print("=" * 60)

    save = input("\nSave to Obsidian? (y/n): ").strip().lower()
    if save == "y":
        path = save_to_obsidian(idea, category, source, result)
        print(f"Saved → {path.name}")
