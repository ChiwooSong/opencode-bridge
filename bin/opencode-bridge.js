#!/usr/bin/env node
import { spawnSync } from 'node:child_process';
import { homedir } from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { copyFileSync, existsSync, lstatSync, mkdirSync, mkdtempSync, readFileSync, renameSync, rmSync } from 'node:fs';

const source = fileURLToPath(new URL('../opencode-bridge/', import.meta.url));
const files = ['SKILL.md', 'scripts/bridge.py', 'scripts/worker.py'];
const usage = [
  'opencode-bridge setup [--distro NAME] [--project PATH] [--bin WSL_PATH] [--server URL]',
  'opencode-bridge install',
  'Install destination: $CLAUDE_CONFIG_DIR/skills/opencode-bridge (default: ~/.claude/skills/opencode-bridge).'
].join('\n');

function install() {
  const skills = path.resolve(process.env.CLAUDE_CONFIG_DIR || path.join(homedir(), '.claude'), 'skills');
  const target = path.join(skills, 'opencode-bridge');
  if (existsSync(target)) {
    const matches = files.every(file => {
      const installed = path.join(target, file);
      return existsSync(installed) && lstatSync(installed).isFile() &&
        readFileSync(installed).equals(readFileSync(path.join(source, file)));
    });
    if (!matches) throw new Error(`Existing skill differs. Review the files before replacing ${target}`);
    console.log(`Already installed: ${target}`);
    return;
  }

  mkdirSync(skills, { recursive: true });
  const staging = mkdtempSync(path.join(skills, '.opencode-bridge-'));
  try {
    mkdirSync(path.join(staging, 'scripts'));
    for (const file of files) copyFileSync(path.join(source, file), path.join(staging, file));
    renameSync(staging, target);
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
