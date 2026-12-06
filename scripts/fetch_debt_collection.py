"""Save the saksornr/debt-collection dataset (small) as plain JSON lines."""

import json
import pathlib

from datasets import load_dataset

NAME = "saksornr/debt-collection"
OUT = pathlib.Path(__file__).parent.parent / "external" / "debt_collection.jsonl"
OUT.parent.mkdir(exist_ok=True)

data = load_dataset(NAME)
print(data)
rows = 0
with OUT.open("w", encoding="utf-8") as out:
    for split, part in data.items():
        for row in part:
            row = {k: v for k, v in row.items() if k != "audio"}
            out.write(json.dumps({"split": split, **row},
                                 ensure_ascii=False, default=str) + "\n")
            rows += 1
print("wrote", rows, "rows to", OUT)
