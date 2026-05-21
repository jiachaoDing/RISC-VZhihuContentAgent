from __future__ import annotations

import base64
import os
import sys
import urllib.request
from pathlib import Path

import httpx
from dotenv import load_dotenv


def load_project_env() -> None:
    root = Path(__file__).resolve().parents[1]
    for env_path in (root / ".env", root.parent / ".env"):
        if env_path.exists():
            load_dotenv(dotenv_path=env_path, override=False, encoding="utf-8")


def required_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise ValueError(f"Missing required env: {name}")
    return value


def build_cover_prompt(title: str, topic_angle: str) -> str:
    return f"""为一篇知乎 RISC-V 技术专栏生成封面图。

主题：{title}
角度：{topic_angle}

要求：
- 克制的科技感，深色背景优先
- 芯片、电路、ISA、CPU 数据流、工程图纸气质
- 不要赛博朋克廉价风
- 不要大量文字，不要假 benchmark，不要虚假芯片参数
- 不要出现品牌 logo
- 适合中文技术读者和知乎专栏封面
"""


def generate_image_from_prompt(prompt: str, output_path: Path) -> Path:
    load_project_env()
    base_url = os.getenv("IMAGE_OPENAI_BASE_URL", "").strip().rstrip("/")
    if not base_url:
        raise ValueError("Missing required env: IMAGE_OPENAI_BASE_URL")
    api_key = required_env("IMAGE_OPENAI_API_KEY")
    model = required_env("IMAGE_MODEL")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    last_error: Exception | None = None
    for size in ("1536x1024", "1024x1024"):
        try:
            payload = {"model": model, "prompt": prompt, "size": size, "n": 1}
            headers = {
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "User-Agent": "Mozilla/5.0",
            }
            response = httpx.post(f"{base_url}/images/generations", headers=headers, json=payload, timeout=240)
            if response.status_code >= 400:
                raise RuntimeError(f"Image API failed: HTTP {response.status_code} {response.text[:500]}")
            image = response.json()["data"][0]
            if image.get("b64_json"):
                output_path.write_bytes(base64.b64decode(image["b64_json"]))
                return output_path
            if image.get("url"):
                with urllib.request.urlopen(image["url"], timeout=60) as resp:
                    output_path.write_bytes(resp.read())
                return output_path
            raise RuntimeError("Image API returned neither b64_json nor url")
        except Exception as exc:
            last_error = exc
    raise RuntimeError(f"Cover image generation failed: {last_error}")


def generate_cover_image(title: str, topic_angle: str, output_path: Path) -> Path:
    return generate_image_from_prompt(build_cover_prompt(title, topic_angle), output_path)


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("Usage: python scripts/generate_images.py <title> <angle> <output.png>", file=sys.stderr)
        return 2
    try:
        generate_cover_image(argv[0], argv[1], Path(argv[2]))
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
