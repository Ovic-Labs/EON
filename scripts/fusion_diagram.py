"""Draw measured bin means for selected synthetic cases."""

import json
from pathlib import Path

root = Path("build")
results = json.loads((root / "evaluation.json").read_text())
lines = [
    '<svg xmlns="http://www.w3.org/2000/svg" width="920" height="320" viewBox="0 0 920 320">',
    '<rect width="920" height="320" fill="#fff"/>',
    '<g font-family="sans-serif" fill="#142941" font-size="14">',
    '<text x="28" y="28" font-size="18">Synthetic directions · accuracy versus top score after abstention</text>',
]
for i, key in enumerate(["vision", "audio", "video", "full"]):
    data = results[key]
    x = 40 + 220 * i
    lines += [
        f'<text x="{x}" y="62">{key} · {data["selected"]} selected</text>',
        f'<path d="M{x} 84v160h160" fill="none" stroke="#637489"/>',
        f'<path d="M{x} 244l160 -160" stroke="#758da3" stroke-dasharray="4 3"/>',
        f'<text x="{x - 16}" y="88">1</text><text x="{x - 16}" y="255">0</text>',
        f'<text x="{x + 157}" y="263">1</text>',
    ]
    for row in data["selected_metrics"]["reliability"]:
        cx, cy = x + 160 * row["confidence"], 244 - 160 * row["accuracy"]
        lines.append(
            f'<circle cx="{cx}" cy="{cy}" r="5" fill="#087d76"><title>n={row["count"]}, mean={row["confidence"]:.5f}, accuracy={row["accuracy"]:.5f}</title></circle>'
        )
lines.append(
    '<text x="28" y="299">Dots show nonempty bins of width 0.1. Dashed line indicates equality. Scores remain unvalidated.</text></g></svg>'
)
(root / "reliability.svg").write_text("\n".join(lines) + "\n", encoding="utf8")
