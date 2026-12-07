import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('../', import.meta.url));
test('install into a custom configuration path and preserve local edits on repeat', t => {
  const config = mkdtempSync(path.join(tmpdir(), '스킬 설치 '));
  t.after(() => rmSync(config, { recursive: true, force: true }));
  const install = () => spawnSync(process.execPath, [path.join(root, 'bin/opencode-bridge.js'), 'install'],
    { encoding: 'utf8', env: { ...process.env, CLAUDE_CONFIG_DIR: config } });
  const target = path.join(config, 'skills/opencode-bridge');
  const first = install();
  assert.equal(first.status, 0, first.stderr);
  for (const file of ['SKILL.md', 'scripts/bridge.py', 'scripts/worker.py']) {
    assert.deepEqual(readFileSync(path.join(target, file)), readFileSync(path.join(root, 'opencode-bridge', file)));
  }
  assert.equal(install().status, 0);
  const existing = path.join(target, 'SKILL.md');
  writeFileSync(existing, 'local edits');
  assert.notEqual(install().status, 0);
  assert.equal(readFileSync(existing, 'utf8'), 'local edits');
});
