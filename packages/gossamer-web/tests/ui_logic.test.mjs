// Unit tests for the DOM-free Web helpers. Run with:
//   node --test packages/gossamer-web/tests
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  normalizeCapabilities,
  capState,
  nodeState,
  exactConfirm,
  passwordStrength,
  fmtBytes,
  fmtDuration,
  normalizeProtection,
  normalizeRecoveryKit,
  recoveryKitText,
  jobIdFrom,
  jobTerminal,
  jobSucceeded,
  rpoInfo,
  scheduleSummary,
  normalizeMfaEnrollment,
  buildOtpauthUri,
  normalizeTargetSecurity,
  sanitizeSetupDraft,
  normalizeSetupDraft,
  reportShapeErrors,
  asArray,
  countOf,
} from '../gossamer_web/assets/static/lib/format.js';

const ocelliCaps = {
  capabilities: {
    api_version: 'v1',
    storage: { backend: 'sqlite', available: true },
    backup: {
      local: true, offsite: false, targets: ['local', 'usb', 'smb', 's3'],
      schedule: true, restore: true,
    },
    seal: { tpm2: false, shamir: true, hardware_backed: false },
    identity: { local: false, oidc: true, saml: false },
    ha: false,
    web: true,
    geoip: false,
    offline: true,
  },
};

test('normalises the Ocelli capabilities envelope', () => {
  const caps = normalizeCapabilities(ocelliCaps);
  assert.equal(caps.apiVersion, 'v1');
  assert.equal(caps.backup.state, 'yes');
  assert.equal(caps.backup.local, 'yes');
  assert.equal(caps.backup.offsite, 'no');
  assert.equal(caps.identity.state, 'yes');
  assert.equal(caps.identity.local, 'no');
  assert.equal(caps.identity.oidc, 'yes');
  assert.equal(caps.storage.backend, 'sqlite');
  assert.equal(caps.offline, 'yes');
  assert.equal(capState(caps, 'backup.offsite'), 'no');
  assert.equal(capState(caps, 'update'), 'unknown');
});

test('normalises a flat capabilities payload', () => {
  const caps = normalizeCapabilities({
    backup: { local: false, offsite: true },
    identity: { local: true },
  });
  assert.equal(caps.backup.local, 'no');
  assert.equal(caps.backup.offsite, 'yes');
  assert.equal(caps.identity.local, 'yes');
  assert.equal(caps.apiVersion, null);
});

test('unknown capabilities are never promoted to success', () => {
  assert.equal(nodeState(undefined), 'unknown');
  assert.equal(nodeState(null), 'unknown');
  assert.equal(nodeState({}), 'unknown');
  assert.equal(nodeState({ available: false }), 'no');
  assert.equal(nodeState({ enabled: 'disabled' }), 'no');
  assert.equal(normalizeCapabilities({}).backup.state, 'unknown');
});

test('typed confirmation is exact and case-sensitive', () => {
  assert.equal(exactConfirm('RESTORE', 'RESTORE'), true);
  assert.equal(exactConfirm('restore', 'RESTORE'), false);
  assert.equal(exactConfirm('RESTORE ', 'RESTORE'), false);
  assert.equal(exactConfirm('', 'DISABLE admin'), false);
});

test('password hints match the server minimum', () => {
  assert.equal(passwordStrength('').label, 'empty');
  assert.equal(passwordStrength('short').score < 5, true);
  const strong = passwordStrength('correct-Horse-9-battery');
  assert.equal(strong.score, 5);
  assert.equal(strong.label, 'strong');
  assert.deepEqual(strong.issues, []);
});

test('byte and duration formatting is stable', () => {
  assert.equal(fmtBytes(0), '0 B');
  assert.equal(fmtBytes(1536), '1.5 KB');
  assert.equal(fmtBytes(null), '—');
  assert.equal(fmtDuration(0), '0s');
  assert.equal(fmtDuration(90061), '1d 1h');
  assert.equal(fmtDuration(null), '—');
});

test('normalises the nested Ocelli protection response', () => {
  const p = normalizeProtection({
    config: {
      target: { kind: 'local', path: '/var/lib/ocelli/backups' },
      schedule: { enabled: true, at: '03:30' },
      retention: { daily: 14, weekly: 8, monthly: 12 },
      offsite: { configured: false, kind: null },
    },
    status: {
      password_set: true, repo_present: true, snapshots: 1,
      last_backup: '2026-12-03T03:30:00Z', last_snapshot: 'abc12345',
      offsite: false,
    },
    snapshots: [{ id: 'abc12345', time: '2026-12-03T03:30:00Z', size: 1234 }],
    warning: 'Local backup only.',
  });
  assert.equal(p.target.kind, 'local');
  assert.equal(p.schedule.at, '03:30');
  assert.equal(p.offsiteConfigured, false);
  assert.equal(p.status.lastSuccess, '2026-12-03T03:30:00Z');
  assert.equal(p.status.passwordSet, true);
  assert.equal(p.snapshots.length, 1);
  assert.equal(p.snapshots[0].id, 'abc12345');
  assert.equal(p.snapshots[0].size, 1234);
  assert.equal(p.warning, 'Local backup only.');
});

