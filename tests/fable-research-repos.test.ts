import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import React from 'react';
import {renderToString} from 'react-dom/server';
import {App} from '../web/src/App';
import {FABLE_SPOTLIGHT_PATH, fableSpotlightItems} from '../web/src/fableSpotlight';
import {FABLE_RESEARCH_PROJECTS_PAGE_DESCRIPTION, FABLE_RESEARCH_PROJECTS_PAGE_TITLE, FABLE_RESEARCH_PROJECTS_PATH, curatedProjectFor, fableResearch, fableResearchRepos, researchAttribution, researchAttributionCounts, researchLicense, researchPostLinks, researchRepositoryLink, researchSubtreeLinks} from '../web/src/fableResearchRepos';
import {allPaths, kindCount, pageMeta, projects, resources, routeForPath} from '../web/src/model';
import {pageSeoHead} from '../web/src/seo';

function read(path: string) {
  return readFileSync(new URL(`../${path}`, import.meta.url), 'utf8');
}

function card(html: string, repo: string) {
  const needle = `data-research-repo="${repo}"`;
  const start = html.indexOf(needle);
  assert.ok(start >= 0, repo);
  return html.slice(start, html.indexOf('</article>', start));
}

test('research repos stay isolated from the curated catalog files', () => {
  assert.equal(fableResearch.unique_repo_count, 123);
  assert.equal(fableResearchRepos.length, 123);
  assert.equal(fableResearch.citing_post_count, 160);
  assert.equal(fableResearch.source_gallery_posts, 3207);
  assert.equal(fableResearch.ledger_updated_at_shanghai, '2026-12-03 02:06');
  assert.equal(fableResearch.exported_at_shanghai, '2026-12-03 16:21');
  assert.deepEqual(researchAttributionCounts(), {author_shared: 113, mixed: 5, mentioned_only: 5});
  assert.equal(new Set(fableResearchRepos.map(repo => repo.example_post)).size, 123);
  assert.equal(fableResearchRepos.reduce((sum, repo) => sum + repo.posts.length, 0), 160);
  const catalogFiles = ['data/resources.json', 'data/evidence.json', 'data/projects.json', 'README.md', 'README.zh-CN.md'];
  const catalogText = catalogFiles.map(file => read(file)).join('\n');
  assert.equal(catalogText.includes('fable-52-research-repos'), false);
  assert.equal(catalogText.includes('voyager-so/vork'), false);
  assert.equal(read('scripts/lib/catalog.mjs').includes('fable-52-research-repos.json'), true);
  assert.equal(read('scripts/check-readme.mjs').includes('fable-52-research-repos'), false);
  assert.equal(read('scripts/traceability.mjs').includes('fable-52-research-repos'), false);
  assert.equal(resources.length, 313);
  assert.equal(projects.length, 54);
  assert.equal(projects.some(project => project.github?.full_name?.toLowerCase() === 'voyager-so/vork'), false);
});

