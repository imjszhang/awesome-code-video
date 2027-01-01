import {casesSources, unifiedCases} from './cases';
import {astraSpotlight, ASTRA_SPOTLIGHT_PATH, type AstraSpotlightItem} from './astraSpotlight';
import {
  curatedProjectFor,
  formatResearchCount,
  researchAttribution,
  researchAttributionCounts,
  researchLicense,
  researchPostLinks,
  researchRepositoryLink,
  researchSubtreeLinks,
  researchTagLabel,
  type CuratedProjectRef,
  type FableResearchAuthorShared,
  type FableResearchPost,
  type FableResearchRepo,
  type ResearchAttribution,
  type ResearchClassification,
  type ResearchLicense,
  type ResearchPostLink,
  type ResearchRepositoryLink,
} from './fableResearchRepos';

export type AstraResearchPost = FableResearchPost;
export type AstraResearchAuthorShared = FableResearchAuthorShared;
export type AstraResearchRepo = FableResearchRepo;
export type {
  CuratedProjectRef,
  ResearchAttribution,
  ResearchClassification,
  ResearchLicense,
  ResearchPostLink,
  ResearchRepositoryLink,
};
export {
  curatedProjectFor,
  formatResearchCount,
  researchAttribution,
  researchAttributionCounts,
  researchLicense,
  researchPostLinks,
  researchRepositoryLink,
  researchSubtreeLinks,
  researchTagLabel,
};

const astraPrimaryRepoCases = unifiedCases.filter(c => c.origin === 'gpt-6-3-astra' && c.deliverables.repo?.primary === true);

export const astraResearchRepos: AstraResearchRepo[] = astraPrimaryRepoCases.map(c => {
  const rp = c.deliverables.repo!;
  return {
    repo: rp.repo,
    repo_url: rp.repo_url,
    cited_urls: rp.cited_urls ?? [rp.repo_url],
    subtree_urls: rp.subtree_urls ?? [],
    post_count: rp.post_count ?? (rp.posts?.length || 1),
    authors: rp.authors ?? [],
    license_status: rp.license_status,
    author_shared: rp.author_shared,
    example_post: rp.example_post ?? c.deliverables.social_post?.url ?? '',
    posts: rp.posts ?? [],
  };
});

const defaultAstraResearch = {
  title: 'GPT-6.3 Astra Cited GitHub Projects',
  exported_at_shanghai: '2026-12-16 06:00 (Asia/Shanghai)',
  ledger_updated_at_shanghai: '2026-12-16 06:00 (Asia/Shanghai)',
  source_gallery_posts: astraSpotlight.item_count,
  unique_repo_count: astraResearchRepos.length,
  citing_post_count: new Set(astraResearchRepos.flatMap(r => r.posts.map(p => p.id))).size,
  notes: [],
  classification_vocabulary: {
    categories: [
      {slug: 'games', label: 'Games & playable'},
      {slug: 'shaders', label: 'Shaders & procedural'},
      {slug: 'scenes', label: '3D worlds & scenes'},
      {slug: 'tools', label: 'Tools & pipelines'},
      {slug: 'other', label: 'Other code video'},
    ],
    tags: [],
  },
  classification_locked_at: '2026-12-16',
  metrics_metadata: {
    fetched_at_shanghai: '2026-12-16 06:00 (Asia/Shanghai)',
    note: 'Post likes and reposts come from the public X collection snapshot; view counts are unavailable.',
  },
};

const sourceMeta = casesSources.astra_research ?? defaultAstraResearch;

export const astraResearch = {
  title: sourceMeta.title,
  exported_at_shanghai: sourceMeta.exported_at_shanghai,
  ledger_updated_at_shanghai: sourceMeta.ledger_updated_at_shanghai,
  source_gallery_posts: sourceMeta.source_gallery_posts,
  unique_repo_count: sourceMeta.unique_repo_count,
  citing_post_count: sourceMeta.citing_post_count,
  notes: sourceMeta.notes,
  repos: astraResearchRepos,
};

