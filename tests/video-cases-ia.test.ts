import test from 'node:test';
import assert from 'node:assert/strict';
import React, {act} from 'react';
import {renderToString} from 'react-dom/server';
import {JSDOM} from 'jsdom';
import {App} from '../web/src/App';
import {createAnalytics, type AnalyticsRuntime} from '../web/src/analytics';
import {
  allPaths,
  casePackKey,
  casesForTool,
  collections,
  durationBucket,
  filterResources,
  filterUnifiedCases,
  generativePromptDetails,
  hasMotionPreview,
  homeGalleryItems,
  isCore,
  isReference,
  LIBRARY_PAGE_SIZE,
  libraryViewCount,
  licenseText,
  pageMeta,
  resources,
  reusabilityLevel,
  routeForPath,
  toolsForCase,
  unifiedCases,
  unifiedViewCount,
  videoOrientation,
} from '../web/src/model';
import {pageSeoHead} from '../web/src/seo';

function maxProjectCountInSlice(list: readonly {project_id: string}[], limit: number): number {
  const counts = new Map<string, number>();
  let max = 0;
  for (const item of list.slice(0, limit)) {
    const next = (counts.get(item.project_id) ?? 0) + 1;
    counts.set(item.project_id, next);
    if (next > max) max = next;
  }
  return max;
}

test('library views partition the 313 public resources cleanly with 100% motion purity in default video cases', () => {
  const cases = filterResources({view: 'cases'});
  const films = filterResources({view: 'films'});
  const clips = filterResources({view: 'clips'});
  const stills = filterResources({view: 'stills'});
  const tools = filterResources({view: 'tools'});
  const all = filterResources({view: 'all'});

  assert.equal(all.length, 313);
  assert.equal(cases.length, 222);
  assert.equal(films.length, 82);
  assert.equal(clips.length, 140);
  assert.equal(stills.length, 45);
  assert.equal(tools.length, 46);
  assert.equal(films.length + clips.length, cases.length);
  assert.equal(cases.length + stills.length + tools.length, all.length);
  assert.equal(libraryViewCount('cases'), 222);

  // Every default video case carries a direct video, verified YouTube embed, or multi-frame animation (>= 98% target).
  assert.ok(cases.every(r => isCore(r) && hasMotionPreview(r)));
  // Static-preview core resources (D1) stay demoted into stills and remain routable.
  assert.ok(stills.every(r => isCore(r) && !hasMotionPreview(r)));
  assert.equal(stills.filter(r => r.project_id === 'swiftclip').length, 32);
  assert.equal(stills.filter(r => r.project_id === 'remotion').length, 11);
  assert.ok(stills.some(r => r.id === 'anatomy-ripple-tank'));
  assert.ok(stills.some(r => r.id === 'amicro-line-reveal'));
  for (const r of stills) assert.equal(routeForPath(`/resources/${r.id}/`).type, 'resource');
  assert.ok(tools.every(isReference));
});

test('anti-flood project interleaving caps single-project repetition to <= 2 in the first 12 cards', () => {
  assert.ok(maxProjectCountInSlice(filterResources({view: 'cases'}), 12) <= 1);
  assert.ok(maxProjectCountInSlice(filterResources({view: 'films'}), 12) <= 2);
  assert.ok(maxProjectCountInSlice(filterResources({view: 'clips'}), 12) <= 2);
  assert.ok(maxProjectCountInSlice(homeGalleryItems(), 12) <= 2);
});

