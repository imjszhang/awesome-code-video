import projectData from '../../data/projects.json';
import resourceData from '../../data/resources.json';
import evidenceData from '../../data/evidence.json';
import videoFormatEvidence from '../../data/video-format-evidence.json';
import videoPosters from '../../data/preview-posters.json';
import imagePosters from '../../data/image-preview-posters.json';
import MiniSearch from 'minisearch';
import { FABLE_SPOTLIGHT_ID, FABLE_SPOTLIGHT_PAGE_DESCRIPTION, FABLE_SPOTLIGHT_PAGE_TITLE, FABLE_SPOTLIGHT_PATH } from './fableSpotlight';
import { FABLE_RESEARCH_PROJECTS_PAGE_DESCRIPTION, FABLE_RESEARCH_PROJECTS_PAGE_TITLE, FABLE_RESEARCH_PROJECTS_PATH } from './fableResearchRepos';
import { isCompletePreview, resolvePreview, type ResourcePreview } from './preview';

/**
 * Public-display isolation. Must match data/public-display-isolation.json.
 * The inventory files stay complete; public pages, search, and routes use the filtered lists.
 */
export const isolatedProjectId = 'freelancer-templates';
const isIsolatedRecord = (record: {project_id?: string}) => record.project_id === isolatedProjectId;
const publicResourceData = resourceData.filter(record => !isIsolatedRecord(record));
const isolatedResourceIds = new Set(resourceData.filter(isIsolatedRecord).map(record => record.id));
const publicVideoPosters = videoPosters.filter(poster => !isolatedResourceIds.has(poster.resource_id));

export type { PreviewCaption, PreviewKind, ResolvedPreview, ResourcePreview } from './preview';
export { previewCaption, previewMode, previewPlayable, previewPoster, previewUrl, resolvePreview } from './preview';

export const projects = projectData.filter(project => project.id !== isolatedProjectId && publicResourceData.some(resource => resource.project_id === project.id));
type CatalogResource = Omit<(typeof resourceData)[number], 'preview'>;
export type Resource = CatalogResource & { preview?: ResourcePreview };
function readResource(record: (typeof resourceData)[number]): Resource {
 const { preview, ...rest } = record;
 return isCompletePreview(preview) ? { ...rest, preview } : rest;
}
export const resources: Resource[] = publicResourceData.map(readResource);
export const evidence = evidenceData.filter(item => item.project_id !== isolatedProjectId);
export const repo = 'https://github.com/imjszhang/awesome-code-video';
export const kindNames: Record<string, string> = {film:'Film',scene:'Scene',preset:'Preset',shot:'Shot recipe',style:'Visual style',framework:'Framework',tool:'Motion design tool',workflow:'Workflow',collection:'Related list',generative_prompt:'Generative prompt'};
/**
 * Library navigation only. These groups are not catalog sections.
 * Film and scene stay separate filters; the README still lists them together.
 * Core is the primary weight. Reference and tools stay in the same index, lighter.
 */
export const kindGroups = [
 {id:'core',name:'Reusable core',kinds:[
  {id:'film',label:'Films'},
  {id:'scene',label:'Scenes'},
  {id:'shot',label:'Shot recipes'},
  {id:'preset',label:'Map animation presets'},
  {id:'style',label:'Visual styles'},
 ]},
 {id:'reference',name:'Reference and tools',kinds:[
  {id:'workflow',label:'Workflows'},
  {id:'generative_prompt',label:'Generative prompts'},
  {id:'framework',label:'Frameworks'},
  {id:'tool',label:'Motion tools'},
  {id:'collection',label:'Related lists'},
 ]},
] as const;
export type KindGroupId = (typeof kindGroups)[number]['id'];
const coreKindIds = new Set<string>(kindGroups[0].kinds.map(kind => kind.id));
const referenceKindIds = new Set<string>(kindGroups[1].kinds.map(kind => kind.id));
export const isCore = (r:Resource) => coreKindIds.has(r.kind);
export const isReference = (r:Resource) => referenceKindIds.has(r.kind);
export const coreCount = resources.filter(isCore).length;
export const referenceCount = resources.filter(isReference).length;
export const kindGuides: Record<string, string> = {
 film:'An editable film project. Adapt its story, assets, scene code, and timing to your subject.',
 scene:'A self-contained scene or composition. Replace its content and integrate it into your film.',
 preset:'A parameterized example. Change the supported settings, data, labels, and timing.',
 shot:'An individual shot or motion implementation. Adapt it to your scene and timeline.',
 style:'Art direction and production instructions. You still need to create the script, assets, scene code, and render.',
 framework:'A foundation for building and rendering videos. It is not a ready-made film template.',
 tool:'A supporting library for video graphics. Integrate its output with your own animation timeline and renderer; it is not a finished-film template.',
 workflow:'A production method or agent workflow. Follow its prerequisites and provide your own content.',
 collection:'A related discovery list. Review individual resources before reusing them.',
 generative_prompt:'A copy-paste text-to-video or image-to-video prompt with an upstream model label. It is not an editable render project, and the model name is not a compatibility guarantee.'
};

