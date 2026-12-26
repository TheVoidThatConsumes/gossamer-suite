"""
Registry of known Gossamer suite tools.

Each entry maps a tool name to the console-script command that invokes it,
and the flag that makes it emit the shared JSON report envelope. This is
the single place that needs updating when VSac / Basemark / Web ship --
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
    # Whether `gossamer audit` includes this tool. False for tools whose
    # audit output depends on host hardware/environment rather than the
    # repository being audited (wyrm's wireless sensor), which would
    # otherwise poison a repo self-audit with unrelated findings. The tool
    # is still listed by `gossamer status` and reachable via passthrough.
    repo_audit: bool = True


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
    # Excluded from repo audits: its findings describe the host's wireless
    # environment, not the repository, so a self-audit gate would fail for
    # reasons unrelated to the code. `gossamer wyrm ...` still works.
    "wyrm": ToolSpec(
        name="wyrm",
        command="wyrm",
        audit_args=("audit", "--json"),
        id_prefix="WW-",
        repo_audit=False,
    ),
    "basemark": ToolSpec(
        name="basemark",
        command="basemark",
        audit_args=("check", "--json"),
        id_prefix="BM-",
    ),
}


def installed_tools() -> list[ToolSpec]:
    """Return registry entries whose command is actually on PATH.

    gossamer never hard-fails because a suite member isn't installed --
    it just audits with whatever's present and says so.
    """
    return [spec for spec in REGISTRY.values() if which(spec.command)]


def missing_tools() -> list[ToolSpec]:
    return [spec for spec in REGISTRY.values() if not which(spec.command)]