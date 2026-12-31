"""Draw count-weighted reliability points for generated test fixtures."""

import json
import sys
from pathlib import Path


def draw(root):
    out = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="780" height="420" viewBox="0 0 780 420">',
        '<rect width="780" height="420" fill="white"/>',
        '<g font-family="sans-serif" font-size="13" fill="#162a43">',
    ]
    for offset, kind in [(65, "vision"), (440, "audio")]:
        evaluation = json.loads((root / (kind + ".json")).read_text())["evaluation"]
        out.append(
            f'<g transform="translate({offset},45)"><text y="-17" font-size="18">{kind.title()} · synthetic only</text>'
        )
        for i in range(6):
            p = i * 56
            out.append(
                f'<path d="M0 {p}H280 M{p} 0V280" stroke="#d4dfe9"/><text x="-30" y="{p + 4}">{1 - i / 5:.1f}</text><text x="{p - 10}" y="300">{i / 5:.1f}</text>'
            )
        out.append(
            '<path d="M0 280L280 0" stroke="#728195" stroke-dasharray="4 4"/><text x="95" y="321">Confidence</text><text transform="translate(-38,172) rotate(-90)">Accuracy</text>'
        )
        for phase, color in [("before_temperature", "#aa491f"), ("test", "#006b68")]:
            for row in evaluation[phase]["reliability"]:
                x = row["confidence"] * 280
                y = (1 - row["accuracy"]) * 280
                r = 3 + row["count"] ** 0.5
                out.append(
                    f'<circle cx="{x}" cy="{y}" r="{r}" fill="{color}" fill-opacity=".50" stroke="{color}"><title>{phase}, n={row["count"]}</title></circle>'
                )
        out.append("</g>")
    out.append(
        '<text x="75" y="400" fill="#aa491f">Before scaling</text><text x="245" y="400" fill="#006b68">After scaling</text><text x="415" y="400">Larger points represent more examples</text></g></svg>'
    )
    (root / "reliability.svg").write_text("\n".join(out) + "\n", encoding="utf8")


if __name__ == "__main__":
    draw(Path(sys.argv[1]))
