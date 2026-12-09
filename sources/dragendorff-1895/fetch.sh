#!/usr/bin/env bash
# Re-create the three-page PDF of Dragendorff's form plates (Taf. I-III) from the offprint scan at
# the MOM's "1001 TAP Salomon Reinach" (the PDF is git-ignored). The offprint has 158 PDF pages;
# the plates are PDF pages 147, 149, 151 (tissue/blank pages between; Taf. IV-VI, photographs of
# sherds, are 153, 155, 157 and not used).
set -euo pipefail
cd "$(dirname "$0")"
curl -fsSL -o offprint.pdf "https://tpsalomonreinach.mom.fr/files/original/ee0b95cf8a1b2b5cebc70809ba1ad98fd0c4f3b8.pdf"
uv run python - <<'PY'
import pymupdf as f
src = f.open("offprint.pdf"); out = f.open()
for p in (147, 149, 151):
    out.insert_pdf(src, from_page=p - 1, to_page=p - 1)
out.save("Dragendorff_1895_BJb96_Taf_I-III.pdf", deflate=True)
PY
rm offprint.pdf
echo "wrote Dragendorff_1895_BJb96_Taf_I-III.pdf"