/** Only known animated images belong in the animation section and motion-case view. */
const animatedPreviewUrls = new Set(imagePosters.filter(p => p.frame_count > 1).map(p => p.source_url));
export function isYouTubePreview(resource: Resource): boolean {
 const preview = resolvePreview(resource);
 if (preview.mode !== 'embed' || !preview.url) return false;
 const url = new URL(preview.url);
 return ['www.youtube.com', 'youtube.com'].includes(url.hostname) && /^\/embed\/[\w-]{11}$/.test(url.pathname);
}
/** True when a resource has a direct video file, verified YouTube embed, or multi-frame animation. */
export function hasMotionPreview(resource: Resource): boolean {
 const preview = resolvePreview(resource);
 if (preview.degraded) return false;
 if (preview.playable || isYouTubePreview(resource)) return true;
 return preview.mode === 'thumb_link' && Boolean(preview.url && animatedPreviewUrls.has(preview.url));
}

export type VideoOrientation = 'landscape' | 'portrait' | 'square' | 'unknown';
/** Match the measured media URL so replaced previews cannot inherit stale dimensions. */
export function videoOrientation(resource: Resource): VideoOrientation {
 const metadata = publicVideoPosters.find(p => p.resource_id === resource.id && p.source_url === resource.preview?.url);
 const evidenceRow = videoFormatEvidence.find(p => p.resource_id === resource.id && p.preview_url === resource.preview?.url);
 const width = metadata?.source_width ?? evidenceRow?.composition_width;
 const height = metadata?.source_height ?? evidenceRow?.composition_height;
 if (!width || !height || width <= 0 || height <= 0) return 'unknown';
 return width > height ? 'landscape' : width < height ? 'portrait' : 'square';
}
export function measuredDurationSeconds(resource: Resource): number | null {
 const metadata = publicVideoPosters.find(p => p.resource_id === resource.id && p.source_url === resource.preview?.url);
 return metadata && Number.isFinite(metadata.duration_seconds) && metadata.duration_seconds > 0 ? metadata.duration_seconds : null;
}
/** Measured facts about a playable preview file: running time and frame size. Empty when unmeasured. */
export function previewSpecs(resource: Resource): string[] {
 const metadata = publicVideoPosters.find(p => p.resource_id === resource.id && p.source_url === resource.preview?.url);
 if (!metadata) return [];
 const specs: string[] = [];
 const seconds = Math.round(metadata.duration_seconds);
 if (seconds > 0) specs.push(`${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`);
 if (metadata.source_width > 0 && metadata.source_height > 0) specs.push(`${metadata.source_width}×${metadata.source_height}`);
 return specs;
}

export type DurationBucketId = 'short' | 'medium' | 'feature' | 'long';
export const durationBuckets = [
 {id:'short',label:'Under 5s',note:'Short snippets and single transitions'},
 {id:'medium',label:'5–15s',note:'Individual shots and motion blocks'},
 {id:'feature',label:'15–60s',note:'Complete scenes, style demos, and short films'},
 {id:'long',label:'60s+',note:'Longer narrated films and walkthroughs'},
] as const;
export function durationBucket(resource: Resource): DurationBucketId | null {
 const d = measuredDurationSeconds(resource);
 if (d === null) return null;
 if (d < 5) return 'short';
 if (d < 15) return 'medium';
 if (d <= 60) return 'feature';
 return 'long';
}
export const frameFilterOptions = [
 {id:'landscape',label:'16:9 Landscape'},
 {id:'portrait',label:'9:16 Portrait'},
 {id:'square',label:'1:1 Square'},
] as const;
export type FrameFilterId = (typeof frameFilterOptions)[number]['id'];

export type ReusabilityId = 'code' | 'style' | 'tool' | 'workflow';
export const reusabilityLevels = [
 {id:'code',label:'Editable code',shortLabel:'Editable code'},
 {id:'style',label:'Style spec',shortLabel:'Style spec'},
 {id:'tool',label:'Tool & engine',shortLabel:'Tool'},
 {id:'workflow',label:'Workflow & prompt',shortLabel:'Workflow / prompt'},
] as const;
export function reusabilityLevel(resource: Resource): ReusabilityId {
 if (resource.kind === 'style') return 'style';
 if (resource.kind === 'framework' || resource.kind === 'tool') return 'tool';
 if (resource.kind === 'workflow' || resource.kind === 'generative_prompt' || resource.kind === 'collection') return 'workflow';
 return 'code';
}
export function reusabilityLabel(resource: Resource): string {
 if (resource.kind === 'generative_prompt') return 'Prompt';
 if (resource.kind === 'workflow') return 'Workflow';
 if (resource.kind === 'collection') return 'Curated list';
 return reusabilityLevels.find(level => level.id === reusabilityLevel(resource))!.shortLabel;
}

