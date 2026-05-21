from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
import yaml
from dotenv import load_dotenv

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT_DIR = SCRIPT_DIR.parent
sys.path.insert(0, str(SCRIPT_DIR))

from generate_images import generate_image_from_prompt
from html_renderer import render_markdown_file
from render_mermaid import render_mermaid_image
from send_mail import send_article_email
from upload_image import upload_image


AI_PHRASES = [
    "作为一个人工智能",
    "作为AI",
    "本文将带你全面了解",
    "在当今快速发展的时代",
    "随着科技的不断发展",
    "本文旨在",
    "综上所述",
    "先把几个关键字",
    "不可忽视",
    "具有重要意义",
]


@dataclass(frozen=True)
class Topic:
    id: str
    title: str
    angle: str
    mermaid: str
    references: list[str]


def configure_stdio() -> None:
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name, None)
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")


def load_project_env() -> None:
    for env_path in (ROOT_DIR / ".env", ROOT_DIR.parent / ".env"):
        if env_path.exists():
            load_dotenv(dotenv_path=env_path, override=False, encoding="utf-8")


def required_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise ValueError(f"Missing required env: {name}")
    return value


def setup_logging() -> Path:
    log_dir = ROOT_DIR / "output" / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / f"{datetime.now():%Y-%m-%d-%H%M%S}.log"
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[
            logging.FileHandler(log_path, encoding="utf-8"),
            logging.StreamHandler(sys.stdout),
        ],
    )
    return log_path


def load_topics() -> list[Topic]:
    data = yaml.safe_load((ROOT_DIR / "topics.yaml").read_text(encoding="utf-8"))
    topics: list[Topic] = []
    for item in data.get("topics", []):
        topics.append(
            Topic(
                id=str(item["id"]),
                title=str(item["title"]),
                angle=str(item["angle"]),
                mermaid=str(item.get("mermaid", "software_stack")),
                references=[str(ref) for ref in item.get("references", [])],
            )
        )
    if not topics:
        raise ValueError("topics.yaml contains no topics")
    return topics


def history_path() -> Path:
    state_dir = ROOT_DIR / "state"
    state_dir.mkdir(parents=True, exist_ok=True)
    return state_dir / "article_history.json"


def load_history() -> list[dict[str, Any]]:
    path = history_path()
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))


def save_history(history: list[dict[str, Any]]) -> None:
    history_path().write_text(json.dumps(history[-120:], ensure_ascii=False, indent=2), encoding="utf-8")


def pick_topic(topics: list[Topic], history: list[dict[str, Any]]) -> Topic:
    recent_ids = {entry.get("topic_id") for entry in history[-7:]}
    for topic in topics:
        if topic.id not in recent_ids:
            return topic
    return topics[0]


def build_article_prompt(topic: Topic) -> str:
    refs = "\n".join(f"- {ref}" for ref in topic.references)
    return f"""你是一位长期写 RISC-V 中文技术专栏的资深工程师。请围绕下面主题写一篇适合知乎发布的中文 Markdown 文章。

主题：{topic.title}
写作角度：{topic.angle}

硬性要求：
- 1800 到 3000 中文字
- 不要写成新闻稿、论文摘要、营销稿、百科词条或 AI 套话
- 读者是懂一点操作系统、编译器或芯片基础的知乎技术读者
- 语言要像人写的技术专栏：有具体场景、工程判断、边界意识和取舍分析
- 不要堆术语，每个关键术语都要落到工程含义
- 不要每段都用“这意味着 / 从工程角度看 / 重要的是”这种连接词
- 不要用“首先、其次、最后”机械排队
- 不要把每节写成定义解释，要穿插例子、反直觉点、踩坑点或实现取舍
- 开头不要泛泛介绍背景，直接从一个具体工程误解、调试场景或设计取舍切入
- 只引用下面给出的参考资料，不要编造论文、链接、组织或项目

写作自由度：
# 标题

> 一句话导读

正文结构由你自由决定，不要套固定模板，不要使用“为什么重要 / 背后概念 / 有什么特点 / 总结”这种机械栏目。
你可以写成问题拆解、工程复盘、概念辨析、设计取舍分析或专栏随笔，但必须围绕一个明确主题展开。
允许使用 4 到 8 个自然的小标题，也允许少量小标题；不要为了凑结构而分节。
文章必须有参考资料段落。

图片标记：
- 在你认为需要配图的位置直接放特殊标记，后续程序会在原位置生成图片并替换。
- 每篇文章放 1 到 3 个图片标记。
- 第一张通常是封面图，可以放在导读后，但不要连续放两张图。
- 技术结构图、流程图、软件栈、pipeline、cache、ISA 层次等必须使用 Mermaid 标记，不要用 AI 绘图。
- 视觉封面或氛围插图使用 IMAGE_PROMPT 标记。

视觉图标记格式，单行：
<!-- IMAGE_PROMPT: 这里写详细生成要求，说明画面主体、风格、不要文字、不要虚假参数 -->

Mermaid 技术图标记格式：
<!-- MERMAID_DIAGRAM_START -->
flowchart LR
  A["..."] --> B["..."]
<!-- MERMAID_DIAGRAM_END -->

---

参考资料：
{refs}
"""


