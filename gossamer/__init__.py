"""gossamer-suite -- unified CLI, shared schema, and Web assets for the
Gossamer supply chain security suite."""

from importlib.metadata import PackageNotFoundError, version


def _source_tree_version() -> str:
    """Fallback for an uninstalled source checkout: read pyproject.toml."""
    try:
        import tomllib
        from pathlib import Path

        pyproject = Path(__file__).resolve().parent.parent / "pyproject.toml"
        return tomllib.loads(pyproject.read_text())["project"]["version"]
    except Exception:  # noqa: BLE001 - version display must never break import
        return "0.0.0"


try:
    __version__ = version("gossamer-suite")
except PackageNotFoundError:
    __version__ = _source_tree_version()

__all__ = ["__version__"]
