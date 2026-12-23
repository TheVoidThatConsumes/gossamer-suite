# nginx Configuration Canonical Form — v1.0

**Location:** `gossamer-suite/specs/nginx-canonical-form.md`
**Status:** Draft
**Applies to:** nginx configuration files (`nginx.conf` and included snippets)

---

## Purpose

Deterministic canonical form for nginx configuration so that formatting,
comments and brace placement do not change the hash, while any directive or
argument change does.

---

## Input assumptions

- UTF-8 text, already tokenized (this spec defines the serialization).
- `include` directives are **not** resolved: the included file is a separate
  input, canonicalized on its own. This keeps the hash stable under include
  path differences but means a semantic change inside an included file is
  drift of that file.
- Comments (`#` to end of line) are dropped.
- Quoted strings are already tokens; a `#` inside quotes is not a comment.

---

## Canonical form rules

### 1. Directive order is preserved

nginx evaluates many directives in order (`location` matching, `rewrite`,
`if`). Never sort.

### 2. One directive per line

- Simple directive: `name arg1 arg2;`
- Block directive: `name arg1 {` ... `}` with the closing brace on its own
  line at the parent's indentation.

### 3. Whitespace is normalized

- Exactly one space between the directive name and arguments, and between
  arguments.
- Two-space indentation per block level.
- No trailing whitespace; no blank lines.
- `;` attaches directly to the last argument; `{` is preceded by one space
  and followed by a newline.

### 4. Arguments are preserved exactly

Do not reorder, lowercase, or rewrite arguments. Quoted tokens keep their
quotes and content (including spaces and `#`). Variable references (`$host`,
`${name}`) are preserved verbatim.

### 5. Empty blocks are preserved as empty blocks

`location /x { }` canonicalizes to:

```
location /x {
}
```

An empty block is not the same as no block: do not drop it.

### 6. Case

Directive names are matched case-sensitively by nginx and are preserved
(the grammar has no case folding). Only the canonical serialization is
defined here.

---

## Algorithm

1. Tokenize (respecting quotes and comments), producing a directive tree.
2. Drop comments and blank lines.
3. Re-emit the tree in order with the whitespace rules above (two-space
   indent).
4. Encode UTF-8, hash with SHA-256.

---

## Reference example

**Input:**

```nginx
# edge config
http    {
  server{
      listen 80;
      location / { return 301 https://$host$request_uri; }
  }
}
```

**Canonical output:**

```
http {
  server {
    listen 80;
    location / {
      return 301 https://$host$request_uri;
    }
  }
}
```

---

## Exclusions / known gaps

- `include` resolution (see Input assumptions).
- Semantic equivalence of regex vs prefix locations, or of equivalent
  `rewrite`/`return` chains, is not resolved.
- Module-specific arguments (e.g. `proxy_pass` upstream equivalence) are
  compared as strings.
- The `if` directive is kept verbatim even though it is famously tricky.
