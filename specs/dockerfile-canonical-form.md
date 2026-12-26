# Dockerfile Canonical Form — v1.0

**Location:** `gossamer-suite/specs/dockerfile-canonical-form.md`
**Status:** Draft
**Applies to:** Dockerfiles and Containerfiles (BuildKit/Buildah-compatible)

---

## Purpose

Deterministic canonical form for a parsed Dockerfile so that two files that
differ only in formatting hash identically, while any instruction or argument
change changes the hash. This is the Basemark target after IAM JSON.

---

## Input assumptions

- UTF-8 text, already parsed into instructions (this spec defines the
  serialization, not the parser).
- Parser directives at the top (`# syntax=...`, `# escape=...`) are metadata:
  they are dropped from the canonical form (they do not change the built
  image layers) but MUST be honoured by the parser before parsing.
- Comments and blank lines are dropped.
- Heredocs are already attached to their instruction by the parser.

---

## Canonical form rules

### 1. Instruction order is preserved

Dockerfile semantics depend on order (layers, `ARG` scope, stage order). Never
sort instructions.

### 2. Instruction keywords are uppercased

`from`, `From` and `FROM` are the same instruction.

### 3. One instruction per line, single space separators

- Collapse runs of whitespace between arguments to one space.
- No leading or trailing whitespace.
- Line continuations (`\` + newline, honouring the parser's escape directive)
  are already joined by the parser; the canonical form has no continuations.

### 4. Arguments are preserved exactly (after whitespace normalization)

Shell-form payloads (`RUN apt-get update && apt-get install -y curl`) keep
their content: quoting, operators and order are semantic. Do not reorder
flags, rewrite `&&` chains, or expand variables.

Exception: whitespace inside quoted strings is preserved (only inter-argument
whitespace collapses).

### 5. JSON form is kept distinct from shell form

`RUN ["executable", "arg"]` (exec form) and `RUN executable arg` (shell form)
have different semantics. Preserve the form and, for JSON form, the exact JSON
array serialization (same string rules as the IAM spec: UTF-8, no ASCII
escaping, minimal escapes).

### 6. Stage names and aliases are preserved

`FROM x AS build` keeps `build` exactly (case-sensitive); only the `AS`
keyword is uppercased.

### 7. Trailing comments are dropped

`RUN echo hi # not an argument` -- the comment is not part of the instruction.

### 8. Final newline

Every canonical instruction line ends with exactly one `\n`; no blank lines.

---

## Algorithm

1. Parse the file (honouring parser directives), producing an ordered list of
   (keyword, arguments, heredoc bodies).
2. Drop comments, blank lines and parser directives.
3. Uppercase the keyword; collapse inter-argument whitespace; keep quoted and
   JSON-form content exact.
4. Re-emit one instruction per line, in order, each terminated by `\n`.
5. Encode as UTF-8; hash with SHA-256.

---

## Reference example

**Input:**

```dockerfile
# syntax=docker/dockerfile:1
from python:3.12-slim as base
RUN apt-get update \
    && apt-get install -y curl
COPY . /app
CMD ["python", "/app/main.py"]
```

**Canonical output:**

```
FROM python:3.12-slim AS base
RUN apt-get update && apt-get install -y curl
COPY . /app
CMD ["python", "/app/main.py"]
```

---

## Exclusions / known gaps

- Base image contents and digests are not resolved (`python:3.12-slim` is
  compared as a string; `python:3.12` vs `python:3.12.1` differ).
- `ARG` values supplied at build time are not substituted.
- `.dockerignore` is out of scope.
- Heredoc body content is preserved verbatim (no shell normalization).