def generate_markdown(topic: Topic) -> str:
    base_url = os.getenv("TEXT_OPENAI_BASE_URL", "").strip().rstrip("/")
    if not base_url:
        raise ValueError("Missing required env: TEXT_OPENAI_BASE_URL")
    api_key = required_env("TEXT_OPENAI_API_KEY")
    model = required_env("TEXT_MODEL")
    prompt = build_article_prompt(topic)

    last_text = ""
    for attempt in range(2):
        payload = {
            "model": model,
            "messages": [
                {
                    "role": "system",
                    "content": "你只输出 Markdown 正文。不要输出解释、JSON 或代码块包裹。",
                },
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.78 if attempt == 0 else 0.65,
        }
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "Mozilla/5.0",
        }
        response = httpx.post(f"{base_url}/chat/completions", headers=headers, json=payload, timeout=180)
        if response.status_code >= 400:
            raise RuntimeError(f"Text API failed: HTTP {response.status_code} {response.text[:500]}")
        data = response.json()
        last_text = data["choices"][0]["message"].get("content") or ""
        if count_chinese_chars(last_text) >= 1500 and has_title(last_text):
            return normalize_article(last_text, topic)
    return normalize_article(last_text, topic)


def has_title(markdown_text: str) -> bool:
    return re.search(r"^#\s+\S+", markdown_text, flags=re.MULTILINE) is not None


def extract_title(markdown_text: str, fallback: str) -> str:
    match = re.search(r"^#\s+(.+?)\s*$", markdown_text, flags=re.MULTILINE)
    if not match:
        return fallback
    return match.group(1).strip()


def count_chinese_chars(text: str) -> int:
    return len(re.findall(r"[\u4e00-\u9fff]", text))


