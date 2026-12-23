# Kubernetes Manifest Canonical Form — v1.0

**Location:** `gossamer-suite/specs/kubernetes-canonical-form.md`
**Status:** Draft
**Applies to:** Kubernetes YAML/JSON manifests (single or multi-document)

---

## Purpose

Deterministic canonical form for Kubernetes manifests so that a manifest that
only changed formatting, key order, or server-injected metadata hashes
identically, while any spec change changes the hash.

---

## Input assumptions

- Input is YAML (one or more `---`-separated documents) or JSON; it is parsed
  to JSON values first. YAML anchors/aliases are resolved by the parser.
- YAML scalar typing is the parser's (YAML 1.1 vs 1.2 differences are the
  parser's responsibility; document the parser used by the producer).
- Duplicate mapping keys are rejected, not silently last-wins.
- Non-string keys are rejected (Kubernetes requires string keys).

---

## Canonical form rules

### 1. Document order is preserved

Multi-document files keep document order (apply order can matter for CRDs and
resources). Empty documents are dropped. A trailing `---` adds nothing.

### 2. Object keys are sorted by Unicode code point, recursively

Same rule and rationale as the IAM JSON spec §1: code point order, not
UTF-16. Object key order is never semantic in Kubernetes.

### 3. Array order is preserved

`containers`, `env`, `volumeMounts`, `imagePullSecrets`, `items` and every
other list keep their order. Several Kubernetes lists are order-insensitive
maps (e.g. `env` keyed by name), but reordering is a review-worthy change and
sorting would hide it. If a producer needs order-insensitive comparison, it
must pre-sort explicitly at the call site.

Exception: `kind: List` is unwrapped? **No** -- its `items` order is
preserved like any other array.

### 4. Server-injected metadata is stripped

Strip these fields wherever they appear in `metadata` (all are assigned by
the API server, not the author):

- `metadata.creationTimestamp`
- `metadata.resourceVersion`
- `metadata.uid`
- `metadata.generation`
- `metadata.managedFields`
- `metadata.selfLink`
- the whole top-level `status` object (server-reported state)

Do not strip `metadata.name`, `namespace`, `labels`, `annotations` (author
content; `kubectl.kubernetes.io/last-applied-configuration` is stripped as
server-injected -- decide at the call site with `--strip-field` if a producer
wants it kept).

### 5. Scalars

- Strings are preserved exactly (no case folding), serialized per the IAM
  spec's string rule (UTF-8, minimal escapes).
- Numbers are normalized per RFC 8785 (the IAM spec §5 rule): `1` and `1.0`
  are the same value. Kubernetes quantities (`"100m"`, `"1Gi"`) are strings
  and are preserved.
- `true`/`false`/`null` are lowercase literals. YAML booleans (`yes`, `on`)
  are already resolved by the parser to `true`.
- Timestamps are strings and are preserved unless stripped above.

### 6. No whitespace

Single-line output, no insignificant whitespace.

---

## Algorithm

1. Parse every document (rejecting duplicate keys, non-string keys).
2. Drop empty documents.
3. Strip the server-injected fields (§4).
4. Recursively sort object keys by code point.
5. Serialize with the IAM spec's string and number rules.
6. Join documents with `\n---\n` (no trailing newline), encode UTF-8, hash
   with SHA-256.

---

## Reference example

**Input:**

```yaml
apiVersion: v1
kind: Pod
metadata:
  name: web
  creationTimestamp: "2026-01-01T00:00:00Z"
  labels: {app: web}
spec:
  containers:
    - name: web
      image: nginx:1.27
      ports: [{containerPort: 80}]
status:
  phase: Running
```

**Canonical output:**

```
{"apiVersion":"v1","kind":"Pod","metadata":{"labels":{"app":"web"},"name":"web"},"spec":{"containers":[{"image":"nginx:1.27","name":"web","ports":[{"containerPort":80}]}]}}
```

---

## Exclusions / known gaps

- Defaulted fields injected by the API server at admission (not in the
  manifest) are not modeled; only the explicitly listed metadata is stripped.
- Semantic equivalence of `image: nginx` vs `image: nginx:latest` is not
  resolved (strings differ).
- Cross-resource references (ConfigMap names, service selectors) are not
  resolved.
- Helm/Kustomize templating is out of scope: canonicalize rendered output.
