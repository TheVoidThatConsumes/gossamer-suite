"""Make the repo root importable when running pytest without installing.

The suite tools validate their own --json output against these schemas from
their own CI, where gossamer-suite may not be pip-installed -- same spirit
here: tests should run from a plain checkout.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