test('research route is public, trailing-slash, and outside primary navigation', () => {
  const path = `/${FABLE_RESEARCH_PROJECTS_PATH}`;
  assert.deepEqual(routeForPath(path), {type: 'spotlight-projects', id: 'fable-5-2'});
  assert.deepEqual(routeForPath(`/awesome-code-video/${FABLE_RESEARCH_PROJECTS_PATH}`, '/awesome-code-video/'), {type: 'spotlight-projects', id: 'fable-5-2'});
  assert.equal(routeForPath('/spotlight/fable-5-2/projects/extra/').type, 'notfound');
  assert.equal(routeForPath('/spotlight/fable-5-2/extra/').type, 'notfound');
  assert.deepEqual(routeForPath(`/${FABLE_SPOTLIGHT_PATH}`), {type: 'spotlight', id: 'fable-5-2'});
  const paths = allPaths();
  assert.deepEqual(paths.filter(entry => entry.startsWith('spotlight/')), [FABLE_SPOTLIGHT_PATH, FABLE_RESEARCH_PROJECTS_PATH]);
  const meta = pageMeta(routeForPath(path));
  assert.equal(meta.title, FABLE_RESEARCH_PROJECTS_PAGE_TITLE);
  assert.equal(meta.description, FABLE_RESEARCH_PROJECTS_PAGE_DESCRIPTION);
  assert.match(meta.description, /not yet in the curated main index/);
  assert.match(meta.description, /Licenses are mostly still unreviewed/);
  assert.match(meta.description, /not a local render test/);
  assert.doesNotMatch(meta.description, /confirmed|SPDX|passed the main-index/i);
  const head = pageSeoHead(routeForPath(path), {site: new URL('https://awesomecodevideo.com'), base: '/', path: FABLE_RESEARCH_PROJECTS_PATH, indexable: true});
  assert.match(head, /<link rel="canonical" href="https:\/\/awesomecodevideo\.com\/spotlight\/fable-5-2\/projects\/"/);
  assert.match(head, /Fable 5\.2 GitHub Projects/);
  assert.match(head, /Projects found in these posts/);
  assert.doesNotMatch(head, /VideoObject|SearchAction/);
  const html = renderToString(React.createElement(App, {path}));
  const nav = html.slice(html.indexOf('id="site-navigation"'), html.indexOf('</nav>', html.indexOf('id="site-navigation"')));
  assert.deepEqual([...nav.matchAll(/href="([^"]+)"/g)].map(match => match[1]), ['/library/', '/collections/', '/projects/', '/about/']);
  assert.doesNotMatch(nav, /spotlight\/fable-5-2/);
});

test('research page lists every repository without prompt text or curated-index claims', () => {
  const html = renderToString(React.createElement(App, {path: `/${FABLE_RESEARCH_PROJECTS_PATH}`}));
  assert.match(html, /<h1>Projects found in these posts<\/h1>/);
  assert.match(html, /GitHub projects shared or cited in public Fable 5\.2 posts\. Research findings from the official gallery; not yet in the curated main index\. Licenses are mostly still unreviewed\. This is not a local render test\./);
  assert.match(html, /113 author-shared, 5 mixed, 5 mentioned only/);
  assert.match(html, /Mentioned only means a post cited the repository\. It does not mean the repo author shared it\./);
  assert.match(html, /Ledger updated 2026-12-03 02:06 \(Asia\/Shanghai\)\. Exported 2026-12-03 16:21\./);
  assert.doesNotMatch(html, /prompt_status|link-only|repo_attribution|I spent some time exploring it/);
  assert.doesNotMatch(html, /SPDX|license confirmed|passed the main-index|已渲染实测|verified render/i);
  assert.doesNotMatch(html, /<video\b|data-spotlight-id=/);
  const cards = [...html.matchAll(/data-research-repo="([^"]+)"/g)].map(match => match[1]);
  assert.equal(cards.length, 123);
  assert.deepEqual(cards, fableResearchRepos.map(repo => repo.repo));
  for (const repo of fableResearchRepos) {
    const piece = card(html, repo.repo);
    const link = researchRepositoryLink(repo);
    assert.match(piece, new RegExp(`href="${link.href}"`));
    assert.match(piece, /target="_blank"/);
    assert.match(piece, /rel="noopener noreferrer"/);
    const posts = researchPostLinks(repo);
    assert.equal(posts[0]?.example, true);
    assert.match(piece, new RegExp(`href="${posts[0].url}"`));
    assert.match(piece, new RegExp(`Example post by @${posts[0].author}`));
    if (repo.post_count > 1) assert.match(piece, new RegExp(`Cited in ${repo.post_count} posts`));
    else assert.doesNotMatch(piece, /Cited in 1 post/);
    for (const subtree of researchSubtreeLinks(repo, link.href)) assert.match(piece, new RegExp(`href="${subtree}"`));
    const license = researchLicense(repo.license_status);
    const recorded = license.recorded.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    assert.match(piece, new RegExp(recorded));
    if (license.pending) {
      assert.match(piece, /<b>Unreviewed<\/b>/);
    } else {
      assert.match(piece, /<b>Recorded status<\/b>/);
      assert.match(piece, /not a completed license review and does not admit the repository to the curated index/);
      assert.doesNotMatch(piece, /<b>Unreviewed<\/b>/);
    }
    const curated = curatedProjectFor(repo, projects);
    if (curated) assert.match(piece, new RegExp(`href="/projects/${curated.id}/"[^>]*>Also in the curated catalog`));
    else assert.doesNotMatch(piece, /Also in the curated catalog/);
    if (repo.author_shared === 'mentioned_only') {
      assert.match(piece, /data-author-shared="mentioned_only"/);
      assert.match(piece, /Mentioned only/);
      assert.match(piece, /Not marked as shared by the repo author/);
      assert.doesNotMatch(piece, /Author shared/);
    }
  }
  const vork = card(html, 'voyager-so/vork');
  assert.match(vork, /href="https:\/\/github\.com\/voyager-so\/vork"/);
  assert.match(vork, /<b>Unreviewed<\/b>/);
  assert.doesNotMatch(vork, /Also in the curated catalog|Recorded status/);
  const fogon = fableResearchRepos.find(repo => repo.repo.includes('git.fogon.gg'));
  assert.ok(fogon);
  const fogonCard = card(html, fogon.repo);
  assert.match(fogonCard, /href="https:\/\/git\.fogon\.gg\/mormon\/weapons\.git"/);
  assert.match(fogonCard, /does not include a canonical github\.com address/);
  assert.doesNotMatch(fogonCard, /github\.com\/https/);
  const subtree = card(html, 'BubbleBrainBB/awesome-fable-5.2');
  assert.match(subtree, /href="https:\/\/github\.com\/BubbleBrainBB\/awesome-fable-5\.2"/);
  assert.match(subtree, /href="https:\/\/github\.com\/BubbleBrainBB\/awesome-fable-5\.2\/tree\/main\/mountain-hike"/);
  assert.match(subtree, /href="https:\/\/github\.com\/BubbleBrainBB\/awesome-fable-5\.2\/tree\/main\/cat-garden"/);
  assert.match(card(html, 'Leonxlnx/cinetic'), /href="\/projects\/cinetic\/"/);
  assert.match(card(html, 'nexu-io/openmotion'), /href="\/projects\/openmotion\/"/);
  assert.equal(researchAttribution(fableResearchRepos.find(repo => repo.author_shared === 'mentioned_only')!).kicker, 'Mentioned only');
});

test('spotlight and homepage keep the film list and the curated counts', () => {
  const home = renderToString(React.createElement(App, {path: '/'}));
  const signal = home.match(/<section\b[^>]*class="collection-signal"[^>]*>([\s\S]*?)<\/section>/)![1];
  assert.match(signal, /<b>313<\/b><span>curated resources<\/span>/);
  assert.match(signal, /<b>142<\/b><span>films &amp; scenes<\/span>/);
  assert.match(signal, /<b>79<\/b><span>shots &amp; presets<\/span>/);
  assert.match(signal, /<b>46<\/b><span>visual styles<\/span>/);
  assert.match(signal, /<b>54<\/b><span>source projects<\/span>/);
  assert.equal(kindCount('film', 'scene'), 142);
  assert.equal(kindCount('shot', 'preset'), 79);
  assert.equal(kindCount('style'), 46);
  const spotlightStart = home.indexOf('class="fable-spotlight"');
  const spotlightEnd = home.indexOf('id="featured"');
  const section = home.slice(spotlightStart, spotlightEnd);
  assert.match(section, new RegExp(`All ${fableSpotlightItems().length} posts`));
  assert.match(section, new RegExp(`href="/${FABLE_RESEARCH_PROJECTS_PATH}"`));
  assert.match(section, /123 projects found in these posts/);
  assert.equal([...section.matchAll(/data-spotlight-id="/g)].length, 24);
  assert.doesNotMatch(section, /data-research-repo=/);
  const nav = home.slice(home.indexOf('id="site-navigation"'), home.indexOf('</nav>', home.indexOf('id="site-navigation"')));
  assert.doesNotMatch(nav, /spotlight\/fable-5-2/);
  const films = renderToString(React.createElement(App, {path: `/${FABLE_SPOTLIGHT_PATH}`}));
  assert.equal([...films.matchAll(/data-spotlight-id="/g)].length, 3207);
  assert.match(films, /3207 public posts, newest first/);
  assert.match(films, new RegExp(`href="/${FABLE_RESEARCH_PROJECTS_PATH}"`));
  assert.match(films, /123 projects found in these posts/);
  assert.doesNotMatch(films, /data-research-repo=/);
  const index = renderToString(React.createElement(App, {path: '/projects/'}));
  assert.equal([...index.matchAll(/class="project-row"/g)].length, 54);
  assert.doesNotMatch(index, /data-research-repo=|voyager-so\/vork|fable-5-2\/projects/);
});
