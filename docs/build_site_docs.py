"""Render docs/guide/*.md into the website: python docs/build_site_docs.py <site dir>.

Each page becomes <site>/docs/<name>.html (index.md → docs/index.html) with the site's look, a nav list, and
links between pages rewritten from .md to .html. Run by .github/workflows/pages.yml; needs `markdown`.
"""
from __future__ import annotations

import html
import re
import sys
from pathlib import Path

import markdown

GUIDE = Path(__file__).parent / "guide"
BASE = "https://reallyfloppypenguin.github.io/OpenSkydive/"
ORDER = ["index", "getting-started", "voice", "pill", "settings", "safety", "mcp", "plugins", "windows", "camera",
         "beta", "troubleshooting"]

CSS = """
:root { color-scheme: light dark; --ink:#0a0a0a; --paper:#fff; --muted:#52525b; --line:#d4d4d8; --code:#f4f4f5; }
@media (prefers-color-scheme: dark) { :root { --ink:#f4f4f5; --paper:#0b0b0c; --muted:#a1a1aa; --line:#3f3f46; --code:#18181b; } }
* { box-sizing: border-box; }
body { margin:0; font:17px/1.65 Inter, system-ui, -apple-system, "Segoe UI", sans-serif; color:var(--ink); background:var(--paper); }
.wrap { max-width: 1100px; margin: 0 auto; padding: 40px 24px 80px; display: grid; grid-template-columns: 220px 1fr; gap: 48px; }
nav { position: sticky; top: 24px; align-self: start; font-size: 15px; }
nav a { display:block; padding: 6px 10px; border-radius: 8px; text-decoration: none; color: var(--muted); min-height: 32px; }
nav a:hover { color: var(--ink); background: var(--code); }
nav a[aria-current="page"] { color: var(--ink); font-weight: 600; background: var(--code); }
nav .home { color: var(--ink); font-weight: 700; margin-bottom: 12px; }
main { min-width: 0; max-width: 760px; }
h1 { font-size: clamp(30px, 4vw, 40px); line-height:1.15; letter-spacing:-0.02em; margin: 0 0 16px; }
h2 { font-size: 24px; margin: 44px 0 10px; letter-spacing:-0.01em; }
h3 { font-size: 18px; margin: 28px 0 8px; }
a { color: inherit; }
a:focus-visible { outline: 2px solid var(--ink); outline-offset: 2px; border-radius: 4px; }
img { max-width:100%; height:auto; border-radius: 12px; border:1px solid var(--line); }
table { border-collapse: collapse; width:100%; font-size: 15px; margin: 12px 0; display: block; overflow-x: auto; }
th, td { text-align:left; padding: 9px 10px; border-bottom: 1px solid var(--line); vertical-align: top; }
code { font: 0.9em ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; background: var(--code); padding: 1px 5px; border-radius: 5px; }
pre { background: var(--code); padding: 14px 16px; border-radius: 10px; overflow-x: auto; font-size: 14px; line-height: 1.5; }
pre code { background: none; padding: 0; }
blockquote { margin: 16px 0; padding: 4px 16px; border-left: 3px solid var(--line); color: var(--muted); }
footer { color: var(--muted); font-size: 14px; margin-top: 64px; border-top: 1px solid var(--line); padding-top: 16px; }
@media (max-width: 760px) { .wrap { grid-template-columns: 1fr; gap: 16px; } nav { position: static; } }
"""


def title_of(md: str, name: str) -> str:
    m = re.search(r"^# (.+)$", md, re.M)
    return m.group(1).strip() if m else name.replace("-", " ").title()


def describe(md: str) -> str:
    for para in re.split(r"\n\s*\n", md):
        p = para.strip()
        if p and not p.startswith(("#", "|", "```", "!", "-", ">")):
            text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", " ".join(p.split()))
            text = re.sub(r"[*`_]", "", text)
            return (text[:157] + "…") if len(text) > 158 else text
    return "The OpenSkydive guide."


def build(out_root: Path):
    out = out_root / "docs"
    out.mkdir(parents=True, exist_ok=True)
    pages = {p.stem: p.read_text(encoding="utf-8") for p in GUIDE.glob("*.md")}
    names = [n for n in ORDER if n in pages] + sorted(set(pages) - set(ORDER))
    titles = {n: title_of(pages[n], n) for n in names}
    for name in names:
        md = pages[name]
        md = re.sub(r"\]\(([\w-]+)\.md(#[\w-]+)?\)", lambda m: f"]({m.group(1)}.html{m.group(2) or ''})", md)
        # images: "../x.png" is docs/x.png on GitHub, and the site root (where the workflow copies it) here
        body = markdown.markdown(md, extensions=["tables", "fenced_code", "toc"])
        body = body.replace("<img ", '<img loading="lazy" ')
        nav = "\n".join(
            f'<a href="{n}.html"{" aria-current=\"page\"" if n == name else ""}>'
            f'{html.escape("Overview" if n == "index" else titles[n])}</a>' for n in names)
        url = BASE + "docs/" + ("" if name == "index" else f"{name}.html")
        title = "OpenSkydive guide" if name == "index" else f"{titles[name]} · OpenSkydive guide"
        page = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
<meta name="description" content="{html.escape(describe(md))}">
<link rel="canonical" href="{url}">
<meta property="og:title" content="{html.escape(title)}">
<meta property="og:url" content="{url}">
<meta property="og:image" content="{BASE}social.png">
<link rel="icon" href="../icon.png">
<style>{CSS}</style>
</head>
<body>
<div class="wrap">
<nav aria-label="Guide">
<a class="home" href="../">OpenSkydive</a>
{nav}
</nav>
<main>
{body}
<footer>OpenSkydive is free and open source (MIT).
<a href="https://github.com/ReallyFloppyPenguin/OpenSkydive/edit/main/docs/guide/{name}.md">Edit this page</a> ·
<a href="https://github.com/ReallyFloppyPenguin/OpenSkydive">GitHub</a></footer>
</main>
</div>
</body>
</html>
"""
        (out / f"{name}.html").write_text(page, encoding="utf-8")
    return [BASE + "docs/" + ("" if n == "index" else f"{n}.html") for n in names]


def add_to_sitemap(out_root: Path, urls: list[str]):
    sm = out_root / "sitemap.xml"
    if not sm.exists():
        return
    xml = sm.read_text(encoding="utf-8")
    extra = "".join(f"  <url><loc>{u}</loc></url>\n" for u in urls if u not in xml)
    sm.write_text(xml.replace("</urlset>", extra + "</urlset>"), encoding="utf-8")


if __name__ == "__main__":
    root = Path(sys.argv[1] if len(sys.argv) > 1 else "_site")
    urls = build(root)
    add_to_sitemap(root, urls)
    print("\n".join(urls))