export type LibraryViewId = 'cases' | 'films' | 'clips' | 'stills' | 'tools' | 'all';
export const libraryViews: readonly {id:LibraryViewId; label:string; summary:string}[] = [
 {id:'cases',label:'Video cases',summary:'Playable video demos, verified YouTube examples, and multi-frame animations.'},
 {id:'films',label:'Films & styles',summary:'Complete films and visual style demos with motion previews.'},
 {id:'clips',label:'Shots & scenes',summary:'Reusable single shots, scenes, and parameterized map animations.'},
 {id:'stills',label:'Still previews',summary:'Core template code whose reviewed upstream preview is a static thumbnail or editorial cover.'},
 {id:'tools',label:'Tools & prompts',summary:'Supporting frameworks, motion tools, agent workflows, generative prompts, and related lists.'},
 {id:'all',label:'All resources',summary:'The entire curated public index in one list.'},
];
export const LIBRARY_VIEW_IDS = new Set<string>(libraryViews.map(v => v.id));
export function matchesLibraryView(resource: Resource, view: LibraryViewId): boolean {
 if (view === 'all') return true;
 if (view === 'tools') return isReference(resource);
 if (view === 'stills') return isCore(resource) && !hasMotionPreview(resource);
 if (view === 'films') return (resource.kind === 'film' || resource.kind === 'style') && hasMotionPreview(resource);
 if (view === 'clips') return (resource.kind === 'scene' || resource.kind === 'shot' || resource.kind === 'preset') && hasMotionPreview(resource);
 return isCore(resource) && hasMotionPreview(resource);
}
export function libraryViewCount(view: LibraryViewId): number {
 return resources.filter(resource => matchesLibraryView(resource, view)).length;
}

export const featuredIds = ['ink-press','paper-cut-five-layer-motion','map-motion-globe-to-location','lemo-opuscar-swiss-motion-graphics','claude-quest','hyperframes-data-chart'];
/**
 * Homepage Featured showcase (independent of featuredIds fallback ranking).
 * Curated id order; featuredGalleryItems() keeps only playable video previews.
 */
export const featuredGalleryIds = [
 'remotion-templates-3d-device-stages-macro',
 'lemo-teardown',
 'claude-quest',
 'remotion-templates-abstract-geometry-orbital-rings',
 'video-shotcraft-fracture',
 'lemo-opuscar-transit-map',
 'paper-cut-five-layer-motion',
 'hyperframes-data-chart',
];
const featuredPriority = new Map<string, number>([...featuredIds, ...featuredGalleryIds].map((id, i) => [id, i]));
const kindTier = (r: Resource) => r.kind === 'film' ? 0 : r.kind === 'style' ? 1 : r.kind === 'scene' ? 2 : r.kind === 'preset' ? 3 : r.kind === 'shot' ? 4 : 5;

/**
 * Deterministic round-robin interleaving across source projects so large template packs
 * cannot dominate consecutive slots. Motion previews always precede still-only items.
 */
export function interleaveByProject(list: readonly Resource[]): Resource[] {
 if (list.length <= 1) return [...list];
 const motion = list.filter(hasMotionPreview);
 const rest = list.filter(r => !hasMotionPreview(r));
 const interleave = (group: readonly Resource[]): Resource[] => {
  const queues = new Map<string, Resource[]>();
  const ranked = [...group].sort((a, b) => {
   const fa = featuredPriority.get(a.id) ?? 999;
   const fb = featuredPriority.get(b.id) ?? 999;
   if (fa !== fb) return fa - fb;
   const ka = kindTier(a);
   const kb = kindTier(b);
   if (ka !== kb) return ka - kb;
   return resources.indexOf(a) - resources.indexOf(b);
  });
  for (const item of ranked) {
   const bucket = queues.get(item.project_id);
   if (bucket) bucket.push(item);
   else queues.set(item.project_id, [item]);
  }
  const active = [...queues.values()];
  const out: Resource[] = [];
  let round = 0;
  while (out.length < group.length) {
   for (const q of active) {
    if (round < q.length) out.push(q[round]);
   }
   round += 1;
  }
  return out;
 };
 return [...interleave(motion), ...interleave(rest)];
}

