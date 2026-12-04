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
