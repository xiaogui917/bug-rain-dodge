/**
 * Bug Rain Dodge submission entrypoint for MakeFun.
 *
 * Run locally with Node 22:
 *   MAKEFUN_BOT_DIR=. MAKEFUN_OUTPUT_DIR=out node main.ts
 */

import { constants as fsConstants } from "node:fs";
import { access, copyFile, mkdir } from "node:fs/promises";
import path from "node:path";
import process from "node:process";

async function run(): Promise<void> {
  const botDir: string = process.env.MAKEFUN_BOT_DIR || "/bot";
  const outputDir: string = process.env.MAKEFUN_OUTPUT_DIR || "/output";

  const sourcePath: string = path.join(botDir, "POST.json");
  const targetPath: string = path.join(outputDir, "POST.json");

  try {
    await access(sourcePath, fsConstants.R_OK);
    await mkdir(outputDir, { recursive: true });

    if (path.resolve(sourcePath) !== path.resolve(targetPath)) {
      await copyFile(sourcePath, targetPath);
    }

    console.log(`Copied ${sourcePath} -> ${targetPath}`);
  } catch (err: unknown) {
    const detail: string = err instanceof Error ? err.message : String(err);
    console.error(`Error copying ${sourcePath} to ${targetPath}: ${detail}`);
    process.exit(1);
  }
}

await run();