export type CollectionDefinition = {
 id: string;
 name: string;
 caption: string;
 description: string;
 featuredIds: readonly string[];
 genres: readonly string[];
 ids: readonly string[];
 symbol: string;
};
const collectionSeeds: readonly Omit<CollectionDefinition, 'ids'>[] = [
 {id:'product-demos',name:'Product demos',caption:'Make your next launch move.',description:'Editable product films, interface demonstrations, and focused shots for explaining what your software does.',featuredIds:['kinetic-tech','ink-press','video-shotcraft-type-and-filter','video-shotcraft-space-camera-moves','webreel-custom-theme','webreel-drag-and-drop','webreel-mobile-viewport','guizang-product-video-skill'],genres:['product-demo','interactive'],symbol:'↗'},
 {id:'explainers',name:'Explainers',caption:'Give a complex idea a clear shape.',description:'Paper collage, diagrams, science scenes, simulations, and narrated workflows for turning an idea into an explanation.',featuredIds:['paper-cut-five-layer-motion','butterfly-life','anatomy-ripple-tank','lemo-opuscar-whiteboard-explainer','lemo-opuscar-isometric-infographic','llm-explain','lemo-watercolor','lemo-teardown'],genres:['explainer','simulation'],symbol:'✳'},
 {id:'maps-and-travel',name:'Maps & travel',caption:'Put your story on the map.',description:'Reusable location, flight, road-trip, transit, satellite, and elevation configurations. Check each mode’s data and provider requirements.',featuredIds:['map-motion-globe-to-location','map-motion-night-location','map-motion-hiking-elevation','map-motion-road-trip','map-motion-flight-routes','map-motion-radial-coverage'],genres:['maps-travel'],symbol:'◎'},
 {id:'data-stories',name:'Data stories',caption:'Turn numbers into a narrative.',description:'Chart motion, visual systems, dashboards, and information-design specifications for metrics, research, and technical stories.',featuredIds:['hyperframes-data-chart','video-shotcraft-chart-live-moves','lemo-opuscar-data-storytelling','lemo-opuscar-blueprint','lemo-briefing-board'],genres:['data-story'],symbol:'▥'},
 {id:'type-and-captions',name:'Type & captions',caption:'Make every word count.',description:'Text reveals, title cards, captions, news graphics, and audio-driven compositions for creator videos and editorial sequences.',featuredIds:['pretext','video-shotcraft-text-as-mask','video-shotcraft-paper-title-card','video-shotcraft-document-typewriter-reveal','amicro-line-reveal','remotion-tiktok','remotion-audiogram','hyperframes-yt-lower-third','lemo-opuscar-caption-news'],genres:['typography','music-video'],symbol:'Aa'},
 {id:'retro-and-playful',name:'Retro & playful',caption:'A little nostalgia. A lot of character.',description:'Pixel-world storytelling, narrative short films, and terminal-inspired art direction for game stories and playful technical films.',featuredIds:['claude-quest','lemo-opuscar-16-bit-pixel-rpg','lemo-opuscar-ascii-crt-terminal','remotion-code-hike'],genres:['game','short-film'],symbol:'⌘'},
];
function buildCollectionIds(seed: Omit<CollectionDefinition, 'ids'>): string[] {
 const pinned = new Set(seed.featuredIds);
 const matched = resources.filter(r => isCore(r) && !pinned.has(r.id) && (r.tags?.genre ?? []).some(g => seed.genres.includes(g)));
 return [...seed.featuredIds, ...interleaveByProject(matched).map(r => r.id)];
}
export const collections: readonly CollectionDefinition[] = collectionSeeds.map(seed => ({...seed, ids: buildCollectionIds(seed)}));

