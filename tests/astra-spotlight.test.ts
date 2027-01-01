import test from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {existsSync, readFileSync} from 'node:fs';
import React, {act} from 'react';
import {JSDOM} from 'jsdom';
import {renderToString} from 'react-dom/server';
import {App} from '../web/src/App';
import {createAnalytics, type AnalyticsRuntime} from '../web/src/analytics';
import {
  ASTRA_SPOTLIGHT_HEADING,
  ASTRA_SPOTLIGHT_ID,
  ASTRA_SPOTLIGHT_PAGE_DESCRIPTION,
  ASTRA_SPOTLIGHT_PAGE_TITLE,
  ASTRA_SPOTLIGHT_PATH,
  astraSpotlight,
  astraSpotlightBlocks,
  astraSpotlightItems,
  astraSpotlightPosters,
  astraSpotlightStill,
} from '../web/src/astraSpotlight';
import {
  ASTRA_RESEARCH_PROJECTS_HEADING,
  ASTRA_RESEARCH_PROJECTS_PAGE_DESCRIPTION,
  ASTRA_RESEARCH_PROJECTS_PAGE_TITLE,
  ASTRA_RESEARCH_PROJECTS_PATH,
  astraResearch,
  astraResearchDisplayRepos,
  astraResearchRepos,
  astraResearchReposByLikes,
} from '../web/src/astraResearchRepos';
import {FABLE_SPOTLIGHT_PATH, fableSpotlightItems} from '../web/src/fableSpotlight';
import {FABLE_RESEARCH_PROJECTS_PATH, fableResearchRepos} from '../web/src/fableResearchRepos';
import {
  allPaths,
  filterResources,
  filterUnifiedCases,
  homeMasonryCases,
  isListedTagFilter,
  pageMeta,
  projects,
  resources,
  routeForPath,
  unifiedCases,
  unifiedTagVocabulary,
  unifiedViewCount,
} from '../web/src/model';
import {pageSeoHead} from '../web/src/seo';

function read(path: string) {
  return readFileSync(new URL(`../${path}`, import.meta.url), 'utf8');
}

test('Astra spotlight keeps valid posts with bundled WebP posters and provenance SHA-256 hashes', () => {
  const items = astraSpotlightItems();
  assert.ok(items.length > 1500, `expected >1500 Astra items, got ${items.length}`);
  assert.equal(astraSpotlight.item_count, items.length);
  assert.equal(new Set(items.map(i => i.id)).size, items.length);
  assert.equal(astraSpotlightPosters.length, items.length);

  for (let i = 1; i < items.length; i++) {
    assert.ok(Date.parse(items[i - 1].created_at_utc) >= Date.parse(items[i].created_at_utc));
  }

  const provenance = JSON.parse(read('data/media-provenance.json')) as {
    astra_posters: {id: string; source_url: string; source_sha256: string; poster: string; poster_sha256: string}[];
  };
  const byId = new Map(provenance.astra_posters.map(r => [r.id, r]));
  assert.equal(byId.size, items.length);

  for (const item of items) {
    assert.equal(new URL(item.url).hostname, 'x.com', item.id);
    assert.equal(new URL(item.video_url).hostname, 'video.twimg.com', item.id);
    const rec = byId.get(item.id);
    assert.ok(rec, `missing provenance for ${item.id}`);
    assert.equal(new URL(rec.source_url).hostname, 'pbs.twimg.com', item.id);
    assert.equal(rec.poster, `/spotlight/gpt-6-3-astra/${item.id}.webp`);
    assert.equal(existsSync(new URL(`../web/public${rec.poster}`, import.meta.url)), true, rec.poster);
    assert.equal(astraSpotlightStill(item, p => `/${p}`), rec.poster);
  }

  // Spot-check SHA-256 hash matches on first 10 generated posters
  for (const rec of provenance.astra_posters.slice(0, 10)) {
    const bytes = readFileSync(new URL(`../web/public${rec.poster}`, import.meta.url));
    assert.equal(createHash('sha256').update(bytes).digest('hex'), rec.poster_sha256, rec.id);
  }

  // Ensure zero leakage into curated catalog / README / isolated archive
  assert.equal(resources.length, 313);
  assert.equal(projects.length, 54);
  assert.equal(fableSpotlightItems().length, 2812);
  const casesDoc = JSON.parse(read('data/cases.json')) as {items: {id: string; tier: string; origin: string}[]};
  const curatedText = JSON.stringify(casesDoc.items.filter(c => c.tier === 'curated'));
  const catalogText = `${curatedText}\n${['data/tools.json', 'data/evidence.json', 'data/projects.json', 'README.md', 'README.zh-CN.md'].map(read).join('\n')}`;
  for (const item of items.slice(0, 50)) {
    assert.equal(catalogText.includes(item.url), false, item.url);
    assert.equal(catalogText.includes(item.id), false, item.id);
  }
});

