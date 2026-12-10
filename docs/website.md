# Website development

The English-first site uses React, Vite, MiniSearch and build-time HTML rendering. It follows AIPOCH Network’s static catalog approach. Every page shares one look, a screening room for the catalog: neutral dark surfaces so the work supplies the colour, Space Grotesk for prose, JetBrains Mono for code and measurements, and `#FCD228` yellow reserved for the playhead: where you are, what is about to play, and the one primary action. The site has a single dark theme; there is no light variant or theme switch. It requires no API keys, database or live GitHub requests.

## Run locally

Use Node.js 24 or newer:

```sh
npm ci --ignore-scripts
npm run dev
```

For the complete static site:

```sh
npm run check:web
npm run preview
```

Preview runs at http://127.0.0.1:4173. The build writes `dist/`; do not commit generated files. `npm run check` validates the original catalog and README. CI runs both checks.

## Content and features

The project’s mission is to help more people discover and start making videos with AI and code. Its current offering is a curated resource collection: videos for inspiration, tools, open-source projects, shot recipes, visual styles and workflows, connected to original sources and reuse notes. The homepage, calls to action and search/share metadata emphasize finding and browsing resources. The About page and both READMEs connect that practical focus to the broader mission. Model names belong in background context and dedicated spotlights; creation takes place in the user’s own tools or AI workflow.

`data/cases.json`, `data/tools.json`, `data/projects.json`, and `data/evidence.json` power the static site (`web/src/cases.ts` and `web/src/model.ts`), while `data/media-provenance.json` and `data/isolated-archive.json` stay strictly server/script-only and are blocked from Vite client bundles. Routes cover the homepage, unified video-case library (`/library/`), dedicated tools, workflows & prompts hub (`/tools/`), projects, use-case collections, resource details (`/resources/<id>/`), saved resources (`/saved/`), Fable 5.2 spotlight (`/spotlight/fable-5-2/`, `/spotlight/fable-5-2/projects/`), and selection policy. Resource details expose upstream links, top-level code/resource licenses alongside preview licenses, clickable `stack` and `genre` tags, reuse guidance, bidirectional tool ↔ case links, copyable `generative_prompt` specifications (`prompt`, `suggestedModels`, `prompt_policy`), and review evidence. Bookmarks stay in this browser’s local storage.

Public pages exclude every isolated `freelancer-templates` record (`data/isolated-archive.json`), and the production build deletes their 688 posters from `dist/previews/` after Vite copies `web/public`. The curated public index is 313 resources (267 core cases + 46 supporting tools/workflows/prompts/lists), 54 source projects, and 6 collections. The homepage number row and the hero chart use these curated counts; README introductions use the 267 curated core set (104 film/scene, 6 map presets, 111 shots, 46 styles).

The `/library/` route opens by default on **All cases** (all **3,100** deduplicated public video cases from `data/cases.json`: **222** curated motion cases, **84** clean-room interactive/MP4 rebuilds, **122** unique primary open-source GitHub repos, **2,812** community showcases, and **45** curated still previews), sorted by **`Featured & diverse`** (interleaving curated templates, live rebuilds, and popular cited repos across distinct projects/authors first), with 36-card SSR and client progressive pagination (`Load 36 more cases`). Visitors can switch tabs (`All cases`, `Curated source`, `Live rebuilds`, `Open-source repos`, `Community feed`, `Still previews`), sort (`Featured & diverse`, `Newest first`, `Most popular`, `Grouped by source pack`, `Duration`, `Name A–Z`), and filter across all 3,100 cases by `Source origin`, `Frame aspect`, `Duration`, `Deliverable & reuse`, `Stack`, `Genre`, `Use case`, `Curated project`, and instant MiniSearch `q`. Curated cards route to `/resources/<id>/`, while rebuild, cited-repo, and community cards open an in-page modal with playback (`no-referrer` blob fetch for `video.twimg.com`, direct `<video>` for local MP4 rebuilds), interactive HTML launch links, honest repo license statuses (`License unreviewed`), and original post links (no raw prompt text published). The six use-case collections pin their curated starter IDs first and append matching core resources by `genre`, covering >85% of the public core catalog while keeping `/collections/<id>/` routes and `ItemList` structured data intact.

Every public route has rendered HTML, a unique title and description. Client-side hydration adds search, filters and local bookmarks. The preview server returns a real 404 for unknown routes. There is no application backend. Optional consent-controlled GA4 analytics is configured separately; see [Search and resource measurement](analytics.md). With analytics disabled, no analytics tag is loaded.

