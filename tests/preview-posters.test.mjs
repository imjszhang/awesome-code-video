import test from 'node:test';
import assert from 'node:assert/strict';
import {existsSync, readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';

import {caseToResourceShape} from '../scripts/lib/catalog.mjs';

const root = new URL('../', import.meta.url);
const read = path => readFileSync(new URL(path, root));
const casesDoc = JSON.parse(read('data/cases.json'));
const tools = JSON.parse(read('data/tools.json'));
const archive = JSON.parse(read('data/isolated-archive.json'));
const provenance = JSON.parse(read('data/media-provenance.json'));
const resources = [
  ...casesDoc.items.filter(c => c.tier === 'curated').map(caseToResourceShape),
  ...tools,
  ...archive.records,
];
const captures = [...provenance.video_posters, ...archive.poster_provenance];
const bundledPoster = poster => typeof poster === 'string' && poster.startsWith('/previews/');

/** Batch L hotlinks upstream media and does not vendor a cover file. */
const HOTLINK_IDS = [
  'kinetic-tech',
  'anatomy-ripple-tank',
  'map-motion-night-location',
  'ai-video-factory',
  'huashu-motion',
  'openfilm',
  'design-agent',
  'herk-edit-kit',
  'snapcn',
  'openmotion',
  'cinetic',
  'claude-animation-skills',
  'motlab',
  'claude-animation-base',
  'motionswift',
  'mg-styles-15',
  'anidoodle',
  'claude-code-video-toolkit',
  'remocn',
  'uberscene',
  'soundkit',
  'brag',
  'tutorials-kit',
  'autocast',
];

/** Playable hotlinks with no still. Do not frame-extract a poster for these. */
const HOTLINK_VIDEO_WITHOUT_POSTER = new Set(['herk-edit-kit', 'cinetic', 'motionswift', 'mg-styles-15', 'anidoodle', 'claude-code-video-toolkit', 'remocn', 'uberscene', 'soundkit', 'brag', 'autocast']);

test('every bundled MP4 has a real, traceable WebP poster', () => {
  const videos = resources.filter(r => r.preview?.kind === 'video' && new URL(r.preview.url).pathname.endsWith('.mp4'));
  const bundled = videos.filter(r => bundledPoster(r.preview.poster));
  assert.equal(captures.length, bundled.length);
  assert.equal(new Set(captures.map(c => c.resource_id)).size, captures.length);
  for (const resource of bundled) {
    const capture = captures.find(c => c.resource_id === resource.id);
    assert.ok(capture, resource.id);
    assert.equal(capture.source_url, resource.preview.url);
    assert.equal(capture.poster, `/previews/${resource.id}.webp`);
    assert.equal(resource.preview.poster, capture.poster);
    assert.equal(capture.license, resource.preview.license);
    assert.equal(capture.attribution, resource.preview.attribution);
    assert(capture.timestamp_seconds >= 0 && capture.timestamp_seconds < capture.duration_seconds);
    assert(capture.source_width > 0 && capture.source_height > 0);
    assert(capture.source_sha256 || capture.source_byte_ranges.length > 0);
    const bytes = read(`web/public${capture.poster}`);
    assert.equal(bytes.toString('ascii', 0, 4), 'RIFF');
    assert.equal(bytes.toString('ascii', 8, 12), 'WEBP');
    assert.equal(createHash('sha256').update(bytes).digest('hex'), capture.poster_sha256);
  }
  for (const resource of videos.filter(r => !bundledPoster(r.preview.poster))) {
    if (HOTLINK_VIDEO_WITHOUT_POSTER.has(resource.id)) assert.equal(Object.hasOwn(resource.preview, 'poster'), false, resource.id);
    else assert.equal(resource.preview.poster.startsWith('https://'), true, resource.id);
    assert.equal(captures.some(c => c.resource_id === resource.id), false, resource.id);
  }
});

test('every gallery preview has a bundled cover or an explicit hotlink', () => {
  const images = provenance.image_posters;
  const pages = provenance.page_posters;
  const all = [...captures, ...images, ...pages];
  const previews = resources.filter(r => r.preview);
  const bundled = previews.filter(r => bundledPoster(r.preview.poster));
  assert.equal(all.length, bundled.length);
  assert.equal(new Set(all.map(c => c.resource_id)).size, all.length);
  for (const resource of bundled) {
    const record = all.find(c => c.resource_id === resource.id);
    assert.ok(record, resource.id);
    assert.equal(record.poster, resource.preview.poster);
    assert.equal(record.page_url || record.source_url, resource.preview.url);
    const bytes = read(`web/public${record.poster}`);
    assert.equal(createHash('sha256').update(bytes).digest('hex'), record.poster_sha256);
    if (record.page_url?.includes('youtube.com/embed/')) {
      assert(record.source_url.includes(record.page_url.split('/').at(-1)));
      assert(record.upstream_title);
    }
  }
  const hotlinks = previews.filter(r => !bundledPoster(r.preview.poster));
  assert.deepEqual(hotlinks.map(r => r.id).sort(), [...HOTLINK_IDS].sort());
  for (const resource of hotlinks) {
    assert.equal(resource.review.render_tested, false, resource.id);
    assert.equal(all.some(c => c.resource_id === resource.id), false, resource.id);
    assert.equal(existsSync(new URL(`web/public/previews/${resource.id}.webp`, root)), false, resource.id);
    if (resource.preview.kind === 'video' && !HOTLINK_VIDEO_WITHOUT_POSTER.has(resource.id)) assert.equal(resource.preview.poster.startsWith('https://'), true, resource.id);
    else assert.equal(Object.hasOwn(resource.preview, 'poster'), false, resource.id);
  }
  const night = resources.find(r => r.id === 'map-motion-night-location');
  assert.equal(night.preview.kind, 'thumb_link');
  assert.equal(night.preview.url, 'https://raw.githubusercontent.com/SpaceZephyr/map-motion/main/docs/media/vlog_locate_bund.webp');
  assert.equal(night.preview.redistributable, false);
  assert.doesNotMatch(night.editorial_note, /No matching export|Preview withheld/);
  assert.equal(resources.find(r => r.id === 'amicro-line-reveal').preview, undefined);
  assert(resources.find(r => r.id === 'map-motion-radial-coverage').preview.url.endsWith('/radiate_dark.webp'));
});