test('Astra cited GitHub repos stay scoped to gpt-6-3-astra without polluting Fable 122 repos', () => {
  assert.equal(fableResearchRepos.length, 122);
  assert.ok(astraResearchRepos.length >= 20, `expected >=20 Astra repos, got ${astraResearchRepos.length}`);
  assert.equal(astraResearch.unique_repo_count, astraResearchRepos.length);
  assert.equal(new Set(astraResearchRepos.map(r => r.repo.toLowerCase())).size, astraResearchRepos.length);
  const fableSlugs = new Set(fableResearchRepos.map(r => r.repo.toLowerCase()));
  for (const repo of astraResearchRepos) {
    assert.equal(fableSlugs.has(repo.repo.toLowerCase()), false, `overlap with Fable repo: ${repo.repo}`);
  }
  assert.equal(unifiedViewCount('repos'), fableResearchRepos.length + astraResearchRepos.length);
  assert.equal(unifiedViewCount('community'), fableSpotlightItems().length + astraSpotlightItems().length);
  assert.ok(astraResearchRepos.some(r => r.repo.toLowerCase() === 'gokayfem/portrait-matter'));
  assert.ok(astraResearchRepos.some(r => r.repo.toLowerCase() === 'shubhu121/kowloon-walled-city'));
  assert.equal(astraResearchReposByLikes().length, astraResearchDisplayRepos().length);
});