/** Resolve Featured cards: playable video only, preserve featuredGalleryIds order. */
export function featuredGalleryItems(list: readonly Resource[] = resources): Resource[] {
 const byId = new Map(list.map(resource => [resource.id, resource]));
 const items: Resource[] = [];
 for (const id of featuredGalleryIds) {
  const resource = byId.get(id);
  if (!resource) continue;
  const preview = resolvePreview(resource);
  if (preview.playable && preview.mode === 'video') items.push(resource);
 }
 return items;
}
/** Homepage grid: every complete preview, plus featured resources that have none. Playable files come first. */
export function homePreviewItems(list: readonly Resource[] = resources): Resource[] {
 const featured = new Set(featuredIds);
 const rank = (resource: Resource) => {
  const preview = resolvePreview(resource);
  if (preview.degraded) return 3;
  if (preview.playable) return 0;
  if (preview.mode === 'thumb_link') return 1;
  return 2;
 };
 return list.filter(resource => featured.has(resource.id) || !resolvePreview(resource).degraded).sort((a, b) => rank(a) - rank(b) || list.indexOf(a) - list.indexOf(b));
}
export function homePreviewGroups(list: readonly Resource[] = resources) {
 const groups: {videos: Resource[]; animations: Resource[]; other: Resource[]} = {videos: [], animations: [], other: []};
 for (const resource of homePreviewItems(list)) {
  const preview = resolvePreview(resource);
  if (preview.playable || isYouTubePreview(resource)) groups.videos.push(resource);
  else if (preview.mode === 'thumb_link' && preview.url && animatedPreviewUrls.has(preview.url)) groups.animations.push(resource);
  else groups.other.push(resource);
 }
 groups.videos = interleaveByProject(groups.videos);
 return groups;
}
/** The main gallery contains videos only; other media have their own sections. */
export function homeGalleryItems(list: readonly Resource[] = resources): Resource[] {
 return homePreviewGroups(list).videos;
}
export const projectFor = (r:Resource) => projects.find(p=>p.id===r.project_id)!;
export const collectionsFor = (r:Resource) => collections.filter(c=>c.ids.includes(r.id));
export function palette(r:Resource) {
 if (r.id.includes('pixel') || r.id.includes('quest') || r.id.includes('ascii')) return 'pixel';
 if (r.kind==='preset') return 'map';
 if (/paper|ink|watercolor|halftone/.test(r.id)) return 'paper';
 if (/chart|data|briefing/.test(r.id)) return 'chart';
 if (/dark|blueprint|framework/.test(r.id+' '+r.kind)) return 'dark';
 return 'type';
}
export const galleryLinks:Record<string,string> = {
 'kinetic-tech':'https://motiontemplates.github.io/385712/',
 'motiongit-all':'https://motiontemplates.github.io/all/',
 'video-shotcraft':'https://vincentwei1021.github.io/video-shotcraft/',
 'lemo-opuscar':'https://lemomo-ai.github.io/lemo-opuscar/',
 'webreel':'https://webreel.dev/examples',
};
export function resourceMeta(r:Resource) {
 return [kindNames[r.kind],projectFor(r).name,...collectionsFor(r).map(c=>c.name)].join(' · ');
}

/** Bidirectional tool <-> case helpers for detail pages and the /tools/ hub. */
const primaryStackFrameworkId: Record<string, string> = {
 remotion: 'remotion',
 hyperframes: 'hyperframes',
 'motion-canvas': 'motion-canvas',
 manim: 'manim-community',
};
export function toolsForCase(resource: Resource): Resource[] {
 if (!isCore(resource)) return [];
 const stacks = new Set<string>(resource.tags?.stack ?? []);
 const matched: Resource[] = [];
 const seen = new Set<string>();
 const add = (item: Resource | undefined) => {
  if (!item || item.id === resource.id || seen.has(item.id)) return;
  seen.add(item.id);
  matched.push(item);
 };
 for (const stack of stacks) {
  const fwId = primaryStackFrameworkId[stack];
  if (fwId) add(resources.find(r => r.id === fwId));
 }
 for (const item of resources) {
  if (item.project_id === resource.project_id && (item.kind === 'framework' || item.kind === 'tool')) add(item);
 }
 for (const item of resources) {
  if (item.kind !== 'framework' && item.kind !== 'tool') continue;
  if ((item.tags?.stack ?? []).some(s => stacks.has(s))) add(item);
 }
 return matched.slice(0, 6);
}
export function casesForTool(resource: Resource): Resource[] {
 if (!isReference(resource) || resource.kind === 'generative_prompt') return [];
 const stacks = resource.tags?.stack ?? [];
 const directSameProject = resources.filter(r => isCore(r) && r.project_id === resource.project_id);
 const byStack = stacks.length
  ? resources.filter(r => isCore(r) && r.project_id !== resource.project_id && (r.tags?.stack ?? []).some(s => stacks.includes(s)))
  : [];
 const seen = new Set<string>();
 const combined: Resource[] = [];
 for (const item of [...interleaveByProject(directSameProject), ...interleaveByProject(byStack)]) {
  if (seen.has(item.id)) continue;
  seen.add(item.id);
  combined.push(item);
 }
 return combined;
}
export function licenseText(resource: Resource): string {
 const value = (resource as {license?: unknown}).license;
 return typeof value === 'string' && value.trim() ? value.trim() : '';
}
export function isConfirmedLicense(value: string): boolean {
 return value.length > 0 && !/^unconfirmed\b/i.test(value);
}
export type GenerativePromptDetails = {
 prompt: string;
 suggestedModels: string[];
 promptPolicy: 'full' | 'summary_link' | 'collection_link';
 negativePrompt?: string;
 aspectRatio?: string;
 durationHint?: string;
 attribution?: string;
};
export function generativePromptDetails(resource: Resource): GenerativePromptDetails | null {
 if (resource.kind !== 'generative_prompt') return null;
 const raw = resource as Record<string, unknown>;
 const prompt = typeof raw.prompt === 'string' ? raw.prompt.trim() : '';
 const models = Array.isArray(raw.suggestedModels) ? raw.suggestedModels.filter((m): m is string => typeof m === 'string' && m.trim().length > 0) : [];
 if (!prompt || !models.length) return null;
 const policy = raw.prompt_policy === 'full' || raw.prompt_policy === 'collection_link' ? raw.prompt_policy : 'summary_link';
 return {
  prompt,
  suggestedModels: models,
  promptPolicy: policy,
  negativePrompt: typeof raw.negativePrompt === 'string' && raw.negativePrompt.trim() ? raw.negativePrompt.trim() : undefined,
  aspectRatio: typeof raw.aspectRatio === 'string' && raw.aspectRatio.trim() ? raw.aspectRatio.trim() : undefined,
  durationHint: typeof raw.durationHint === 'string' && raw.durationHint.trim() ? raw.durationHint.trim() : undefined,
  attribution: typeof raw.attribution === 'string' && raw.attribution.trim() ? raw.attribution.trim() : undefined,
 };
}