Where a reviewed preview exists, a card shows it: a bundled still frame from the upstream demo video, or the upstream image itself, labeled Upstream demo or Preview. A resource without a reviewed preview gets an original editorial title card labeled Editorial cover carrying the resource's own name; no two covers repeat. The title card is not a screenshot, footage, or a verified reproduction. On the homepage and on a resource's own page, Play loads and starts the upstream demo video; it begins muted with native controls so the viewer can unmute it. Main-catalog previews are still click-to-play. Fable Spotlight uses muted looping previews after a card enters the viewport. Animated images may move when loaded. A playing preview is not a local render test. Browse cards (library, use cases, projects, saved list) rest on stills and link to the resource; playback belongs to the homepage gallery and the resource detail page. Optional preview metadata hotlinks upstream files and pages; full video files are not copied into this repository; small frame captures are bundled as posters. A `generative_prompt` resource uses the same `video` or `thumb_link` preview and renders its `prompt` (labelled by `prompt_policy`), `suggestedModels`, optional `negativePrompt` / `aspectRatio` / `durationHint`, and a copy button on its detail page. Known upstream galleries are linked separately. The homepage runs in this order: a hero whose demo reel is drawn by code; the collection in numbers; a Fable 5.2 spotlight of public posts; a featured row of playable demos; the three kinds of starting point (films and scenes, shot recipes, visual styles) with live counts linking to the filtered library; the index, with video, animated-example, and other-resource tabs; use cases; and the selection standard. Cards for measured video files show the running time and frame size recorded in `data/preview-posters.json`; a preview whose URL no longer matches that record shows neither. Each category starts with 12 cards and adds up to 12 on “Load more”; switching categories preserves their expanded counts for this visit. Only the active category's visible cards are mounted. The card's “Source & license” disclosure retains its full preview explanation, attribution, upstream link, and source-review date.

`data/cases.json` (`origin: "fable-5-2"`) also powers the standalone `/spotlight/fable-5-2/` and `/spotlight/fable-5-2/projects/` views through `web/src/fableSpotlight.ts`, `web/src/fableResearchRepos.ts`, and `web/src/fablePromptRebuilds.ts`, preserving the 2,812-post gallery, the 122 unique deduplicated cited GitHub repositories, and the 84 clean-room local code rebuilds (`/spotlight/fable-5-2-rebuilds/`). Heavy poster SHA-256 checksums stay in `data/media-provenance.json` outside the client JS bundle; stills are stored in `web/public/spotlight/fable-5-2/` (regenerate with `python3 scripts/generate-fable-posters.py`). Chrome sends this site's Referer on a `<video>` element request even when the element asks for none, so external `video.twimg.com` streams are fetched with `referrerPolicy: "no-referrer"` and played from a Blob URL without copying third-party videos into the repository.

`web/src/styles.css` is the shared visual system for every page (`web/src/homepage.css` scopes homepage sections under `.home-site`). The homepage adopts the Fable 5.2 screening-room gallery grammar across the entire unified 3,100-case library without duplicating a standalone spotlight block: compact Hero (6-second Canvas code reel + inline quick search & popular filter tags) → slim clickable unified numbers ruler (`3,100` video cases, `267` curated source, `84` live rebuilds, `122` open-source repos, `46` tools & prompts) → sticky filter rail (`All`, `Curated`, `Live rebuilds`, `Open-source`, `Community`, `Stills & guides` + `All` / `16:9` / `9:16` / `1:1` aspect toggle) → true mixed-aspect-ratio staggered masonry video wall (`homeMasonryCases` + shortest-column append-stable `distributeMasonryColumns`, 24 cards per batch with `IntersectionObserver` infinite auto-load and manual fallback button, responsive 2–5 columns up to `1680px` wide, full-bleed `object-fit: cover` frames, up to 6 viewport-centered muted auto-looping videos supporting both `no-referrer-fetch` blob URLs and `direct` video URLs, opening `UnifiedCaseModal` on click) → streamlined dark bottom rail linking the 6 use-case collections, 5 live curated kind filters, `/tools/`, `/projects/`, and `/about/`. Standalone `/spotlight/fable-5-2/` and `/spotlight/fable-5-2/projects/` remain routable public pages.

The reel's Pause / Play button controls only the reel, independently of gallery videos. Dragging the timeline, or focusing it and pressing the arrow keys, holds the chosen frame; Play resumes from there. A reduced-motion preference starts it paused on the finished title and is observed while the page is open; the viewer can explicitly play it. Playback stops when the hero leaves the viewport or the browser tab is hidden, then resumes from the same frame. The reel advances at 30 frames per second and pixel density is capped at 2×. Both controls are disabled until the canvas is ready. The page heading and navigation remain ordinary static HTML.

Category tabs support Left/Right arrows, Home, and End. Existing category hashes select the corresponding tab on load. Switching categories stops playback and releases its media source; returning does not resume it automatically. Loading more moves focus and the viewport to the first new card. Without JavaScript, the initial video batch is available and the library link leads to the full server-rendered catalog.

## Preview media

