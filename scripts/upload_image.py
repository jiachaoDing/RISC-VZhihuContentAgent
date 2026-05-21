from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def upload_image(image_path: Path) -> str:
    script_path = Path(__file__).resolve().parent / "upload_to_r2.py"
    command = [sys.executable, str(script_path), str(image_path)]
    result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip()
        raise RuntimeError(f"Image upload failed for {image_path}: {detail}")

    urls = [line.strip() for line in result.stdout.splitlines() if line.strip().startswith(("http://", "https://"))]
    if not urls:
        raise RuntimeError(f"Image upload returned no URL for {image_path}: {result.stdout.strip()}")
    return urls[-1]


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("Usage: python scripts/upload_image.py <image_path>", file=sys.stderr)
        return 2
    try:
        print(upload_image(Path(argv[0])))
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
