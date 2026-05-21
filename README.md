# RISC-V Zhihu Content Agent

一个长期运行的中文 RISC-V 技术专栏内容 Agent。它每天生成一篇适合知乎发布的 Markdown 文章，生成封面图和技术结构图，上传图片到 Cloudflare R2，渲染 HTML，并通过 SMTP 发到邮箱。

## 功能

- 自动轮换 `topics.yaml` 主题，避免最近 7 天重复。
- 使用文本模型生成 1800-3000 中文字技术文章。
- 使用图片模型生成 1 张知乎风格封面图。
- 使用 Mermaid 生成技术结构图，不用 AI 绘图伪造结构图。
- 上传图片到 Cloudflare R2，Markdown 和 HTML 中只保留图床 URL。
- HTML 作为邮件正文，Markdown 作为附件。
- 质量检查失败时不发送邮件。

## 配置

复制 `.env.example` 为 `.env`，填写以下配置：

```env
TEXT_OPENAI_BASE_URL=
TEXT_OPENAI_API_KEY=
TEXT_MODEL=

IMAGE_OPENAI_BASE_URL=
IMAGE_OPENAI_API_KEY=
IMAGE_MODEL=

mail_host=
mail_port=
mail_user=
mail_pass=
mail_to=
mail_retry_count=3
mail_retry_delay_seconds=10

ACCOUNT_ID=
ACCESS_KEY_ID=
SECRET_ACCESS_KEY=
BUCKET_NAME=
PUBLIC_BASE_URL=
```

`mail_user` 是 SMTP 登录账号和默认发件人。`mail_to` 是额外收件人，支持用英文逗号或分号分隔多个邮箱；每次发送都会同时发送给 `mail_user` 自己一份。
`mail_retry_count` 和 `mail_retry_delay_seconds` 控制 SMTP 发送重试，只重试邮件发送，不会重新生成文章或重复上传图片。

## Windows 测试

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts\generate_article.py --send
```

输出文件：

- `output/articles/YYYY-MM-DD-title.md`
- `output/articles/YYYY-MM-DD-title.html`
- `output/images/`
- `output/logs/`

## Linux 定时运行

服务器需要 Python 3.10+、Node.js 18+ 和 npm。

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

每天早上 8 点运行：

```cron
0 8 * * * cd /path/to/RISC-VZhihuContentAgent && .venv/bin/python scripts/generate_article.py --send >> output/logs/cron.log 2>&1
```

## 质量门禁

发送邮件前会检查：

- 有一级标题。
- 有参考资料。
- 至少有 1 个图床图片 URL。
- 中文正文不少于 1500 字。
- 不包含明显 AI 套话。
- 最近 7 天主题不重复。
- 图片生成、Mermaid 渲染、R2 上传、HTML 渲染和 SMTP 全部成功。

任一环节失败都会写入 `output/logs/`，并停止发送。
