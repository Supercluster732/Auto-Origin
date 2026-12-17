"""Run python -m mobile.build from the project root."""
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

from auto_origin.molar_calculator import ATOMIC_MASS
from periodictable import elements

src = Path(__file__).resolve().parent
out = src.parent / "dist" / "molar-mobile"


def read(name):
    return (src / name).read_text(encoding="utf-8")


def build():
    out.mkdir(parents=True, exist_ok=True)
    html = (read("template.html")
            .replace("/*masses*/", json.dumps(ATOMIC_MASS) + ";")
            .replace("/*calculator*/", read("calculator.js"))
            .replace("/*table*/", read("table.js").replace("/*symbols*/", json.dumps(
                [elements[n].symbol for n in range(1, 119)])))
            .replace("/*ui*/", read("ui.js")))
    (out.parent / "molar-mobile.html").write_text(html, encoding="utf-8")
    links = '<link rel="manifest" href="./manifest.webmanifest"><link rel="apple-touch-icon" href="./180.png">'
    assets = {"index.html": html.replace("<!--install-->", links).encode()}
    for name in ("180.png", "192.png", "512.png", "manifest.webmanifest"):
        assets[name] = (src / name).read_bytes()
    version = hashlib.sha256(b"".join(assets.values())).hexdigest()[:16]
    assets["sw.js"] = read("sw.js").replace("BUILD_ID", version).encode()
    with ZipFile(out.parent / "molar-mobile.zip", "w", ZIP_DEFLATED) as archive:
        for name, content in assets.items():
            (out / name).write_bytes(content)
            archive.writestr(name, content)


if __name__ == "__main__":
    build()
