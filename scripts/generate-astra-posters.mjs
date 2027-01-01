#!/usr/bin/env node
/**
 * Generate local derived WebP posters (<= 640px, quality 82) for GPT-6.3 Astra
 * showcase items and record SHA-256 provenance in data/media-provenance.json.
 *
 * Videos are never downloaded. Raw thumbnails are cached under
 * .cache/astra-posters/. Items whose preview URL fails to download or decode
 * are recorded in .cache/astra-posters/report.json so indexing can exclude them.
 */
import { createHash } from 'node:crypto';
import { execFile } from 'node:child_process';
import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { promisify } from 'node:util';

const execFileAsync = promisify(execFile);

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const COLLECTION = path.join(ROOT, 'collections/gpt-6-3-astra/gpt-6-3-astra-x-collection.json');
const PROVENANCE = path.join(ROOT, 'data/media-provenance.json');
const CACHE = path.join(ROOT, '.cache/astra-posters');
const OUT = path.join(ROOT, 'web/public/spotlight/gpt-6-3-astra');
const REPORT = path.join(CACHE, 'report.json');
const CWEBP = '/opt/homebrew/bin/cwebp';
const FFMPEG = '/opt/homebrew/bin/ffmpeg';
const FFPROBE = '/opt/homebrew/bin/ffprobe';
const CONCURRENCY = Number(process.env.ASTRA_POSTER_CONCURRENCY || 16);
const MAX_DIM = 640;
const QUALITY = '82';

function sha256(buf) {
  return createHash('sha256').update(buf).digest('hex');
}

async function fileExistsNonEmpty(filePath) {
  try {
    const stat = await fs.stat(filePath);
    return stat.isFile() && stat.size > 0;
  } catch {
    return false;
  }
}

async function download(url, dest) {
  if (await fileExistsNonEmpty(dest)) return;
  const partial = `${dest}.${process.pid}.${Math.random().toString(36).slice(2)}.part`;
  try {
    await execFileAsync(
      'curl',
      ['-fsSL', '--retry', '2', '--retry-delay', '1', '--connect-timeout', '12', '--max-time', '45', '-o', partial, url],
      { timeout: 65000 },
    );
    if (!(await fileExistsNonEmpty(partial))) {
      throw new Error('Downloaded file is empty');
    }
    await fs.rename(partial, dest);
  } catch (err) {
    await fs.rm(partial, { force: true }).catch(() => {});
    throw err;
  }
}

async function probeDimensions(filePath) {
  try {
    const { stdout } = await execFileAsync(
      FFPROBE,
      ['-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width,height', '-of', 'json', filePath],
      { timeout: 15000 },
    );
    const data = JSON.parse(stdout);
    const stream = data?.streams?.[0];
    if (stream && Number(stream.width) > 0 && Number(stream.height) > 0) {
      return { width: Number(stream.width), height: Number(stream.height) };
    }
  } catch {
    // Fall back to ffmpeg decoding below.
  }
  return null;
}

async function convertToWebp(sourceFile, outFile) {
  const tmpOut = `${outFile}.${process.pid}.${Math.random().toString(36).slice(2)}.webp.part`;
  const tmpPng = `${sourceFile}.${process.pid}.${Math.random().toString(36).slice(2)}.png`;
  try {
    const dims = await probeDimensions(sourceFile);
    if (dims) {
      const args = ['-quiet', '-q', QUALITY];
      if (dims.width > MAX_DIM || dims.height > MAX_DIM) {
        if (dims.width >= dims.height) {
          args.push('-resize', String(MAX_DIM), '0');
        } else {
          args.push('-resize', '0', String(MAX_DIM));
        }
      }
      args.push(sourceFile, '-o', tmpOut);
      try {
        await execFileAsync(CWEBP, args, { timeout: 30000 });
        if (await fileExistsNonEmpty(tmpOut)) {
          await fs.rename(tmpOut, outFile);
          return;
        }
      } catch {
        // Fallback to ffmpeg -> png -> cwebp
      }
    }

    await execFileAsync(
      FFMPEG,
      [
        '-loglevel', 'error',
        '-y',
        '-i', sourceFile,
        '-vf', `scale='min(${MAX_DIM},iw)':'min(${MAX_DIM},ih)':force_original_aspect_ratio=decrease`,
        '-frames:v', '1',
        '-f', 'image2',
        '-c:v', 'png',
        tmpPng,
      ],
      { timeout: 30000 },
    );
    await execFileAsync(CWEBP, ['-quiet', '-q', QUALITY, tmpPng, '-o', tmpOut], { timeout: 30000 });
    if (!(await fileExistsNonEmpty(tmpOut))) {
      throw new Error('Converted WebP output is empty');
    }
    await fs.rename(tmpOut, outFile);
  } catch (err) {
    await fs.rm(tmpOut, { force: true }).catch(() => {});
    throw err;
  } finally {
    await fs.rm(tmpPng, { force: true }).catch(() => {});
  }
}