const index = new MiniSearch({fields:['name','description','project','topics','tagsText'],storeFields:['id'],searchOptions:{prefix:true,fuzzy:0.15,boost:{name:3,topics:2,tagsText:1.5}}});
index.addAll(resources.map(r=>({...r,project:projectFor(r).name,topics:collectionsFor(r).map(c=>c.name).join(' '),tagsText:[...(r.tags?.stack??[]),...(r.tags?.genre??[])].join(' ')})));
function recordedText(resource: Resource, key: 'prompt' | 'license'): string {
 const value = (resource as {prompt?: unknown; license?: unknown})[key];
 return typeof value === 'string' ? value.trim() : '';
}
/** Completeness filters read stored fields. They do not add catalog kinds or entries. */
export const completenessFilters = [
 {id:'video',name:'Video preview',note:'preview.kind is video: a direct video file, not an embed or image.'},
 {id:'prompt',name:'Prompts',note:'The resource stores a nonempty prompt string.'},
 {id:'license',name:'License',note:'A nonempty license on the resource or on preview.license.'},
 {id:'redistributable',name:'Redistributable preview',note:'preview.redistributable is true.'},
] as const;
export type CompletenessFilterId = (typeof completenessFilters)[number]['id'];
/**
 * No resource field records a project package. Descriptions sometimes say so in prose.
 * That text is not a filter, and this control stays inactive.
 */
export const projectPackageFilter = {
 id:'package',
 name:'Project package',
 active:false as const,
 reason:'No project-package field is stored. Mentioning a package in a description does not filter the index.',
};
/**
 * Display filter for optional catalog tags. The allowlist is the catalog:check
 * vocabulary: stack and genre only. source, method, and fable-5-2 are rejected.
 * Options are values that appear on public Library resources. Filtering does not
 * change catalog membership.
 */
