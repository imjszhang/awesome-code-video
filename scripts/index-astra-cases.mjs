#!/usr/bin/env node
/**
 * Index validated GPT-6.3 Astra showcase items (those with generated local WebP
 * posters) and their cited public GitHub repositories into data/cases.json.
 *
 * Preserves ALL existing catalog + fable-5-2 items verbatim and untouched.
 * Never copies third-party repackaged HTML or prompt fields.
 */
import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const COLLECTION_PATH = path.join(ROOT, 'collections/gpt-6-3-astra/gpt-6-3-astra-x-collection.json');
const CASES_PATH = path.join(ROOT, 'data/cases.json');
const PROVENANCE_PATH = path.join(ROOT, 'data/media-provenance.json');
const REPORT_PATH = path.join(ROOT, '.cache/astra-posters/report.json');
const ENRICHED_PATH = '/Users/jszhang/github/projects/js-html-studio/.local/astra-discovery/enriched.json';
const TRIAGE_PATH = '/Users/jszhang/github/projects/js-html-studio/.local/astra-discovery/triage-github.json';

const ALLOWED_STACK = new Set([
  'remotion', 'hyperframes', 'motion-canvas', 'revideo', 'theatre-js',
  'blender', 'unreal', 'unity', 'threejs', 'html', 'python', 'manim',
]);

const ALLOWED_GENRE = new Set([
  'short-film', 'game', 'interactive', 'explainer', 'music-video',
  'motion-graphics', 'simulation', 'product-demo', 'data-story',
  'maps-travel', 'typography',
]);

function inferStack(text) {
  const s = text.toLowerCase();
  const out = [];
  if (/\bremotion\b/.test(s)) out.push('remotion');
  if (/\bhyperframes?\b/.test(s)) out.push('hyperframes');
  if (/\bmotion[\s-]?canvas\b/.test(s)) out.push('motion-canvas');
  if (/\brevideo\b/.test(s)) out.push('revideo');
  if (/\btheatre\.?js\b/.test(s)) out.push('theatre-js');
  if (/\bblender\b/.test(s)) out.push('blender');
  if (/\bunreal\b|\bue5\b|\bue4\b/.test(s)) out.push('unreal');
  if (/\bunity\b/.test(s)) out.push('unity');
  if (/\bthree\.?js\b|\bwebgl\b|\bwebgpu\b|\bglsl\b|\bshader\b|\btwigl\b/.test(s)) out.push('threejs');
  if (/\bhtml\b|\bcanvas\b|\bcss\b|\bsvg\b|\bwebsite\b|\bweb app\b|\bbrowser\b/.test(s)) out.push('html');
  if (/\bpython\b/.test(s)) out.push('python');
  if (/\bmanim\b/.test(s)) out.push('manim');
  return out.filter(t => ALLOWED_STACK.has(t));
}

function inferGenre(text, extraCategory = '') {
  const s = text.toLowerCase();
  const out = [];
  if (extraCategory === 'games' || /\bgame\b|\bplayable\b|\brpg\b|\bshooter\b|\bplatformer\b|\barcade\b|游戏|射击|赛车|高尔夫/.test(s)) out.push('game');
  if (extraCategory === 'interactive' || /\binteractive\b|\bexplorable\b|\bwebsite\b|\bapp\b|交互|可探索|网页/.test(s)) out.push('interactive');
  if (/\bexplainer\b|\btutorial\b|\bexplain\b|\bmath\b|\bphysics\b|\bscience\b|\bhistory\b|科普|讲解|历史|教程|演示原理/.test(s)) out.push('explainer');
  if (/\bmusic\b|\baudio\b|\bsong\b|\bbeat\b|\bsynth\b|\bpiano\b|\borchestra\b|\blilypond\b|音乐|配乐|旋律|歌曲/.test(s)) out.push('music-video');
  if (/\bsimulat|\bfluid\b|\bcloth\b|\bparticle\b|\bweather\b|\bocean\b|\bvolumetric\b|\bcloud\b|\bwater\b|\bdestruction\b|\bworld\b|模拟|流体|物理|海洋|云层|场景|复原|重建/.test(s)) out.push('simulation');
  if (/\bproduct\b|\blaunch\b|\bdemo\b|\bui\b|\bdashboard\b|\bsaas\b|产品|发布|界面/.test(s)) out.push('product-demo');
  if (/\bchart\b|\bdata\b|\bgraph\b|\bvisualiz|\bstat\b|数据|图表|可视化/.test(s)) out.push('data-story');
  if (/\bmap\b|\bglobe\b|\bcity\b|\btravel\b|\btransit\b|\bstreet\b|\bkowloon\b|地图|地球|城市|九龙|街景|路线/.test(s)) out.push('maps-travel');
  if (/\btypography\b|\btitle\b|\bcaption\b|\bsubtitle\b|\bfont\b|\btext\b|字幕|字体|排版/.test(s)) out.push('typography');
  if (/\bmotion\s*graphics?\b|\bshader\b|\bglsl\b|\banimation\b|\bloop\b|\babstract\b|\bparticle\b|动效|动画|着色器/.test(s)) out.push('motion-graphics');
  if (/\bfilm\b|\bmovie\b|\btrailer\b|\bcinema|\bshort\b|\bstory\b|短片|电影|预告|镜头|故事/.test(s)) out.push('short-film');
  const valid = [...new Set(out)].filter(t => ALLOWED_GENRE.has(t));
  return valid.length ? valid.slice(0, 3) : ['motion-graphics'];
}