test('Astra spotlight and projects routes are public, SEO-canonical, and outside primary nav', () => {
  const path = `/${ASTRA_SPOTLIGHT_PATH}`;
  const projectsPath = `/${ASTRA_RESEARCH_PROJECTS_PATH}`;
  assert.deepEqual(routeForPath(path), {type: 'spotlight', id: ASTRA_SPOTLIGHT_ID});
  assert.deepEqual(routeForPath(`/awesome-code-video/${ASTRA_SPOTLIGHT_PATH}`, '/awesome-code-video/'), {type: 'spotlight', id: ASTRA_SPOTLIGHT_ID});
  assert.deepEqual(routeForPath(projectsPath), {type: 'spotlight-projects', id: ASTRA_SPOTLIGHT_ID});
  assert.deepEqual(routeForPath(`/awesome-code-video/${ASTRA_RESEARCH_PROJECTS_PATH}`, '/awesome-code-video/'), {type: 'spotlight-projects', id: ASTRA_SPOTLIGHT_ID});
  assert.equal(routeForPath('/spotlight/gpt-6-3-astra/extra/').type, 'notfound');
  assert.equal(routeForPath('/spotlight/gpt-6-3-astra/projects/extra/').type, 'notfound');

  const spotlightPaths = allPaths().filter(entry => entry.startsWith('spotlight/'));
  assert.deepEqual(spotlightPaths, [
    FABLE_SPOTLIGHT_PATH,
    FABLE_RESEARCH_PROJECTS_PATH,
    ASTRA_SPOTLIGHT_PATH,
    ASTRA_RESEARCH_PROJECTS_PATH,
  ]);

  assert.equal(pageMeta(routeForPath(path)).title, ASTRA_SPOTLIGHT_PAGE_TITLE);
  assert.equal(pageMeta(routeForPath(path)).description, ASTRA_SPOTLIGHT_PAGE_DESCRIPTION);
  assert.equal(pageMeta(routeForPath(projectsPath)).title, ASTRA_RESEARCH_PROJECTS_PAGE_TITLE);
  assert.equal(pageMeta(routeForPath(projectsPath)).description, ASTRA_RESEARCH_PROJECTS_PAGE_DESCRIPTION);

  const head = pageSeoHead(routeForPath(path), {site: new URL('https://awesomecodevideo.com'), base: '/', path: ASTRA_SPOTLIGHT_PATH, indexable: true});
  assert.match(head, /<link rel="canonical" href="https:\/\/awesomecodevideo\.com\/spotlight\/gpt-6-3-astra\/"/);
  assert.match(head, /GPT-6\.3 Astra/);
  const pHead = pageSeoHead(routeForPath(projectsPath), {site: new URL('https://awesomecodevideo.com'), base: '/', path: ASTRA_RESEARCH_PROJECTS_PATH, indexable: true});
  assert.match(pHead, /<link rel="canonical" href="https:\/\/awesomecodevideo\.com\/spotlight\/gpt-6-3-astra\/projects\/"/);

  const html = renderToString(React.createElement(App, {path}));
  assert.match(html, new RegExp(`<h1>${ASTRA_SPOTLIGHT_HEADING}</h1>`));
  assert.equal([...html.matchAll(/data-spotlight-id="/g)].length, astraSpotlightItems().length);
  const nav = html.slice(html.indexOf('id="site-navigation"'), html.indexOf('</nav>', html.indexOf('id="site-navigation"')));
  assert.doesNotMatch(nav, /spotlight\/gpt-6-3-astra/);

  const pHtml = renderToString(React.createElement(App, {path: projectsPath}));
  assert.match(pHtml, new RegExp(`<h1>${ASTRA_RESEARCH_PROJECTS_HEADING}</h1>`));
  assert.equal([...pHtml.matchAll(/data-research-repo="/g)].length, astraResearchRepos.length);
  assert.doesNotMatch(pHtml, /video\.twimg\.com|pbs\.twimg\.com/);
});

test('origin filter pills filter Library & homepage masonry wall and reject gpt-6-3-astra as tag', async () => {
  const astraFiltered = filterUnifiedCases({origin: 'gpt-6-3-astra'});
  const fableFiltered = filterUnifiedCases({origin: 'fable-5-2'});
  const catalogFiltered = filterUnifiedCases({origin: 'catalog'});
  assert.ok(astraFiltered.length > 1500);
  assert.equal(astraFiltered.every(c => c.origin === 'gpt-6-3-astra'), true);
  assert.equal(catalogFiltered.length + fableFiltered.length + astraFiltered.length, unifiedCases.length);
  assert.equal(homeMasonryCases('all', 'all', 'gpt-6-3-astra').length, astraFiltered.length);

  // Rejected as controlled tag value
  const offered = new Set(unifiedTagVocabulary.groups.flatMap(g => g.options.map(o => o.value)));
  assert.equal(offered.has('gpt-6-3-astra'), false);
  assert.equal(isListedTagFilter('stack', 'gpt-6-3-astra'), false);
  assert.equal(isListedTagFilter('genre', 'gpt-6-3-astra'), false);
  assert.deepEqual(filterResources({stack: 'gpt-6-3-astra'}).map(r => r.id), resources.map(r => r.id));

  // Analytics accepts origin=gpt-6-3-astra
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
  assert.equal(analytics.trackEvent('filter_resources', {filter_name: 'origin', filter_value: 'gpt-6-3-astra', result_count: astraFiltered.length}), true);

  // DOM interaction for Library origin filter pills
  const dom = new JSDOM('<!doctype html><html><body><div id="root"></div></body></html>', {url: 'https://awesomecodevideo.com/library/'});
  const values = {window: dom.window, document: dom.window.document, location: dom.window.location, history: dom.window.history, localStorage: dom.window.localStorage, navigator: dom.window.navigator, Element: dom.window.Element, HTMLElement: dom.window.HTMLElement, Node: dom.window.Node, IS_REACT_ACT_ENVIRONMENT: true};
  const prev = new Map(Object.keys(values).map(k => [k, Object.getOwnPropertyDescriptor(globalThis, k)]));
  for (const [k, v] of Object.entries(values)) Object.defineProperty(globalThis, k, {value: v, writable: true, configurable: true});
  const {createRoot} = await import('react-dom/client');
  const root = createRoot(dom.window.document.getElementById('root')!);
  try {
    await act(async () => { root.render(React.createElement(App, {path: '/library/'})); });
    const astraPill = dom.window.document.querySelector('[data-origin-filter="gpt-6-3-astra"]') as HTMLButtonElement;
    assert.ok(astraPill, 'GPT-6.3 Astra origin pill exists');
    await act(async () => { astraPill.click(); });
    assert.equal(astraPill.getAttribute('aria-pressed'), 'true');
    assert.match(dom.window.location.search, /origin=gpt-6-3-astra/);
    assert.equal(dom.window.document.querySelector('.results-toolbar b')?.textContent, astraFiltered.length.toLocaleString('en-US'));
    const fablePill = dom.window.document.querySelector('[data-origin-filter="fable-5-2"]') as HTMLButtonElement;
    await act(async () => { fablePill.click(); });
    assert.equal(fablePill.getAttribute('aria-pressed'), 'true');
    assert.match(dom.window.location.search, /origin=fable-5-2/);
    assert.equal(dom.window.document.querySelector('.results-toolbar b')?.textContent, fableFiltered.length.toLocaleString('en-US'));
  } finally {
    await act(async () => root.unmount());
    dom.window.close();
    for (const [k, d] of prev) {
      if (d) Object.defineProperty(globalThis, k, d);
      else Reflect.deleteProperty(globalThis, k);
    }
  }
});

test('clicking an Astra spotlight card opens its same-page modal', async () => {
  const first = astraSpotlightBlocks(astraSpotlightItems())[0].items[0];
  const dom = new JSDOM('<!doctype html><html><body><div id="root"></div></body></html>', {url: `https://awesomecodevideo.com/${ASTRA_SPOTLIGHT_PATH}`});
  const proto = dom.window.HTMLMediaElement.prototype as unknown as {play: () => Promise<void>; pause: () => void; load: () => void};
  proto.play = () => Promise.resolve();
  proto.pause = () => {};
  proto.load = () => {};
  const fakeFetch = async () => ({ok: true, status: 200, blob: async () => new Blob(['mp4'], {type: 'video/mp4'})} as Response);
  const origCreateObj = URL.createObjectURL;
  const origRevokeObj = URL.revokeObjectURL;
  URL.createObjectURL = () => 'blob:astra-modal-test';
  URL.revokeObjectURL = () => {};
  const values = {window: dom.window, document: dom.window.document, location: dom.window.location, history: dom.window.history, localStorage: dom.window.localStorage, navigator: dom.window.navigator, Element: dom.window.Element, HTMLElement: dom.window.HTMLElement, Node: dom.window.Node, fetch: fakeFetch, IS_REACT_ACT_ENVIRONMENT: true};
  const prev = new Map(Object.keys(values).map(k => [k, Object.getOwnPropertyDescriptor(globalThis, k)]));
  for (const [k, v] of Object.entries(values)) Object.defineProperty(globalThis, k, {value: v, writable: true, configurable: true});
  const {createRoot} = await import('react-dom/client');
  const root = createRoot(dom.window.document.getElementById('root')!);
  try {
    await act(async () => { root.render(React.createElement(App, {path: `/${ASTRA_SPOTLIGHT_PATH}`})); });
    const opener = dom.window.document.querySelector('.spotlight-index button.art-link')!;
    await act(async () => {
      opener.dispatchEvent(new dom.window.MouseEvent('click', {bubbles: true}));
      for (let i = 0; i < 6; i++) await new Promise(r => setTimeout(r, 0));
    });
    const dialog = dom.window.document.querySelector('[role="dialog"]')!;
    assert.ok(dialog);
    assert.equal(dialog.querySelector('img')?.getAttribute('src'), `/spotlight/gpt-6-3-astra/${first.id}.webp`);
    assert.equal(dialog.querySelector('video')?.getAttribute('poster'), `/spotlight/gpt-6-3-astra/${first.id}.webp`);
    assert.equal(dialog.querySelector('a')?.getAttribute('href'), first.url);
    await act(async () => { dom.window.dispatchEvent(new dom.window.KeyboardEvent('keydown', {key: 'Escape'})); });
    assert.equal(dom.window.document.querySelector('[role="dialog"]'), null);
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
