#!/usr/bin/env python3
import json
from pathlib import Path

data = json.loads(Path("disputes_classified.json").read_text())
print(f"Total records: {len(data)}")

sample = data[0]
print("\nAll keys:", list(sample.keys()))
print("\numaResolutionStatuses raw:", repr(sample.get("umaResolutionStatuses")))
print("conditionId:", sample.get("conditionId"))
print("slug:", sample.get("slug"))
print("question:", str(sample.get("question", ""))[:100])
