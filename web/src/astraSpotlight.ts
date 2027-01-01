import {casesSources, unifiedCases} from './cases';
import {
  fableSpotlightBlocks,
  fableSpotlightItems,
  spotlightDuration,
  spotlightExcerpt,
  spotlightFrame,
  spotlightFrameOrder,
  type FableSpotlightCollection,
  type FableSpotlightItem,
  type FableSpotlightPoster,
  type SpotlightFrame,
} from './fableSpotlight';

export type AstraSpotlightItem = FableSpotlightItem;
export type AstraSpotlightCollection = FableSpotlightCollection;
export type AstraSpotlightPoster = FableSpotlightPoster;
export type {SpotlightFrame};
export {spotlightDuration, spotlightExcerpt, spotlightFrame, spotlightFrameOrder};

const astraGalleryCases = unifiedCases.filter(
  c => c.origin === 'gpt-6-3-astra' && Boolean(c.deliverables.social_post) && Boolean(c.media.poster?.startsWith('/spotlight/gpt-6-3-astra/')),
);

const astraGalleryItems: AstraSpotlightItem[] = astraGalleryCases.map(c => {
  const sp = c.deliverables.social_post!;
  return {
    id: sp.id,
    url: sp.url,
    author: sp.author,
    author_name: sp.author_name,
    created_at_utc: sp.created_at_utc,
    created_at_shanghai: sp.created_at_shanghai,
    likes: sp.likes,
    text: sp.text ?? '',
    has_video: true,
    video_url: c.media.url ?? '',
    preview: c.media.poster ?? '',
    duration_ms: typeof c.media.duration_sec === 'number' ? Math.round(c.media.duration_sec * 1000) : 0,
    why: sp.why ?? c.summary,
    tags: c.tags.extra ?? [],
  };
});

const defaultAstraSource = {
  id: 'gpt-6-3-astra',
  title: 'GPT-6.3 Astra',
  eyebrow: 'New wave',
  description: 'Public posts of code videos made with GPT-6.3 Astra across Blender, GLSL shaders, Three.js, and single-file HTML pipelines. These posts are not yet in the curated main index. Stills stay on this site. Muted previews loop after a card enters the viewport; the original post stays linked.',
  updated_at_shanghai: '2026-12-16 06:00 (Asia/Shanghai)',
  source: 'Standalone GPT-6.3 Astra collection from public X search. Pending queue remains isolated.',
};

export const astraSpotlight: AstraSpotlightCollection = {
  ...(casesSources.astra_spotlight ?? defaultAstraSource),
  item_count: astraGalleryItems.length,
  items: astraGalleryItems,
};

export const ASTRA_SPOTLIGHT_ID = 'gpt-6-3-astra';
export const ASTRA_SPOTLIGHT_PATH = `spotlight/${ASTRA_SPOTLIGHT_ID}/`;
export const ASTRA_SPOTLIGHT_HEADING = 'GPT-6.3 Astra';
export const ASTRA_SPOTLIGHT_PAGE_TITLE = 'GPT-6.3 Astra Code Videos | Awesome Code Video';
export const ASTRA_SPOTLIGHT_PAGE_DESCRIPTION = 'GPT-6.3 Astra code videos from public posts across Blender, GLSL shaders, Three.js, and single-file HTML pipelines. These posts are not yet in the curated main index. Stills stay on this site. Muted previews loop after a card enters the viewport; the original post stays linked.';
export const ASTRA_SPOTLIGHT_HOME_LIMIT = 24;

export const astraSpotlightPosters: AstraSpotlightPoster[] = astraGalleryCases.map(c => ({
  id: c.deliverables.social_post!.id,
  source_url: '',
  source_sha256: '',
  poster: c.media.poster!,
  poster_sha256: '',
  ...(c.media.still_note ? {still_note: c.media.still_note} : {}),
}));

const posterById = new Map(astraSpotlightPosters.map(record => [record.id, record]));

/** Bundled Astra still when generated; otherwise the upstream preview. */
export function astraSpotlightStill(item: Pick<AstraSpotlightItem, 'id' | 'preview'>, href: (path?: string) => string = path => path ?? ''): string {
  const record = posterById.get(item.id);
  if (!record?.poster.startsWith('/spotlight/')) return item.preview;
  return href(record.poster.slice(1));
}

export function astraSpotlightItems(items: readonly AstraSpotlightItem[] = astraSpotlight.items): AstraSpotlightItem[] {
  return fableSpotlightItems(items);
}

export function astraSpotlightHomeItems(items: readonly AstraSpotlightItem[] = astraSpotlight.items): AstraSpotlightItem[] {
  return astraSpotlightItems(items).slice(0, ASTRA_SPOTLIGHT_HOME_LIMIT);
}

export function astraSpotlightBlocks(items: readonly AstraSpotlightItem[]) {
  return fableSpotlightBlocks(items);
}