function parseFrameAndSize(videoUrl) {
  const m = String(videoUrl || '').match(/(\d{2,5})x(\d{2,5})/);
  if (!m) return { frame: 'landscape', width: undefined, height: undefined };
  const width = Number(m[1]);
  const height = Number(m[2]);
  if (!(width > 0) || !(height > 0)) return { frame: 'landscape', width: undefined, height: undefined };
  const frame = width === height ? 'square' : width > height ? 'landscape' : 'portrait';
  return { frame, width, height };
}

function cleanTitle(item) {
  const lines = String(item.text || '')
    .split('\n')
    .map(l => l.replace(/https?:\/\/\S+/g, '').replace(/\s+/g, ' ').trim())
    .filter(Boolean);
  if (lines.length) {
    const t = lines[0];
    return t.length <= 120 ? t : `${t.slice(0, 119).trimEnd()}…`;
  }
  const sum = String(item.summary || '').trim();
  if (sum) return sum.length <= 120 ? sum : `${sum.slice(0, 119).trimEnd()}…`;
  return `@${item.author} GPT-6.3 Astra showcase`;
}

function slugifyRepo(repoSlug) {
  return repoSlug
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '');
}

function inferRepoCategory(repoSlug, text, triageInfo) {
  const s = `${repoSlug} ${text} ${triageInfo?.description || ''}`.toLowerCase();
  if (/\bgame\b|\bgolf\b|\bsiege\b|\bshooter\b|\bcyling\b|\bmars-ride\b/.test(s)) return { slug: 'games', label: 'Games & playable' };
  if (/\bshader\b|\bglsl\b|\bcloud\b|\btree\b|\bmatter\b|\bfluid\b|\bpapercraft\b|\b3d-styles\b/.test(s)) return { slug: 'shaders', label: 'Shaders & procedural' };
  if (/\bblender\b|\bkowloon\b|\btaohuayuan\b|\bhomecoming\b|\bcinematic\b/.test(s)) return { slug: 'scenes', label: '3D worlds & scenes' };
  if (/\bskill\b|\bcli\b|\bexplainer\b|\bshotcraft\b|\bfetch-logos\b|\bworld-taste\b|\bpulse\b|\bmusic\b/.test(s)) return { slug: 'tools', label: 'Tools & pipelines' };
  return { slug: 'other', label: 'Other code video' };
}

function inferRepoTags(repoSlug, text) {
  const s = `${repoSlug} ${text}`.toLowerCase();
  const out = [];
  if (/\bthree\.?js\b/.test(s)) out.push('threejs');
  if (/\bblender\b/.test(s)) out.push('blender');
  if (/\bhtml\b|\bwebgl\b|\bwebsite\b|\bbrowser\b/.test(s)) out.push('html');
  if (/\bpython\b/.test(s)) out.push('python');
  if (/\bwebgl\b|\bglsl\b|\bshader\b/.test(s)) out.push('webgl');
  if (/\bwebgpu\b/.test(s)) out.push('webgpu');
  if (/\bcity\b|\bkowloon\b/.test(s)) out.push('city');
  if (/\btree\b|\bcloud\b|\bnature\b|\btaohuayuan\b/.test(s)) out.push('nature');
  if (/\bmusic\b/.test(s)) out.push('music');
  if (/\binteractive\b|\bexplorable\b/.test(s)) out.push('interactive');
  return [...new Set(out)];
}

