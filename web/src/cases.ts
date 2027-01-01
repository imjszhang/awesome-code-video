import casesJson from '../../data/cases.json';
import toolsJson from '../../data/tools.json';

export type UnifiedCaseTier = 'curated' | 'rebuild' | 'repo' | 'community';
export type UnifiedCaseOrigin = 'catalog' | 'fable-5-2' | 'gpt-6-3-astra';
export type UnifiedCaseFrame = 'landscape' | 'portrait' | 'square' | 'unknown';
export type UnifiedCasePlayback = 'direct' | 'no-referrer-fetch' | 'embed' | 'iframe' | 'still';

export type UnifiedCaseRepoPost = {
  id: string;
  url: string;
  author: string;
  prompt_status: string;
  repo_source: string;
  repo_author_shared: boolean;
  repo_license_status: string;
  repo_attribution: string | null;
  cited_repo_url: string;
  metrics?: Record<string, number>;
};

export type UnifiedCaseRepo = {
  repo: string;
  repo_url: string;
  license_status: string;
  author_shared: string;
  primary: boolean;
  primary_case_id?: string;
  cited_urls?: string[];
  subtree_urls?: string[];
  post_count?: number;
  authors?: string[];
  example_post?: string;
  posts?: UnifiedCaseRepoPost[];
  metrics?: {
    fetched_post_count: number;
    example_post_created_at?: string;
    example_post_metrics?: Record<string, number>;
    totals?: Record<string, number>;
    missing_ids?: string[];
  } | null;
  classification?: {
    category: string;
    category_label: string;
    tags: string[];
    confidence: string;
    evidence: string;
    doubts: string;
  };
};

export type UnifiedCaseRebuild = {
  slug: string;
  kind: 'html' | 'mp4' | 'svg' | 'lilypond' | string;
  basis: 'full-prompt' | 'prompt-excerpt' | 'post-description' | string;
  title: string;
  summary: string;
  category: string;
  tags: string[];
  entry_url: string;
  source_url: string | null;
  source_files: string[];
  poster: string;
  frame: UnifiedCaseFrame | string;
  width: number | null;
  height: number | null;
  duration_sec: number | null;
  file_bytes: number;
};

export type UnifiedCaseSocialPost = {
  id: string;
  url: string;
  author: string;
  author_name: string;
  created_at_utc: string;
  created_at_shanghai: string;
  likes: number;
  text?: string;
  why?: string;
  prompt_status?: string;
  metrics?: Record<string, number>;
};

export type UnifiedCase = {
  id: string;
  title: string;
  summary: string;
  tier: UnifiedCaseTier;
  readme_listed: boolean;
  kind: 'film' | 'scene' | 'preset' | 'shot' | 'style' | 'showcase' | 'interactive-rebuild' | 'repo-case';
  origin: UnifiedCaseOrigin;
  created_at: string;
  section?: string;
  editorial_note?: string;
  attribution?: string;
  tags: {
    stack?: string[];
    genre: string[];
    extra?: string[];
  };
  media: {
    kind: 'video' | 'embed' | 'thumb_link' | 'interactive-html' | 'svg' | 'score' | 'none';
    url?: string;
    poster?: string;
    playback: UnifiedCasePlayback;
    has_motion: boolean;
    frame: UnifiedCaseFrame;
    width?: number;
    height?: number;
    duration_sec?: number;
    license?: string;
    attribution?: string;
    redistributable: boolean;
    source?: string;
    checked_at?: string;
    still_note?: string;
  };
  deliverables: {
    source_url?: string;
    project_id?: string;
    repo?: UnifiedCaseRepo;
    rebuild?: UnifiedCaseRebuild;
    social_post?: UnifiedCaseSocialPost;
  };
  license: string;
  evidence_ids?: string[];
  review: {
    level: 'source-reviewed' | 'render-tested' | 'community-indexed';
    reviewed_at: string;
    render_tested: boolean;
  };
};

export type ToolRecord = (typeof toolsJson)[number];

export type CasesDocument = {
  schema_version: number;
  updated_at: string;
  sources: {
    fable_spotlight: {
      id: string;
      title: string;
      eyebrow: string;
      description: string;
      updated_at_shanghai: string;
      source: string;
    };
    fable_research: {
      title: string;
      exported_at_shanghai: string;
      ledger_updated_at_shanghai: string;
      source_gallery_posts: number;
      unique_repo_count: number;
      citing_post_count: number;
      notes: string[];
      classification_vocabulary: {
        categories: { slug: string; label: string }[];
        tags: { slug: string; label: string }[];
        confidence: { slug: string; meaning: string }[];
        tag_rules?: unknown;
      };
      classification_locked_at: string;
      metrics_metadata: {
        fetched_at_shanghai: string;
        source_repo_count: number;
        total_post_ids: number;
        fetched_post_count: number;
        unavailable_post_count: number;
        total_views: number;
        total_likes: number;
        method: string;
        note: string;
      };
    };
    fable_rebuilds: {
      title: string;
      exported_at_shanghai: string;
      source_gallery_posts: number;
      rebuild_count: number;
      notes: string[];
    };
    astra_spotlight?: {
      id: string;
      title: string;
      eyebrow: string;
      description: string;
      updated_at_shanghai: string;
      source: string;
    };
    astra_research?: {
      title: string;
      exported_at_shanghai: string;
      ledger_updated_at_shanghai: string;
      source_gallery_posts: number;
      unique_repo_count: number;
      citing_post_count: number;
      notes: string[];
      classification_vocabulary: {
        categories: { slug: string; label: string }[];
        tags: ({ slug: string; label: string } | string)[];
      };
      classification_locked_at: string;
      metrics_metadata: {
        fetched_at_shanghai: string;
        note: string;
      };
    };
  };
  items: UnifiedCase[];
};

export const casesDocument = casesJson as unknown as CasesDocument;
export const unifiedCases: readonly UnifiedCase[] = casesDocument.items;
export const casesSources = casesDocument.sources;
export const toolsInventory: readonly ToolRecord[] = toolsJson;

export const curatedCases: readonly UnifiedCase[] = unifiedCases.filter(c => c.tier === 'curated');
export const unifiedCaseById = new Map<string, UnifiedCase>(unifiedCases.map(c => [c.id, c]));
export const curatedCaseById = new Map<string, UnifiedCase>(curatedCases.map(c => [c.id, c]));

export const LIBRARY_PAGE_SIZE = 36;

export function casePackKey(c: UnifiedCase): string {
  if (c.deliverables.project_id) return `project:${c.deliverables.project_id}`;
  if (c.deliverables.repo) return `repo:${c.deliverables.repo.repo.toLowerCase()}`;
  if (c.deliverables.social_post?.author) return `author:${c.deliverables.social_post.author.toLowerCase()}`;
  return `case:${c.id}`;
}

export function caseEngagementScore(c: UnifiedCase): number {
  const repoLikes = c.deliverables.repo?.metrics?.totals?.like_count ?? 0;
  const postLikes = c.deliverables.social_post?.likes ?? 0;
  const views = c.deliverables.repo?.metrics?.totals?.view_count ?? c.deliverables.social_post?.metrics?.view_count ?? 0;
  return repoLikes * 10 + postLikes * 5 + Math.round(views / 100);
}

export function caseTierLabel(c: UnifiedCase): string {
  if (c.tier === 'curated') return c.media.has_motion ? 'Curated source' : 'Still preview';
  if (c.tier === 'rebuild') return 'Live rebuild';
  if (c.tier === 'repo') return 'Open-source repo';
  return 'Community showcase';
}
