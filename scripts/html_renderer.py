from __future__ import annotations

from pathlib import Path

import markdown
from bs4 import BeautifulSoup


def render_markdown(markdown_text: str, title: str) -> str:
    body = markdown.markdown(
        markdown_text,
        extensions=["extra", "tables", "toc", "fenced_code"],
        output_format="html5",
    )
    soup = BeautifulSoup(body, "html.parser")
    for img in soup.find_all("img"):
        img["style"] = "max-width:100%;height:auto;border-radius:6px;"

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{title}</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; line-height: 1.75; color: #1f2328; max-width: 860px; margin: 0 auto; padding: 32px 20px; }}
    h1, h2, h3 {{ line-height: 1.35; }}
    h1 {{ font-size: 30px; }}
    h2 {{ margin-top: 32px; border-bottom: 1px solid #eaeef2; padding-bottom: 6px; }}
    blockquote {{ color: #57606a; border-left: 4px solid #d0d7de; margin: 20px 0; padding: 4px 16px; }}
    code {{ background: #f6f8fa; padding: 2px 4px; border-radius: 4px; }}
    pre {{ background: #f6f8fa; padding: 16px; overflow-x: auto; border-radius: 6px; }}
    a {{ color: #0969da; }}
  </style>
</head>
<body>
{soup}
</body>
</html>
"""


def render_markdown_file(markdown_path: Path, html_path: Path, title: str) -> None:
    text = markdown_path.read_text(encoding="utf-8")
    html_path.write_text(render_markdown(text, title), encoding="utf-8")
