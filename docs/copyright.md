# Copyright firewall

This is a load-bearing design constraint, not a footnote. Build every feature to respect it.

## The line

- **Facts are free.** Form numbers (e.g. `CLAIR-C Dn9.11`), names, date ranges, the
  vessel class, page numbers, and attribute descriptions *we author* are facts or our own
  expression. These may be stored and shared.
- **The plates and book text are copyrighted.** Line drawings and the typology's own prose
  live **only** in the user's own legally-obtained PDF. They are rendered on demand from that
  local file and are **never** bundled, exported, or committed.

## Consequences for the code

1. Source PDFs (`sources/*/*.pdf`, `corpus/`) are git-ignored and never enter version control.
2. Rendered pages/crops are a transient cache, also ignored. Do not add a feature that exports
   plate images.
3. The **shareable index bundle** = catalog records + original archetype silhouettes + page
   pointers + (optionally) derived feature vectors. No plates, no book text.
4. Page pointers reference a source by short title + page (`DICOCER (Lattara 6), p. 188`) and
   bind to a user's file by content checksum. A colleague's bundle renders nothing until the
   matching PDF is present locally.
5. Derived feature vectors (embeddings) are representations, not reproductions; still, keep them
   out of the public bundle unless we are confident they cannot reconstruct the image.

When in doubt: would this let someone who lacks the book obtain its drawings or text? If yes,
it does not ship.

## Owner's exception: the hosted catalogue browser (2026-11-30)

The project owner (Sebastian Heath) has decided that the catalogue browser may be hosted **with
drawings** for the project's own members, which he considers fair use. The exception is narrow:

- Only **cropped drawings** (one image per located drawing, `iaccm browse --deploy`).
  Never whole pages, never the PDFs, never book text beyond what falls inside a crop.
- Only behind an **access login** limited to named project members (Cloudflare Access; see
  `docs/deploy-browser.md`), with search engines told not to index it.
- The build output (`build/browse/`) is git-ignored and never committed or put in the bundle.

Everything else above still holds: the repository, the bundle and anything public carry no
plates. With `--no-drawings` the build is facts only and needs no exception. Do not widen this
(public hosting, whole pages, PDFs) without the owner's explicit decision — whole pages of a
source marked shareable are the one decided case (below).

## Sources marked shareable: `rights` in profile.yaml (2026-12-06)

A source's profile can record that its pages may be shared — a book out of copyright, or one
under an open licence. The owner sets this per source; IACCM records the status, never a legal
argument for it (owner's decision: no `basis` field).

```yaml
rights:
  status: public-domain-us   # in-copyright (default) | public-domain | public-domain-us | open-licence
  share: pages               # crops (default) | pages
  scan: https://…            # where the scan comes from
  scan_licence: ""           # the scan provider's licence, as they state it
  attribution: "…"           # credit line shown with every image of the source
```

- Without a `rights` block a source is `in-copyright`, `share: crops`: everything above applies.
- `share: pages` (allowed only with a status other than `in-copyright`): the whole page is also
  shown — in the local browser, and in the hosted build as one image per page — with the status
  and the scan's credit next to every image of the source. Crops are made as for any source.
- PDFs stay git-ignored even for shareable sources; the source folder has a script that fetches
  the scan again (e.g. `sources/oelmann-1914/fetch.sh`).
- `public-domain-us` means public domain in the United States only (e.g. published before 1931)
  — not necessarily elsewhere. The hosted browser is still behind its login.
- First use: Oelmann 1914, *Die Keramik des Kastells Niederbieber* (`sources/oelmann-1914/`).