async function processItem(item) {
  const id = String(item.id);
  const source = String(item.preview);
  const cacheFile = path.join(CACHE, sha256(Buffer.from(source, 'utf8')));
  const outFile = path.join(OUT, `${id}.webp`);

  await download(source, cacheFile);
  if (!(await fileExistsNonEmpty(outFile))) {
    await convertToWebp(cacheFile, outFile);
  }

  const [sourceBuf, posterBuf] = await Promise.all([
    fs.readFile(cacheFile),
    fs.readFile(outFile),
  ]);

  return {
    id,
    source_url: source,
    source_sha256: sha256(sourceBuf),
    poster: `/spotlight/gpt-6-3-astra/${id}.webp`,
    poster_sha256: sha256(posterBuf),
  };
}

async function main() {
  await Promise.all([
    fs.mkdir(CACHE, { recursive: true }),
    fs.mkdir(OUT, { recursive: true }),
  ]);

  const collection = JSON.parse(await fs.readFile(COLLECTION, 'utf8'));
  const rawItems = Array.isArray(collection.items) ? collection.items : [];
  const items = rawItems.filter(
    it => it && typeof it.id === 'string' && typeof it.preview === 'string' && it.preview.startsWith('https://') && typeof it.video_url === 'string' && it.video_url.startsWith('https://'),
  );
  const skippedNoMedia = rawItems.length - items.length;
  console.log(`Astra posters: ${items.length} eligible (${skippedNoMedia} skipped missing media), concurrency=${CONCURRENCY}`);

  const recordsById = new Map();
  const failed = [];
  let completed = 0;
  let cursor = 0;

  async function worker() {
    while (true) {
      const idx = cursor++;
      if (idx >= items.length) break;
      const item = items[idx];
      try {
        const rec = await processItem(item);
        recordsById.set(rec.id, rec);
      } catch (err) {
        failed.push({ id: String(item.id), url: String(item.preview), error: String(err?.message || err).slice(0, 200) });
      }
      completed++;
      if (completed % 100 === 0 || completed === items.length) {
        console.log(`Progress: ${completed}/${items.length} (ok=${recordsById.size}, failed=${failed.length})`);
      }
    }
  }

  await Promise.all(Array.from({ length: Math.min(CONCURRENCY, items.length) }, () => worker()));

  const orderedRecords = [];
  for (const item of items) {
    const rec = recordsById.get(String(item.id));
    if (rec) orderedRecords.push(rec);
  }

  const provenance = JSON.parse(await fs.readFile(PROVENANCE, 'utf8'));
  provenance.astra_posters = orderedRecords;
  await fs.writeFile(PROVENANCE, `${JSON.stringify(provenance, null, 2)}\n`);

  const report = {
    generated_at: new Date().toISOString(),
    total_collection_items: rawItems.length,
    eligible_items: items.length,
    skipped_missing_media: skippedNoMedia,
    generated: orderedRecords.length,
    failed: failed.length,
    failure_rate: items.length ? Number((failed.length / items.length).toFixed(4)) : 0,
    failed_items: failed,
  };
  await fs.writeFile(REPORT, `${JSON.stringify(report, null, 2)}\n`);

  console.log(`Completed: ${orderedRecords.length}/${items.length} generated, ${failed.length} failed (${(report.failure_rate * 100).toFixed(2)}%).`);
  if (failed.length > 0) {
    console.log('Sample failures:', failed.slice(0, 10));
  }
  if (items.length > 0 && failed.length / items.length > 0.25) {
    console.error('ABORT: More than 25% of posters failed to download/convert.');
    process.exit(2);
  }
}

main().catch(err => {
  console.error(err);
  process.exit(1);
});
