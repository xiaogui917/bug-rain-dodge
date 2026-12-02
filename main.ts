// make.fun entry point (Node 22, standard library only): the gate reads
// /output/POST.json, so this program copies the repository's POST.json there.
// Outside the grader's container, MAKEFUN_BOT_DIR and MAKEFUN_OUTPUT_DIR stand
// in for /bot and /output:
//   mkdir -p out && MAKEFUN_BOT_DIR=. MAKEFUN_OUTPUT_DIR=out node main.ts

import { copyFileSync, mkdirSync } from 'node:fs';
import { join } from 'node:path';

const BOT_DIR = process.env.MAKEFUN_BOT_DIR ?? '/bot';
const OUTPUT_DIR = process.env.MAKEFUN_OUTPUT_DIR ?? '/output';
const SOURCE = join(BOT_DIR, 'POST.json');
const TARGET = join(OUTPUT_DIR, 'POST.json');

try {
  mkdirSync(OUTPUT_DIR, { recursive: true });
  copyFileSync(SOURCE, TARGET);
  console.log(`copied ${SOURCE} -> ${TARGET}`);
} catch (err) {
  const message = err instanceof Error ? err.message : String(err);
  console.error(`POST.json could not be copied from ${BOT_DIR}: ${message}`);
  process.exit(1);
}
