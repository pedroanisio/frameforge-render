"""Compatibility imports for portable, byte-pinned font metrics.

``frameforge-fonts`` owns closure import, face selection, HarfBuzz shaping,
strict/permissive substitution, and caches.  The renderer keeps this historical
module path so existing integrations continue to import cleanly, while a direct
re-export prevents the two packages from drifting apart again.
"""

from frameforge_fonts import ClosureMetrics, closure_provider, load_closure

__all__ = [
    "ClosureMetrics",
    "closure_provider",
    "load_closure",
]
