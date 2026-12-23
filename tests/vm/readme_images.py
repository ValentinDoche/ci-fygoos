"""Replace the images of the README with those taken on FygoOS.

  readme_images.py <folder of new images> <version>

The README names them docs/screenshots/<name>[-<version>].png. The version in
the name keeps browsers and GitHub from showing the old image.
"""
import pathlib
import re
import shutil
import sys

new, version = pathlib.Path(sys.argv[1]), sys.argv[2]
folder = pathlib.Path("docs/screenshots")
readme = pathlib.Path("README.md")
text = readme.read_text(encoding="utf-8")
for image in sorted(new.glob("*.png")):
    pattern = re.escape(image.stem) + r"(-\d[^\"/]*)?\.png"
    name = f"{image.stem}-{version}.png"
    text, used = re.subn(f"docs/screenshots/{pattern}", f"docs/screenshots/{name}", text)
    if used or (image.stem == "background" and "docs/screenshots/hero" in text):
        folder.mkdir(parents=True, exist_ok=True)
        for old in folder.glob("*.png"):
            if re.fullmatch(pattern, old.name):
                old.unlink()
        # The bare desktop under the hero image keeps its name.
        shutil.copy(image, folder / ("background.png" if image.stem == "background" else name))
        print(image.name)
readme.write_text(text, encoding="utf-8", newline="\n")
