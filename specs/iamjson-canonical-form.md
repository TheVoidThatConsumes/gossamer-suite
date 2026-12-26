# IAM JSON Canonical Form — v1.0

**Location:** `gossamer-suite/specs/iamjson-canonical-form.md`  
**Status:** Frozen v1.0  
**Applies to:** AWS IAM policy documents (identity-based, resource-based, trust policies)

---

## Purpose

This spec defines a deterministic canonical form for IAM JSON policy documents. Any two
policy documents that are semantically equivalent must produce identical canonical output.
Any two documents that differ semantically must produce different canonical output.

"Semantically equivalent" here means: equal JSON values after parsing. Object member order
and insignificant whitespace are ignored; numbers compare by mathematical value (`1` and
`1.0` are the same value); strings compare by exact Unicode code point sequence. Documents
that are not valid JSON values (duplicate object keys, `NaN`/`Infinity`, lone surrogates)
have no canonical form and are rejected at parse time (see Input assumptions).

Tools that hash IAM policy documents for baseline comparison (e.g. Basemark) must canonicalize
according to this spec before hashing. Hash disputes must cite the specific version of this
spec in effect at the time the baseline was produced.

---

## Input assumptions

- Input is a valid JSON document representing an IAM policy, decoded as UTF-8 text.
- Input has already been parsed; encoding issues are the caller's responsibility. The
  parser MUST reject, not silently coerce:
  - duplicate object keys (a duplicate key has no single meaning, so there is no single
    canonical form),
  - `NaN`, `Infinity`, and `-Infinity` (not JSON values),
  - lone UTF-16 surrogates (not encodable as UTF-8).
- Numbers may be integers or finite floats; they are compared by mathematical value (see §5).
- Comments are not valid JSON and will not appear in IAM policy documents. No comment-stripping
  step is needed.

---

## Canonical form rules

### 1. Key ordering — recursive, lexicographic

All JSON object keys are sorted lexicographically (Unicode code point order) at every level of
nesting. This applies to the top-level policy object, each `Statement` object, each `Principal`
object, and any other nested object regardless of depth.

**Frozen decision (v1.0): code point order, deliberately not UTF-16.**
RFC 8785 (JCS) §3.2.3 sorts object keys by UTF-16 code units; this spec does not. Rationale:
the equivalence relation stated in Purpose compares strings by Unicode code point sequence;
code point order equals UTF-8 byte order for valid UTF-8 (so hashing the UTF-8 canonical form
agrees with comparing the parsed keys); and Python/Go/Rust compare strings in code point
(byte) order, while only ECMAScript compares by UTF-16 code units. The two orders differ only
when the keys mix a non-BMP character (U+10000 and above) with a BMP character in
U+E000-U+FFFF: UTF-16 puts the non-BMP key first (leading surrogate D800-DBFF), code point
order puts the U+E000-U+FFFF key first. The reference fixture pins this with
`key_ordering_non_bmp`. Any future change to this rule requires a new spec version, since
existing baselines would stop verifying.

Arrays are **not** reordered. Array element order is preserved exactly as-is (see §4 for
rationale).

### 2. Whitespace — minimal

- No whitespace between tokens.
- No trailing whitespace.
- No newlines except as required by the above (i.e. none).

The canonical form is a single unbroken line of JSON.

### 3. String values — preserved exactly, serialized as UTF-8

String values are not normalized. Case, spacing, and punctuation in values such as ARNs,
action names, and condition values are preserved as-is. Canonicalization is a structural
operation, not a semantic one.

Example: `"arn:aws:iam::123456789012:root"` and `"arn:aws:iam::123456789012:ROOT"` are
different strings and will produce different hashes. Semantic equivalence of ARNs is out
of scope.

