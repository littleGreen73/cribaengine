// Prepara la fuente de la web de documentación (GitHub Pages) sin duplicar las guías:
// copia docs-site/ (portada, diseño, temas y configuración) y las guías de la raíz con su front matter.
// Jekyll construye después el HTML. Mismo esquema que la web de la Software Factory.
// Uso: node docs-site/build.mjs [carpeta-destino]   (por defecto _site-src/)
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');

// Guías publicadas. Una guía nueva solo aparece en la web si se añade aquí.
export const GUIDES = ['README.md', 'docs/instalar.md', 'docs/comando-criba.md', 'docs/configuracion.md', 'CHANGELOG.md'];

// Temas disponibles: assets/tema-<nombre>.css. El de por defecto se elige en _config.yml.
export const TEMAS = ['rumbo-norte', 'factory'];

export function titleOf(markdown, fallback) {
  const line = markdown.split(/\r?\n/).find(l => /^#\s+\S/.test(l));
  return line ? line.replace(/^#\s+/, '').trim() : fallback;
}

// Front matter + contenido protegido de Liquid: lo que parezca {{ }} o {% %} en una guía se publica tal cual.
export function wrapGuide(markdown, sourcePath) {
  const body = markdown.replace(/^﻿/, '').replace(/\r\n/g, '\n');
  if (body.includes('{% endraw %}')) throw new Error(`${sourcePath}: contiene {% endraw %} y no se puede proteger`);
  const title = titleOf(body, path.basename(sourcePath, '.md'));
  return [
    '---',
    `title: ${JSON.stringify(title)}`,
    `source_path: ${JSON.stringify(sourcePath)}`,
    '---',
    '{% raw %}',
    body.trimEnd(),
    '{% endraw %}',
    '',
  ].join('\n');
}

function copyDir(from, to) {
  fs.mkdirSync(to, { recursive: true });
  for (const entry of fs.readdirSync(from, { withFileTypes: true })) {
    const a = path.join(from, entry.name), b = path.join(to, entry.name);
    if (entry.isDirectory()) copyDir(a, b);
    else if (entry.name !== 'build.mjs' && !entry.name.endsWith('.test.js')) fs.copyFileSync(a, b);
  }
}

export function build(out = path.join(ROOT, '_site-src'), root = ROOT) {
  out = path.resolve(out);
  if (out === path.resolve(root)) throw new Error('El destino no puede ser la raíz del repositorio');
  fs.rmSync(out, { recursive: true, force: true });
  copyDir(path.join(root, 'docs-site'), out);
  for (const guide of GUIDES) {
    fs.mkdirSync(path.dirname(path.join(out, guide)), { recursive: true });
    fs.writeFileSync(path.join(out, guide), wrapGuide(fs.readFileSync(path.join(root, guide), 'utf8'), guide));
  }
  return out;
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const out = build(process.argv[2] ? path.resolve(process.argv[2]) : undefined);
  console.log(`Fuente de la web lista en ${path.relative(process.cwd(), out) || '.'}`);
}