function inferAuthorShared(author, repoSlug) {
  const owner = repoSlug.split('/')[0].toLowerCase().replace(/[^a-z0-9]/g, '');
  const handle = String(author || '').toLowerCase().replace(/[^a-z0-9]/g, '');
  if (!owner || !handle) return 'mentioned_only';
  if (owner === handle || owner.includes(handle) || handle.includes(owner)) return 'author_shared';
  // Known creator handle/owner pairings from the snapshot
  const knownPairs = new Map([
    ['jimliu/taohuayuan', 'dotey'],
    ['petergpt/cpp-3d-styles', 'nftchen'],
  ]);
  if (knownPairs.get(repoSlug.toLowerCase()) === handle) return 'author_shared';
  return 'mentioned_only';
}

function buildMetrics(item) {
  const likeCount = Number(item.likes || 0);
  const repostCount = Number(item.reposts || 0);
  const replyCount = Number(item.replies || 0);
  const quoteCount = Number(item.quotes || 0);
  const bookmarkCount = Number(item.bookmarks || 0);
  return {
    like_count: likeCount,
    retweet_count: repostCount,
    repost_count: repostCount,
    reply_count: replyCount,
    quote_count: quoteCount,
    bookmark_count: bookmarkCount,
  };
}

async function readJsonOptional(filePath) {
  try {
    return JSON.parse(await fs.readFile(filePath, 'utf8'));
  } catch (err) {
    if (err?.code === 'ENOENT') return null;
    throw err;
  }
}