export const ASTRA_RESEARCH_PROJECTS_PATH = `${ASTRA_SPOTLIGHT_PATH}projects/`;
export const ASTRA_RESEARCH_PROJECTS_HEADING = 'Projects found in these posts';
export const ASTRA_RESEARCH_PROJECTS_PAGE_TITLE = 'GPT-6.3 Astra GitHub Projects | Awesome Code Video';
export const ASTRA_RESEARCH_PROJECTS_PAGE_DESCRIPTION = 'GitHub projects shared or cited in public GPT-6.3 Astra posts. Research findings from the Astra collection; not yet in the curated main index. Licenses remain unreviewed until checked upstream. This is not a local render test.';
export const ASTRA_RESEARCH_METRICS_NOTE = `Public original-post likes and reposts are a snapshot from ${sourceMeta.metrics_metadata.fetched_at_shanghai}, not a live API.`;

const galleryById = new Map(astraSpotlight.items.map(item => [item.id, item]));
const classByRepo = new Map(
  astraPrimaryRepoCases
    .filter(c => c.deliverables.repo?.classification)
    .map(c => [c.deliverables.repo!.repo.toLowerCase(), c.deliverables.repo!.classification!]),
);

const allCategories = sourceMeta.classification_vocabulary.categories;
const allTags = sourceMeta.classification_vocabulary.tags.map(t => (typeof t === 'string' ? t : t.slug));

export function astraResearchExampleId(repo: Pick<AstraResearchRepo, 'example_post' | 'posts'>): string | null {
  const match = repo.example_post.match(/\/status\/(\d+)/);
  if (match) return match[1];
  return repo.posts.find(post => post.url === repo.example_post)?.id ?? null;
}

export function astraResearchGalleryItem(id: string): AstraSpotlightItem | null {
  return galleryById.get(id) ?? null;
}

export function astraResearchExampleItem(repo: Pick<AstraResearchRepo, 'example_post' | 'posts'>): AstraSpotlightItem | null {
  const id = astraResearchExampleId(repo);
  return id ? astraResearchGalleryItem(id) : null;
}

export function astraResearchDisplayRepos(repos: readonly AstraResearchRepo[] = astraResearchRepos): AstraResearchRepo[] {
  return [...repos];
}

export function astraResearchClassification(repo: Pick<AstraResearchRepo, 'repo'>): ResearchClassification {
  const row = classByRepo.get(repo.repo.toLowerCase());
  return {category: row?.category ?? '', category_label: row?.category_label ?? '', tags: row?.tags ?? []};
}

export function astraResearchCategories() {
  return allCategories;
}

export function astraResearchCategoryCounts(repos: readonly AstraResearchRepo[] = astraResearchDisplayRepos()) {
  return allCategories
    .map(category => ({
      ...category,
      count: repos.filter(repo => astraResearchClassification(repo).category === category.slug).length,
    }))
    .filter(c => c.count > 0);
}

export function astraResearchTagCounts(category = '', repos: readonly AstraResearchRepo[] = astraResearchDisplayRepos()) {
  const scoped = repos.filter(repo => !category || astraResearchClassification(repo).category === category);
  const counts = new Map<string, number>();
  for (const repo of scoped) {
    for (const tag of astraResearchClassification(repo).tags) counts.set(tag, (counts.get(tag) ?? 0) + 1);
  }
  return allTags.flatMap(slug => {
    const count = counts.get(slug) ?? 0;
    return count > 0 ? [{slug, label: researchTagLabel(slug), count}] : [];
  });
}

export function astraResearchMatchesFilters(repo: AstraResearchRepo, category = '', tags: readonly string[] = []): boolean {
  const info = astraResearchClassification(repo);
  if (category && info.category !== category) return false;
  return tags.every(tag => info.tags.includes(tag));
}

export function astraResearchCardLikes(repo: Pick<AstraResearchRepo, 'posts'>): number {
  return repo.posts.reduce((sum, post) => {
    const p = post as AstraResearchPost & {metrics?: {like_count?: number}};
    return sum + (p.metrics?.like_count ?? 0);
  }, 0);
}

export function astraResearchReposByLikes(repos: readonly AstraResearchRepo[] = astraResearchDisplayRepos()): AstraResearchRepo[] {
  return [...repos].sort((a, b) => {
    const likesDelta = astraResearchCardLikes(b) - astraResearchCardLikes(a);
    if (likesDelta !== 0) return likesDelta;
    if (a.post_count !== b.post_count) return b.post_count - a.post_count;
    return a.repo.localeCompare(b.repo, 'en');
  });
}
