"""Canonicalize ``FormRecord.vessel_class`` to a consistent English vocabulary.

``vessel_class`` is a DISPLAY field (it appears in the agent's candidate list); it is not part of an
``id``, retrieval filter, or dedup key, so normalizing it is functionally inert — it only makes the
catalog read cleanly. This module is the single source of truth, used both at ingest (so new records
are born canonical) and by the ``iaccm normalize-catalog`` migration (to clean existing records).

Deterministic and idempotent — no model calls. Faithful transcription stays the model's job; this is
the separate, auditable translation/normalization layer that sits after it.
"""

from __future__ import annotations

import re

# Shape words → English, applied token-wise (keys lowercased): French (DICOCER, Sciallano),
# German and Italian (the Conspectus prints all three).
_FR_TERMS: dict[str, str] = {
    "amphore": "amphora",
    "coupe": "cup",
    "assiette": "plate",
    "plat": "dish",
    "cruche": "jug",
    "couvercle": "lid",
    "petit": "small",
    "modèle": "model",
    "modele": "model",
    # German / Italian
    "platte": "platter",
    "teller": "plate",
    "schale": "cup",
    "schalenboden": "cup base",
    "kelch": "chalice",
    "calice": "chalice",
    "deckel": "lid",
    "coperchio": "lid",
    "topf": "jar",
    "tintenfaß": "inkwell",
    "tintenfass": "inkwell",
}

# Single-word English head nouns whose pure combinations may be reordered to a canonical order
# (so "dish/bowl" and "bowl/dish" converge). Modifier phrases are never reordered.
_HEADS = {"amphora", "bowl", "casserole", "chalice", "cup", "dish", "jar", "jug", "lid", "plate",
          "platter"}

# Whole-string overrides (lowercased key) for values that are not a simple token-translation:
# 'bord' is a rim sub-entry, not a shape (interim 'amphora rim' — see plan's future-work note);
# the French parenthetical is tidied here rather than left as "amphora (small model)".
CANONICAL: dict[str, str] = {
    "bord": "amphora rim",
    "amphore (petit modèle)": "amphora (small)",
}

# Every class word DICOCER prints (sources/dicocer/evidence/entries.yaml), in English: Greek
# shape names in their usual English transliteration, French generic names translated.
DICOCER: dict[str, str] = {
    "alabastre": "alabastron", "amphorisque": "amphoriskos", "aryballe": "aryballos",
    "askos": "askos", "bassine": "basin", "bol": "bowl", "bol caréné": "carinated bowl",
    "bol à anses": "handled bowl", "bouchon": "amphora stopper",
    "bouchon d'amphore": "amphora stopper", "bouteille": "bottle", "caccabus": "caccabus",
    "caccabé": "caccabus", "calice": "chalice", "canthare": "kantharos", "chytra": "chytra",
    "coupe carénée": "carinated cup", "coupe sans tige": "stemless cup",
    "coupe type b": "cup (type B)", "coupe type c": "cup (type C)",
    "coupe à anses": "handled cup", "coupe à pied": "footed cup",
    "coupe à une anse": "one-handled cup", "coupe-canthare": "kantharos-cup",
    "coupe-skyphos": "skyphos-cup", "coupelle": "small bowl",
    "coupelle carénée": "carinated small bowl", "coupelle à pied": "footed small bowl",
    "coupelle à une anse": "one-handled small bowl", "couvercle en y": "lid (Y-shaped)",
    "cratère": "krater", "cratérisque": "kraterisk", "dinos": "dinos", "encrier": "inkwell",
    "entonnoir": "funnel", "faisselle": "cheese strainer", "gobelet": "beaker",
    "gobelet caréné": "carinated beaker", "gobelet à anses": "handled beaker",
    "gobelet à une anse": "one-handled beaker", "gourde": "flask", "guttus": "guttus",
    "hydrie": "hydria", "jarre": "storage jar", "jatte": "deep bowl", "kalathos": "kalathos",
    "kernos": "kernos", "kyathos": "kyathos", "kylix": "kylix", "lebes": "lebes",
    "lopas": "lopas", "loutrophore": "loutrophoros", "lydion": "lydion", "lécythe": "lekythos",
    "lécythe aryballistique": "aryballic lekythos", "lékané": "lekane",
    "marmite": "cooking pot", "mastos": "mastos", "mortier": "mortar", "oenochoé": "oinochoe",
    "olla": "olla", "olpé": "olpe", "passoire": "strainer", "patella": "patella",
    "patina": "patina", "peliké": "pelike", "péliké": "pelike", "phiale": "phiale",
    "pichet": "pitcher", "plat à marli": "flanged dish", "plat à poisson": "fish plate",
    "plémochoé": "plemochoe", "pot": "pot", "poêle": "frying pan", "psykter": "psykter",
    "pyxis": "pyxis", "situle": "situla", "skyphos": "skyphos", "stamnos": "stamnos",
    "support": "stand", "tirelire": "money box", "unguentarium": "unguentarium",
    "urne": "jar", "urne balustre": "baluster jar", "urne basse": "low jar",
    "urne sans col": "neckless jar", "urne à deux anses": "two-handled jar",
    "urne à oreillettes": "lugged jar", "urne à une anse": "one-handled jar",
    "vase fermé à anses": "handled closed vessel", "vase miniature": "miniature vessel",
    "vase ouvert à anses": "handled open vessel", "vase plastique": "plastic vase",
}
CANONICAL |= DICOCER
_CANONICAL_VALUES = {v.lower(): v for v in CANONICAL.values()}


def _translate(part: str) -> str:
    return " ".join(_FR_TERMS.get(w, w) for w in part.split())


def normalize_vessel_class(raw: str) -> str:
    """Return the canonical English ``vessel_class`` for a raw printed/extracted value.

    Idempotent: ``normalize(normalize(x)) == normalize(x)``. Collapses whitespace, lowercases,
    translates French shape words, and unifies separator+order for bare two-shape compounds.
    Modifier phrases ("flat-based dish", "dish (variant)") are translated/lowercased, not reordered.
    """
    s = re.sub(r"\s+", " ", (raw or "").strip()).replace("’", "'")
    if not s:
        return ""
    key = s.lower()
    if key in CANONICAL:
        return CANONICAL[key]
    if key in _CANONICAL_VALUES:  # already canonical, e.g. "cup (type B)" — keep its capitals
        return _CANONICAL_VALUES[key]
    parts: list[str] = []
    for chunk in re.split(r"/| oder | or ", key):  # "Platte oder Teller/platter or plate"
        t = _translate(chunk.strip()).strip()
        if t and t not in parts:  # translate each side, drop duplicates ("lid / couvercle" → "lid")
            parts.append(t)
    if not parts:
        return ""
    if all(p in _HEADS for p in parts):  # only pure head-noun combos get a stable canonical order
        parts = sorted(parts)
    return "/".join(parts)


__all__ = ["normalize_vessel_class", "CANONICAL"]
