export const GALLERY_BATCH_SIZE = 24;
export const GALLERY_CATEGORY_IDS = ['all', 'curated', 'rebuilds', 'repos', 'community', 'stills'] as const;
export type GalleryCategory = typeof GALLERY_CATEGORY_IDS[number];

export const LEGACY_GALLERY_HASH_MAP: Record<string, GalleryCategory> = {
  '#video-gallery': 'curated',
  '#live-rebuilds': 'rebuilds',
  '#open-source-repos': 'repos',
  '#community-feed': 'community',
  '#animated-examples': 'curated',
  '#other-resources': 'stills',
};

export function resolveGalleryHash(hash: string): GalleryCategory | undefined {
  const direct = GALLERY_CATEGORY_IDS.find(id => `#${id}` === hash);
  return direct ?? LEGACY_GALLERY_HASH_MAP[hash];
}

export type GalleryBrowseState = {
  activeCategory: GalleryCategory;
  visibleCounts: Record<GalleryCategory, number>;
};

export function createGalleryBrowseState(): GalleryBrowseState {
  return {
    activeCategory: 'all',
    visibleCounts: {
      all: GALLERY_BATCH_SIZE,
      curated: GALLERY_BATCH_SIZE,
      rebuilds: GALLERY_BATCH_SIZE,
      repos: GALLERY_BATCH_SIZE,
      community: GALLERY_BATCH_SIZE,
      stills: GALLERY_BATCH_SIZE,
    },
  };
}

export function selectGalleryCategory(state: GalleryBrowseState, category: GalleryCategory): GalleryBrowseState {
  return category === state.activeCategory ? state : {...state, activeCategory: category};
}

export function loadMoreGalleryItems(state: GalleryBrowseState, total: number): GalleryBrowseState {
  const category = state.activeCategory;
  const nextCount = Math.min(state.visibleCounts[category] + GALLERY_BATCH_SIZE, total);
  if (nextCount <= state.visibleCounts[category]) return state;
  return {...state, visibleCounts: {...state.visibleCounts, [category]: nextCount}};
}

export type MasonryAspectInput = {
  media: {
    frame?: string;
    width?: number;
    height?: number;
  };
};

const MIN_ASPECT_RATIO = 0.52;
const MAX_ASPECT_RATIO = 2.2;
/** Estimated normalized vertical space occupied by the compact caption under each tile. */
const CAPTION_WEIGHT = 0.34;

/** Return a clamped width/height ratio so staggered masonry tiles honor real framing cleanly. */
export function caseAspectRatio(item: MasonryAspectInput): number {
  const {width, height, frame} = item.media;
  let ratio: number;
  if (typeof width === 'number' && typeof height === 'number' && Number.isFinite(width) && Number.isFinite(height) && width > 0 && height > 0) {
    ratio = width / height;
  } else if (frame === 'portrait') {
    ratio = 9 / 16;
  } else if (frame === 'square') {
    ratio = 1;
  } else {
    ratio = 16 / 9;
  }
  return Math.min(MAX_ASPECT_RATIO, Math.max(MIN_ASPECT_RATIO, ratio));
}

/**
 * Deterministic greedy shortest-column packing.
 * Reading order flows top-left to top-right, and appending new batches only adds
 * cards to column tails without moving already-mounted items or active video loops.
 */
export function distributeMasonryColumns<T extends MasonryAspectInput>(items: readonly T[], columnCount: number): T[][] {
  const count = Math.max(1, Math.floor(columnCount));
  const columns: T[][] = Array.from({length: count}, () => []);
  const heights = new Array<number>(count).fill(0);
  for (const item of items) {
    let target = 0;
    for (let i = 1; i < count; i++) {
      if (heights[i] < heights[target]) target = i;
    }
    columns[target].push(item);
    heights[target] += 1 / caseAspectRatio(item) + CAPTION_WEIGHT;
  }
  return columns;
}

export function masonryColumnCountForWidth(width: number): number {
  if (width >= 1520) return 5;
  if (width >= 1100) return 4;
  if (width >= 720) return 3;
  return 2;
}