test('accepts the flat protection contract and string targets', () => {
  const p = normalizeProtection({
    target: 'usb',
    schedule: { enabled: false },
    retention: { daily: 2 },
    status: { last_success: '2026-12-04T00:00:00Z', offsite: true },
    restore_points: [{ snapshot: 'snap1', timestamp: '2026-12-04T00:00:00Z' }],
  });
  assert.equal(p.target.kind, 'usb');
  assert.equal(p.offsiteConfigured, true);
  assert.equal(p.snapshots[0].id, 'snap1');
  assert.equal(p.snapshots[0].time, '2026-12-04T00:00:00Z');
});

test('job ids and terminal states are contract-tolerant', () => {
  assert.equal(jobIdFrom({ job_id: 'contract-id' }), 'contract-id');
  assert.equal(jobIdFrom({ id: 'ocelli-id' }), 'ocelli-id');
  assert.equal(jobIdFrom({}), null);
  assert.equal(jobTerminal('succeeded'), true);
  assert.equal(jobTerminal('running'), false);
  assert.equal(jobTerminal('failed'), true);
  assert.equal(jobSucceeded('succeeded'), true);
  assert.equal(jobSucceeded('failed'), false);
});

test('RPO uses the schedule and never turns a missing backup green', () => {
  const now = Date.parse('2026-12-04T12:00:00Z');
  const within = rpoInfo(normalizeProtection({
    schedule: { enabled: true, at: '03:30' },
    status: { last_success: '2026-12-04T06:00:00Z' },
  }), now);
  assert.equal(within.state, 'yes');
  assert.equal(within.targetSeconds, 86400);
  const stale = rpoInfo(normalizeProtection({
    schedule: { enabled: true, at: '03:30' },
    status: { last_success: '2026-12-02T12:00:00Z' },
  }), now);
  assert.equal(stale.state, 'warn');
  const none = rpoInfo(normalizeProtection({
    schedule: { enabled: true, at: '03:30' },
    status: {},
  }), now);
  assert.equal(none.state, 'warn');
  const manual = rpoInfo(normalizeProtection({
    schedule: { enabled: false },
    status: {},
  }), now);
  assert.equal(manual.state, 'unknown');
});

test('recovery kit normalisation handles text and code arrays', () => {
  assert.equal(recoveryKitText(normalizeRecoveryKit('one-time-text')), 'one-time-text');
  const kit = normalizeRecoveryKit({ id: 'k1', codes: ['a', 'b'] });
  assert.equal(kit.id, 'k1');
  assert.equal(recoveryKitText(kit), 'a\nb');
  assert.equal(normalizeRecoveryKit(null), null);
});

test('schedule summary describes the configured cadence', () => {
  assert.equal(scheduleSummary({ enabled: true, at: '03:30' }), 'daily at 03:30');
  assert.equal(scheduleSummary({ enabled: true, mode: 'weekly', day: 'Sunday', at: '04:00' }), 'weekly on Sunday at 04:00');
  assert.equal(scheduleSummary({ enabled: false }), 'manual');
});

test('MFA enrolment normalisation accepts nested shapes and never invents material', () => {
  const direct = normalizeMfaEnrollment({
    secret: 'JBSWY3DPEHPK3PXP',
    provisioning_uri: 'otpauth://totp/Ocelli:admin?secret=JBSWY3DPEHPK3PXP',
    recovery_codes: ['AAAA-BBBB', 'CCCC-DDDD'],
  });
  assert.equal(direct.secret, 'JBSWY3DPEHPK3PXP');
  assert.equal(direct.provisioningUri.startsWith('otpauth://'), true);
  assert.deepEqual(direct.recoveryCodes, ['AAAA-BBBB', 'CCCC-DDDD']);
  assert.equal(direct.hasMaterial, true);

  const nested = normalizeMfaEnrollment({
    mfa: { shared_secret: 'NESTED', otpauth_url: 'otpauth://totp/x', backup_codes: 'one\ntwo' },
  });
  assert.equal(nested.secret, 'NESTED');
  assert.deepEqual(nested.recoveryCodes, ['one', 'two']);

  const empty = normalizeMfaEnrollment({});
  assert.equal(empty.hasMaterial, false);
  assert.equal(empty.secret, '');
  assert.deepEqual(empty.recoveryCodes, []);
  assert.equal(buildOtpauthUri('', 'admin'), '');
  assert.match(buildOtpauthUri('JBSWY3DPEHPK3PXP', 'admin'), /^otpauth:\/\/totp\/Ocelli%3Aadmin\?/);
});

