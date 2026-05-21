from __future__ import annotations

import argparse
import mimetypes
import os
import re
import smtplib
import ssl
import sys
import time
from email.message import EmailMessage
from pathlib import Path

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


def optional_env(name: str) -> str:
    return os.getenv(name, "").strip()


def parse_recipients(raw_value: str, fallback: str) -> list[str]:
    value = raw_value or fallback
    recipients = []
    seen = set()
    for item in [part.strip() for part in re.split(r"[;,]", value) if part.strip()]:
        normalized = item.lower()
        if normalized not in seen:
            recipients.append(item)
            seen.add(normalized)
    if not recipients:
        raise ValueError("No mail recipients configured")
    return recipients


def merge_recipients_with_self(mail_to: str, self_address: str) -> list[str]:
    recipients = parse_recipients(mail_to, self_address)
    seen = {item.lower() for item in recipients}
    if self_address.lower() not in seen:
        recipients.append(self_address)
    return recipients


def parse_int_env(name: str, default: int, *, minimum: int, maximum: int) -> int:
    raw_value = optional_env(name)
    if not raw_value:
        return default
    try:
        value = int(raw_value)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer") from exc
    if value < minimum or value > maximum:
        raise ValueError(f"{name} must be between {minimum} and {maximum}")
    return value


def deliver_message(host: str, port: int, user: str, password: str, msg: EmailMessage) -> None:
    if port == 465:
        context = ssl.create_default_context()
        with smtplib.SMTP_SSL(host, port, context=context, timeout=30) as server:
            server.login(user, password)
            server.send_message(msg)
    else:
        with smtplib.SMTP(host, port, timeout=30) as server:
            server.starttls(context=ssl.create_default_context())
            server.login(user, password)
            server.send_message(msg)


def send_article_email(title: str, html_path: Path, markdown_path: Path, date_text: str) -> None:
    load_project_env()
    host = required_env("mail_host")
    port = int(required_env("mail_port"))
    user = required_env("mail_user")
    password = required_env("mail_pass")
    recipients = merge_recipients_with_self(optional_env("mail_to"), user)
    retry_count = parse_int_env("mail_retry_count", 3, minimum=1, maximum=10)
    retry_delay_seconds = parse_int_env("mail_retry_delay_seconds", 10, minimum=0, maximum=3600)

    html = html_path.read_text(encoding="utf-8")
    markdown_text = markdown_path.read_text(encoding="utf-8")

    msg = EmailMessage()
    msg["Subject"] = f"【RISC-V知乎文章】{date_text} - {title}"
    msg["From"] = user
    msg["To"] = ", ".join(recipients)
    msg.set_content(markdown_text)
    msg.add_alternative(html, subtype="html")

    content_type, _ = mimetypes.guess_type(markdown_path.name)
    maintype, subtype = (content_type or "text/markdown").split("/", 1)
    msg.add_attachment(
        markdown_text.encode("utf-8"),
        maintype=maintype,
        subtype=subtype,
        filename=markdown_path.name,
    )

    last_error: Exception | None = None
    for attempt in range(1, retry_count + 1):
        try:
            deliver_message(host, port, user, password, msg)
            return
        except Exception as exc:
            last_error = exc
            print(f"SMTP send attempt {attempt}/{retry_count} failed: {exc}", file=sys.stderr)
            if attempt < retry_count and retry_delay_seconds > 0:
                time.sleep(retry_delay_seconds)
    raise RuntimeError(f"SMTP send failed after {retry_count} attempts: {last_error}") from last_error


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--title", required=True)
    parser.add_argument("--html", required=True)
    parser.add_argument("--markdown", required=True)
    parser.add_argument("--date", required=True)
    args = parser.parse_args(argv)
    try:
        send_article_email(args.title, Path(args.html), Path(args.markdown), args.date)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
