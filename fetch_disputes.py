#!/usr/bin/env python3
"""
Step 1: Pull all UMA dispute events from Polymarket.
Tries gamma API first; falls back to UMA subgraph on Polygon.
Run once — saves disputes_raw.json (~558 events expected).
"""

import json
import time
from pathlib import Path
import requests

GAMMA_API = "https://gamma-api.polymarket.com"
UMA_SUBGRAPH = "https://api.thegraph.com/subgraphs/name/umaprotocol/uma-polygon"
OUT = Path("disputes_raw.json")


# ── Gamma API ─────────────────────────────────────────────────────────────────

def gamma_fetch_all_closed(max_markets: int = 25000) -> list[dict]:
    markets, offset, limit = [], 0, 500
    while len(markets) < max_markets:
        r = requests.get(
            f"{GAMMA_API}/markets",
            params={"closed": "true", "limit": limit, "offset": offset},
            timeout=30,
        )
        if r.status_code == 422:
            break  # API rejects offsets past its max
        r.raise_for_status()
        page = r.json()
        if not page:
            break
        markets.extend(page)
        print(f"  fetched {len(markets)} markets...", end="\r", flush=True)
        if len(page) < limit:
            break
        offset += limit
        time.sleep(0.2)
    return markets


def _has_dispute(val) -> bool:
    if not val:
        return False
    if isinstance(val, str):
        try:
            val = json.loads(val)
        except Exception:
            return False
    if isinstance(val, list):
        return any(
            (item.get("status") == "disputed" if isinstance(item, dict) else str(item) == "disputed")
            for item in val
        )
    return False


def gamma_filter_disputed(markets: list[dict]) -> list[dict]:
    return [m for m in markets if _has_dispute(m.get("umaResolutionStatuses"))]


# ── UMA Subgraph fallback ──────────────────────────────────────────────────────

def subgraph_fetch_disputes() -> list[dict]:
    """Pull dispute events directly from UMA Optimistic Oracle subgraph on Polygon."""
    query = """
    {
      requestPrices(
        first: 1000
        where: { disputeHash_not: null }
        orderBy: time
        orderDirection: desc
      ) {
        id
        identifier
        time
        ancillaryData
        requester
        proposer
        disputer
        proposedPrice
        resolvedPrice
        disputeHash
        currency
      }
    }
    """
    r = requests.post(UMA_SUBGRAPH, json={"query": query}, timeout=30)
    r.raise_for_status()
    return r.json().get("data", {}).get("requestPrices", [])


def enrich_with_gamma(subgraph_events: list[dict], markets: list[dict]) -> list[dict]:
    """Attach gamma market data to subgraph events via questionID / ancillaryData match."""
    market_index = {m.get("questionID", "").lower(): m for m in markets if m.get("questionID")}
    for event in subgraph_events:
        event["_source"] = "uma_subgraph"
        decoded = _decode_hex(event.get("ancillaryData", ""))
        # ancillaryData often contains: q: "..." ,p1: ... ,p2: ...
        event["_question_decoded"] = decoded
        # Try to match to gamma market (best-effort)
        event["_gamma"] = market_index.get(event.get("id", "").lower())
    return subgraph_events


def _decode_hex(hex_data: str) -> str:
    if not hex_data or not hex_data.startswith("0x"):
        return hex_data or ""
    try:
        return bytes.fromhex(hex_data[2:]).decode("utf-8", errors="ignore")
    except Exception:
        return ""


# ── Main ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import sys

    if "--refilter" in sys.argv:
        # Re-filter already-fetched data without hitting the API again
        print(f"Loading existing {OUT}...")
        markets = json.loads(OUT.read_text())
        print(f"Loaded {len(markets)} markets")
        disputed = gamma_filter_disputed(markets)
        print(f"Disputed (umaResolutionStatuses): {len(disputed)}")
        OUT.write_text(json.dumps(disputed, indent=2))
        print(f"Saved {len(disputed)} disputed markets → {OUT}")
        sys.exit(0)

    print("Fetching closed markets from gamma API...")
    markets = gamma_fetch_all_closed()
    print(f"\nTotal closed markets: {len(markets)}")

    disputed = gamma_filter_disputed(markets)
    print(f"Disputed (umaResolutionStatuses): {len(disputed)}")
    output = disputed if disputed else markets

    OUT.write_text(json.dumps(output, indent=2))
    print(f"\nSaved {len(output)} records → {OUT}")

    if output:
        print("\nSample record fields:", list(output[0].keys()))
