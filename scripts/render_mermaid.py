from __future__ import annotations

import subprocess
import sys
import shutil
from pathlib import Path


def render_mermaid_image(mermaid_text: str, output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    mmd_path = output_path.with_suffix(".mmd")
    mmd_path.write_text(mermaid_text, encoding="utf-8")

    npx = shutil.which("npx.cmd") or shutil.which("npx")
    if not npx:
        raise RuntimeError("npx was not found. Install Node.js/npm before rendering Mermaid diagrams.")
    command = [npx, "-y", "@mermaid-js/mermaid-cli", "-i", str(mmd_path), "-o", str(output_path)]
    result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip()
        raise RuntimeError(f"Mermaid render failed: {detail}")
    if not output_path.exists():
        raise RuntimeError(f"Mermaid render did not create output: {output_path}")
    return output_path


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("Usage: python scripts/render_mermaid.py <input.mmd> <output.png>", file=sys.stderr)
        return 2
    try:
        mermaid_text = Path(argv[0]).read_text(encoding="utf-8")
        render_mermaid_image(mermaid_text, Path(argv[1]))
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