async function main() {
  const [collection, casesDoc, provenance, report, enriched, triage] = await Promise.all([
    fs.readFile(COLLECTION_PATH, 'utf8').then(JSON.parse),
    fs.readFile(CASES_PATH, 'utf8').then(JSON.parse),
    fs.readFile(PROVENANCE_PATH, 'utf8').then(JSON.parse),
    readJsonOptional(REPORT_PATH),
    readJsonOptional(ENRICHED_PATH),
    readJsonOptional(TRIAGE_PATH),
  ]);

  const validPosters = new Map();
  for (const p of provenance.astra_posters || []) {
    if (p?.id && typeof p.poster === 'string' && p.poster.startsWith('/spotlight/gpt-6-3-astra/')) {
      validPosters.set(String(p.id), p);
    }
  }
  if (validPosters.size === 0) {
    throw new Error('No astra_posters found in data/media-provenance.json. Run scripts/generate-astra-posters.mjs first.');
  }

  // Keep ALL existing non-gpt-6-3-astra items completely untouched!
  const preservedItems = casesDoc.items.filter(c => c.origin !== 'gpt-6-3-astra');
  const existingPrimaryRepos = new Set(
    preservedItems
      .filter(c => c.deliverables?.repo?.primary === true)
      .map(c => c.deliverables.repo.repo.toLowerCase()),
  );

  // Build repo mapping from enriched.json (showcase posts inside collection.items only!)
  const astraItemById = new Map(collection.items.map(it => [String(it.id), it]));
  const triageByRepo = new Map();
  for (const r of triage?.tierA || []) {
    triageByRepo.set(r.repo.toLowerCase(), r);
  }

  const reposByPostId = new Map(); // postId -> [repoSlug, ...]
  const postsByRepo = new Map(); // lowerSlug -> { slug, postIds: [] }
  for (const row of enriched?.results || []) {
    const pid = String(row.id);
    if (!astraItemById.has(pid)) continue;
    const rawRepos = Array.isArray(row.githubRepos) ? row.githubRepos : [];
    for (const raw of rawRepos) {
      const m = String(raw).match(/^https?:\/\/github\.com\/([A-Za-z0-9_.-]+)\/([A-Za-z0-9_.-]+)/i)
        || String(raw).match(/^([A-Za-z0-9_.-]+)\/([A-Za-z0-9_.-]+)$/);
      if (!m) continue;
      const slug = `${m[1]}/${m[2].replace(/\.git$/, '')}`;
      const key = slug.toLowerCase();
      if (existingPrimaryRepos.has(key)) continue;
      if (!reposByPostId.has(pid)) reposByPostId.set(pid, []);
      if (!reposByPostId.get(pid).some(x => x.toLowerCase() === key)) {
        reposByPostId.get(pid).push(slug);
      }
      if (!postsByRepo.has(key)) postsByRepo.set(key, { slug, postIds: [] });
      if (!postsByRepo.get(key).postIds.includes(pid)) {
        postsByRepo.get(key).postIds.push(pid);
      }
    }
  }

  const assignedPrimaryRepos = new Set();
  const newAstraItems = [];
  let excludedCount = 0;
  let showcaseCount = 0;
  let primaryRepoCount = 0;
  let extraRepoCount = 0;

  // Sort items newest first (matches spotlight convention)
  const sortedCollectionItems = [...collection.items].sort((a, b) => {
    const d = Date.parse(b.created_at_utc) - Date.parse(a.created_at_utc);
    if (d !== 0) return d;
    return String(a.id) < String(b.id) ? 1 : -1;
  });

  function makeRepoDeliverable(slug, postItems) {
    const lower = slug.toLowerCase();
    const triageInfo = triageByRepo.get(lower);
    const primaryPost = postItems[0];
    const authors = [...new Set(postItems.map(p => p.author))];
    const repoUrl = `https://github.com/${slug}`;
    const posts = postItems.map(p => {
      const shared = inferAuthorShared(p.author, slug) === 'author_shared';
      return {
        id: String(p.id),
        url: p.url,
        author: p.author,
        prompt_status: 'none',
        repo_source: p.url,
        repo_author_shared: shared,
        repo_license_status: triageInfo?.license ? `${triageInfo.license} (GitHub API, unreviewed)` : 'unreviewed',
        repo_attribution: shared ? p.author : null,
        cited_repo_url: repoUrl,
        metrics: buildMetrics(p),
      };
    });
    const sharedStates = new Set(posts.map(p => p.repo_author_shared));
    const authorShared = sharedStates.size === 1
      ? (sharedStates.has(true) ? 'author_shared' : 'mentioned_only')
      : 'mixed';
    const cat = inferRepoCategory(slug, `${primaryPost.text || ''} ${primaryPost.summary || ''}`, triageInfo);
    const rTags = inferRepoTags(slug, `${primaryPost.text || ''} ${primaryPost.summary || ''} ${triageInfo?.description || ''}`);
    const totalLikes = posts.reduce((sum, p) => sum + (p.metrics?.like_count || 0), 0);
    const licenseStatus = triageInfo?.license
      ? `${triageInfo.license} (GitHub API, unreviewed)`
      : 'unreviewed';
    return {
      repo: slug,
      repo_url: repoUrl,
      license_status: licenseStatus,
      author_shared: authorShared,
      primary: true,
      cited_urls: [repoUrl],
      subtree_urls: [],
      post_count: posts.length,
      authors,
      example_post: primaryPost.url,
      posts,
      metrics: null,
      classification: {
        category: cat.slug,
        category_label: cat.label,
        tags: rTags,
        confidence: 'medium',
        evidence: `${triageInfo?.description ? `${triageInfo.description} ` : ''}Cited by @${primaryPost.author}: ${primaryPost.summary || ''}`.trim(),
        doubts: '',
      },
      _totalLikes: totalLikes,
    };
  }

  const citingPostIds = new Set();

  for (const item of sortedCollectionItems) {
    const id = String(item.id);
    const posterRec = validPosters.get(id);
    if (!posterRec || !item.video_url) {
      excludedCount++;
      continue;
    }

    const { frame, width, height } = parseFrameAndSize(item.video_url);
    const durationSec = typeof item.duration_ms === 'number' && item.duration_ms > 0
      ? Math.round(item.duration_ms / 10) / 100
      : undefined;
    const combinedText = `${item.text || ''}\n${item.summary || ''}\n${item.why || ''}`;
    const stack = inferStack(combinedText);
    const genre = inferGenre(combinedText);
    const reviewedAt = String(item.created_at_utc || '').slice(0, 10) || '2026-12-16';
    const media = {
      kind: 'video',
      url: item.video_url,
      poster: posterRec.poster,
      playback: 'no-referrer-fetch',
      has_motion: true,
      frame,
      redistributable: false,
      ...(width && height ? { width, height } : {}),
      ...(durationSec ? { duration_sec: durationSec } : {}),
    };
    const socialPost = {
      id,
      url: item.url,
      author: item.author,
      author_name: item.author_name || item.author,
      created_at_utc: item.created_at_utc,
      created_at_shanghai: item.created_at_shanghai,
      likes: Number(item.likes || 0),
      text: item.text || '',
      ...(item.why ? { why: item.why } : {}),
      prompt_status: 'none',
      metrics: buildMetrics(item),
    };

    const linkedRepos = (reposByPostId.get(id) || []).filter(slug => !assignedPrimaryRepos.has(slug.toLowerCase()));
    if (linkedRepos.length > 0) {
      const slug = linkedRepos[0];
      assignedPrimaryRepos.add(slug.toLowerCase());
      citingPostIds.add(id);
      const allPostItems = (postsByRepo.get(slug.toLowerCase())?.postIds || [id])
        .map(pid => astraItemById.get(pid))
        .filter(Boolean);
      const repoDeliv = makeRepoDeliverable(slug, allPostItems.length ? allPostItems : [item]);
      delete repoDeliv._totalLikes;
      const tags = {
        ...(stack.length ? { stack } : {}),
        genre,
        extra: ['made-with-astra', ...repoDeliv.classification.tags],
      };
      newAstraItems.push({
        id: `astra-${id}`,
        title: slug,
        summary: String(item.summary || item.why || slug).trim(),
        tier: 'repo',
        readme_listed: false,
        kind: 'repo-case',
        origin: 'gpt-6-3-astra',
        created_at: item.created_at_utc,
        tags,
        media,
        deliverables: {
          social_post: socialPost,
          source_url: repoDeliv.repo_url,
          repo: repoDeliv,
        },
        license: 'Unreviewed (see repo)',
        review: {
          level: 'community-indexed',
          reviewed_at: reviewedAt,
          render_tested: false,
        },
      });
      primaryRepoCount++;
    } else {
      const tags = {
        ...(stack.length ? { stack } : {}),
        genre,
        extra: ['made-with-astra'],
      };
      newAstraItems.push({
        id: `astra-${id}`,
        title: cleanTitle(item),
        summary: String(item.summary || item.why || cleanTitle(item)).trim(),
        tier: 'community',
        readme_listed: false,
        kind: 'showcase',
        origin: 'gpt-6-3-astra',
        created_at: item.created_at_utc,
        tags,
        media,
        deliverables: {
          social_post: socialPost,
        },
        license: 'External post (rights with author)',
        review: {
          level: 'community-indexed',
          reviewed_at: reviewedAt,
          render_tested: false,
        },
      });
      showcaseCount++;
    }
  }

  // Emit standalone astra-repo-* entries for any additional repos cited on multi-repo posts
  const uniqueRepoKeys = [...postsByRepo.keys()].sort();
  for (const key of uniqueRepoKeys) {
    if (assignedPrimaryRepos.has(key)) continue;
    const entry = postsByRepo.get(key);
    const allPostItems = entry.postIds
      .map(pid => astraItemById.get(pid))
      .filter(Boolean);
    if (!allPostItems.length) continue;
    const primaryPost = allPostItems[0];
    if (!validPosters.has(String(primaryPost.id))) continue;
    citingPostIds.add(String(primaryPost.id));
    assignedPrimaryRepos.add(key);

    const repoDeliv = makeRepoDeliverable(entry.slug, allPostItems);
    delete repoDeliv._totalLikes;
    const { frame } = parseFrameAndSize(primaryPost.video_url);
    const combinedText = `${entry.slug} ${primaryPost.text || ''} ${primaryPost.summary || ''}`;
    const stack = inferStack(combinedText);
    const genre = inferGenre(combinedText, repoDeliv.classification.category);
    const reviewedAt = String(primaryPost.created_at_utc || '').slice(0, 10) || '2026-12-16';
    const caseId = `astra-repo-${slugifyRepo(entry.slug)}`;
    newAstraItems.push({
      id: caseId,
      title: entry.slug,
      summary: String(triageByRepo.get(key)?.description || primaryPost.summary || entry.slug).trim(),
      tier: 'repo',
      readme_listed: false,
      kind: 'repo-case',
      origin: 'gpt-6-3-astra',
      created_at: primaryPost.created_at_utc,
      tags: {
        ...(stack.length ? { stack } : {}),
        genre,
        extra: ['made-with-astra', ...repoDeliv.classification.tags],
      },
      media: {
        kind: 'none',
        playback: 'still',
        has_motion: false,
        frame,
        redistributable: false,
      },
      deliverables: {
        source_url: repoDeliv.repo_url,
        repo: repoDeliv,
        social_post: {
          id: String(primaryPost.id),
          url: primaryPost.url,
          author: primaryPost.author,
          author_name: primaryPost.author_name || primaryPost.author,
          created_at_utc: primaryPost.created_at_utc,
          created_at_shanghai: primaryPost.created_at_shanghai,
          likes: Number(primaryPost.likes || 0),
          prompt_status: 'none',
          metrics: buildMetrics(primaryPost),
        },
      },
      license: 'Unreviewed (see repo)',
      review: {
        level: 'community-indexed',
        reviewed_at: reviewedAt,
        render_tested: false,
      },
    });
    primaryRepoCount++;
    extraRepoCount++;
  }

  const totalCommunityWithPoster = showcaseCount + (primaryRepoCount - extraRepoCount);
  const categories = [
    { slug: 'games', label: 'Games & playable' },
    { slug: 'shaders', label: 'Shaders & procedural' },
    { slug: 'scenes', label: '3D worlds & scenes' },
    { slug: 'tools', label: 'Tools & pipelines' },
    { slug: 'other', label: 'Other code video' },
  ];
  const allRepoTags = [...new Set(
    newAstraItems
      .filter(c => c.deliverables?.repo?.primary)
      .flatMap(c => c.deliverables.repo.classification?.tags || []),
  )].sort();

  const updatedCases = {
    schema_version: casesDoc.schema_version,
    updated_at: new Date().toISOString().slice(0, 10),
    sources: {
      ...casesDoc.sources,
      astra_spotlight: {
        id: 'gpt-6-3-astra',
        title: 'GPT-6.3 Astra',
        eyebrow: 'New wave',
        description: 'Public posts of code videos made with GPT-6.3 Astra across Blender, GLSL shaders, Three.js, and single-file HTML pipelines. These posts are not yet in the curated main index. Stills stay on this site. Muted previews loop after a card enters the viewport; the original post stays linked.',
        updated_at_shanghai: collection.updated_at_shanghai || '2026-12-16 06:00 (Asia/Shanghai)',
        source: 'Standalone GPT-6.3 Astra collection (collections/gpt-6-3-astra/gpt-6-3-astra-x-collection.json) from public X search. Pending queue remains isolated and is not indexed.',
      },
      astra_research: {
        title: 'GPT-6.3 Astra Cited GitHub Projects',
        exported_at_shanghai: collection.updated_at_shanghai || '2026-12-16 06:00 (Asia/Shanghai)',
        ledger_updated_at_shanghai: collection.updated_at_shanghai || '2026-12-16 06:00 (Asia/Shanghai)',
        source_gallery_posts: totalCommunityWithPoster,
        unique_repo_count: primaryRepoCount,
        citing_post_count: citingPostIds.size,
        notes: [
          'GitHub repositories linked from GPT-6.3 Astra showcase posts only; pending_next_round remains isolated.',
          'Licenses reported by the GitHub API remain labeled unreviewed until manually verified.',
        ],
        classification_vocabulary: {
          categories,
          tags: allRepoTags.map(slug => ({ slug, label: slug })),
        },
        classification_locked_at: '2026-12-16',
        metrics_metadata: {
          fetched_at_shanghai: collection.updated_at_shanghai || '2026-12-16 06:00 (Asia/Shanghai)',
          note: 'Post likes and reposts come from the public X collection snapshot; view counts are unavailable.',
        },
      },
    },
    items: [...preservedItems, ...newAstraItems],
  };

  await fs.writeFile(CASES_PATH, `${JSON.stringify(updatedCases, null, 2)}\n`);

  console.log(JSON.stringify({
    preserved_items: preservedItems.length,
    astra_collection_total: collection.items.length,
    astra_excluded_dead_media: excludedCount,
    astra_poster_failed_in_report: report?.failed ?? 0,
    astra_showcase_items: showcaseCount,
    astra_primary_repos: primaryRepoCount,
    astra_extra_repo_cards: extraRepoCount,
    astra_citing_posts: citingPostIds.size,
    astra_community_with_poster: totalCommunityWithPoster,
    astra_new_cases_total: newAstraItems.length,
    cases_total_after: updatedCases.items.length,
  }, null, 2));
}

main().catch(err => {
  console.error(err);
  process.exit(1);
});