Serialization of strings is normative: emit UTF-8 with **no ASCII escaping**
(`ensure_ascii=false` in Python terms). Non-ASCII characters appear literally. Escape only
what JSON requires: `"` as `\"`, `\` as `\\`, and control characters U+0000–U+001F (`\b`,
`\f`, `\n`, `\r`, `\t`, everything else as `\u00XX` with lowercase hex). An ASCII-escaped
serialization of the same document would hash differently, so it is not conformant.

### 4. Array ordering — preserved, not sorted

`Statement`, `Action`, `Resource`, `NotAction`, `NotResource`, and `Principal` arrays are
**not** sorted. Rationale: IAM evaluates statements in order for some policy types, and
reordering could obscure a meaningful operator change. A tool that sorts arrays would treat
a reordered policy as identical to the original, hiding a potential drift event. False
negatives are the worse failure mode for a security tool; accept the false positive risk of
flagging a semantically-equivalent reorder instead.

If a specific deployment is known to produce non-deterministic array ordering from tooling
(e.g. a policy generator that randomises statement order), use `--strip-fields` or a
pre-canonicalization sort step configured explicitly at the call site — do not bake
array sorting into the canonical form.

### 5. Numeric values — normalized per RFC 8785

JSON numbers are compared by mathematical value, so `1` and `1.0` are the same value and
MUST serialize identically. Numbers are serialized as specified by RFC 8785 (JCS) §3.2.2.3,
i.e. ECMAScript's `Number::toString`: the shortest decimal that round-trips, no leading
`+`, no superfluous `.0`, exponent notation only for magnitude ≥ 1e21 or < 1e-6, and `-0`
serialized as `0`. `NaN` and `Infinity` are not JSON and are rejected at parse time.

(The previous revision preserved `1.0` verbatim, which contradicted the semantic-equivalence
goal in Purpose: two equal JSON numbers would have hashed differently.)

### 6. Boolean and null values — lowercase literals

`true`, `false`, and `null` are emitted as lowercase JSON literals. This matches standard
JSON; no IAM document should contain uppercase variants, but if one is encountered after
parsing it will be normalised to lowercase by any compliant JSON serialiser.

---

## Fields excluded from canonicalization (strip list)

The following fields are stripped before canonicalization if present. They are metadata
injected by AWS or tooling and do not reflect operator-authored policy content.

| Field path | Reason for exclusion |
|---|---|
| `$.id` (top-level policy `Id`) | AWS-assigned; not always present; not operator-authored in managed policies |

No other fields are stripped by default. Fields added by specific AWS services or third-party
tooling that cause false positives should be handled via `--strip-fields` at the call site,
not added to this normative strip list without a cross-repo PR.

**Note:** `Version` (e.g. `"2012-10-17"`) is **not** stripped. It is operator-meaningful and
a change to it should register as drift.

---

## Algorithm — step by step

1. Parse the input JSON document, rejecting duplicate keys, `NaN`/`Infinity`, and lone
   surrogates.
2. Strip any fields in the normative strip list (§ Fields excluded).
3. Recursively sort all object keys lexicographically, at every level of nesting.
4. Serialize to JSON with no whitespace, using the string rule (§3: UTF-8, no ASCII
   escaping), the number rule (§5: RFC 8785), lowercase `true`/`false`/`null`, and no
   insignificant whitespace.
5. Encode the result as UTF-8.
6. Hash with SHA-256. The hex digest is the canonical hash for this document.

---

## Reference input / output

**Input** (formatted for readability):

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "AllowS3Read",
      "Effect": "Allow",
      "Action": [
        "s3:GetObject",
        "s3:ListBucket"
      ],
      "Resource": "*",
      "Principal": {
        "AWS": "arn:aws:iam::123456789012:root"
      }
    }
  ]
}
```

**Canonical output** (single line, keys sorted at every level):

```
{"Statement":[{"Action":["s3:GetObject","s3:ListBucket"],"Effect":"Allow","Principal":{"AWS":"arn:aws:iam::123456789012:root"},"Resource":"*","Sid":"AllowS3Read"}],"Version":"2012-10-17"}
```

**SHA-256 of the above UTF-8 string:** recorded (with the input and canonical string) in
[`specs/fixtures/iamjson-canonical-form.reference.json`](fixtures/iamjson-canonical-form.reference.json)
and exercised by `tests/test_specs.py` — not hardcoded here, so the spec and the fixture
cannot drift apart silently.

---

## Explicit exclusions / known gaps

- **Semantic equivalence of ARNs** — wildcards, partition variants, and region variants are not
  resolved. `arn:aws:s3:::my-bucket` and `arn:aws:s3:::my-bucket/*` will hash differently even
  if a policy evaluates them identically in some contexts. This is intentional.
- **Condition block key normalisation** — condition operator keys (e.g. `StringEquals` vs
  `stringequals`) are preserved as-is. AWS treats these case-insensitively; this spec does not.
  A change in case will register as drift.
- **Cross-account and service principal equivalence** — not resolved.
- **Non-deterministic array ordering from generators** — not solved by this spec; use an
  explicit pre-sort step at the call site if needed (see §4).

---

## Version history

| Version | Changes |
|---|---|
| 1.0 | Initial spec |
| 1.0 (frozen) | Status Draft -> Frozen. Key ordering frozen to Unicode code point order; the deviation from RFC 8785 §3.2.3 (UTF-16 code units) is now recorded normatively in §1 and pinned by a fixture. |