test('six use-case collections cover >= 85% of public core resources and motion video cases while keeping curated starters pinned', () => {
  const core = resources.filter(isCore);
  const motion = core.filter(hasMotionPreview);
  const coveredCore = new Set<string>();
  const coveredMotion = new Set<string>();
  for (const c of collections) {
    assert.equal(new Set(c.ids).size, c.ids.length, `no duplicates in ${c.id}`);
    assert.deepEqual(c.ids.slice(0, c.featuredIds.length), [...c.featuredIds], `featured starters pinned in ${c.id}`);
    for (const id of c.ids) {
      const r = resources.find(item => item.id === id);
      assert.ok(r, `valid resource ${id}`);
      if (isCore(r)) coveredCore.add(id);
      if (isCore(r) && hasMotionPreview(r)) coveredMotion.add(id);
    }
  }
  assert.ok(coveredCore.size / core.length >= 0.85, `core coverage ${coveredCore.size}/${core.length}`);
  assert.ok(coveredMotion.size / motion.length >= 0.85, `motion coverage ${coveredMotion.size}/${motion.length}`);
});

test('new creator filters (frame, duration, reuse, sort) filter accurately and pass analytics validation', () => {
  const portrait = filterResources({view: 'cases', frame: 'portrait'});
  assert.ok(portrait.length > 0 && portrait.every(r => videoOrientation(r) === 'portrait'));
  const square = filterResources({view: 'cases', frame: 'square'});
  assert.ok(square.length > 0 && square.every(r => videoOrientation(r) === 'square'));

  for (const bucket of ['short', 'medium', 'feature', 'long'] as const) {
    const matched = filterResources({view: 'cases', duration: bucket});
    assert.ok(matched.length > 0, `bucket ${bucket} has results`);
    assert.ok(matched.every(r => durationBucket(r) === bucket), bucket);
  }

  for (const reuse of ['code', 'style', 'tool', 'workflow'] as const) {
    const matched = filterResources({reuse});
    assert.ok(matched.length > 0, `reuse ${reuse} has results`);
    assert.ok(matched.every(r => reusabilityLevel(r) === reuse), reuse);
  }

  const longest = filterResources({view: 'films', sort: 'longest'});
  const shortest = filterResources({view: 'films', sort: 'shortest'});
  assert.notEqual(longest[0].id, shortest[0].id);

  const commands: unknown[][] = [];
  const runtime: AnalyticsRuntime = {
    href: () => 'https://awesomecodevideo.com/library/',
    referrer: () => '',
    readConsent: () => 'granted',
    writeConsent: () => {},
    command: (...args) => { commands.push(args); },
    loadTag: () => {},
    removeTag: () => {},
    setDisabled: () => {},
    reload: () => {},
    listenForConsent: () => () => {},
  };
  const analytics = createAnalytics({enabled: 'true', measurementId: 'G-TEST123456', production: true}, runtime);
  analytics.initializeAnalytics();
  analytics.trackEvent('filter_resources', {filter_name: 'view', filter_value: 'films', result_count: 82});
  analytics.trackEvent('filter_resources', {filter_name: 'frame', filter_value: 'portrait', result_count: portrait.length});
  analytics.trackEvent('filter_resources', {filter_name: 'duration', filter_value: 'feature', result_count: 60});
  analytics.trackEvent('filter_resources', {filter_name: 'reuse', filter_value: 'style', result_count: 46});
  analytics.trackEvent('filter_resources', {filter_name: 'sort', filter_value: 'project', result_count: 222});
  const sent = commands.filter(c => c[0] === 'event' && c[1] === 'filter_resources');
  assert.equal(sent.length, 5);
});

