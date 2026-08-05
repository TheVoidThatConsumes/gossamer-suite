# IAM JSON Canonical Form — v1.0

**Location:** `gossamer-suite/specs/iam-json-canonical-form.md`  
**Status:** Draft  
**Applies to:** AWS IAM policy documents (identity-based, resource-based, trust policies)

---

## Purpose

This spec defines a deterministic canonical form for IAM JSON policy documents. Any two
policy documents that are semantically equivalent must produce identical canonical output.
Any two documents that differ semantically must produce different canonical output.

Tools that hash IAM policy documents for baseline comparison (e.g. Molt) must canonicalize
according to this spec before hashing. Hash disputes must cite the specific version of this
spec in effect at the time the baseline was produced.

---

## Input assumptions

- Input is a valid JSON document representing an IAM policy.
- Input has already been parsed; encoding issues are the caller's responsibility.
- Comments are not valid JSON and will not appear in IAM policy documents. No comment-stripping
  step is needed.

---

## Canonical form rules

### 1. Key ordering — recursive, lexicographic

All JSON object keys are sorted lexicographically (Unicode code point order) at every level of
nesting. This applies to the top-level policy object, each `Statement` object, each `Principal`
object, and any other nested object regardless of depth.

Arrays are **not** reordered. Array element order is preserved exactly as-is (see §4 for
rationale).

### 2. Whitespace — minimal

- No whitespace between tokens.
- No trailing whitespace.
- No newlines except as required by the above (i.e. none).

The canonical form is a single unbroken line of JSON.

### 3. String values — preserved exactly

String values are not normalized. Case, spacing, and punctuation in values such as ARNs,
action names, and condition values are preserved as-is. Canonicalization is a structural
operation, not a semantic one.

Example: `"arn:aws:iam::123456789012:root"` and `"arn:aws:iam::123456789012:ROOT"` are
different strings and will produce different hashes. Semantic equivalence of ARNs is out
of scope.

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

### 5. Numeric values — preserved as parsed

JSON numbers are preserved in their parsed form. `1` and `1.0` are not normalised to each
other; if a policy document contains `1.0`, the canonical form contains `1.0`.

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

1. Parse the input JSON document.
2. Strip any fields in the normative strip list (§ Fields excluded).
3. Recursively sort all object keys lexicographically, at every level of nesting.
4. Serialize to JSON with no whitespace, using lowercase literals for booleans and null.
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

**SHA-256 of the above UTF-8 string:**  
`e3b0...` *(to be computed and recorded in the test fixture; do not hardcode in this spec)*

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