def normalize_article(markdown_text: str, topic: Topic) -> str:
    text = markdown_text.strip()
    text = strip_think_blocks(text)
    text = re.sub(r"^```(?:markdown)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text).strip()
    if not has_title(text):
        text = f"# {topic.title}\n\n{text}"
    if "参考资料" not in text:
        refs = "\n".join(f"- {ref}" for ref in topic.references)
        text = f"{text.rstrip()}\n\n---\n\n参考资料：\n{refs}\n"
    return text.rstrip() + "\n"


def strip_think_blocks(text: str) -> str:
    text = re.sub(r"<think\b[^>]*>.*?</think>", "", text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"</?think\b[^>]*>", "", text, flags=re.IGNORECASE)
    return text.strip()


def mermaid_for_topic(topic: Topic) -> str:
    title = topic.title.replace('"', "")
    templates = {
        "boot_flow": f"""flowchart LR
  A["Reset"] --> B["BootROM"]
  B --> C["OpenSBI / M mode"]
  C --> D["Linux kernel / S mode"]
  D --> E["Device tree"]
  E --> F["Root filesystem"]
  F --> G["User space"]
  T["{title}"] -.-> C
""",
        "compiler_flow": f"""flowchart LR
  A["C / Rust source"] --> B["Frontend"]
  B --> C["IR optimization"]
  C --> D["RISC-V instruction selection"]
  D --> E["Register allocation"]
  E --> F["Relaxation / linking"]
  F --> G["ELF binary"]
  T["{title}"] -.-> D
""",
        "pipeline": f"""flowchart LR
  A["Fetch"] --> B["Decode"]
  B --> C["Rename"]
  C --> D["Issue"]
  D --> E["Execute"]
  E --> F["Commit"]
  D --> L["Load / Store Queue"]
  T["{title}"] -.-> C
""",
        "cache_flow": f"""flowchart LR
  A["CPU core"] --> B["L1 cache"]
  B --> C["L2 / LLC"]
  C --> D["Memory controller"]
  E["DMA device"] --> C
  F["Coherence protocol"] -.-> B
  F -.-> C
  T["{title}"] -.-> F
""",
        "privilege_layers": f"""flowchart TB
  A["User mode U"] --> B["Supervisor mode S"]
  B --> C["Machine mode M"]
  B --> D["Page table / MMU"]
  C --> E["SBI / firmware"]
  T["{title}"] -.-> B
""",
        "isa_stack": f"""flowchart TB
  A["Application"] --> B["Compiler"]
  B --> C["RISC-V base ISA"]
  C --> D["Standard extensions"]
  D --> E["Vector extension"]
  E --> F["Microarchitecture"]
  T["{title}"] -.-> E
""",
        "software_stack": f"""flowchart TB
  A["Application"] --> B["glibc / runtime"]
  B --> C["Linux kernel"]
  C --> D["OpenSBI"]
  D --> E["QEMU virt / hardware"]
  T["{title}"] -.-> C
""",
    }
    return templates.get(
        topic.mermaid,
        f"""flowchart LR
  A["Problem"] --> B["RISC-V ISA"]
  B --> C["Toolchain"]
  C --> D["Operating system"]
  D --> E["SoC implementation"]
  T["{title}"] -.-> B
""",
    )


def slugify(text: str, fallback: str) -> str:
    cleaned = "".join(ch if ch.isalnum() else "-" for ch in text)
    cleaned = re.sub(r"-+", "-", cleaned).strip("-")
    return (cleaned or fallback)[:80]


def process_image_markers(markdown_text: str, topic: Topic, title: str, date_text: str) -> str:
    image_dir = ROOT_DIR / "output" / "images"
    marker_pattern = re.compile(
        r"<!--\s*IMAGE_PROMPT:\s*(?P<prompt>.*?)\s*-->|"
        r"<!--\s*MERMAID_DIAGRAM_START\s*-->\s*(?P<mermaid>.*?)\s*<!--\s*MERMAID_DIAGRAM_END\s*-->",
        flags=re.DOTALL,
    )
    matches = list(marker_pattern.finditer(markdown_text))
    if not matches:
        fallback_prompt = build_fallback_cover_prompt(title, topic.angle)
        marker = f"\n\n<!-- IMAGE_PROMPT: {fallback_prompt} -->\n"
        lead = re.search(r"(^>\s+.+?$)", markdown_text, flags=re.MULTILINE)
        if lead:
            markdown_text = markdown_text[: lead.end()] + marker + markdown_text[lead.end() :]
        else:
            markdown_text = f"{markdown_text.rstrip()}{marker}"
        matches = list(marker_pattern.finditer(markdown_text))

    if len(matches) > 3:
        raise RuntimeError(f"Too many image markers: {len(matches)}. Maximum is 3.")

    rendered = []
    last = 0
    for index, match in enumerate(matches, start=1):
        rendered.append(markdown_text[last : match.start()])
        if match.group("prompt") is not None:
            prompt = build_visual_prompt(match.group("prompt").strip(), title)
            local_path = image_dir / f"{date_text}-{topic.id}-image-{index}.png"
            generate_image_from_prompt(prompt, local_path)
            logging.info("Prompt image generated: %s", local_path)
            url = upload_image(local_path)
            rendered.append(f"\n\n![配图 {index}]({url})\n\n")
        else:
            mermaid_text = match.group("mermaid").strip()
            local_path = image_dir / f"{date_text}-{topic.id}-diagram-{index}.png"
            render_mermaid_image(mermaid_text, local_path)
            logging.info("Mermaid diagram generated: %s", local_path)
            url = upload_image(local_path)
            rendered.append(f"\n\n![技术结构图 {index}]({url})\n\n")
        last = match.end()
    rendered.append(markdown_text[last:])
    return "".join(rendered).rstrip() + "\n"


def build_visual_prompt(raw_prompt: str, title: str) -> str:
    return f"""为中文知乎技术专栏生成一张克制的科技感配图。

文章标题：{title}
图片要求：{raw_prompt}

统一约束：
- 不要文字，不要 logo，不要水印
- 不要虚假 benchmark、参数表、芯片型号或性能数字
- 不要廉价赛博朋克风，不要过度花哨
- 深色背景优先，工程感、芯片、电路、数据流、ISA 抽象视觉
- 适合技术文章正文或封面
"""


def build_fallback_cover_prompt(title: str, topic_angle: str) -> str:
    return f"封面图。主题：{title}。角度：{topic_angle}。克制深色科技感，芯片、电路、数据流，不要文字。"


def insert_diagram_after_core_intro(markdown_text: str, diagram_markdown: str) -> str:
    headings = list(re.finditer(r"^##\s+(.+?)\s*$", markdown_text, flags=re.MULTILINE))
    target = None
    if len(headings) >= 2:
        target = headings[1]
    elif headings:
        target = headings[0]
    else:
        return markdown_text.rstrip() + f"\n\n{diagram_markdown}\n"

    next_heading = next((heading for heading in headings if heading.start() > target.start()), None)
    section_end = next_heading.start() if next_heading else len(markdown_text)
    section = markdown_text[target.end() : section_end]
    paragraph_match = re.search(r"\n\n(.+?)(?=\n\n|$)", section, flags=re.DOTALL)
    if paragraph_match:
        insert_at = target.end() + paragraph_match.end()
    else:
        insert_at = target.end()
    return markdown_text[:insert_at].rstrip() + f"\n\n{diagram_markdown}\n\n" + markdown_text[insert_at:].lstrip()


def validate_article(markdown_text: str, topic: Topic, history: list[dict[str, Any]]) -> list[str]:
    errors: list[str] = []
    if not has_title(markdown_text):
        errors.append("missing level-1 title")
    if "参考资料" not in markdown_text:
        errors.append("missing references section")
    if not re.search(r"!\[[^\]]*\]\(https?://[^)]+\)", markdown_text):
        errors.append("missing uploaded image URL")
    if re.search(r"</?think\b", markdown_text, flags=re.IGNORECASE):
        errors.append("contains leaked think tag")
    if "IMAGE_PROMPT:" in markdown_text or "MERMAID_DIAGRAM_START" in markdown_text:
        errors.append("unprocessed image marker remains")
    if re.search(r"!\[[^\]]*\]\(https?://[^)]+\)\s*\n\s*!\[[^\]]*\]\(https?://[^)]+\)", markdown_text):
        errors.append("images are adjacent; diagram must be placed inside the article body")
    if count_chinese_chars(markdown_text) < 1500:
        errors.append(f"too short: {count_chinese_chars(markdown_text)} Chinese chars")
    for phrase in AI_PHRASES:
        if phrase in markdown_text:
            errors.append(f"contains AI-style phrase: {phrase}")
    recent_ids = {entry.get("topic_id") for entry in history[-7:]}
    if topic.id in recent_ids:
        errors.append(f"topic repeated in recent 7 articles: {topic.id}")
    return errors


def run_pipeline(send: bool) -> dict[str, str]:
    load_project_env()
    topics = load_topics()
    history = load_history()
    topic = pick_topic(topics, history)
    logging.info("Selected topic: %s", topic.id)

    today = datetime.now().strftime("%Y-%m-%d")
    article_dir = ROOT_DIR / "output" / "articles"
    image_dir = ROOT_DIR / "output" / "images"
    article_dir.mkdir(parents=True, exist_ok=True)
    image_dir.mkdir(parents=True, exist_ok=True)

    draft = generate_markdown(topic)
    title = extract_title(draft, topic.title)
    slug = slugify(title, topic.id)

    draft_path = article_dir / f"{today}-{slug}-draft.md"
    draft_path.write_text(draft, encoding="utf-8")
    logging.info("Draft written: %s", draft_path)

    final_markdown = process_image_markers(draft, topic, title, today)
    logging.info("Image markers processed")
    errors = validate_article(final_markdown, topic, history)
    if errors:
        raise RuntimeError("Quality check failed: " + "; ".join(errors))

    markdown_path = article_dir / f"{today}-{slug}.md"
    html_path = article_dir / f"{today}-{slug}.html"
    markdown_path.write_text(final_markdown, encoding="utf-8")
    render_markdown_file(markdown_path, html_path, title)
    logging.info("Article rendered: %s", html_path)

    if send:
        send_article_email(title, html_path, markdown_path, today)
        logging.info("Email sent")
    else:
        logging.info("Email skipped because --send was not provided")

    history.append(
        {
            "date": today,
            "topic_id": topic.id,
            "title": title,
            "markdown": str(markdown_path.relative_to(ROOT_DIR)),
            "html": str(html_path.relative_to(ROOT_DIR)),
        }
    )
    save_history(history)
    return {"title": title, "markdown": str(markdown_path), "html": str(html_path)}


def main(argv: list[str]) -> int:
    configure_stdio()
    parser = argparse.ArgumentParser(description="Generate and send a RISC-V Zhihu article.")
    parser.add_argument("--send", action="store_true", help="Send the generated article by SMTP.")
    args = parser.parse_args(argv)

    log_path = setup_logging()
    try:
        result = run_pipeline(send=args.send)
    except Exception as exc:
        logging.exception("Run failed")
        print(f"FAILED: {exc}")
        print(f"LOG: {log_path}")
        return 1

    print(f"OK: {result['title']}")
    print(f"MARKDOWN: {result['markdown']}")
    print(f"HTML: {result['html']}")
    print(f"LOG: {log_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
