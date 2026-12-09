#!/usr/bin/env bash
# Re-create the one-page PDF of Dressel's Tab. II from the image (the PDF is git-ignored).
set -euo pipefail
cd "$(dirname "$0")"
curl -fsSL -o tab2.jpg "https://kimross.home.blog/wp-content/uploads/2018/10/dressel_table.jpg"
uv run python - <<'PY'
import pymupdf as f
from PIL import Image
w, h = Image.open("tab2.jpg").size
doc = f.open(); page = doc.new_page(width=w * 0.72, height=h * 0.72)  # 100 dpi
page.insert_image(page.rect, filename="tab2.jpg")
doc.save("Dressel_1899_CIL_XV_2_1_Tab_II.pdf", deflate=True)
PY
rm tab2.jpg
echo "wrote Dressel_1899_CIL_XV_2_1_Tab_II.pdf"
