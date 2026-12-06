"""Minimal Markdown -> print-ready HTML for the runbook PDF.

Only the constructs the runbook actually uses are supported (headings, tables, fenced code,
bullet lists, blockquotes-free paragraphs, inline bold/code, images). Anything unexpected is
left as literal text rather than silently dropped.

  python tools/build_html.py        # docs/runbook.html
"""
import html
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"

CSS = """
@page { size: A4; margin: 16mm 14mm 16mm 14mm; }
body { font-family: "Microsoft YaHei", "Segoe UI", sans-serif; font-size: 10.5pt; line-height: 1.55; color: #111827; }
h1 { font-size: 20pt; border-bottom: 2px solid #2563eb; padding-bottom: 6px; }
h2 { font-size: 14pt; margin-top: 22px; border-left: 4px solid #2563eb; padding-left: 8px; }
h3 { font-size: 11.5pt; margin-top: 16px; color: #1f2937; }
table { border-collapse: collapse; width: 100%; margin: 8px 0 14px; font-size: 9pt; }
th, td { border: 1px solid #d1d5db; padding: 4px 6px; text-align: left; vertical-align: top; }
th { background: #f3f4f6; }
code { background: #f3f4f6; padding: 1px 4px; border-radius: 3px; font-family: Consolas, monospace; font-size: 9pt; }
pre { background: #f8fafc; border: 1px solid #e5e7eb; border-left: 3px solid #2563eb; padding: 8px 10px; overflow-x: auto; }
pre code { background: none; padding: 0; }
ul { margin: 6px 0 10px 18px; }
img { max-width: 100%; }
.cover { font-size: 9.5pt; color: #4b5563; margin-bottom: 12px; }
"""


def inline(text: str) -> str:
    text = html.escape(text)
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"!\[([^\]]*)\]\(([^)]+)\)", r"<img alt='\1' src='\2'>", text)
    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"<span>\1</span>", text)
    return text


def convert(markdown: str) -> str:
    out, in_code, table_buffer = [], False, []
    for line in markdown.splitlines():
        if line.startswith("```"):
            if in_code:
                out.append("</code></pre>")
            else:
                out.append("<pre><code>")
            in_code = not in_code
            continue
        if in_code:
            out.append(html.escape(line))
            continue
        if line.startswith("|"):
            table_buffer.append(line)
            continue
        if table_buffer:
            out.extend(render_table(table_buffer))
            table_buffer = []
        if not line.strip():
            out.append("")
        elif line.startswith("### "):
            out.append(f"<h3>{inline(line[4:])}</h3>")
        elif line.startswith("## "):
            out.append(f"<h2>{inline(line[3:])}</h2>")
        elif line.startswith("# "):
            out.append(f"<h1>{inline(line[2:])}</h1>")
        elif line.startswith("- "):
            out.append(f"<li>{inline(line[2:])}</li>")
        else:
            out.append(f"<p>{inline(line)}</p>")
    if table_buffer:
        out.extend(render_table(table_buffer))
    body = "\n".join(out)
    body = re.sub(r"(?:<li>.*?</li>\n?)+", lambda m: "<ul>" + m.group(0) + "</ul>", body, flags=re.S)
    return body


def render_table(lines):
    rows = [[cell.strip() for cell in line.strip().strip("|").split("|")] for line in lines]
    header, body = rows[0], [r for r in rows[1:] if not all(set(c) <= set("-: ") for c in r)]
    result = ["<table><thead><tr>"]
    result += [f"<th>{inline(cell)}</th>" for cell in header]
    result.append("</tr></thead><tbody>")
    for row in body:
        result.append("<tr>" + "".join(f"<td>{inline(cell)}</td>" for cell in row) + "</tr>")
    result.append("</tbody></table>")
    return result


def main() -> int:
    markdown = (DOCS / "runbook.md").read_text(encoding="utf-8")
    body = convert(markdown)
    page = (
        "<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'>"
        "<title>会员空间平台 · 生产切换 Runbook</title>"
        f"<style>{CSS}</style></head><body><div class='cover'>"
        "S4-GO-012 · 生产切换 Runbook · 内部使用 · 数据均为虚构示例</div>"
        f"{body}</body></html>"
    )
    (DOCS / "runbook.html").write_text(page, encoding="utf-8", newline="\n")
    print(f"docs/runbook.html ({len(page)} chars)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
