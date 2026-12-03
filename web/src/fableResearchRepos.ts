import research from '../../data/fable-52-research-repos.json';
import metricsFile from '../../data/fable-52-research-post-metrics.json';
import classificationFile from '../../data/fable-52-research-classification.json';
import {fableSpotlight, FABLE_SPOTLIGHT_PATH, type FableSpotlightItem} from './fableSpotlight';

/**
 * GitHub projects shared or cited in public Fable 5.2 posts.
 * This file stays outside the curated catalog. Do not merge it into
 * data/resources.json, data/evidence.json, data/projects.json, either README,
 * or catalog counts. The page lists repositories only: no prompt text.
 */
export type FableResearchPost = {
  id: string;
  url: string;
  author: string;
  prompt_status: string;
  repo_source: string;
  repo_author_shared: boolean;
  repo_license_status: string;
  repo_attribution: string | null;
  cited_repo_url: string;
};

export type FableResearchAuthorShared = 'author_shared' | 'mixed' | 'mentioned_only';

export type FableResearchRepo = {
  repo: string;
  repo_url: string;
  cited_urls: string[];
  subtree_urls: string[];
  post_count: number;
  authors: string[];
  license_status: string;
  author_shared: FableResearchAuthorShared | string;
  example_post: string;
  posts: FableResearchPost[];
};

export type FableResearchCollection = {
  title: string;
  exported_at_shanghai: string;
  ledger_updated_at_shanghai: string;
  source_gallery_posts: number;
  unique_repo_count: number;
  citing_post_count: number;
  notes: string[];
  repos: FableResearchRepo[];
};

export const fableResearch = research as FableResearchCollection;
export const fableResearchRepos = fableResearch.repos;
export const FABLE_RESEARCH_PROJECTS_PATH = `${FABLE_SPOTLIGHT_PATH}projects/`;
export const FABLE_RESEARCH_PROJECTS_HEADING = 'Projects found in these posts';
/** Search title for the research-repo page. These rows stay outside the curated index. */
export const FABLE_RESEARCH_PROJECTS_PAGE_TITLE = 'Fable 5.2 GitHub Projects | Awesome Code Video';
/**
 * Search description and visible introduction.
 * License notes on this page are research records, not curated-index admission.
 */
export const FABLE_RESEARCH_PROJECTS_PAGE_DESCRIPTION = 'GitHub projects shared or cited in public Fable 5.2 posts. Research findings from the official gallery; not yet in the curated main index. Licenses are mostly still unreviewed. This is not a local render test.';