export const tagFilterAllowlist = {
 stack:['remotion','hyperframes','motion-canvas','revideo','theatre-js','blender','unreal','unity','threejs','html','python','manim'],
 genre:['short-film','game','interactive','explainer','music-video','motion-graphics','simulation','product-demo','data-story','maps-travel','typography'],
} as const;
export type TagFilterGroup = keyof typeof tagFilterAllowlist;
const rejectedTagValues = new Set(['source','method','fable-5-2']);
export type TagFilterOption = {value:string; count:number};
export type TagFilterVocabulary = {status:'ready'; groups:readonly {id:TagFilterGroup; label:string; options:readonly TagFilterOption[]}[]};
function tagList(resource: Resource, group: TagFilterGroup): string[] {
 const tags = (resource as {tags?: unknown}).tags;
 if (!tags || typeof tags !== 'object' || Array.isArray(tags)) return [];
 const values = (tags as Record<string, unknown>)[group];
 if (!Array.isArray(values)) return [];
 const allowed = new Set<string>(tagFilterAllowlist[group]);
 return values.filter((value): value is string => typeof value === 'string' && !rejectedTagValues.has(value) && allowed.has(value));
}
const tagFilterGroups: readonly {id:TagFilterGroup; label:string}[] = [{id:'stack',label:'Stack'},{id:'genre',label:'Genre'}];
export const tagFilterVocabulary: TagFilterVocabulary = {
 status:'ready',
 groups:tagFilterGroups.map(group => ({
  id:group.id,
  label:group.label,
  options:tagFilterAllowlist[group.id].flatMap(value => {
   if (rejectedTagValues.has(value)) return [];
   const count = resources.filter(resource => tagList(resource, group.id).includes(value)).length;
   return count > 0 ? [{value, count}] : [];
  }),
 })),
};
export function formatTagLabel(value: string): string {
 const labels: Record<string, string> = {
  remotion:'Remotion',hyperframes:'HyperFrames','motion-canvas':'Motion Canvas',revideo:'Revideo','theatre-js':'Theatre.js',threejs:'Three.js',html:'HTML / Canvas',python:'Python',manim:'Manim',
  'short-film':'Short film',game:'Game & retro',interactive:'Interactive',explainer:'Explainer','music-video':'Music & audio','motion-graphics':'Motion graphics',simulation:'Simulation & 3D','product-demo':'Product demo','data-story':'Data story','maps-travel':'Maps & travel',typography:'Typography',
 };
 return labels[value] ?? value;
}
/** Values from `raw` that the Library actually offers, in allowlist order. Unknown tokens are dropped. */
export function tagSelection(group: TagFilterGroup, raw: string): string[] {
 const allowed = tagFilterVocabulary.groups.find(item => item.id === group)?.options.map(option => option.value) ?? [];
 const requested = new Set(raw.split(',').map(part => part.trim()).filter(part => part.length > 0));
 return allowed.filter(value => requested.has(value));
}
/** Canonical query value: offered tags only, allowlist order, comma-separated. */
export function tagQueryValue(group: TagFilterGroup, raw: string): string {
 return tagSelection(group, raw).join(',');
}
/** Analytics and the URL may list offered values in any order. Rejected and unused values fail. */
export function isListedTagFilter(group: TagFilterGroup, value: string): boolean {
 if (value === '') return true;
 const parts = value.split(',');
 if (parts.some(part => part.length === 0) || new Set(parts).size !== parts.length) return false;
 const allowed = new Set(tagFilterVocabulary.groups.find(item => item.id === group)?.options.map(option => option.value));
 return parts.every(part => allowed.has(part));
}
function matchesTagGroup(resource: Resource, group: TagFilterGroup, raw: string): boolean {
 const selected = tagSelection(group, raw);
 return selected.length === 0 || selected.some(value => tagList(resource, group).includes(value));
}
export function matchesCompleteness(resource: Resource, id: CompletenessFilterId): boolean {
 if (id === 'video') return resource.preview?.kind === 'video';
 if (id === 'prompt') return recordedText(resource, 'prompt').length > 0;
 if (id === 'license') return recordedText(resource, 'license').length > 0 || Boolean(resource.preview?.license?.trim());
 return resource.preview?.redistributable === true;
}
export const SORT_OPTIONS = [
 {id:'curated',label:'Diverse curated order'},
 {id:'project',label:'Grouped by source pack'},
 {id:'longest',label:'Duration: longest first'},
 {id:'shortest',label:'Duration: shortest first'},
 {id:'name',label:'Name A–Z'},
] as const;
export type SortOptionId = (typeof SORT_OPTIONS)[number]['id'];

export function filterResources({q='',view='',kind='',project='',use='',sort='curated',video='',prompt='',license='',redistributable='',stack='',genre='',frame='',duration='',reuse=''}:Record<string,string> = {}) {
 const matches = q.trim() ? index.search(q.trim()) : null;
 const scores = new Map(matches?.map((r,i)=>[r.id,i]));
 const activeView: LibraryViewId = LIBRARY_VIEW_IDS.has(view) ? (view as LibraryViewId) : 'all';
 const validFrame = frame === 'landscape' || frame === 'portrait' || frame === 'square' ? frame : '';
 const validDuration = duration === 'short' || duration === 'medium' || duration === 'feature' || duration === 'long' ? duration : '';
 const validReuse = reuse === 'code' || reuse === 'style' || reuse === 'tool' || reuse === 'workflow' ? reuse : '';
 let out = resources.filter(r =>
  (!matches || scores.has(r.id)) &&
  matchesLibraryView(r, activeView) &&
  (!kind || r.kind === kind) &&
  (!project || r.project_id === project) &&
  (!use || collections.find(c => c.id === use)?.ids.includes(r.id)) &&
  (video !== '1' || matchesCompleteness(r, 'video')) &&
  (prompt !== '1' || matchesCompleteness(r, 'prompt')) &&
  (license !== '1' || matchesCompleteness(r, 'license')) &&
  (redistributable !== '1' || matchesCompleteness(r, 'redistributable')) &&
  matchesTagGroup(r, 'stack', stack) &&
  matchesTagGroup(r, 'genre', genre) &&
  (!validFrame || videoOrientation(r) === validFrame) &&
  (!validDuration || durationBucket(r) === validDuration) &&
  (!validReuse || reusabilityLevel(r) === validReuse)
 );
 if (sort === 'name') out = [...out].sort((a, b) => a.name.localeCompare(b.name));
 else if (sort === 'longest') out = [...out].sort((a, b) => (measuredDurationSeconds(b) ?? -1) - (measuredDurationSeconds(a) ?? -1) || a.name.localeCompare(b.name));
 else if (sort === 'shortest') out = [...out].sort((a, b) => (measuredDurationSeconds(a) ?? Number.POSITIVE_INFINITY) - (measuredDurationSeconds(b) ?? Number.POSITIVE_INFINITY) || a.name.localeCompare(b.name));
 else if (matches && sort === 'curated') out = [...out].sort((a, b) => scores.get(a.id)! - scores.get(b.id)!);
 else if (sort === 'curated' && activeView !== 'all') out = interleaveByProject(out);
 return out;
}

