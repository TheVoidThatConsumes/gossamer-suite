"""gossamer-web — the Gossamer Web dashboard assets.

Web belongs to the Gossamer suite. This package ships only the static Web
assets so other tools (e.g. Ocelli) can consume the UI without installing the
suite CLI or any suite member.
"""
from pathlib import Path

WEB_DIR = Path(__file__).parent / "assets"

__all__ = ["WEB_DIR"]
