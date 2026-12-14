"""
Registry of known Gossamer suite tools.

Each entry maps a tool name to the console-script command that invokes it,
and the flag that makes it emit the shared JSON report envelope. This is
the single place that needs updating when VSac / Molt / Web ship --
nothing else in the CLI should hardcode tool names.
"""

from dataclasses import dataclass
from shutil import which


@dataclass(frozen=True)
class ToolSpec:
    name: str            # suite name, e.g. "tokenwatch"
    command: str         # binary on PATH, e.g. "tokenwatch"
    audit_args: tuple     # args that produce the shared JSON envelope
    id_prefix: str        # finding id prefix, e.g. "TW-"


REGISTRY: dict[str, ToolSpec] = {
    "tokenwatch": ToolSpec(
        name="tokenwatch",
        command="tokenwatch",
        audit_args=("scan", "--history", "--json"),
        id_prefix="TW-",
    ),
    "pipewatch": ToolSpec(
        name="pipewatch",
        command="pipewatch",
        audit_args=("audit", "--json"),
        id_prefix="PW-",
    ),
    "vsac": ToolSpec(
        name="vsac",
        command="vsac",
        audit_args=("scan", "--json"),
        id_prefix="VS-",
    ),
    # Wireless sensor (same-LAN edge IDS). Its audit surface emits the shared
    # finding envelope; the sensor daemon and hardware stay outside the suite.
    "wyrm": ToolSpec(
        name="wyrm",
        command="wyrm",
        audit_args=("audit", "--json"),
        id_prefix="WW-",
    ),
    
    # "molt": ToolSpec(name="molt", command="molt", audit_args=("check", "--json"), id_prefix="ML-"),
}


def installed_tools() -> list[ToolSpec]:
    """Return registry entries whose command is actually on PATH.

    gossamer never hard-fails because a suite member isn't installed --
    it just audits with whatever's present and says so.
    """
    return [spec for spec in REGISTRY.values() if which(spec.command)]


def missing_tools() -> list[ToolSpec]:
    return [spec for spec in REGISTRY.values() if not which(spec.command)]