test('dedicated /tools/ hub renders all 46 supporting resources with canonical SEO and case counts', () => {
  assert.ok(allPaths().includes('tools/'));
  assert.deepEqual(routeForPath('/tools/'), {type: 'tools'});
  const meta = pageMeta({type: 'tools'});
  assert.match(meta.title, /Tools, Workflows & Prompts/);
  const head = pageSeoHead({type: 'tools'}, {site: new URL('https://awesomecodevideo.com'), base: '/', path: 'tools/', indexable: true});
  assert.match(head, /<link rel="canonical" href="https:\/\/awesomecodevideo\.com\/tools\/"/);
  assert.match(head, /BreadcrumbList/);
  const html = renderToString(React.createElement(App, {path: '/tools/'}));
  assert.equal([...html.matchAll(/<article class="resource-card/g)].length, 46);
  assert.match(html, /class="card-cases-link"/);
});

test('detail pages render top-level license, tag links, generative prompts (D3), and bidirectional tool<->case links', () => {
  const prompts = resources.filter(r => r.kind === 'generative_prompt');
  assert.equal(prompts.length, 10);
  for (const r of resources) {
    assert.ok(licenseText(r).length > 0, `top-level license on ${r.id}`);
  }
  for (const p of prompts) {
    assert.equal(casesForTool(p).length, 0, `${p.id} prompt should not list stack cases`);
    const details = generativePromptDetails(p);
    assert.ok(details, p.id);
    const html = renderToString(React.createElement(App, {path: `/resources/${p.id}/`}));
    assert.match(html, /id="prompt"/, p.id);
    assert.match(html, /class="prompt-block"/, p.id);
    assert.match(html, /Copy prompt/, p.id);
    for (const model of details.suggestedModels) assert.ok(html.includes(model), `${p.id} missing ${model}`);
    assert.equal((html.match(/data-primary-resource=/g) || []).length, 1, p.id);
    const cardIds = [...html.matchAll(/data-resource-id="([^"]+)"/g)].map(m => m[1]);
    assert.equal(new Set(cardIds).size, cardIds.length, `${p.id} has no duplicate cards`);
  }
  const remotionCards = [...renderToString(React.createElement(App, {path: '/resources/remotion/'})).matchAll(/data-resource-id="([^"]+)"/g)].map(m => m[1]);
  assert.equal(new Set(remotionCards).size, remotionCards.length, 'remotion detail has no duplicate cards');
  const ink = resources.find(r => r.id === 'ink-press')!;
  assert.ok(toolsForCase(ink).some(t => t.id === 'remotion'));
  const inkHtml = renderToString(React.createElement(App, {path: '/resources/ink-press/'}));
  assert.match(inkHtml, /Code \/ resource license/);
  assert.match(inkHtml, /Apache-2\.0/);
  assert.match(inkHtml, /href="\/library\/\?stack=remotion"/);
  assert.match(inkHtml, /href="\/library\/\?genre=product-demo"/);
  assert.match(inkHtml, /href="\/resources\/remotion\/"/);

  const remotion = resources.find(r => r.id === 'remotion')!;
  assert.ok(casesForTool(remotion).length > 50);
  const remotionHtml = renderToString(React.createElement(App, {path: '/resources/remotion/'}));
  assert.match(remotionHtml, /id="built-with-this"/);
  assert.match(remotionHtml, /Video cases using this stack/);
});

test('unified /library/ defaults to all 3,100 cases, supports 36-card pagination, grouped packs, and modal preview in DOM', async () => {
  assert.equal(unifiedCases.length, 3100);
  assert.equal(unifiedViewCount('all'), 3100);
  assert.equal(unifiedViewCount('curated'), 222);
  assert.equal(unifiedViewCount('rebuilds'), 84);
  assert.equal(unifiedViewCount('repos'), 122);
  assert.equal(unifiedViewCount('community'), 2812);
  assert.equal(unifiedViewCount('stills'), 45);
  assert.equal(filterUnifiedCases({}).length, 3100);
  const top12Packs = new Map<string, number>();
  for (const c of filterUnifiedCases({}).slice(0, 12)) {
    const key = casePackKey(c);
    top12Packs.set(key, (top12Packs.get(key) ?? 0) + 1);
  }
  assert.ok(Math.max(...top12Packs.values()) <= 2, 'Featured & diverse caps single pack/author repetition in first 12');

  const dom = new JSDOM('<!doctype html><html><body><div id="root"></div></body></html>', {url: 'https://awesomecodevideo.com/library/?view=cases&sort=project'});
  const values = {window: dom.window, document: dom.window.document, location: dom.window.location, history: dom.window.history, localStorage: dom.window.localStorage, navigator: dom.window.navigator, Element: dom.window.Element, HTMLElement: dom.window.HTMLElement, Node: dom.window.Node, IS_REACT_ACT_ENVIRONMENT: true};
  const prev = new Map(Object.keys(values).map(k => [k, Object.getOwnPropertyDescriptor(globalThis, k)]));
  for (const [k, v] of Object.entries(values)) Object.defineProperty(globalThis, k, {value: v, writable: true, configurable: true});
  const {createRoot} = await import('react-dom/client');
  const root = createRoot(dom.window.document.getElementById('root')!);
  try {
    await act(async () => { root.render(React.createElement(App, {path: '/library/'})); });
    assert.ok(dom.window.document.querySelectorAll('.pack-group').length >= 10);
    assert.ok(dom.window.document.querySelectorAll('details.pack-overflow').length >= 3);
    const stillsTab = dom.window.document.querySelector('[data-library-view="stills"]') as HTMLButtonElement;
    await act(async () => { stillsTab.click(); });
    assert.equal(dom.window.document.querySelector('.results-toolbar b')?.textContent, '45');
    assert.match(dom.window.location.search, /view=stills/);
    const allTab = dom.window.document.querySelector('[data-library-view="all"]') as HTMLButtonElement;
    await act(async () => { allTab.click(); });
    const sortSelect = dom.window.document.querySelector('select[aria-label="Sort video cases"]') as HTMLSelectElement;
    await act(async () => { sortSelect.value = 'featured'; sortSelect.dispatchEvent(new dom.window.Event('change', {bubbles: true})); });
    assert.equal(dom.window.document.querySelectorAll('.library-results article').length, LIBRARY_PAGE_SIZE);
    const loadMoreBtn = dom.window.document.querySelector('.gallery-load-more') as HTMLButtonElement;
    await act(async () => { loadMoreBtn.click(); });
    assert.equal(dom.window.document.querySelectorAll('.library-results article').length, LIBRARY_PAGE_SIZE * 2);
    const rebuildsTab = dom.window.document.querySelector('[data-library-view="rebuilds"]') as HTMLButtonElement;
    await act(async () => { rebuildsTab.click(); });
    assert.equal(dom.window.document.querySelector('.results-toolbar b')?.textContent, '84');
    const firstModalBtn = dom.window.document.querySelector('.unified-open-title') as HTMLButtonElement;
    await act(async () => { firstModalBtn.click(); });
    assert.ok(dom.window.document.querySelector('[data-case-modal]'), 'clicking a unified rebuild/repo/community card opens UnifiedCaseModal');
    const closeModalBtn = dom.window.document.querySelector('.spotlight-modal-close') as HTMLButtonElement;
    await act(async () => { closeModalBtn.click(); });
    assert.equal(dom.window.document.querySelector('[data-case-modal]'), null);
    const curatedTab = dom.window.document.querySelector('[data-library-view="curated"]') as HTMLButtonElement;
    await act(async () => { curatedTab.click(); });
    const genreBox = dom.window.document.querySelector('input[name="genre"][value="product-demo"]') as HTMLInputElement;
    await act(async () => { genreBox.click(); });
    assert.match(dom.window.location.search, /view=curated/);
    assert.match(dom.window.location.search, /genre=product-demo/);
    const tablist = dom.window.document.querySelector('[role="tablist"]')!;
    assert.equal(tablist.querySelector('a'), null, 'tablist contains only tab controls');
  } finally {
    await act(async () => root.unmount());
    dom.window.close();
    for (const [k, d] of prev) {
      if (d) Object.defineProperty(globalThis, k, d);
      else Reflect.deleteProperty(globalThis, k);
    }
  }
});

test('homepage compact hero, Fable-style masonry wall, viewport loop previews, and modal work in DOM', async () => {
  const dom = new JSDOM('<!doctype html><html><body><div id="root"></div></body></html>', {url: 'https://awesomecodevideo.com/'});
  Object.defineProperty(dom.window, 'innerWidth', {value: 1280, configurable: true});
  Object.defineProperty(dom.window, 'innerHeight', {value: 800, configurable: true});
  const fetchedUrls: string[] = [];
  const fakeFetch = async (input: string | URL | Request) => {
    fetchedUrls.push(String(input));
    return {ok: true, status: 200, blob: async () => new Blob(['mp4'], {type: 'video/mp4'})} as Response;
  };
  let blobSeq = 0;
  const origCreateObj = URL.createObjectURL;
  const origRevokeObj = URL.revokeObjectURL;
  URL.createObjectURL = () => `blob:test-masonry-${++blobSeq}`;
  URL.revokeObjectURL = () => {};
  const proto = dom.window.HTMLMediaElement.prototype as unknown as {play: () => Promise<void>; pause: () => void; load: () => void};
  proto.play = () => Promise.resolve();
  proto.pause = () => {};
  proto.load = () => {};
  const values = {window: dom.window, document: dom.window.document, location: dom.window.location, history: dom.window.history, localStorage: dom.window.localStorage, navigator: dom.window.navigator, Element: dom.window.Element, HTMLElement: dom.window.HTMLElement, Node: dom.window.Node, fetch: fakeFetch, IS_REACT_ACT_ENVIRONMENT: true};
  const prev = new Map(Object.keys(values).map(k => [k, Object.getOwnPropertyDescriptor(globalThis, k)]));
  for (const [k, v] of Object.entries(values)) Object.defineProperty(globalThis, k, {value: v, writable: true, configurable: true});
  const {createRoot} = await import('react-dom/client');
  const root = createRoot(dom.window.document.getElementById('root')!);
  const positionCards = (doc: Document) => {
    const cards = [...doc.querySelectorAll<HTMLElement>('.masonry-card')];
    cards.forEach((card, i) => {
      const top = i < 8 ? 100 + i * 60 : 5000;
      card.getBoundingClientRect = () => ({left: 100, top, width: 280, height: 180, right: 380, bottom: top + 180, x: 100, y: top, toJSON: () => ({})});
    });
  };
  try {
    await act(async () => { root.render(React.createElement(App, {path: '/'})); });
    const doc = dom.window.document;
    assert.ok(doc.querySelector('form.hero-search[action="/library/"] input[name="q"]'));
    assert.ok(doc.querySelectorAll('.hero-quick-tags a').length >= 6);
    assert.equal(doc.querySelectorAll('.signal-stats a.signal-link').length, 5);
    assert.equal(doc.querySelector('.fable-spotlight'), null);
    assert.equal(doc.getElementById('featured'), null);
    assert.equal(doc.querySelector('.masonry-wall')?.getAttribute('data-columns'), '4');
    assert.equal(doc.querySelectorAll('.masonry-card').length, 24);
    assert.equal(doc.querySelectorAll('.bottom-rail-pill').length, 6);

    // Record initial column index for all 24 cards, then Load 24 more and confirm zero relocation.
    const beforeCol = new Map<string, string>();
    for (const card of doc.querySelectorAll<HTMLElement>('.masonry-card')) {
      beforeCol.set(card.dataset.caseId!, card.closest<HTMLElement>('.masonry-col')!.dataset.col!);
    }
    const loadMore = doc.querySelector<HTMLButtonElement>('.gallery-load-more')!;
    await act(async () => { loadMore.click(); });
    assert.equal(doc.querySelectorAll('.masonry-card').length, 48);
    for (const [id, col] of beforeCol) {
      const el = [...doc.querySelectorAll<HTMLElement>('.masonry-card')].find(n => n.dataset.caseId === id)!;
      assert.equal(el.closest<HTMLElement>('.masonry-col')!.dataset.col, col, `card ${id} stays in column ${col}`);
    }

    // Approaching the bottom sentinel auto-loads the next 24 cards without stealing focus.
    const sentinel = doc.querySelector<HTMLElement>('[data-masonry-sentinel="active"]')!;
    const focusedBefore = doc.activeElement;
    let baseSentinelTop = 900;
    sentinel.getBoundingClientRect = () => {
      const top = baseSentinelTop + Math.max(0, doc.querySelectorAll('.masonry-card').length - 48) * 80;
      return {left: 0, top, width: 1000, height: 48, right: 1000, bottom: top + 48, x: 0, y: top, toJSON: () => ({})};
    };
    await act(async () => {
      dom.window.dispatchEvent(new dom.window.Event('scroll'));
      await new Promise(r => setTimeout(r, 30));
    });
    assert.equal(doc.querySelectorAll('.masonry-card').length, 72, 'scrolling near the bottom auto-loads the next batch');
    assert.equal(doc.activeElement, focusedBefore, 'scroll-triggered auto-load does not move keyboard focus');
    baseSentinelTop = 5000;
    for (const [id, col] of beforeCol) {
      const el = [...doc.querySelectorAll<HTMLElement>('.masonry-card')].find(n => n.dataset.caseId === id)!;
      assert.equal(el.closest<HTMLElement>('.masonry-col')!.dataset.col, col, `card ${id} stays in column ${col} after auto-load`);
    }

    // Trigger viewport recalculation and verify capped 6-slot muted autoplay without autoplay attr.
    positionCards(doc);
    await act(async () => {
      dom.window.dispatchEvent(new dom.window.Event('scroll'));
      await new Promise(r => setTimeout(r, 15));
    });
    const activeVideos = [...doc.querySelectorAll<HTMLVideoElement>('.masonry-card video')];
    assert.equal(activeVideos.length, 6, 'caps viewport-centered looping previews at 6');
    for (const v of activeVideos) {
      assert.equal(v.hasAttribute('playsinline'), true);
      assert.equal(v.hasAttribute('autoplay'), false);
    }

    // Direct curated MP4s attach directly without calling no-referrer fetch.
    const curatedTab = doc.getElementById('curated-tab') as HTMLButtonElement;
    await act(async () => { curatedTab.click(); });
    fetchedUrls.length = 0;
    positionCards(doc);
    await act(async () => {
      dom.window.dispatchEvent(new dom.window.Event('scroll'));
      await new Promise(r => setTimeout(r, 15));
    });
    assert.equal(fetchedUrls.length, 0, 'direct curated videos do not trigger blob fetch');
    assert.ok(doc.querySelectorAll('.masonry-card video[src^="http"]').length > 0);
    const curatedOpener = doc.querySelector<HTMLButtonElement>('#curated .masonry-card .spotlight-open')!;
    await act(async () => { curatedOpener.click(); });
    assert.ok(doc.querySelector('[data-case-modal] a[href^="/resources/"]'), 'curated modal links to full resource page');
    assert.equal(doc.querySelectorAll('.masonry-card video').length, 0, 'background loops pause while modal is open');
    await act(async () => { doc.querySelector<HTMLButtonElement>('.spotlight-modal-close')!.click(); });
    assert.equal(doc.querySelector('[data-case-modal]'), null);

    // Filter tabs and aspect ratio filter toggle cleanly.
    const portraitBtn = doc.querySelector<HTMLButtonElement>('[data-frame-filter="portrait"]')!;
    await act(async () => { portraitBtn.click(); });
    assert.equal(portraitBtn.getAttribute('aria-pressed'), 'true');
    const renderedFrames = new Set([...doc.querySelectorAll<HTMLElement>('.masonry-card')].map(n => n.dataset.frame));
    assert.deepEqual([...renderedFrames], ['portrait']);

    const rebuildsTab = doc.getElementById('rebuilds-tab') as HTMLButtonElement;
    await act(async () => { rebuildsTab.click(); });
    assert.equal(rebuildsTab.getAttribute('aria-selected'), 'true');
    assert.equal(doc.querySelectorAll('#rebuilds .masonry-card').length, 24);
  } finally {
    await act(async () => root.unmount());
    dom.window.close();
    URL.createObjectURL = origCreateObj;
    URL.revokeObjectURL = origRevokeObj;
    for (const [k, d] of prev) {
      if (d) Object.defineProperty(globalThis, k, d);
      else Reflect.deleteProperty(globalThis, k);
    }
  }
});