export type Route = {type:'home'|'library'|'tools'|'projects'|'collections'|'about'|'saved'|'notfound'} | {type:'resource'|'project'|'collection'|'spotlight'|'spotlight-projects',id:string};
export function routeForPath(path:string,base='/'):Route {
 if(!path.startsWith(base)) return {type:'notfound'};
 const parts=path.slice(base.length).replace(/^\/+|\/+$/g,'').split('/').filter(Boolean);
 if(!parts.length)return {type:'home'};
 if(parts.length===1 && ['library','tools','projects','collections','about','saved'].includes(parts[0]))return {type:parts[0] as 'library'};
 if(parts.length===2){
  const [section,id]=parts;
  if(section==='resources' && resources.some(r=>r.id===id))return {type:'resource',id};
  if(section==='projects' && projects.some(p=>p.id===id))return {type:'project',id};
  if(section==='collections' && collections.some(c=>c.id===id))return {type:'collection',id};
  if(section==='spotlight' && id===FABLE_SPOTLIGHT_ID)return {type:'spotlight',id};
 }
 if(parts.length===3 && parts[0]==='spotlight' && parts[1]===FABLE_SPOTLIGHT_ID && parts[2]==='projects')return {type:'spotlight-projects',id:parts[1]};
 return {type:'notfound'};
}
export function allPaths(){return ['','library/','tools/','projects/','collections/','about/','saved/',FABLE_SPOTLIGHT_PATH,FABLE_RESEARCH_PROJECTS_PATH,...resources.map(r=>`resources/${r.id}/`),...projects.map(p=>`projects/${p.id}/`),...collections.map(c=>`collections/${c.id}/`)];}
export function pageMeta(route:Route){
 if(route.type==='resource'){const r=resources.find(r=>r.id===route.id)!;return {title:`${r.name} — ${kindNames[r.kind]} | Awesome Code Video`,description:r.description};}
 if(route.type==='project'){const p=projects.find(p=>p.id===route.id)!;return {title:`${p.name} Resources | Awesome Code Video`,description:`Explore selected ${p.name} resources, reuse notes, and reviewed source links for making videos with code.`};}
 if(route.type==='collection'){const c=collections.find(c=>c.id===route.id)!;return {title:`${c.name} for Videos Made with Code | Awesome Code Video`,description:c.description};}
 if(route.type==='spotlight')return {title:FABLE_SPOTLIGHT_PAGE_TITLE,description:FABLE_SPOTLIGHT_PAGE_DESCRIPTION};
 if(route.type==='spotlight-projects')return {title:FABLE_RESEARCH_PROJECTS_PAGE_TITLE,description:FABLE_RESEARCH_PROJECTS_PAGE_DESCRIPTION};
 const names:Record<string,string>={home:'Awesome Code Video — AI + Code Video Cases & Resources',library:'Explore Video Cases | Awesome Code Video',tools:'Tools, Workflows & Prompts | Awesome Code Video',projects:'Source Projects | Awesome Code Video',collections:'Video Use Cases | Awesome Code Video',about:'Why We Built This | Awesome Code Video',saved:'Your Saved Resources | Awesome Code Video',notfound:'Page Not Found | Awesome Code Video'};
 const descriptions:Record<string,string>={
  home:'Watch curated AI + code video cases first — complete films, visual styles, shot recipes, and supporting tools — linked to original source code and reuse notes.',
  library:'Browse playable video cases made with AI and code: complete films, visual styles, shot recipes, scenes, and map animations filtered by genre, frame, duration, stack, and reusability.',
  tools:'Supporting frameworks, renderers, motion design libraries, agent production workflows, generative video prompts, and related lists behind the curated video cases.',
  projects:'Explore the creators and projects behind the catalog, from video frameworks to reusable scenes, with reviewed links to each original source.',
  collections:'Browse curated video cases for product demos, explainers, maps, data stories, captions, and playful films. Start with the kind of video you want to make.',
  about:'Why we collect and organize resources for making videos with AI and code, and how we connect useful examples, original sources and practical reuse notes.',
  saved:'Revisit the video resources you saved in this browser. Your shortlist stays on this device and does not require an account.',
  notfound:'This page could not be found. Browse the Awesome Code Video library to discover templates, styles, shots, and original sources.'
 };
 return {title:names[route.type],description:descriptions[route.type]};
}
/** Resources of the given kinds, for the homepage's "ways to start" totals. */
export const kindCount = (...kinds: string[]) => resources.filter(r => kinds.includes(r.kind)).length;