const pendingLicense = /unreviewed|待确认|未另审/i;
const githubRepository = /^https:\/\/github\.com\/[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+\/?$/i;

export type ResearchRepositoryLink = {
  href: string;
  label: string;
  kind: 'github' | 'cited';
};

/** Canonical github.com repository when the record has one. Otherwise the cited URL. */
export function researchRepositoryLink(repo: Pick<FableResearchRepo, 'repo' | 'repo_url' | 'cited_urls'>): ResearchRepositoryLink {
  if (githubRepository.test(repo.repo_url)) {
    const url = new URL(repo.repo_url);
    const [owner, name] = url.pathname.split('/').filter(Boolean);
    return {href: `https://github.com/${owner}/${name}`, label: repo.repo, kind: 'github'};
  }
  const cited = repo.cited_urls.find(value => {
    try { return ['https:', 'http:'].includes(new URL(value).protocol); }
    catch { return false; }
  });
  const href = cited ?? repo.repo_url;
  let label = repo.repo;
  try {
    const url = new URL(href);
    const parts = url.pathname.replace(/\.git$/, '').split('/').filter(Boolean);
    label = parts.length >= 2 ? parts.slice(-2).join('/') : `${url.hostname}${url.pathname.replace(/\/$/, '')}`;
  } catch { /* Keep the recorded label. */ }
  return {href, label, kind: 'cited'};
}

/** Path links that add a location inside the repository. They do not replace the repository URL. */
export function researchSubtreeLinks(repo: Pick<FableResearchRepo, 'subtree_urls'>, repositoryHref: string): string[] {
  const root = repositoryHref.replace(/\/$/, '');
  const seen = new Set<string>();
  const links: string[] = [];
  for (const value of repo.subtree_urls) {
    let href: string;
    try { href = new URL(value).href.replace(/\/$/, ''); }
    catch { continue; }
    if (href === root || seen.has(href)) continue;
    seen.add(href);
    links.push(href);
  }
  return links;
}

export type ResearchLicense = {
  /** True when the recorded status still says the license is unreviewed or pending. */
  pending: boolean;
  recorded: string;
};

/** Keep the recorded status. Pending notes stay labeled unreviewed and are not treated as confirmed SPDX. */
export function researchLicense(status: string): ResearchLicense {
  return {pending: pendingLicense.test(status), recorded: status};
}

export type ResearchAttribution = {kicker: string; detail: string};

/** mentioned_only is a citation, not an author-shared post. */
export function researchAttribution(repo: Pick<FableResearchRepo, 'author_shared' | 'authors'>): ResearchAttribution {
  const names = repo.authors.map(author => `@${author}`).join(', ');
  if (repo.author_shared === 'mentioned_only') {
    return {
      kicker: 'Mentioned only',
      detail: `Cited by ${names}. Not marked as shared by the repo author.`,
    };
  }
  if (repo.author_shared === 'mixed') {
    return {
      kicker: 'Mixed attribution',
      detail: `Some citing posts come from the repo author. Others only mention it. Posts by ${names}.`,
    };
  }
  if (repo.author_shared === 'author_shared') {
    return {kicker: 'Author shared', detail: `Shared by ${names}.`};
  }
  return {kicker: 'Attribution unreviewed', detail: `Posts by ${names}.`};
}

export function researchAttributionCounts(repos: readonly Pick<FableResearchRepo, 'author_shared'>[] = fableResearchRepos) {
  return {
    author_shared: repos.filter(repo => repo.author_shared === 'author_shared').length,
    mixed: repos.filter(repo => repo.author_shared === 'mixed').length,
    mentioned_only: repos.filter(repo => repo.author_shared === 'mentioned_only').length,
  };
}

export type ResearchPostLink = {url: string; author: string; example: boolean};

/** Example post first, then the other citing posts. Prompt fields stay off this list. */
export function researchPostLinks(repo: Pick<FableResearchRepo, 'example_post' | 'posts'>): ResearchPostLink[] {
  return [...repo.posts]
    .map(post => ({url: post.url, author: post.author, example: post.url === repo.example_post}))
    .sort((a, b) => Number(b.example) - Number(a.example));
}

export type CuratedProjectRef = {
  id: string;
  url: string;
  urls?: string[];
  github?: {full_name?: string};
};

function githubSlug(value: string): string | null {
  try {
    const url = new URL(value);
    if (url.hostname.toLowerCase() !== 'github.com') return null;
    const [owner, name] = url.pathname.split('/').filter(Boolean);
    if (!owner || !name) return null;
    return `${owner}/${name}`.toLowerCase();
  } catch { return null; }
}

const galleryById = new Map(fableSpotlight.items.map(item => [item.id, item]));

/** Numeric status id for the example post. Other citing posts stay text links. */
export function researchExampleId(repo: Pick<FableResearchRepo, 'example_post' | 'posts'>): string | null {
  const match = repo.example_post.match(/\/status\/(\d+)/);
  if (match) return match[1];
  return repo.posts.find(post => post.url === repo.example_post)?.id ?? null;
}

/**
 * Official gallery record for the example post.
 * Cards use its still and video only. Post text stays off the card.
 */
export function researchGalleryItem(id: string): FableSpotlightItem | null {
  return galleryById.get(id) ?? null;
}

export function researchExampleItem(repo: Pick<FableResearchRepo, 'example_post' | 'posts'>): FableSpotlightItem | null {
  const id = researchExampleId(repo);
  return id ? researchGalleryItem(id) : null;
}

/** Public curated project for this repository, when one already has a project page. */
export function curatedProjectFor(repo: Pick<FableResearchRepo, 'repo' | 'repo_url'>, projects: readonly CuratedProjectRef[]): CuratedProjectRef | null {
  const slugs = new Set<string>();
  const fromUrl = githubSlug(repo.repo_url);
  if (fromUrl) slugs.add(fromUrl);
  if (/^[^/\s]+\/[^/\s]+$/.test(repo.repo)) slugs.add(repo.repo.toLowerCase());
  if (!slugs.size) return null;
  for (const project of projects) {
    const names = new Set<string>();
    if (project.github?.full_name) names.add(project.github.full_name.toLowerCase());
    for (const url of [project.url, ...(project.urls ?? [])]) {
      const slug = githubSlug(url);
      if (slug) names.add(slug);
    }
    for (const slug of slugs) if (names.has(slug)) return project;
  }
  return null;
}

type ResearchMetricsRecord = {
  repo: string;
  post_count: number;
  fetched_post_count: number;
  totals: {view_count: number; like_count: number};
  missing_ids: string[];
};

type ResearchMetricsPost = {id: string; metrics: {view_count: number; like_count: number}};

type ResearchMetricsFile = {
  metadata: {fetched_at_shanghai: string};
  posts: ResearchMetricsPost[];
  repos: ResearchMetricsRecord[];
};

/** Public X snapshot for this page only. Not a curated catalog entry. */
export const fableResearchMetrics = metricsFile as ResearchMetricsFile;
const metricsPostById = new Map(fableResearchMetrics.posts.map(post => [post.id, post]));

type ResearchClassRow = {
  repo: string;
  repo_url: string;
  example_post?: {id: string; url: string};
  category: string;
  category_label: string;
  tags: string[];
};

type ResearchClassificationFile = {
  vocabulary_version: string;
  vocabulary: {categories: {slug: string; label: string}[]; tags: string[]};
  repos: ResearchClassRow[];
};

/** Locked categories for this page only. Internal notes stay off the cards. */
export const fableResearchClassification = classificationFile as ResearchClassificationFile;
const classByRepo = new Map(fableResearchClassification.repos.map(row => [row.repo, row]));

const researchTagLabels: Record<string, string> = {
  threejs: 'Three.js',
  blender: 'Blender',
  html: 'HTML',
  python: 'Python',
  webgl: 'WebGL',
  webgpu: 'WebGPU',
  remotion: 'Remotion',
  svg: 'SVG',
  space: 'Space',
  underwater: 'Underwater',
  city: 'City',
  nature: 'Nature',
  interior: 'Interior',
  vehicle: 'Vehicle',
  robot: 'Robot',
  typography: 'Typography',
  map: 'Map',
  music: 'Music',
  interactive: 'Interactive',
  realtime: 'Realtime',
  'single-file': 'Single file',
  'public-prompt': 'Public prompt',
};

export function researchTagLabel(slug: string): string {
  return researchTagLabels[slug] ?? slug;
}

export function researchCategories() {
  return fableResearchClassification.vocabulary.categories;
}

function repoIdentity(repo: {repo: string; repo_url: string}): string {
  for (const value of [repo.repo_url, repo.repo]) {
    try {
      const url = new URL(value);
      if (url.hostname.toLowerCase() === 'github.com') {
        const [owner, name] = url.pathname.split('/').filter(Boolean);
        if (owner && name) return `github:${owner}/${name}`.toLowerCase();
      }
    } catch { /* A owner/name string is handled below. */ }
  }
  if (/^[^/\s]+\/[^/\s]+$/.test(repo.repo)) return `github:${repo.repo.toLowerCase()}`;
  return `raw:${repo.repo}`;
}

function classRowFor(repo: {repo: string; repo_url: string}): ResearchClassRow | undefined {
  return classByRepo.get(repo.repo) ?? fableResearchClassification.repos.find(row => repoIdentity(row) === repoIdentity(repo));
}

function mergedAuthorShared(posts: readonly FableResearchPost[]): FableResearchRepo['author_shared'] {
  if (posts.every(post => post.repo_author_shared)) return 'author_shared';
  if (posts.some(post => post.repo_author_shared)) return 'mixed';
  return 'mentioned_only';
}

/** One card per GitHub repository. Case-variant rows keep every citing post. */
export function researchDisplayRepos(repos: readonly FableResearchRepo[] = fableResearchRepos): FableResearchRepo[] {
  const groups = new Map<string, FableResearchRepo[]>();
  for (const repo of repos) {
    const key = repoIdentity(repo);
    const list = groups.get(key) ?? [];
    list.push(repo);
    groups.set(key, list);
  }
  return [...groups.values()].map(group => {
    const canonical = group.find(repo => classByRepo.has(repo.repo)) ?? group[0];
    const info = classRowFor(canonical) ?? classRowFor(group[0]);
    if (group.length === 1 && info) return {...canonical, repo: info.repo, repo_url: info.repo_url, example_post: info.example_post?.url ?? canonical.example_post};
    const seen = new Set<string>();
    const posts: FableResearchPost[] = [];
    const exampleId = info?.example_post?.id;
    const ordered = [...group].sort((a, b) => Number(b.repo === info?.repo) - Number(a.repo === info?.repo));
    const example = ordered.flatMap(repo => repo.posts).find(post => post.id === exampleId);
    if (example) { posts.push(example); seen.add(example.id); }
    for (const post of ordered.flatMap(repo => repo.posts)) {
      if (seen.has(post.id)) continue;
      seen.add(post.id);
      posts.push(post);
    }
    return {
      ...canonical,
      repo: info?.repo ?? canonical.repo,
      repo_url: info?.repo_url ?? canonical.repo_url,
      example_post: info?.example_post?.url ?? canonical.example_post,
      posts,
      post_count: posts.length,
      authors: [...new Set(ordered.flatMap(repo => repo.authors))],
      author_shared: mergedAuthorShared(posts),
      cited_urls: [...new Set(ordered.flatMap(repo => repo.cited_urls))],
      subtree_urls: [...new Set(ordered.flatMap(repo => repo.subtree_urls))],
    };
  });
}

export type ResearchClassification = {category: string; category_label: string; tags: string[]};

export function researchClassification(repo: Pick<FableResearchRepo, 'repo' | 'repo_url'>): ResearchClassification {
  const row = classRowFor(repo);
  return {category: row?.category ?? '', category_label: row?.category_label ?? '', tags: row?.tags ?? []};
}

export function researchCategoryCounts(repos: readonly FableResearchRepo[] = researchDisplayRepos()) {
  return researchCategories().map(category => ({
    ...category,
    count: repos.filter(repo => researchClassification(repo).category === category.slug).length,
  }));
}

/** Tags with no repositories in the current category stay off the filter. */
export function researchTagCounts(category = '', repos: readonly FableResearchRepo[] = researchDisplayRepos()) {
  const scoped = repos.filter(repo => !category || researchClassification(repo).category === category);
  const counts = new Map<string, number>();
  for (const repo of scoped) for (const tag of researchClassification(repo).tags) counts.set(tag, (counts.get(tag) ?? 0) + 1);
  return fableResearchClassification.vocabulary.tags.flatMap(slug => {
    const count = counts.get(slug) ?? 0;
    return count > 0 ? [{slug, label: researchTagLabel(slug), count}] : [];
  });
}

export function researchMatchesFilters(repo: FableResearchRepo, category = '', tags: readonly string[] = []): boolean {
  const info = researchClassification(repo);
  if (category && info.category !== category) return false;
  return tags.every(tag => info.tags.includes(tag));
}

/** Visible note. Counts come from the snapshot, not a live API. */
export const FABLE_RESEARCH_METRICS_NOTE = `Public original-post metrics are a snapshot from ${fableResearchMetrics.metadata.fetched_at_shanghai}, not a live API. Two repositories have no usable metrics and are listed at the end.`;

export type ResearchCardMetrics =
  | {available: false}
  | {available: true; views: number; likes: number; unavailablePosts: number};

/** Missing posts stay unavailable. They are not measured zeros. */
export function researchCardMetrics(repo: Pick<FableResearchRepo, 'posts'>): ResearchCardMetrics {
  const fetched = repo.posts.flatMap(post => {
    const record = metricsPostById.get(post.id);
    return record ? [record] : [];
  });
  if (!fetched.length) return {available: false};
  return {
    available: true,
    views: fetched.reduce((sum, post) => sum + post.metrics.view_count, 0),
    likes: fetched.reduce((sum, post) => sum + post.metrics.like_count, 0),
    unavailablePosts: repo.posts.length - fetched.length,
  };
}

export function formatResearchCount(value: number): string {
  return new Intl.NumberFormat('en-US').format(value);
}

/**
 * Views, then likes, then citing-post count, then repository name.
 * Repositories with no fetched posts stay at the end.
 */
export function researchReposByMetrics(repos: readonly FableResearchRepo[] = researchDisplayRepos()): FableResearchRepo[] {
  return [...repos].sort((a, b) => {
    const left = researchCardMetrics(a);
    const right = researchCardMetrics(b);
    if (left.available !== right.available) return left.available ? -1 : 1;
    if (!left.available || !right.available) return a.repo.localeCompare(b.repo, 'en');
    if (left.views !== right.views) return right.views - left.views;
    if (left.likes !== right.likes) return right.likes - left.likes;
    if (a.post_count !== b.post_count) return b.post_count - a.post_count;
    return a.repo.localeCompare(b.repo, 'en');
  });
}
