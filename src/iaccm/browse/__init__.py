"""``iaccm browse --serve`` — a local HTML browser of the ingested typologies.

Facts come from ``bundle/catalog.jsonl`` (via ``CatalogStore``), each source's profile and its
reviewed corrections. Drawing crops are rendered on demand from the user's own PDFs and only when
the server is bound to loopback, never written into anything shareable (docs/copyright.md)."""
