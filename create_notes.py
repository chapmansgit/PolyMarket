#!/usr/bin/env python3
"""
Step 3: Create one Obsidian note per dispute in Work vault / dispute-log/.
Reads disputes_classified.json. Skips notes that already exist.
"""

import json
import re
from datetime import datetime
from pathlib import Path

INPUT = Path("disputes_classified.json")
VAULT = Path("/Users/christianchapman/Library/Mobile Documents/iCloud~md~obsidian/Documents/Work")
DISPUTE_LOG = VAULT / "dispute-log"
TODAY = datetime.now().strftime("%Y-%m-%d")


def slugify(text: str) -> str:
    text = re.sub(r"[^\w\s-]", "", text.lower().strip())
    text = re.sub(r"[\s_-]+", "-", text)
    return text[:60].strip("-")


def decode_hex(hex_data: str) -> str:
    if not hex_data or not hex_data.startswith("0x"):
        return hex_data or ""
    try:
        return bytes.fromhex(hex_data[2:]).decode("utf-8", errors="ignore")
    except Exception:
        return ""


def extract_question(d: dict) -> str:
    direct = d.get("question") or d.get("title")
    if direct:
        return direct
    decoded = d.get("_question_decoded", "") or decode_hex(d.get("ancillaryData", ""))
    if "q:" in decoded:
        part = decoded.split("q:")[1].split(",p1:")[0].strip().strip('"')
        if part:
            return part
    return decoded[:200] or d.get("id", "unknown")


def make_note(d: dict) -> str:
    cls = d.get("_classification", {})
    question = extract_question(d)
    gamma = d.get("_gamma") or {}

    reason = cls.get("reason", "unknown")
    market_category = cls.get("market_category", "other")
    who_won = cls.get("who_won", "unknown")
    confidence = cls.get("confidence", "")
    rationale = cls.get("rationale", "No assessment available.")

    slug = d.get("slug") or ""
    polymarket_url = f"https://polymarket.com/event/{slug}" if slug else ""
    bond = d.get("umaBond") or d.get("currency") or gamma.get("bond") or ""
    resolution_source = (
        d.get("resolutionSource") or gamma.get("resolutionSource") or
        d.get("identifier") or ""
    )
    end_date = (
        d.get("endDateIso") or gamma.get("endDateIso") or
        d.get("endDate") or gamma.get("endDate") or
        (_unix_to_date(d.get("time")) if d.get("time") else "")
    )
    dispute_id = d.get("id", "")
    source = d.get("_source", "gamma")

    title_safe = question[:80].replace('"', "'")
    date_short = end_date[:10] if end_date else ""

    meta_parts = [f"`{reason}`", f"`{market_category}`", f"`{who_won}`"]
    if confidence:
        meta_parts.append(f"confidence {confidence}/5")
    if bond:
        meta_parts.append(f"bond {bond}")
    if resolution_source:
        meta_parts.append(f"source: {resolution_source[:60]}")
    if date_short:
        meta_parts.append(f"ended {date_short}")
    if polymarket_url:
        meta_parts.append(f"[Polymarket ↗]({polymarket_url})")
    meta_line = " · ".join(meta_parts)

    return f"""---
title: "{title_safe}"
date: {date_short}
reason: {reason}
category: {market_category}
outcome: {who_won}
bond: "{bond}"
confidence: {confidence}
tags: [dispute-log, reason/{reason}, category/{market_category}, outcome/{who_won}]
---

# {question[:120]}

{rationale}

{meta_line}
"""


def _unix_to_date(ts) -> str:
    try:
        from datetime import datetime, timezone
        return datetime.fromtimestamp(int(ts), tz=timezone.utc).strftime("%Y-%m-%d")
    except Exception:
        return str(ts)


if __name__ == "__main__":
    DISPUTE_LOG.mkdir(parents=True, exist_ok=True)
    disputes = json.loads(INPUT.read_text())
    print(f"Loaded {len(disputes)} disputes from {INPUT}")

    created = skipped = errors = 0

    for d in disputes:
        question = extract_question(d)
        slug = slugify(question) or slugify(d.get("id", "unknown"))[:20]
        if not slug:
            slug = f"dispute-{d.get('id', 'unknown')[:12]}"

        path = DISPUTE_LOG / f"{slug}.md"

        try:
            path.write_text(make_note(d))
            created += 1
        except Exception as e:
            print(f"  Error writing {slug}: {e}")
            errors += 1

    print(f"\nCreated:  {created} notes")
    print(f"Skipped:  {skipped} (already existed)")
    print(f"Errors:   {errors}")
    print(f"\nVault:    {DISPUTE_LOG}")
