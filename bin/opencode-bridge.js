#!/usr/bin/env node
import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { homedir } from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { copyFileSync, existsSync, lstatSync, mkdirSync, mkdtempSync, readFileSync, renameSync, rmSync } from 'node:fs';

const source = fileURLToPath(new URL('../opencode-bridge/', import.meta.url));
const files = ['SKILL.md', 'scripts/bridge.py', 'scripts/worker.py'];
const previousRelease = {
  'SKILL.md': 'a4df8b07a64f53f2156bc01bbd0bffbc428cc0550c36252f1bb796a0ee375b9b',
  'scripts/bridge.py': '3791fcd18ae3471f0ddff9779f6948e519dd1d7d4a98a52d739e98a3f1bb9b7c',
  'scripts/worker.py': '705b50eebbacd465fa506a54a7491a5b5b572142719dc18e6f82de138c28e41a'
};
const usage = [
  'opencode-bridge setup [--distro NAME] [--project PATH] [--bin WSL_PATH] [--server URL] [--cli-only]',
  'opencode-bridge install',
  'Install destination: $CLAUDE_CONFIG_DIR/skills/opencode-bridge (default: ~/.claude/skills/opencode-bridge).'
].join('\n');

function install() {
  const skills = path.resolve(process.env.CLAUDE_CONFIG_DIR || path.join(homedir(), '.claude'), 'skills');
  const target = path.join(skills, 'opencode-bridge');
  let updates;
  if (existsSync(target)) {
    updates = files.filter(file => {
      const installed = path.join(target, file);
      if (!lstatSync(installed).isFile()) throw new Error(`Review existing skill file: ${installed}`);
      const content = readFileSync(installed);
      if (content.equals(readFileSync(path.join(source, file)))) return false;
      if (createHash('sha256').update(content).digest('hex') !== previousRelease[file]) {
        throw new Error(`Local changes detected. Review ${installed} before upgrading.`);
      }
      return true;
    });
    if (!updates.length) {
      console.log(`Already installed: ${target}`);
      return;
    }
    if (![target, path.join(target, 'scripts')].every(dir => lstatSync(dir).isDirectory())) {
      throw new Error(`Review linked installation before upgrading: ${target}`);
    }
  }

  mkdirSync(skills, { recursive: true });
  const staging = mkdtempSync(path.join(skills, '.opencode-bridge-'));
  try {
    mkdirSync(path.join(staging, 'scripts'));
    for (const file of files) copyFileSync(path.join(source, file), path.join(staging, file));
    if (updates) {
      for (const file of updates.reverse()) renameSync(path.join(staging, file), path.join(target, file));
    } else {
      renameSync(staging, target);
    }
  } finally {
    rmSync(staging, { recursive: true, force: true });
  }
  console.log(`Installed: ${target}\nOpen Claude Code in your project and run /opencode-bridge.`);
}

const [action, ...args] = process.argv.slice(2);
try {
  if (action === 'setup') {
    const result = spawnSync('python', [path.join(source, 'scripts', 'bridge.py'), 'setup', ...args], { stdio: 'inherit' });
    if (result.error) throw result.error;
    process.exitCode = result.status ?? 1;
  } else if (action === 'install' && !args.length) {
    install();
  } else {
    console.log(usage);
    if (action && !['--help', '-h'].includes(action)) process.exitCode = 2;
  }
} catch (error) {
  console.error(error.message);
  process.exitCode = 1;
}
