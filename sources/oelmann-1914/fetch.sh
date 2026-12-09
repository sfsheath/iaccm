#!/usr/bin/env bash
# Re-create the one-page PDF from UB Heidelberg's IIIF image server (the PDF is git-ignored).
set -euo pipefail
cd "$(dirname "$0")"
curl -fsSL -o p065.png "https://digi.ub.uni-heidelberg.de/iiif/2/oelmann1914%3A065.jpg/full/full/0/default.png"
uv run python - <<'PY'
import pymupdf as f
from PIL import Image
w, h = Image.open("p065.png").size
doc = f.open(); page = doc.new_page(width=w * 72 / 300, height=h * 72 / 300)
page.insert_image(page.rect, filename="p065.png")
doc.save("Oelmann_1914_Niederbieber_p065.pdf", deflate=True)
PY
rm p065.png
echo "wrote Oelmann_1914_Niederbieber_p065.pdf"