The catalog field list is in [Catalog maintenance](catalog-maintenance.md#preview-media). `web/src/preview.ts` reads that same object. `poster` accepts an HTTPS image or a bundled `/previews/<resource-id>.webp` frame capture. It stays omitted when unknown. `source` is the evidence id plus the upstream URL and notes. No other keys are accepted.

| Record | Homepage gallery | Honest label |
| --- | --- | --- |
| Complete `video` | Rest on a poster image when one exists, otherwise an editorial placeholder. The poster also stays on the video element while loading. The file URL is assigned only after Play (click or Enter/Space), then playback starts muted, with native controls so it can be unmuted. Main-catalog videos do not autoplay; animated images can animate when loaded. Until Play, the element stays `preload="none"` and has no file URL. Only one demo plays at a time; starting another releases the previous file. | Upstream demo |
| Complete `embed` | Show its verified upstream thumbnail and link the upstream page. Do not iframe it. | Preview |
| Complete `thumb_link` | Show a bundled static cover with lazy loading; clicking it opens the upstream image or animated GIF. GIFs never use the video player. | Preview |
| Missing or invalid `preview` | Keep the editorial cover (mode C). Featured homepage resources still appear this way. | Editorial cover |

`resolvePreview`, `previewMode`, `previewPlayable`, `previewCaption`, `previewUrl`, and `previewPoster` choose that treatment. `coverStill` returns the still a browse card rests on: the bundled poster, or the upstream image itself. `homePreviewItems` collects complete previews and featured fallbacks. `homePreviewGroups` partitions them into videos (direct video files and verified YouTube embed URLs), animations (source images with multiple frames recorded in the image manifest), and other resources (static images, non-video pages, and editorial fallbacks). `homeGalleryItems` returns only the video group. Tab totals are derived from the current catalog, independently of the visible batch size. Only a complete `video` is playable. `redistributable: true` is accepted for video files and image previews when upstream terms allow it. Play buttons call `toggleGalleryPlayback` (homepage) or the resource page’s own playback state: the media URL is assigned only then, playback starts muted, native controls appear so the viewer can unmute, and starting another preview on the homepage pauses, resets, and releases the previous file. Enter and Space activate the same button; Tab leaves it. Images link to the upstream source; editorial covers without a reviewed preview are not links. Main-catalog videos do not autoplay; animated images can animate when loaded, and a playing preview is not a local render test. Fable Spotlight instead plays muted looping previews after a card enters the viewport.

## Production build

Production: https://awesomecodevideo.com, hosted on GitHub Pages. Every push to `main` runs `.github/workflows/deploy.yml`, validates the catalog and website, builds indexable HTML, and deploys `dist/`. DNS is managed in Cloudflare (DNS-only records pointing at GitHub Pages).

Reproduce the production build locally:

```sh
SITE_URL=https://awesomecodevideo.com SITE_INDEXING=true npm run build
```

Set `SITE_BASE=/your-subdirectory/` at build time when deploying beneath a path; also set it when running the preview server. `SITE_URL` must be the origin only. Deploy `dist/` to a static host with directory-index support and configure `404.html` as its error page. Do not configure an SPA fallback to the homepage.

Builds default to `noindex` and disallow crawling. Production builds add canonical URLs, a sitemap, robots rules, social sharing metadata, homepage WebSite structured data, detail breadcrumbs and collection ItemList data. Saved resources remain noindex and are omitted from the sitemap; crawling is allowed so search engines can read that directive. Review production URLs and indexability before publishing.

## Typography and licensing

Every page uses Space Grotesk Variable for prose and JetBrains Mono Variable for code, labels and measurements. Both are bundled locally through Fontsource; no Google Fonts requests are made. Both use the SIL Open Font License; copies are distributed in `/licenses/` in the built site. Upstream resources retain their own licenses; inclusion in this catalog does not grant reuse rights.

Deployment verifies public HTTPS with bounded retries. Configure the custom domain and HTTPS enforcement once using an authorized repository administrator; the Actions GITHUB_TOKEN cannot update these repository settings. Do not treat permission errors as certificate provisioning delays.

## Video frame posters

Run `python3 scripts/generate-preview-posters.py` with curl, ffprobe, and ffmpeg installed to extract MP4 posters. Source metadata and the byte ranges needed to decode each frame are cached under ignored `.cache/preview-videos/`; only WebP frames with a maximum dimension of 640 pixels ship in `web/public/previews/`. The default frame is at 35% of the duration. Review frames visually; use `--id RESOURCE --at SECONDS` to choose a better frame.

`data/media-provenance.json` (`video_posters`) and `data/isolated-archive.json` (`poster_provenance`) record each source URL, capture time, duration, source dimensions, downloaded source-byte-range hashes (or a complete-source SHA-256 when available), poster SHA-256, license, and attribution. Posters are upstream video stills, not locally rendered reproductions. They retain the source material's terms and do not alter its redistribution flag. Gallery image paths respect `SITE_BASE`; images load lazily and MP4 URLs remain unassigned until Play.

Resources isolated from public display keep their poster files in this repository. The production build copies `web/public` and then removes those isolated posters from `dist/previews`, so the deployed site does not serve them. The same build omits their detail pages, project page, search entries, sitemap URLs, and rows in `dist/data/catalog.json`. See [Catalog maintenance](catalog-maintenance.md#public-display-isolation).

## Image and page covers

`python3 scripts/generate-image-posters.py` (Pillow and curl required) bundles static stills for image/animation previews. `data/media-provenance.json` (`image_posters` and `page_posters`) records source hashes, frame selection, YouTube oEmbed pairings, and page covers. See [the preview audit](preview-audit.md) for scope and the removed incorrect pairing.
