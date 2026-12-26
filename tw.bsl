{
  "version": 1,
  "entries": [
    {
      "fingerprint": "twfp1:a195328ab3b7b661fad1a79f572a14f4d0c167fd9b28379c2cf93e931075168e",
      "path": "packages/gossamer-web/tests/ui_logic.test.mjs",
      "rule": "PRIVATEKEY",
      "reason": "Fake PEM private key (body is the literal 'ABC') used only as a UI test fixture in ui_logic.test.mjs. It is not a credential and never was one.",
      "expires": "2027-06-30",
      "approved_by": "tokenwatch maintainers (TW-26)"
    },
    {
      "fingerprint": "twfp1:0bb762ef868a44e58445f0d539502722095cef8066a8d443883ba80c68db7e57",
      "path": "packages/gossamer-web/gossamer_web/assets/static/api.js",
      "rule": "GENERICSECRET",
      "reason": "Fetch/XHR option keyed `credentials` with the literal 'same-origin' in the Web API client -- browser request semantics, not a credential value.",
      "expires": "2027-06-30"
    },
    {
      "fingerprint": "twfp1:439663591dc9ed172453b1f453c5b458555d1c0e452fc314955358c07ed2cf77",
      "path": "packages/gossamer-web/gossamer_web/assets/static/api.js",
      "rule": "GENERICSECRET",
      "reason": "Fetch option keyed `credentials` whose value is a caller-supplied options object -- not a credential value.",
      "expires": "2027-06-30"
    },
    {
      "fingerprint": "twfp1:05b75fce294c91ff319718badda75c4c57de18f9097fd2eaea2be53829e3dbd6",
      "path": "packages/gossamer-web/gossamer_web/assets/static/headless.js",
      "rule": "GENERICSECRET",
      "reason": "A SQLite MIME type string passed to a Blob constructor -- not a secret.",
      "expires": "2027-06-30"
    },
    {
      "fingerprint": "twfp1:c402077dfafb8312a60116c0e6f9acc0df72ceed7a261bfe6840dc57c4d61bfa",
      "path": "web/dashboard.html",
      "rule": "ENTROPY",
      "reason": "Historical copy (commit 76a4e9e35f) of a SQLite MIME type string; the file no longer exists in the tree. Not a secret.",
      "expires": "2027-06-30"
    }
  ],
  "hmac": "6b37e9eb6310d735cd921882d7af5accbed90a1ea3a590792c45a42a643a2301"
}