test('target security indicators never promote unknown to green', () => {
  const unknown = normalizeTargetSecurity({});
  assert.equal(unknown.tls, 'unknown');
  assert.equal(unknown.version, '');
  assert.equal(unknown.objectLock, 'unknown');

  const reported = normalizeTargetSecurity({
    secure: true, smb_version: '3.1.1', object_lock: false,
  });
  assert.equal(reported.tls, 'yes');
  assert.equal(reported.version, '3.1.1');
  assert.equal(reported.objectLock, 'no');

  const off = normalizeTargetSecurity({ tls: false, tls_required: true });
  assert.equal(off.tls, 'no');
});

test('setup draft sanitation drops credential-shaped fields and private keys', () => {
  const clean = sanitizeSetupDraft({
    tls: { enabled: true, hostname: 'ocelli.example', cert_path: '/etc/ocelli/tls/server.crt' },
    data: { retention_days: 30, storage_backend: 'sqlite' },
    password: 'never',
    nested: {
      secret: 'never',
      secretKey: 'never',
      token: 'never',
      private_key: 'never',
      notes: 'keep me',
      // Split so secret scanners don't flag the source; the sanitiser still
      // receives a PEM-shaped value at runtime.
      pem: '-----BEGIN '
        + 'PRIVATE KEY'
        + '-----\nABC\n-----END '
        + 'PRIVATE KEY-----',
    },
    list: [{ api_key: 'never', value: 1 }],
  });
  assert.equal(clean.tls.hostname, 'ocelli.example');
  assert.equal(clean.data.retention_days, 30);
  assert.equal(clean.nested.notes, 'keep me');
  assert.equal('password' in clean, false);
  assert.equal('secret' in clean.nested, false);
  assert.equal('secretKey' in clean.nested, false);
  assert.equal('token' in clean.nested, false);
  assert.equal('private_key' in clean.nested, false);
  assert.equal('pem' in clean.nested, false);
  assert.equal('api_key' in clean.list[0], false);
  assert.equal(clean.list[0].value, 1);
});

test('setup draft normalisation accepts envelopes and safe defaults', () => {
  const d = normalizeSetupDraft({
    draft: {
      tls: { enabled: true, mode: 'existing', hostname: 'ocelli.example', port: 8443, cert_path: '/x.pem' },
      data: { retention_days: 90, storage_backend: 'postgres' },
      protection: { enabled: true, offsite_kind: 's3', offsite_endpoint: 's3.example' },
    },
  });
  assert.equal(d.tls.enabled, true);
  assert.equal(d.tls.mode, 'existing');
  assert.equal(d.tls.listen_host, '127.0.0.1');
  assert.equal(d.tls.port, 8443);
  assert.equal(d.data.retention_days, 90);
  assert.equal(d.protection.offsite_kind, 's3');
  assert.equal(d.protection.offsite_endpoint, 's3.example');

  const empty = normalizeSetupDraft({});
  assert.equal(empty.tls.enabled, false);
  assert.equal(empty.tls.port, 443);
  assert.equal(empty.data.retention_days, 30);
  assert.equal(empty.protection.offsite_kind, 'none');
});

test('report shape guard accepts a well-formed report', () => {
  const report = {
    schema_version: '1.0', suite: 'gossamer', timestamp: '2026-08-04T08:00:00Z',
    repo: '.', tools_run: ['pipewatch'], tools_missing: [], errors: [],
    findings: [{
      id: 'PW-INJ-001', severity: 'CRITICAL', category: 'pull-request-target',
      title: 'x', location: 'ci.yml:1', non_scored: false,
    }],
    summary: { total: 1, CRITICAL: 1, HIGH: 0, MEDIUM: 0, LOW: 0, INFO: 0 },
  };
  assert.deepEqual(reportShapeErrors(report), []);
  assert.deepEqual(reportShapeErrors({ findings: [], dependencies: [] }), []);
});

test('report shape guard rejects non-objects and malformed findings', () => {
  assert.deepEqual(reportShapeErrors(null), ['report must be a JSON object']);
  assert.deepEqual(reportShapeErrors([]), ['report must be a JSON object']);
  assert.deepEqual(reportShapeErrors({ findings: {} }), ['findings must be an array']);
  assert.deepEqual(reportShapeErrors({ dependencies: 'nope' }), ['dependencies must be an array']);

  const bad = reportShapeErrors({
    findings: [
      null,
      { id: 7, severity: 'critical', category: 'x', title: '', location: 'l', non_scored: 'true' },
    ],
  });
  assert.ok(bad.some((e) => e.includes('findings[0] must be an object')));
  assert.ok(bad.some((e) => e.includes('findings[1].id must be a non-empty string')));
  assert.ok(bad.some((e) => e.includes('findings[1].severity is not a known severity')));
  assert.ok(bad.some((e) => e.includes('findings[1].title must be a non-empty string')));
  assert.ok(bad.some((e) => e.includes('findings[1].non_scored must be a boolean')));
});

test('array and count helpers never trust imported values', () => {
  assert.deepEqual(asArray('x'), []);
  assert.deepEqual(asArray([1]), [1]);
  assert.equal(countOf('12'), 12);
  assert.equal(countOf('nope'), 0);
  assert.equal(countOf(undefined), 0);
});
