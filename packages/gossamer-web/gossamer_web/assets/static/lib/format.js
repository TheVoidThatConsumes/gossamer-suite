// lib/format.js — DOM-free formatting and contract-normalisation helpers.
// Kept dependency-free so the same functions can be unit-tested with Node's
// built-in test runner (no npm packages, no build step).

export const isObject = (v) => !!v && typeof v === 'object' && !Array.isArray(v);

export function asObject(v) {
  return isObject(v) ? v : {};
}

export function firstDefined(...values) {
  for (const v of values) if (v !== undefined && v !== null) return v;
  return undefined;
}

export function fmtBytes(n) {
  if (n === null || n === undefined || n === '' || !Number.isFinite(Number(n))) return '—';
  const num = Math.max(0, Number(n));
  if (num < 1024) return `${Math.round(num)} B`;
  const units = ['KB', 'MB', 'GB', 'TB', 'PB'];
  let value = num / 1024;
  let i = 0;
  while (value >= 1024 && i < units.length - 1) { value /= 1024; i += 1; }
  return `${value >= 10 ? value.toFixed(0) : value.toFixed(1)} ${units[i]}`;
}

export function fmtDuration(seconds) {
  if (seconds === null || seconds === undefined || !Number.isFinite(Number(seconds))) return '—';
  let s = Math.max(0, Math.round(Number(seconds)));
  const d = Math.floor(s / 86400); s %= 86400;
  const h = Math.floor(s / 3600); s %= 3600;
  const m = Math.floor(s / 60); s %= 60;
  if (d) return `${d}d ${h}h`;
  if (h) return `${h}h ${m}m`;
  if (m) return `${m}m ${s}s`;
  return `${s}s`;
}

export function fmtDate(iso, fallback = '—') {
  if (!iso) return fallback;
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return String(iso);
  return d.toLocaleString(undefined, {
    year: 'numeric', month: 'short', day: 'numeric',
    hour: '2-digit', minute: '2-digit',
  });
}

export function timeAgo(iso) {
  if (!iso) return 'never';
  const t = new Date(iso).getTime();
  if (Number.isNaN(t)) return String(iso);
  const s = Math.max(0, Math.round((Date.now() - t) / 1000));
  if (s < 60) return `${s}s ago`;
  if (s < 3600) return `${Math.round(s / 60)}m ago`;
  if (s < 86400) return `${Math.round(s / 3600)}h ago`;
  return `${Math.round(s / 86400)}d ago`;
}

// Coerce the many shapes a capability can take into yes / no / unknown.
// Unknown is deliberately not rendered as success.
export function nodeState(value) {
  if (value === undefined || value === null) return 'unknown';
  if (value === true) return 'yes';
  if (value === false) return 'no';
  if (typeof value === 'number') return value > 0 ? 'yes' : 'no';
  if (typeof value === 'string') {
    const v = value.trim().toLowerCase();
    if (['true', 'yes', 'available', 'enabled', 'ready', 'configured',
      'complete', 'active', 'installed', 'supported', 'ok'].includes(v)) return 'yes';
    if (['false', 'no', 'unavailable', 'disabled', 'missing', 'absent',
      'not_configured', 'none'].includes(v)) return 'no';
    return 'unknown';
  }
  if (Array.isArray(value)) return value.length ? 'yes' : 'no';
  if (isObject(value)) {
    for (const key of ['available', 'enabled', 'configured', 'ready',
      'installed', 'supported', 'present']) {
      if (key in value) return nodeState(value[key]);
    }
    if (Array.isArray(value.targets)) return value.targets.length ? 'yes' : 'no';
    const booleans = Object.values(value).filter((v) => typeof v === 'boolean');
    if (booleans.length) return booleans.some(Boolean) ? 'yes' : 'no';
    return 'unknown';
  }
  return 'unknown';
}

export function normalizeCapabilities(payload) {
  const body = asObject(payload);
  const nested = asObject(body.capabilities);
  const raw = Object.keys(nested).length ? nested : body;
  const backup = asObject(raw.backup);
  const identity = asObject(raw.identity);
  const storage = asObject(raw.storage);
  const seal = asObject(raw.seal);
  return {
    raw,
    apiVersion: firstDefined(raw.api_version, raw.apiVersion) ?? null,
    version: firstDefined(raw.version) ?? null,
    tls: firstDefined(raw.tls) ?? null,
    retention: firstDefined(raw.retention) ?? null,
    update: firstDefined(raw.update) ?? null,
    backup: {
      state: nodeState(backup),
      local: nodeState(backup.local),
      offsite: nodeState(backup.offsite),
      schedule: nodeState(backup.schedule),
      restore: nodeState(backup.restore),
      targets: Array.isArray(backup.targets) ? backup.targets : [],
    },
    identity: {
      state: nodeState(identity),
      local: nodeState(identity.local),
      oidc: nodeState(identity.oidc),
      saml: nodeState(identity.saml),
    },
    storage: {
      state: nodeState(storage),
      backend: storage.backend || storage.kind || null,
    },
    seal: {
      state: nodeState(seal),
      tpm2: nodeState(seal.tpm2),
      shamir: nodeState(seal.shamir),
      hardwareBacked: nodeState(seal.hardware_backed),
    },
    ha: nodeState(raw.ha),
    web: nodeState(raw.web),
    geoip: nodeState(raw.geoip),
    offline: nodeState(raw.offline),
  };
}

// Only yes means yes. Unknown is rendered as "not reported", never green.
export function capState(caps, path) {
  if (!caps) return 'unknown';
  const raw = caps.raw && typeof caps.raw === 'object' ? caps.raw : caps;
  const parts = String(path || '').split('.').filter(Boolean);
  let node = raw;
  for (const part of parts) {
    if (!isObject(node) || !(part in node)) return 'unknown';
    node = node[part];
  }
  return nodeState(node);
}

export function exactConfirm(input, expected) {
  return String(input ?? '') === String(expected ?? '');
}

// Password strength is a client-side hint only. The server remains the
// authority; this never blocks a submit by itself.
export function passwordStrength(password) {
  const pw = String(password ?? '');
  const issues = [];
  if (pw.length < 12) issues.push('Use at least 12 characters');
  if (!/[a-z]/.test(pw)) issues.push('Add a lowercase letter');
  if (!/[A-Z]/.test(pw)) issues.push('Add an uppercase letter');
  if (!/[0-9]/.test(pw)) issues.push('Add a number');
  if (!/[^A-Za-z0-9]/.test(pw)) issues.push('Add a symbol');
  const score = Math.max(0, 5 - issues.length);
  const label = !pw ? 'empty' : score >= 5 ? 'strong' : score >= 4 ? 'good'
    : score >= 3 ? 'fair' : 'weak';
  return { score, label, issues };
}
