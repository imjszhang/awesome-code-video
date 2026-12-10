import {casesSources, unifiedCases} from './cases';
import {researchCategories, researchGalleryItem, researchTagLabel} from './fableResearchRepos';
import type {FableSpotlightItem, SpotlightFrame} from './fableSpotlight';

/**
 * Clean-room local code rebuilds created from public Fable 5.2 prompts or post
 * descriptions, derived from the unified data/cases.json store.
 */
export type FablePromptRebuildKind = 'html' | 'mp4' | 'svg' | 'lilypond';
export type FablePromptRebuildBasis = 'full-prompt' | 'prompt-excerpt' | 'post-description';

export type FablePromptRebuild = {
  slug: string;
  post_id: string;
  post_url: string;
  author: string;
  author_name: string;
  created_at_utc: string;
  created_at_shanghai: string;
  likes: number;
  kind: FablePromptRebuildKind | string;
  basis: FablePromptRebuildBasis | string;
  title: string;
  summary: string;
  category: string;
  tags: string[];
  entry_url: string;
  source_url: string | null;
  source_files: string[];
  poster: string;
  frame: SpotlightFrame | string;
  width: number | null;
  height: number | null;
  duration_sec: number | null;
  file_bytes: number;
};

export type FablePromptRebuildsCollection = {
  title: string;
  exported_at_shanghai: string;
  source_gallery_posts: number;
  rebuild_count: number;
  notes: string[];
  rebuilds: FablePromptRebuild[];
};

export const fableRebuilds: FablePromptRebuild[] = unifiedCases
  .filter(c => Boolean(c.deliverables.rebuild))
  .map(c => {
    const rb = c.deliverables.rebuild!;
    const sp = c.deliverables.social_post!;
    return {
      slug: rb.slug,
      post_id: sp.id,
      post_url: sp.url,
      author: sp.author,
      author_name: sp.author_name,
      created_at_utc: sp.created_at_utc,
      created_at_shanghai: sp.created_at_shanghai,
      likes: sp.likes,
      kind: rb.kind,
      basis: rb.basis,
      title: rb.title,
      summary: rb.summary,
      category: rb.category,
      tags: rb.tags,
      entry_url: rb.entry_url,
      source_url: rb.source_url,
      source_files: rb.source_files,
      poster: rb.poster,
      frame: rb.frame,
      width: rb.width,
      height: rb.height,
      duration_sec: rb.duration_sec,
      file_bytes: rb.file_bytes,
    };
  });

export const fablePromptRebuilds: FablePromptRebuildsCollection = {
  title: casesSources.fable_rebuilds.title,
  exported_at_shanghai: casesSources.fable_rebuilds.exported_at_shanghai,
  source_gallery_posts: casesSources.fable_rebuilds.source_gallery_posts,
  rebuild_count: fableRebuilds.length,
  notes: casesSources.fable_rebuilds.notes,
  rebuilds: fableRebuilds,
};

const rebuildByPostMap = new Map(fableRebuilds.map(item => [item.post_id, item]));
const categoryLabelBySlug = new Map(researchCategories().map(cat => [cat.slug, cat.label]));

export const rebuildKindOrder = ['html', 'mp4', 'svg', 'lilypond'] as const;

const rebuildKindLabels: Record<string, string> = {
  html: 'Interactive HTML',
  mp4: 'Video MP4',
  svg: 'Animated SVG',
  lilypond: 'LilyPond score',
};

const rebuildBasisLabels: Record<string, string> = {
  'full-prompt': 'Full public prompt',
  'prompt-excerpt': 'Prompt excerpt',
  'post-description': 'Post description',
};

const extraTagLabels: Record<string, string> = {
  canvas: 'Canvas 2D',
  lilypond: 'LilyPond',
  science: 'Science',
  character: 'Character',
};

const orderedRebuildTags = [
  'html',
  'python',
  'threejs',
  'blender',
  'webgl',
  'canvas',
  'svg',
  'lilypond',
  'single-file',
  'interactive',
  'realtime',
  'music',
  'science',
  'typography',
  'space',
  'city',
  'nature',
  'vehicle',
  'character',
  'map',
];

export function rebuildKindLabel(kind: string): string {
  return rebuildKindLabels[kind] ?? kind;
}

export function rebuildBasisLabel(basis: string): string {
  return rebuildBasisLabels[basis] ?? basis;
}

export function rebuildCategoryLabel(category: string): string {
  return categoryLabelBySlug.get(category) ?? category;
}

export function rebuildTagLabel(slug: string): string {
  return extraTagLabels[slug] ?? researchTagLabel(slug);
}

export function rebuildByPostId(postId: string): FablePromptRebuild | null {
  return rebuildByPostMap.get(postId) ?? null;
}

export function rebuildOriginalItem(item: Pick<FablePromptRebuild, 'post_id'>): FableSpotlightItem | null {
  return researchGalleryItem(item.post_id);
}

export function rebuildKindCounts(list: readonly FablePromptRebuild[] = fableRebuilds) {
  return rebuildKindOrder.map(kind => ({
    kind,
    label: rebuildKindLabel(kind),
    count: list.filter(item => item.kind === kind).length,
  }));
}

export function rebuildCategoryCounts(kind = '', list: readonly FablePromptRebuild[] = fableRebuilds) {
  const scoped = list.filter(item => !kind || item.kind === kind);
  return researchCategories().map(category => ({
    ...category,
    count: scoped.filter(item => item.category === category.slug).length,
  })).filter(entry => entry.count > 0);
}

export function rebuildTagCounts(kind = '', category = '', list: readonly FablePromptRebuild[] = fableRebuilds) {
  const scoped = list.filter(item => (!kind || item.kind === kind) && (!category || item.category === category));
  const counts = new Map<string, number>();
  for (const item of scoped) for (const tag of item.tags) counts.set(tag, (counts.get(tag) ?? 0) + 1);
  const ordered = orderedRebuildTags.filter(slug => counts.has(slug));
  const extras = [...counts.keys()].filter(slug => !orderedRebuildTags.includes(slug)).sort();
  return [...ordered, ...extras].map(slug => ({
    slug,
    label: rebuildTagLabel(slug),
    count: counts.get(slug) ?? 0,
  }));
}

export function rebuildMatchesFilters(
  item: Pick<FablePromptRebuild, 'kind' | 'category' | 'tags'>,
  kind = '',
  category = '',
  tags: readonly string[] = [],
): boolean {
  if (kind && item.kind !== kind) return false;
  if (category && item.category !== category) return false;
  return tags.every(tag => item.tags.includes(tag));
}

export function rebuildDuration(durationSec: number | null): string | null {
  if (durationSec == null || !Number.isFinite(durationSec) || durationSec <= 0) return null;
  const rounded = Math.round(durationSec);
  return `${Math.floor(rounded / 60)}:${String(rounded % 60).padStart(2, '0')}`;
}

export function formatRebuildFileSize(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return '0 B';
  if (bytes >= 1_000_000) return `${(bytes / 1_000_000).toFixed(1)} MB`;
  return `${Math.max(1, Math.round(bytes / 1_000))} KB`;
}
