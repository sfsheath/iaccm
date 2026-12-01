"""Vessel shape from typology drawings: drawing crop → half-section profile → 3D model.

A wheel-made vessel is a surface of revolution, so the half-section drawn beside the axis on a
typology plate defines the whole pot. This package recovers that section from a drawing crop
(`extract`), normalises it to a scale-independent profile (`models.Profile`), and spins it into a
mesh (`revolve`). `pipeline` wires it to the catalogue and the user's PDFs. See docs/shapes.md.

Optional dependencies (numpy, scikit-image, matplotlib — the ``shape`` extra) are imported lazily.
"""

from .models import Profile

__all__ = ["Profile"]
