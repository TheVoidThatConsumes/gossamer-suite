"""Reference implementation of the IAM JSON canonical form v1.0.

Normative document: specs/iamjson-canonical-form.md (frozen v1.0).

This module is the executable definition shared by the specification's
fixtures and tests. It is intentionally not part of the `gossamer` runtime
package: it exists so the spec, its reference vectors and its SHA-256 pin
cannot drift apart silently.

Deliberate deviation from RFC 8785 (JCS), recorded in the spec section 1:
object keys are sorted by Unicode CODE POINT order, not by UTF-16 code units.
Everything else here (string escaping, number formatting) follows JCS.

Zero dependencies (stdlib only).
"""

from __future__ import annotations

import hashlib
import json
import math
import re

# Fields stripped before canonicalization (spec "Fields excluded"): only the
# top-level AWS-assigned policy Id. Nested "id" keys are policy content.
_STRIP_TOP_LEVEL = ("id",)


class CanonicalizationError(ValueError):
    """The input has no canonical form (invalid JSON, no single meaning)."""


# ---------------------------------------------------------------------------
# Parsing: reject everything the spec rejects at parse time
# ---------------------------------------------------------------------------

def _reject_constant(value):
    raise CanonicalizationError(f"non-JSON number: {value}")


def _no_duplicate_keys(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise CanonicalizationError(f"duplicate object key: {key!r}")
        obj[key] = value
    return obj


def _check_strings(value):
    if isinstance(value, str):
        if any(0xD800 <= ord(ch) <= 0xDFFF for ch in value):
            raise CanonicalizationError("lone UTF-16 surrogate in string data")
    elif isinstance(value, dict):
        for key, item in value.items():
            _check_strings(key)
            _check_strings(item)
    elif isinstance(value, list):
        for item in value:
            _check_strings(item)


def parse(text):
    """Parse JSON text, rejecting duplicate keys, NaN/Infinity and surrogates."""
    try:
        value = json.loads(text, object_pairs_hook=_no_duplicate_keys,
                           parse_constant=_reject_constant)
    except json.JSONDecodeError as exc:
        raise CanonicalizationError(f"invalid JSON: {exc}") from exc
    _check_strings(value)
    return value


# ---------------------------------------------------------------------------
# Serialization
# ---------------------------------------------------------------------------

_ESCAPES = {
    '"': '\\"', "\\": "\\\\",
    "\b": "\\b", "\f": "\\f", "\n": "\\n", "\r": "\\r", "\t": "\\t",
}


def _string(value):
    out = ['"']
    for ch in value:
        if ch in _ESCAPES:
            out.append(_ESCAPES[ch])
        elif ord(ch) < 0x20:
            out.append("\\u%04x" % ord(ch))
        else:
            out.append(ch)
    out.append('"')
    return "".join(out)


def number_to_json(value):
    """ECMAScript Number::toString (RFC 8785 section 3.2.2.3, ECMA-262 7.1.12.1)."""
    if isinstance(value, bool):
        raise CanonicalizationError("boolean is not a number")
    if isinstance(value, int):
        if abs(value) <= 2 ** 53:
            return str(value)
        value = float(value)
    number = float(value)
    if not math.isfinite(number):
        raise CanonicalizationError("non-finite number")
    if number == 0:
        return "0"  # covers -0.0
    sign = "-" if number < 0 else ""
    text = repr(abs(number))
    if "e" in text:
        mantissa, exponent = text.split("e")
        exponent = int(exponent)
    else:
        mantissa, exponent = text, 0
    # repr(9007199254740992.0) == '9007199254740992.0': the trailing zero is
    # not a significant digit and would leak into the digit string.
    if "." in mantissa:
        mantissa = mantissa.rstrip("0").rstrip(".")
    int_part, _, frac_part = mantissa.partition(".")
    all_digits = int_part + frac_part
    stripped = all_digits.lstrip("0")
    leading = len(all_digits) - len(stripped)
    digits = stripped
    # value == 0.<digits> * 10**n
    n = len(int_part) - leading + exponent
    k = len(digits)
    if k <= n <= 21:
        return sign + digits + "0" * (n - k)
    if 0 < n <= 21:
        return sign + digits[:n] + "." + digits[n:]
    if -6 < n <= 0:
        return sign + "0." + "0" * (-n) + digits
    exp = n - 1
    mantissa = digits[0] + ("." + digits[1:] if k > 1 else "")
    return sign + mantissa + "e" + ("+" if exp >= 0 else "-") + str(abs(exp))


def _strip_top_level(value):
    if isinstance(value, dict):
        return {k: v for k, v in value.items() if k not in _STRIP_TOP_LEVEL}
    return value


def serialize(value):
    """Serialize an already-parsed JSON value to the canonical string."""
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, str):
        return _string(value)
    if isinstance(value, (int, float)):
        return number_to_json(value)
    if isinstance(value, list):
        return "[" + ",".join(serialize(item) for item in value) + "]"
    if isinstance(value, dict):
        # Code point order (spec section 1), not UTF-16 (RFC 8785 3.2.3).
        items = sorted(value.items(), key=lambda kv: kv[0])
        return "{" + ",".join(_string(k) + ":" + serialize(v) for k, v in items) + "}"
    raise CanonicalizationError(f"not a JSON value: {type(value).__name__}")


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def canonicalize(value):
    """Canonical string for a parsed JSON value (top-level `id` stripped)."""
    return serialize(_strip_top_level(value))


def canonicalize_text(text):
    return canonicalize(parse(text))


def canonical_bytes(value):
    return canonicalize(value).encode("utf-8")


def canonical_hash(value):
    """SHA-256 hex digest of the canonical UTF-8 form (spec algorithm step 6)."""
    return hashlib.sha256(canonical_bytes(value)).hexdigest()


def canonical_hash_text(text):
    return canonical_hash(parse(text))


# Kept for symmetry with readers of the spec's step list.
__all__ = [
    "CanonicalizationError", "parse", "serialize", "canonicalize",
    "canonicalize_text", "canonical_bytes", "canonical_hash",
    "canonical_hash_text",
]
