import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { build, GUIDES, TEMAS, wrapGuide, titleOf } from './build.mjs';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');

test('every published guide exists and keeps a clean text', () => {
  for (const guide of GUIDES) {
    const text = fs.readFileSync(path.join(ROOT, guide), 'utf8').replace(/\r\n/g, '\n');
    assert.doesNotMatch(text, /[\x00-\x08\x0b\x0c\r\x0e-\x1f]/, guide);
  }
});

test('wrapGuide adds front matter and protects Liquid', () => {
  const out = wrapGuide('﻿# Título "raro"\r\nUsa {{ x }} y {% if %}.\r\n', 'X.md');
  assert.match(out, /^---\ntitle: "Título \\"raro\\""\nsource_path: "X.md"\n---\n\{% raw %\}\n# Título/);
  assert.match(out, /\{% endraw %\}\n$/);
  assert.doesNotMatch(out, /\r/);
  assert.throws(() => wrapGuide('# a\n{% endraw %}', 'Y.md'));
  assert.equal(titleOf('sin título', 'fallback'), 'fallback');
});

test('the default theme exists and every theme ships its stylesheet', () => {
  const config = fs.readFileSync(path.join(ROOT, 'docs-site/_config.yml'), 'utf8');
  const tema = config.match(/^tema:\s*(\S+)/m)?.[1];
  assert.ok(TEMAS.includes(tema), `tema por defecto desconocido: ${tema}`);
  for (const t of TEMAS) assert.ok(fs.existsSync(path.join(ROOT, `docs-site/assets/tema-${t}.css`)), t);
  const layout = fs.readFileSync(path.join(ROOT, 'docs-site/_layouts/default.html'), 'utf8');
  for (const t of TEMAS) assert.match(layout, new RegExp(`<option value="${t}">`), t);
});

test('build publishes the site and the guides, and nothing else from the repo', () => {
  const out = build(fs.mkdtempSync(path.join(os.tmpdir(), 'docs-site-')));
  try {
    for (const guide of GUIDES) assert.match(fs.readFileSync(path.join(out, guide), 'utf8'), /^---\ntitle: /);
    for (const file of ['index.md', '_config.yml', '_layouts/default.html', ...TEMAS.map(t => `assets/tema-${t}.css`)]) {
      assert.ok(fs.existsSync(path.join(out, file)), file);
    }
    assert.ok(!fs.existsSync(path.join(out, 'build.mjs')));
    const all = fs.readdirSync(out, { recursive: true }).map(String);
    assert.ok(!all.some(f => /\.env|\.sqlite|client_secret|\.py$/i.test(f)), all.join(', '));
  } finally {
    fs.rmSync(out, { recursive: true, force: true });
  }
  assert.throws(() => build(ROOT));
});

test('pages workflow only deploys from main and keeps write permissions in the deploy job', () => {
  const wf = fs.readFileSync(path.join(ROOT, '.github/workflows/pages.yml'), 'utf8').replace(/\r\n/g, '\n');
  const [head, jobs] = wf.split('\njobs:\n');
  assert.match(head, /permissions:\n  contents: read\n/);
  assert.doesNotMatch(wf, /pull_request_target|secrets\.|write-all/);
  const [b, deploy] = jobs.split('\n  deploy:\n');
  assert.doesNotMatch(b, /pages: write|id-token: write/);
  assert.match(deploy, /if: github\.event_name != 'pull_request' && github\.ref == 'refs\/heads\/main'/);
  assert.match(deploy, /pages: write\n      id-token: write/);
  assert.match(b, /node --test docs-site\/build\.test\.js/);
});
