"""Собирает автономную HTML-презентацию без сторонних библиотек."""
import base64
import mimetypes
import re
import sys
from pathlib import Path


def build_deck(root: Path) -> str:
    html = (root / "index.html").read_text(encoding="utf-8")
    css = (root / "styles.css").read_text(encoding="utf-8")
    html = html.replace('<link rel="stylesheet" href="styles.css">', f"<style>{css}</style>")
    scripts = re.findall(r'<script defer src="([^"]+)"></script>', html)
    for name in scripts:
        html = html.replace(f'<script defer src="{name}"></script>', "")
    for path in (root / "assets").iterdir():
        if path.suffix not in {".png", ".webp", ".svg", ".woff2"}:
            continue
        mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        data = base64.b64encode(path.read_bytes()).decode("ascii")
        html = html.replace("assets/" + path.name, f"data:{mime};base64,{data}")
    code = "\n".join(f'<script>{(root / name).read_text(encoding="utf-8")}</script>' for name in scripts)
    return html.replace("</body>", code + "\n</body>")


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("Sfera.html")
    target.write_text(build_deck(Path(__file__).resolve().parents[2] / "presentation"), encoding="utf-8")
    print(target.resolve())
