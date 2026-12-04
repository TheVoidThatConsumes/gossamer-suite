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
