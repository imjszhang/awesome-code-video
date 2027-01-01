import React,{useCallback,useEffect,useRef,useState} from 'react';
import {HeroMotion} from './HeroMotion';
import {PrivacyChoices} from './PrivacyChoices';
import {getAnalyticsConsent,subscribeAnalytics,trackEvent,type AnalyticsPlacement} from './analytics';
import {abandonGalleryPlayback,resetPreview,toggleGalleryPlayback,type GalleryPlaybackState} from './galleryPlayback';
import {GALLERY_BATCH_SIZE,GALLERY_CATEGORY_IDS,caseAspectRatio,createGalleryBrowseState,distributeMasonryColumns,loadMoreGalleryItems,masonryColumnCountForWidth,resolveGalleryHash,selectGalleryCategory,type GalleryCategory} from './galleryBrowsing';
import {astraSpotlight,astraSpotlightItems,astraSpotlightStill,ASTRA_SPOTLIGHT_HEADING,ASTRA_SPOTLIGHT_ID,ASTRA_SPOTLIGHT_PATH} from './astraSpotlight';
import {astraResearch,astraResearchCardLikes,astraResearchCategoryCounts,astraResearchClassification,astraResearchDisplayRepos,astraResearchExampleItem,astraResearchGalleryItem,astraResearchMatchesFilters,astraResearchReposByLikes,astraResearchTagCounts,ASTRA_RESEARCH_METRICS_NOTE,ASTRA_RESEARCH_PROJECTS_HEADING,ASTRA_RESEARCH_PROJECTS_PAGE_DESCRIPTION,ASTRA_RESEARCH_PROJECTS_PATH} from './astraResearchRepos';
import {fableSpotlight,fableSpotlightBlocks,fableSpotlightItems,spotlightDuration,spotlightExcerpt,spotlightFrame,spotlightStill,FABLE_SPOTLIGHT_HEADING,FABLE_SPOTLIGHT_PATH,type FableSpotlightItem} from './fableSpotlight';
import {curatedProjectFor,fableResearch,formatResearchCount,researchAttribution,researchAttributionCounts,researchCardMetrics,researchCategoryCounts,researchClassification,researchDisplayRepos,researchExampleItem,researchGalleryItem,researchLicense,researchMatchesFilters,researchPostLinks,researchReposByMetrics,researchRepositoryLink,researchSubtreeLinks,researchTagCounts,researchTagLabel,FABLE_RESEARCH_METRICS_NOTE,FABLE_RESEARCH_PROJECTS_HEADING,FABLE_RESEARCH_PROJECTS_PAGE_DESCRIPTION,FABLE_RESEARCH_PROJECTS_PATH,type FableResearchRepo} from './fableResearchRepos';
import {fablePromptRebuilds,fableRebuilds,formatRebuildFileSize,rebuildBasisLabel,rebuildByPostId,rebuildCategoryCounts,rebuildCategoryLabel,rebuildDuration,rebuildKindCounts,rebuildKindLabel,rebuildMatchesFilters,rebuildOriginalItem,rebuildTagCounts,rebuildTagLabel,type FablePromptRebuild} from './fablePromptRebuilds';
import {SpotlightLoopVideo,SpotlightModalVideo,useSpotlightPreviews} from './spotlightPreview';
import {resources,projects,evidence,repo,kindNames,kindGuides,kindGroups,isCore,isReference,hasMotionPreview,completenessFilters,matchesCompleteness,projectPackageFilter,tagFilterVocabulary,tagQueryValue,tagSelection,formatTagLabel,collections,projectFor,collectionsFor,palette,galleryLinks,filterResources,routeForPath,pageMeta,homeMasonryCases,previewSpecs,kindCount,durationBuckets,frameFilterOptions,reusabilityLevels,reusabilityLabel,libraryViews,libraryViewCount,LIBRARY_VIEW_IDS,SORT_OPTIONS,toolsForCase,casesForTool,licenseText,isConfirmedLicense,generativePromptDetails,unifiedCases,unifiedCaseById,unifiedLibraryTabs,unifiedViewCount,UNIFIED_VIEW_IDS,UNIFIED_SORT_OPTIONS,unifiedTagVocabulary,unifiedTagSelection,unifiedTagQueryValue,unifiedReuseOptions,filterUnifiedCases,formatCaseDuration,casePackKey,caseTierLabel,LIBRARY_PAGE_SIZE,type UnifiedCase,type UnifiedLibraryViewId,type LibraryViewId,type HomeMasonryFrame,type HomeMasonryOrigin,type TagFilterGroup,isYouTubePreview,resolvePreview,type Resource} from './model';

export type SiteMeasurement={trackEvent:typeof trackEvent;getAnalyticsConsent:typeof getAnalyticsConsent;subscribeAnalytics:typeof subscribeAnalytics};
const defaultMeasurement:SiteMeasurement={trackEvent,getAnalyticsConsent,subscribeAnalytics};

function Arrow(){return <span aria-hidden="true">↗</span>}
/** The code-brackets-and-play mark, drawn inline so the header needs no icon font. */
function BrandMark(){return <svg className="brand-mark" viewBox="0 0 64 64" aria-hidden="true" focusable="false"><rect width="64" height="64" rx="13" fill="#fcd228"/><path d="m23 19.5-10.5 12.5 10.5 12.5m18-25 10.5 12.5-10.5 12.5" fill="none" stroke="#111" strokeWidth="5" strokeLinecap="round" strokeLinejoin="round"/><path d="m28 23 12 9-12 9z" fill="#111"/></svg>}
function Visual({resource,hero=false}:{resource:Resource,hero?:boolean}){
 const theme=palette(resource);
 return <div className={`visual visual-${theme} ${hero?'visual-hero':''}`} aria-hidden="true">
  {theme==='paper'?<><div className="paper-sheet sheet-back"/><div className="paper-sheet sheet-front"><span>FIELD NOTES / 01</span><strong>{resource.id.includes('cut')?'CUT.\nLAYER.\nMOVE.':'Ideas,\nin motion.'}</strong><i>↗</i></div><div className="paper-stamp">MAKE IT<br/>YOUR OWN</div></>:
   theme==='map'?<><svg viewBox="0 0 400 240"><defs><pattern id={'grid-'+resource.id} width="25" height="25" patternUnits="userSpaceOnUse"><path d="M25 0H0V25" fill="none" stroke="currentColor" strokeOpacity=".13"/></pattern></defs><rect x="-400" width="1200" height="240" stroke="none" fill={`url(#grid-${resource.id})`}/><ellipse cx="200" cy="120" rx="100" ry="91"/><ellipse cx="200" cy="120" rx="50" ry="91"/><path d="M100 120h200M113 80h174M113 160h174M200 29v182"/><path className="route-path" d="M115 159Q165 38 270 81"/><circle cx="115" cy="159" r="5"/><circle cx="270" cy="81" r="6"/></svg><span className="coordinates">35.68° N → 139.69° E</span></>:
   theme==='pixel'?<><div className="pixel-stars">+ · + · + · +</div><div className="pixel-word">INSERT<br/><span>STORY_</span></div><div className="pixel-ground">▟▙ ▟▙ ▟▙ ▟▙ ▟▙ ▟▙ ▟▙</div><span className="pixel-label">PRESS PLAY TO BEGIN</span></>:
   theme==='chart'?<><span className="chart-label">A STORY IN NUMBERS</span><div className="chart-bars">{[30,52,43,74,90].map((h,i)=><i key={i} style={{height:h+'%'}}/> )}</div><span className="chart-caption">01 — 02 — 03 — 04 — 05</span></>:
   theme==='dark'?<><div className="wire-box"><div/><div/><div/></div><span className="dark-label">BUILD / FRAME / RENDER</span></>:
   <><div className="type-orbit"/><span className="type-kind">{kindNames[resource.kind]}</span><div className="type-word" data-fit={resource.name.length<=8?'short':resource.name.length<=14?'medium':resource.name.length<=22?'long':'longest'}>{resource.name}</div><span className="type-star">✳</span></>}
 </div>;
}
function External({href,children,className='',primaryResource}:{href:string,children:React.ReactNode,className?:string,primaryResource?:string}){return <a href={href} className={className} target="_blank" rel="noopener noreferrer" data-primary-resource={primaryResource}>{children}<Arrow/></a>}
function resourceParams(resource:Resource){return {resource_id:resource.id,resource_kind:resource.kind,project_id:resource.project_id};}

// Only the explicit resource CTA denotes reuse intent; other links remain diagnostic.
export function navigationAction(href:string,origin:string,base='/',resourceId?:string,primaryResourceId?:string){
 let target:URL;try{target=new URL(href,origin);}catch{return null;}
 if(!['http:','https:'].includes(target.protocol))return null;
 const resource=resources.find(r=>r.id===(primaryResourceId||resourceId));
 if(primaryResourceId&&resource&&target.href===new URL(resource.url).href)return {event:'open_resource' as const,resource,destination_domain:target.hostname};
 if(target.origin===origin){
  const destination=routeForPath(target.pathname,base);
  return destination.type==='resource'&&resource&&destination.id===resource.id?{event:'select_resource' as const,resource}:null;
 }
 if(target.href===`${repo}/issues/new/choose`)return {event:'suggest_resource_click' as const,destination_domain:target.hostname};
 return {event:'outbound_click' as const,resource,destination_domain:target.hostname};
}

type PreviewPlaybackProps={activeId:string|null,playing:boolean,onToggle:(id:string)=>void,onPlayback:(id:string,playing:boolean)=>void,onVideo:(id:string,node:HTMLVideoElement|null,url?:string|null)=>void};
function upstreamLabel(resource:Resource){
 const preview=resolvePreview(resource);
 return preview.playable&&preview.url?'Upstream file':isYouTubePreview(resource)?'Watch on YouTube':preview.mode==='thumb_link'?'Upstream image':'Upstream page';
}
/**
 * The picture for a resource: a playable upstream demo, a linked upstream image or page, or the editorial cover.
 * Shared by the homepage gallery and the resource page so both follow the same playback and labelling rules.
 */
function PreviewFrame({resource,href,activeId,playing,onToggle,onPlayback,onVideo,measurement=defaultMeasurement,placement,fallbackHref,hero=false,editorialCaption}:PreviewPlaybackProps&{resource:Resource,href:(path?:string)=>string,measurement?:SiteMeasurement,placement:AnalyticsPlacement,fallbackHref?:string,hero?:boolean,editorialCaption?:string}){
 const {trackEvent}=measurement;
 const preview=resolvePreview(resource);
 const poster=preview.poster?.startsWith('/previews/')?href(preview.poster.slice(1)):preview.poster;
 const still=poster||preview.url;
 const canPlay=Boolean(preview.playable&&preview.url);
 // Scope the playback session by placement so Featured and the browse gallery can
 // host the same resource without sharing one <video> registry key.
 const playbackId=`${placement}:${resource.id}`;
 const previewDomId=`preview-${placement}-${resource.id.replaceAll('-','_')}`;
 const armed=canPlay&&activeId===playbackId;
 const showPause=armed&&playing;
 const previewStarted=useRef(false);
 useEffect(()=>{if(!armed)previewStarted.current=false;},[armed]);
 function previewPlaying(){onPlayback(playbackId,true);if(armed&&!previewStarted.current){previewStarted.current=true;trackEvent('preview_start',{...resourceParams(resource),placement});}}
 function previewEnded(){onPlayback(playbackId,false);if(previewStarted.current){trackEvent('preview_complete',{...resourceParams(resource),placement});previewStarted.current=false;}}
 const bind=useCallback((node:HTMLVideoElement|null)=>{onVideo(playbackId,node,preview.url);},[onVideo,playbackId,preview.url]);
 const media=canPlay?<>
  <button type="button" className={`preview-play${armed?' is-armed':''}`} aria-pressed={showPause} aria-controls={previewDomId} aria-label={`${showPause?'Pause':'Play'} upstream demo: ${resource.name}`} onClick={()=>onToggle(playbackId)}><span aria-hidden="true">{showPause?'Pause':'Play'}</span></button>
  {poster?<img className="preview-media preview-poster" src={poster} alt="" loading="lazy" decoding="async"/>:<Visual resource={resource} hero={hero}/>}
  <video id={previewDomId} ref={bind} className={`preview-media preview-player${armed?' is-armed':''}`} preload="none" poster={poster||undefined} playsInline referrerPolicy="no-referrer" tabIndex={armed?undefined:-1} controls={armed||undefined} aria-hidden={armed?undefined:true} onPlay={()=>onPlayback(playbackId,true)} onPlaying={previewPlaying} onEnded={previewEnded} onEmptied={()=>{previewStarted.current=false;}} onPause={()=>onPlayback(playbackId,false)}/>
 </>:!preview.degraded&&preview.mode==='thumb_link'&&still?<img className="preview-media preview-poster" src={still} alt="" loading="lazy" decoding="async"/>:!preview.degraded&&preview.mode==='embed'&&poster?<img className="preview-media preview-poster" src={poster} alt="" loading="lazy" decoding="async"/>:!preview.degraded&&preview.mode==='embed'?<div className="preview-embed"><span>UPSTREAM PAGE</span><b>Open the source page.</b></div>:<Visual resource={resource} hero={hero}/>;
 const target=preview.url||fallbackHref;
 const frame=canPlay||!target?<div className="art-link">{media}</div>:<a className="art-link" href={target} target={preview.url?'_blank':undefined} rel={preview.url?'noopener noreferrer':undefined} aria-label={`Open ${preview.mode==='embed'?'source page':'upstream preview'}: ${resource.name}`}>{media}</a>;
 return <div className="art-frame">{frame}<span className="art-caption">{preview.degraded&&editorialCaption?editorialCaption:preview.caption}</span></div>;
}


export function GalleryCard({resource,href,saved,onSave,activeId,playing,onToggle,onPlayback,onVideo,measurement=defaultMeasurement,placement='home_gallery'}:PreviewPlaybackProps&{resource:Resource,href:(path?:string)=>string,saved:boolean,onSave:(id:string)=>void,measurement?:SiteMeasurement,placement?:AnalyticsPlacement}){
 const preview=resolvePreview(resource);
 return <article className="resource-card gallery-card" data-resource-id={resource.id}>
  <PreviewFrame resource={resource} href={href} activeId={activeId} playing={playing} onToggle={onToggle} onPlayback={onPlayback} onVideo={onVideo} measurement={measurement} placement={placement} fallbackHref={href(`resources/${resource.id}/`)}/>
  <div className="card-body">
   <div className="card-kicker">
    <KindMeta resource={resource}/>
    <button className={`save-button ${saved?'is-saved':''}`} aria-label={`${saved?'Unsave':'Save'} ${resource.name}`} aria-pressed={saved} onClick={()=>onSave(resource.id)}>{saved?'★':'☆'}</button>
   </div>
   <h3><a href={href(`resources/${resource.id}/`)}>{resource.name}<Arrow/></a></h3>
   <p className="card-description">{resource.description}</p>
   <details className="preview-details">
    <summary className="preview-summary">
     <span className="card-project">{projectFor(resource).name}</span>
     <span className="preview-details-label">Source &amp; license <span aria-hidden="true">+</span></span>
    </summary>
    <div className="preview-details-content">
     <p className="preview-note">{preview.detail}{preview.degraded?null:<> {preview.license}. {preview.attribution}</>}</p>
     {!preview.degraded&&preview.url?<External href={preview.url} className="preview-source">{upstreamLabel(resource)}</External>:null}
     <p className="preview-review">Source reviewed · {resource.review.reviewed_at}</p>
    </div>
   </details>
  </div>
 </article>;
}
type HomePlaybackControls={
 playback:GalleryPlaybackState;
 onVideo:(id:string,node:HTMLVideoElement|null,url?:string|null)=>void;
 onPlayback:(id:string,playing:boolean)=>void;
 toggle:(id:string)=>void;
 resetPlayback:()=>void;
};

function useHomePlayback():HomePlaybackControls{
 const videos=useRef(new Map<string,HTMLVideoElement>());
 const sources=useRef(new Map<string,string>());
 const [playback,setPlayback]=useState<GalleryPlaybackState>({activeId:null,playing:false});
 const playbackRef=useRef(playback);
 const playRequest=useRef(0);
 const onVideo=useCallback((id:string,node:HTMLVideoElement|null,url?:string|null)=>{
  if(node){videos.current.set(id,node);if(url)sources.current.set(id,url);}
  else{
   const previous=videos.current.get(id);
   if(previous)resetPreview(previous);
   videos.current.delete(id);
   sources.current.delete(id);
  }
 },[]);
 const onPlayback=useCallback((id:string,isPlaying:boolean)=>{
  if(playbackRef.current.activeId!==id)return;
  const next={activeId:id,playing:isPlaying};
  playbackRef.current=next;
  setPlayback(next);
 },[]);
 const toggle=useCallback((id:string)=>{
  const request=++playRequest.current;
  const result=toggleGalleryPlayback(playbackRef.current,id,videos.current,sources.current);
  playbackRef.current=result.state;
  setPlayback(result.state);
  void result.play?.catch(()=>{
   if(request!==playRequest.current)return;
   const next=abandonGalleryPlayback(playbackRef.current,id);
   playbackRef.current=next;
   setPlayback(next);
   const video=videos.current.get(id);
   if(video&&next.activeId!==id)resetPreview(video);
  });
 },[]);
 const resetPlayback=useCallback(()=>{
  ++playRequest.current;
  const previousId=playbackRef.current.activeId;
  const idle={activeId:null,playing:false};
  playbackRef.current=idle;
  setPlayback(idle);
  if(previousId){const previous=videos.current.get(previousId);if(previous)resetPreview(previous);}
 },[]);
 return {playback,onVideo,onPlayback,toggle,resetPlayback};
}

function SpotlightModal({item,href,onClose,stillUrl,showRebuild=true}:{item:FableSpotlightItem,href:(path?:string)=>string,onClose:()=>void,stillUrl?:string,showRebuild?:boolean}){
 const frame=spotlightFrame(item);
 const still=stillUrl??(spotlightStill(item,href)||'');
 const rebuild=showRebuild?rebuildByPostId(item.id):null;
 const closeButton=useRef<HTMLButtonElement>(null);
 useEffect(()=>{
  function onKey(event:KeyboardEvent){if(event.key==='Escape')onClose();}
  window.addEventListener('keydown',onKey);
  closeButton.current?.focus();
  return()=>window.removeEventListener('keydown',onKey);
 },[onClose]);
 return <div className="spotlight-modal" onClick={onClose}>
  <div className="spotlight-modal-dialog" role="dialog" aria-modal="true" aria-labelledby="spotlight-modal-title" data-frame={frame} onClick={event=>event.stopPropagation()}>
   <button ref={closeButton} type="button" className="spotlight-modal-close" aria-label="Close" onClick={onClose}>Close</button>
   <div className="spotlight-modal-stage">
    {still?<img className="preview-media preview-poster" src={still} alt=""/>:null}
    {item.video_url?<SpotlightModalVideo url={item.video_url} poster={still}/>:null}
   </div>
   <div className="spotlight-modal-copy">
    <p className="card-kicker">{`@${item.author}`}</p>
    <h2 id="spotlight-modal-title">{item.author_name}</h2>
    <p><time dateTime={item.created_at_utc}>{item.created_at_shanghai}</time></p>
    <p className="spotlight-modal-text">{item.text}</p>
    <div className="spotlight-modal-actions">
     <a href={item.url} target="_blank" rel="noopener noreferrer">Original post<Arrow/></a>
     {rebuild?<a href={href(`${FABLE_RESEARCH_PROJECTS_PATH}#rebuild-${item.id}`)}>{`View local rebuild (${rebuildKindLabel(rebuild.kind)})`}<Arrow/></a>:null}
     {rebuild&&rebuild.kind!=='mp4'?<a href={href(rebuild.entry_url.slice(1))} target="_blank" rel="noopener noreferrer">Launch local rebuild<Arrow/></a>:null}
    </div>
   </div>
  </div>
 </div>;
}

function RebuildVideoModal({item,href,onClose,onCompareOriginal}:{item:FablePromptRebuild,href:(path?:string)=>string,onClose:()=>void,onCompareOriginal:(()=>void)|null}){
 const poster=href(item.poster.slice(1));
 const entry=href(item.entry_url.slice(1));
 const source=item.source_url?href(item.source_url.slice(1)):null;
 const closeButton=useRef<HTMLButtonElement>(null);
 useEffect(()=>{
  function onKey(event:KeyboardEvent){if(event.key==='Escape')onClose();}
  window.addEventListener('keydown',onKey);
  closeButton.current?.focus();
  return()=>window.removeEventListener('keydown',onKey);
 },[onClose]);
 return <div className="spotlight-modal" onClick={onClose}>
  <div className="spotlight-modal-dialog" role="dialog" aria-modal="true" aria-labelledby="rebuild-modal-title" data-frame={item.frame} onClick={event=>event.stopPropagation()}>
   <button ref={closeButton} type="button" className="spotlight-modal-close" aria-label="Close" onClick={onClose}>Close</button>
   <div className="spotlight-modal-stage">
    <img className="preview-media preview-poster" src={poster} alt=""/>
    <SpotlightModalVideo url={entry} poster={poster}/>
   </div>
   <div className="spotlight-modal-copy">
    <p className="card-kicker">{`Local rebuild · ${rebuildKindLabel(item.kind)} · ${rebuildBasisLabel(item.basis)}`}</p>
    <h2 id="rebuild-modal-title">{item.title}</h2>
    <p className="rebuild-description">{item.summary}</p>
    <div className="spotlight-modal-actions">
     {source?<a href={source} target="_blank" rel="noopener noreferrer">{`Source script (${item.source_files[0]||'code'})`}<Arrow/></a>:null}
     {onCompareOriginal?<button type="button" className="rebuild-action-button" onClick={onCompareOriginal}>Compare original post</button>:null}
     <a href={item.post_url} target="_blank" rel="noopener noreferrer">{`Original post by @${item.author}`}<Arrow/></a>
    </div>
   </div>
  </div>
 </div>;
}

function SpotlightCard({item,href,onOpen,active,bind,onFail,stillUrl}:{item:FableSpotlightItem,href:(path?:string)=>string,onOpen:()=>void,active:boolean,bind:(id:string,node:HTMLElement|null)=>void,onFail:(id:string)=>void,stillUrl?:string}){
 const still=stillUrl??(spotlightStill(item,href)||'');
 const clock=spotlightDuration(item.duration_ms);
 const excerpt=spotlightExcerpt(item.text);
 const root=useCallback((node:HTMLElement|null)=>bind(item.id,node),[bind,item.id]);
 return <article ref={root} className="spotlight-card" data-spotlight-id={item.id} data-frame={spotlightFrame(item)}>
  <div className="art-frame">
   <button type="button" className="art-link" aria-label={`Open preview by ${item.author_name}`} onClick={onOpen}>
    {still?<img className="preview-media preview-poster" src={still} alt="" loading="lazy" decoding="async"/>:null}
    {active&&item.video_url?<SpotlightLoopVideo url={item.video_url} poster={still} onFail={()=>onFail(item.id)}/>:null}
   </button>
   <a className="art-caption" href={item.url} target="_blank" rel="noopener noreferrer">Original post</a>
  </div>
  <div className="card-body">
   <p className="card-kicker"><span className="card-meta"><span>{`@${item.author}`}</span>{clock?<span className="card-spec">{clock}</span>:null}</span></p>
   <h3><button type="button" className="spotlight-open" onClick={onOpen}>{item.author_name}<Arrow/></button></h3>
   {excerpt?<p>{excerpt}</p>:null}
  </div>
 </article>;
}

function SpotlightFrames({items,href,heading,stillFor,showRebuild=true}:{items:FableSpotlightItem[],href:(path?:string)=>string,heading:'h2'|'h3',stillFor?:(item:FableSpotlightItem)=>string,showRebuild?:boolean}){
 const Title=heading;
 const [openId,setOpenId]=useState<string|null>(null);
 const close=useCallback(()=>setOpenId(null),[]);
 const open=items.find(item=>item.id===openId)??null;
 const previews=useSpotlightPreviews(open===null);
 return <>
  {fableSpotlightBlocks(items).map(block=><section key={block.frame} className="fable-frame" data-frame={block.frame} aria-labelledby={`fable-${heading}-${block.frame}`}>
   <Title id={`fable-${heading}-${block.frame}`} className="fable-frame-title">{block.label}</Title>
   <div className="fable-spotlight-grid">
    {block.items.map(item=><SpotlightCard key={item.id} item={item} href={href} stillUrl={stillFor?.(item)} active={open===null&&previews.active.has(item.id)} bind={previews.bind} onFail={previews.block} onOpen={()=>setOpenId(item.id)}/>)}
   </div>
  </section>)}
  {open?<SpotlightModal item={open} href={href} stillUrl={stillFor?.(open)} showRebuild={showRebuild} onClose={close}/>:null}
 </>;
}

function FableSpotlightPage({href}:{href:(path?:string)=>string}){
 const items=fableSpotlightItems();
 return <>
  <nav className="breadcrumbs" aria-label="Breadcrumb"><a href={href()}>Home</a><span>/</span><span>{FABLE_SPOTLIGHT_HEADING}</span></nav>
  <Intro label={fableSpotlight.eyebrow} title={FABLE_SPOTLIGHT_HEADING} text={fableSpotlight.description}/>
  <div className="page-actions">
   <a href={href(FABLE_RESEARCH_PROJECTS_PATH)}>{`${researchDisplayRepos().length} projects found in these posts `}<Arrow/></a>
   <a href={href(`${FABLE_RESEARCH_PROJECTS_PATH}#rebuilds`)}>{`${fableRebuilds.length} prompt rebuilds `}<Arrow/></a>
  </div>
  <section className="spotlight-index" aria-label={FABLE_SPOTLIGHT_HEADING}>
   <p className="spotlight-count">{`${items.length} public posts, newest first`}</p>
   <SpotlightFrames items={items} href={href} heading="h2"/>
  </section>
 </>;
}

function AstraSpotlightPage({href}:{href:(path?:string)=>string}){
 const items=astraSpotlightItems();
 const stillFor=useCallback((item:FableSpotlightItem)=>astraSpotlightStill(item,href)||'',[href]);
 return <>
  <nav className="breadcrumbs" aria-label="Breadcrumb"><a href={href()}>Home</a><span>/</span><span>{ASTRA_SPOTLIGHT_HEADING}</span></nav>
  <Intro label={astraSpotlight.eyebrow} title={ASTRA_SPOTLIGHT_HEADING} text={astraSpotlight.description}/>
  <div className="page-actions">
   <a href={href(ASTRA_RESEARCH_PROJECTS_PATH)}>{`${astraResearchDisplayRepos().length} projects found in these posts `}<Arrow/></a>
  </div>
  <section className="spotlight-index" aria-label={ASTRA_SPOTLIGHT_HEADING}>
   <p className="spotlight-count">{`${items.length} public posts, newest first`}</p>
   <SpotlightFrames items={items} href={href} heading="h2" stillFor={stillFor} showRebuild={false}/>
  </section>
 </>;
}

function AstraResearchRepoCard({repo,href,active,bind,onFail,onOpen}:{repo:FableResearchRepo,href:(path?:string)=>string,active:boolean,bind:(id:string,node:HTMLElement|null)=>void,onFail:(id:string)=>void,onOpen:()=>void}){
 const item=astraResearchExampleItem(repo);
 const link=researchRepositoryLink(repo);
 const attribution=researchAttribution(repo);
 const license=researchLicense(repo.license_status);
 const posts=researchPostLinks(repo);
 const subtrees=researchSubtreeLinks(repo,link.href);
 const curated=curatedProjectFor(repo,projects);
 const likes=astraResearchCardLikes(repo);
 const classification=astraResearchClassification(repo);
 const still=item?astraSpotlightStill(item,href)||'':'';
 const frame=item?spotlightFrame(item):'landscape';
 const root=useCallback((node:HTMLElement|null)=>{if(item)bind(item.id,node);},[bind,item]);
 return <article ref={root} className="research-repo" data-research-repo={repo.repo} data-example-post={repo.example_post} data-author-shared={repo.author_shared} data-category={classification.category} data-spotlight-id={item?.id} data-frame={frame}>
  <div className="research-repo-layout">
   <div className="research-media" data-frame={frame}>
    <div className="art-frame">
     <button type="button" className="art-link" aria-label={`Open preview of ${repo.repo}`} onClick={onOpen} disabled={!item}>
      {still?<img className="preview-media preview-poster" src={still} alt="" loading="lazy" decoding="async"/>:null}
      {active&&item?.video_url?<SpotlightLoopVideo url={item.video_url} poster={still} onFail={()=>onFail(item.id)}/>:null}
     </button>
    </div>
   </div>
   <div className="research-copy">
    <p className="research-kicker">{attribution.kicker}</p>
    {classification.category_label?<p className="research-category">{classification.category_label}</p>:null}
    {classification.tags.length>0?<ul className="research-tags">{classification.tags.map(tag=><li key={tag} data-tag={tag}>{researchTagLabel(tag)}</li>)}</ul>:null}
    <h2><External href={link.href}>{link.label}</External></h2>
    <p className="research-metrics"><span>{`${formatResearchCount(likes)} likes`}</span></p>
    <p className="research-attribution">{attribution.detail}</p>
    <div className="research-posts">
     {repo.post_count>1?<p className="research-count">{`Cited in ${repo.post_count} posts`}</p>:null}
     <div className="research-links">
      {posts.map(post=><External key={post.url} href={post.url}>{post.example?`Example post by @${post.author}`:`Post by @${post.author}`}</External>)}
     </div>
    </div>
    {subtrees.length>0&&<div className="research-subtree"><p>Path cited in a post</p><div className="research-links">{subtrees.map(url=>{let label=url;try{const parsed=new URL(url);label=parsed.pathname.replace(/^\//,'');}catch{/* Keep the URL. */}return <External key={url} href={url}>{label}</External>;})}</div></div>}
    <p className="research-license">{license.pending?<><b>Unreviewed</b><span>{license.recorded}</span></>:<><b>Recorded status</b><span>{`${license.recorded}. This recorded note is not a completed license review and does not admit the repository to the curated index.`}</span></>}</p>
    {curated?<p className="research-curated"><a href={href(`projects/${curated.id}/`)}>Also in the curated catalog</a></p>:null}
   </div>
  </div>
 </article>;
}

function AstraResearchProjectsPage({href}:{href:(path?:string)=>string}){
 const display=astraResearchDisplayRepos();
 const counts=researchAttributionCounts(display);
 const citingPosts=new Set(display.flatMap(repo=>repo.posts.map(post=>post.id))).size;
 const [category,setCategory]=useState('');
 const [tags,setTags]=useState<string[]>([]);
 const [openId,setOpenId]=useState<string|null>(null);
 const closeOriginal=useCallback(()=>setOpenId(null),[]);
 const previews=useSpotlightPreviews(openId===null);
 const open=openId?astraResearchGalleryItem(openId):null;
 const tagOptions=astraResearchTagCounts(category,display);
 const visible=astraResearchReposByLikes(display.filter(repo=>astraResearchMatchesFilters(repo,category,tags)));
 function chooseCategory(next:string){
  setCategory(next);
  setTags(current=>current.filter(tag=>astraResearchTagCounts(next,display).some(option=>option.slug===tag)));
 }
 function toggleTag(slug:string){
  setTags(current=>current.includes(slug)?current.filter(tag=>tag!==slug):[...current,slug]);
 }
 return <>
  <nav className="breadcrumbs" aria-label="Breadcrumb"><a href={href()}>Home</a><span>/</span><a href={href(ASTRA_SPOTLIGHT_PATH)}>{ASTRA_SPOTLIGHT_HEADING}</a><span>/</span><span>{ASTRA_RESEARCH_PROJECTS_HEADING}</span></nav>
  <Intro label="GPT-6.3 Astra research" title={ASTRA_RESEARCH_PROJECTS_HEADING} text={ASTRA_RESEARCH_PROJECTS_PAGE_DESCRIPTION}/>
  <section className="research-repos" aria-label={ASTRA_RESEARCH_PROJECTS_HEADING}>
   <div className="research-summary">
    <p>{`${display.length} unique repositories cited across ${citingPosts} posts in the ${astraResearch.source_gallery_posts}-post gallery. This list is not the curated source-project index.`}</p>
    <p>{`${counts.author_shared} author-shared, ${counts.mixed} mixed, ${counts.mentioned_only} mentioned only. Mentioned only means a post cited the repository. It does not mean the repo author shared it.`}</p>
    <p>{`Ledger updated ${astraResearch.ledger_updated_at_shanghai}. Exported ${astraResearch.exported_at_shanghai}.`}</p>
    <p>{ASTRA_RESEARCH_METRICS_NOTE}</p>
   </div>
   <div className="research-filters">
    <div className="research-filter" role="group" aria-label="Category">
     <p>Category</p>
     <div className="research-filter-row">
      <button type="button" data-research-category="" aria-pressed={category===''} onClick={()=>chooseCategory('')}>All <span>{display.length}</span></button>
      {astraResearchCategoryCounts(display).map(item=><button key={item.slug} type="button" data-research-category={item.slug} aria-pressed={category===item.slug} onClick={()=>chooseCategory(item.slug)}>{item.label} <span>{item.count}</span></button>)}
     </div>
    </div>
    {tagOptions.length>0?<div className="research-filter" role="group" aria-label="Tags">
     <p>Tags</p>
     <p className="research-filter-note">Selected tags all have to match.</p>
     <div className="research-filter-row">
      {tagOptions.map(item=><button key={item.slug} type="button" data-research-tag={item.slug} aria-pressed={tags.includes(item.slug)} onClick={()=>toggleTag(item.slug)}>{item.label} <span>{item.count}</span></button>)}
     </div>
    </div>:null}
   </div>
   <div className="research-repo-list">
    {visible.map(repo=>{
     const item=astraResearchExampleItem(repo);
     return <AstraResearchRepoCard key={repo.repo} repo={repo} href={href} active={item!=null&&openId===null&&previews.active.has(item.id)} bind={previews.bind} onFail={previews.block} onOpen={()=>{if(item)setOpenId(item.id);}}/>;
    })}
   </div>
  </section>
  {open?<SpotlightModal item={open} href={href} stillUrl={astraSpotlightStill(open,href)||''} showRebuild={false} onClose={closeOriginal}/>:null}
 </>;
}

function ResearchRepoCard({repo,href,active,bind,onFail,onOpen}:{repo:FableResearchRepo,href:(path?:string)=>string,active:boolean,bind:(id:string,node:HTMLElement|null)=>void,onFail:(id:string)=>void,onOpen:()=>void}){
 const item=researchExampleItem(repo);
 const link=researchRepositoryLink(repo);
 const attribution=researchAttribution(repo);
 const license=researchLicense(repo.license_status);
 const posts=researchPostLinks(repo);
 const subtrees=researchSubtreeLinks(repo,link.href);
 const curated=curatedProjectFor(repo,projects);
 const metrics=researchCardMetrics(repo);
 const classification=researchClassification(repo);
 const still=item?spotlightStill(item,href)||'':'';
 const frame=item?spotlightFrame(item):'landscape';
 const root=useCallback((node:HTMLElement|null)=>{if(item)bind(item.id,node);},[bind,item]);
 return <article ref={root} className="research-repo" data-research-repo={repo.repo} data-example-post={repo.example_post} data-author-shared={repo.author_shared} data-category={classification.category} data-spotlight-id={item?.id} data-frame={frame}>
  <div className="research-repo-layout">
   <div className="research-media" data-frame={frame}>
    <div className="art-frame">
     <button type="button" className="art-link" aria-label={`Open preview of ${repo.repo}`} onClick={onOpen} disabled={!item}>
      {still?<img className="preview-media preview-poster" src={still} alt="" loading="lazy" decoding="async"/>:null}
      {active&&item?.video_url?<SpotlightLoopVideo url={item.video_url} poster={still} onFail={()=>onFail(item.id)}/>:null}
     </button>
    </div>
   </div>
   <div className="research-copy">
    <p className="research-kicker">{attribution.kicker}</p>
    <p className="research-category">{classification.category_label}</p>
    {classification.tags.length>0?<ul className="research-tags">{classification.tags.map(tag=><li key={tag} data-tag={tag}>{researchTagLabel(tag)}</li>)}</ul>:null}
    <h2><External href={link.href}>{link.label}</External></h2>
    {metrics.available?<p className="research-metrics"><span>{`${formatResearchCount(metrics.views)} views`}</span><span>{`${formatResearchCount(metrics.likes)} likes`}</span>{metrics.unavailablePosts>0?<span className="research-metrics-gap">{`${metrics.unavailablePosts} ${metrics.unavailablePosts===1?'post':'posts'} unavailable`}</span>:null}</p>:<p className="research-metrics">Metrics unavailable</p>}
    <p className="research-attribution">{attribution.detail}</p>
    <div className="research-posts">
     {repo.post_count>1?<p className="research-count">{`Cited in ${repo.post_count} posts`}</p>:null}
     <div className="research-links">
      {posts.map(post=><External key={post.url} href={post.url}>{post.example?`Example post by @${post.author}`:`Post by @${post.author}`}</External>)}
     </div>
    </div>
    {subtrees.length>0&&<div className="research-subtree"><p>Path cited in a post</p><div className="research-links">{subtrees.map(url=>{let label=url;try{const parsed=new URL(url);label=parsed.pathname.replace(/^\//,'');}catch{/* Keep the URL. */}return <External key={url} href={url}>{label}</External>;})}</div></div>}
    <p className="research-license">{license.pending?<><b>Unreviewed</b><span>{license.recorded}</span></>:<><b>Recorded status</b><span>{`${license.recorded}. This recorded note is not a completed license review and does not admit the repository to the curated index.`}</span></>}</p>
    {curated?<p className="research-curated"><a href={href(`projects/${curated.id}/`)}>Also in the curated catalog</a></p>:null}
   </div>
  </div>
 </article>;
}

function PromptRebuildCard({item,href,active,bind,onFail,onPlayVideo,onOpenOriginal}:{item:FablePromptRebuild,href:(path?:string)=>string,active:boolean,bind:(id:string,node:HTMLElement|null)=>void,onFail:(id:string)=>void,onPlayVideo:()=>void,onOpenOriginal:(()=>void)|null}){
 const entry=href(item.entry_url.slice(1));
 const source=item.source_url&&item.source_url!==item.entry_url?href(item.source_url.slice(1)):null;
 const poster=href(item.poster.slice(1));
 const clock=rebuildDuration(item.duration_sec);
 const sizeLabel=formatRebuildFileSize(item.file_bytes);
 const isMp4=item.kind==='mp4';
 const root=useCallback((node:HTMLElement|null)=>{bind(`rebuild:${item.slug}`,node);},[bind,item.slug]);
 const primaryLabel=isMp4?'Play rebuilt video':item.kind==='lilypond'?'Open LilyPond score (.ly)':'Launch live demo';
 return <article ref={root} id={`rebuild-${item.post_id}`} className="research-repo" data-rebuild-slug={item.slug} data-rebuild-post-id={item.post_id} data-rebuild-kind={item.kind} data-category={item.category} data-frame={item.frame}>
  <div className="research-repo-layout">
   <div className="research-media" data-frame={item.frame}>
    <div className="art-frame">
     {isMp4?
      <button type="button" className="art-link" aria-label={`Play rebuilt video: ${item.title}`} onClick={onPlayVideo}>
       <img className="preview-media preview-poster" src={poster} alt="" loading="lazy" decoding="async"/>
       {active?<SpotlightLoopVideo url={entry} poster={poster} onFail={()=>onFail(`rebuild:${item.slug}`)}/>:null}
      </button>
      :<a className="art-link" href={entry} target="_blank" rel="noopener noreferrer" aria-label={`Launch ${item.title}`}>
       <img className="preview-media preview-poster" src={poster} alt="" loading="lazy" decoding="async"/>
      </a>}
    </div>
   </div>
   <div className="research-copy">
    <p className="research-kicker">{`Local rebuild · ${rebuildKindLabel(item.kind)} · ${rebuildBasisLabel(item.basis)}`}</p>
    <p className="research-category">{rebuildCategoryLabel(item.category)}</p>
    {item.tags.length>0?<ul className="research-tags">{item.tags.map(tag=><li key={tag} data-tag={tag}>{rebuildTagLabel(tag)}</li>)}</ul>:null}
    <h2>{isMp4?<button type="button" className="rebuild-heading-button" onClick={onPlayVideo}>{item.title}<Arrow/></button>:<a href={entry} target="_blank" rel="noopener noreferrer">{item.title}<Arrow/></a>}</h2>
    <p className="rebuild-description">{item.summary}</p>
    <p className="rebuild-meta">
     {item.width&&item.height?<span>{`${item.width}×${item.height}`}</span>:null}
     {clock?<span>{clock}</span>:null}
     <span>{sizeLabel}</span>
     {item.source_files.length>1?<span>{`${item.source_files.length} source files`}</span>:null}
     <span>{`Post likes ${item.likes}`}</span>
    </p>
    <div className="rebuild-actions">
     {isMp4?
      <button type="button" className="rebuild-action-primary" onClick={onPlayVideo}>{primaryLabel}</button>
      :<a className="rebuild-action-primary" href={entry} target="_blank" rel="noopener noreferrer">{primaryLabel}<Arrow/></a>}
     {source?<a className="rebuild-link" href={source} target="_blank" rel="noopener noreferrer">Source script<Arrow/></a>:null}
     {onOpenOriginal?<button type="button" className="rebuild-action-button" onClick={onOpenOriginal}>Compare original post</button>:null}
     <External href={item.post_url} className="rebuild-link">{`Original post by @${item.author}`}</External>
    </div>
   </div>
  </div>
 </article>;
}

type ResearchProjectsTab='repos'|'rebuilds';

function researchTabFromHash(hash:string):ResearchProjectsTab{
 if(hash==='#rebuilds'||/^#rebuild-\d+$/.test(hash))return 'rebuilds';
 return 'repos';
}

function FableResearchProjectsPage({href}:{href:(path?:string)=>string}){
 const display=researchDisplayRepos();
 const counts=researchAttributionCounts(display);
 const citingPosts=new Set(display.flatMap(repo=>repo.posts.map(post=>post.id))).size;
 const [activeTab,setActiveTab]=useState<ResearchProjectsTab>('repos');
 const [category,setCategory]=useState('');
 const [tags,setTags]=useState<string[]>([]);
 const [rebuildKind,setRebuildKind]=useState('');
 const [rebuildCategory,setRebuildCategory]=useState('');
 const [rebuildTags,setRebuildTags]=useState<string[]>([]);
 const [openId,setOpenId]=useState<string|null>(null);
 const [openRebuildSlug,setOpenRebuildSlug]=useState<string|null>(null);
 const closeOriginal=useCallback(()=>setOpenId(null),[]);
 const closeRebuild=useCallback(()=>setOpenRebuildSlug(null),[]);
 const previews=useSpotlightPreviews(openId===null&&openRebuildSlug===null);
 useEffect(()=>{
  function syncFromHash(){
   const hash=window.location.hash;
   const next=researchTabFromHash(hash);
   setActiveTab(next);
   setOpenId(null);
   setOpenRebuildSlug(null);
   const match=hash.match(/^#rebuild-(\d+)$/);
   if(match){
    requestAnimationFrame(()=>{
     document.querySelector<HTMLElement>(`[data-rebuild-post-id="${match[1]}"]`)?.scrollIntoView({block:'start'});
    });
   }
  }
  if(window.location.hash)syncFromHash();
  window.addEventListener('hashchange',syncFromHash);
  return()=>window.removeEventListener('hashchange',syncFromHash);
 },[]);
 function selectTab(next:ResearchProjectsTab){
  setOpenId(null);
  setOpenRebuildSlug(null);
  setActiveTab(next);
  try{window.history.replaceState(window.history.state,'',next==='rebuilds'?'#rebuilds':'#repos');}catch{}
 }
 const open=openId?researchGalleryItem(openId):null;
 const openRebuild=openRebuildSlug?fableRebuilds.find(item=>item.slug===openRebuildSlug)??null:null;
 const tagOptions=researchTagCounts(category,display);
 const visible=researchReposByMetrics(display.filter(repo=>researchMatchesFilters(repo,category,tags)));
 const rebuildKindOptions=rebuildKindCounts(fableRebuilds);
 const rebuildCategoryOptions=rebuildCategoryCounts(rebuildKind,fableRebuilds);
 const rebuildTagOptions=rebuildTagCounts(rebuildKind,rebuildCategory,fableRebuilds);
 const visibleRebuilds=fableRebuilds.filter(item=>rebuildMatchesFilters(item,rebuildKind,rebuildCategory,rebuildTags));
 function chooseCategory(next:string){
  setCategory(next);
  setTags(current=>current.filter(tag=>researchTagCounts(next,display).some(option=>option.slug===tag)));
 }
 function toggleTag(slug:string){
  setTags(current=>current.includes(slug)?current.filter(tag=>tag!==slug):[...current,slug]);
 }
 function chooseRebuildKind(next:string){
  setRebuildKind(next);
  const validCategories=rebuildCategoryCounts(next,fableRebuilds);
  const nextCat=validCategories.some(option=>option.slug===rebuildCategory)?rebuildCategory:'';
  setRebuildCategory(nextCat);
  setRebuildTags(current=>current.filter(tag=>rebuildTagCounts(next,nextCat,fableRebuilds).some(option=>option.slug===tag)));
 }
 function chooseRebuildCategory(next:string){
  setRebuildCategory(next);
  setRebuildTags(current=>current.filter(tag=>rebuildTagCounts(rebuildKind,next,fableRebuilds).some(option=>option.slug===tag)));
 }
 function toggleRebuildTag(slug:string){
  setRebuildTags(current=>current.includes(slug)?current.filter(tag=>tag!==slug):[...current,slug]);
 }
 return <>
  <nav className="breadcrumbs" aria-label="Breadcrumb"><a href={href()}>Home</a><span>/</span><a href={href(FABLE_SPOTLIGHT_PATH)}>{FABLE_SPOTLIGHT_HEADING}</a><span>/</span><span>{FABLE_RESEARCH_PROJECTS_HEADING}</span></nav>
  <Intro label="Fable 5.2 research" title={FABLE_RESEARCH_PROJECTS_HEADING} text={FABLE_RESEARCH_PROJECTS_PAGE_DESCRIPTION}/>
  <section className="research-repos" aria-label={FABLE_RESEARCH_PROJECTS_HEADING}>
   <div className="research-tabs" role="tablist" aria-label="Fable 5.2 project sources">
    <button type="button" role="tab" id="research-tab-repos" aria-controls="research-panel-repos" aria-selected={activeTab==='repos'} className="research-tab" onClick={()=>selectTab('repos')}>Cited GitHub repos <span>{display.length}</span></button>
    <button type="button" role="tab" id="research-tab-rebuilds" aria-controls="research-panel-rebuilds" aria-selected={activeTab==='rebuilds'} className="research-tab" onClick={()=>selectTab('rebuilds')}>Prompt rebuilds <span>{fableRebuilds.length}</span></button>
   </div>
   {activeTab==='repos'?<div id="research-panel-repos" role="tabpanel" aria-labelledby="research-tab-repos">
    <div className="research-summary">
     <p>{`${display.length} unique repositories cited across ${citingPosts} posts in the ${fableResearch.source_gallery_posts}-post gallery. This list is not the curated source-project index.`}</p>
     <p>{`${counts.author_shared} author-shared, ${counts.mixed} mixed, ${counts.mentioned_only} mentioned only. Mentioned only means a post cited the repository. It does not mean the repo author shared it.`}</p>
     <p>{`Ledger updated ${fableResearch.ledger_updated_at_shanghai} (Asia/Shanghai). Exported ${fableResearch.exported_at_shanghai}.`}</p>
     <p>{FABLE_RESEARCH_METRICS_NOTE}</p>
    </div>
    <div className="research-filters">
     <div className="research-filter" role="group" aria-label="Category">
      <p>Category</p>
      <div className="research-filter-row">
       <button type="button" data-research-category="" aria-pressed={category===''} onClick={()=>chooseCategory('')}>All <span>{display.length}</span></button>
       {researchCategoryCounts(display).map(item=><button key={item.slug} type="button" data-research-category={item.slug} aria-pressed={category===item.slug} onClick={()=>chooseCategory(item.slug)}>{item.label} <span>{item.count}</span></button>)}
      </div>
     </div>
     <div className="research-filter" role="group" aria-label="Tags">
      <p>Tags</p>
      <p className="research-filter-note">Selected tags all have to match.</p>
      <div className="research-filter-row">
       {tagOptions.map(item=><button key={item.slug} type="button" data-research-tag={item.slug} aria-pressed={tags.includes(item.slug)} onClick={()=>toggleTag(item.slug)}>{item.label} <span>{item.count}</span></button>)}
      </div>
     </div>
    </div>
    <div className="research-repo-list">
     {visible.map(repo=>{
      const item=researchExampleItem(repo);
      return <ResearchRepoCard key={repo.repo} repo={repo} href={href} active={item!=null&&openId===null&&previews.active.has(item.id)} bind={previews.bind} onFail={previews.block} onOpen={()=>{if(item)setOpenId(item.id);}}/>;
     })}
    </div>
   </div>:<div id="research-panel-rebuilds" role="tabpanel" aria-labelledby="research-tab-rebuilds">
    <div className="research-summary">
     <p>{`${fableRebuilds.length} clean-room local code rebuilds created from public Fable 5.2 prompts or post descriptions across the ${fablePromptRebuilds.source_gallery_posts}-post gallery.`}</p>
     <p>These are standalone local implementations hosted on this site, not original author repositories and not part of the curated main index. Prompt text is omitted; use Compare original post on any card to watch the original post alongside the rebuild.</p>
    </div>
    <div className="research-filters">
     <div className="research-filter" role="group" aria-label="Output format">
      <p>Output format</p>
      <div className="research-filter-row">
       <button type="button" data-rebuild-kind-filter="" aria-pressed={rebuildKind===''} onClick={()=>chooseRebuildKind('')}>All <span>{fableRebuilds.length}</span></button>
       {rebuildKindOptions.map(item=><button key={item.kind} type="button" data-rebuild-kind-filter={item.kind} aria-pressed={rebuildKind===item.kind} onClick={()=>chooseRebuildKind(item.kind)}>{item.label} <span>{item.count}</span></button>)}
      </div>
     </div>
     <div className="research-filter" role="group" aria-label="Category">
      <p>Category</p>
      <div className="research-filter-row">
       <button type="button" data-rebuild-category="" aria-pressed={rebuildCategory===''} onClick={()=>chooseRebuildCategory('')}>All <span>{fableRebuilds.filter(item=>!rebuildKind||item.kind===rebuildKind).length}</span></button>
       {rebuildCategoryOptions.map(item=><button key={item.slug} type="button" data-rebuild-category={item.slug} aria-pressed={rebuildCategory===item.slug} onClick={()=>chooseRebuildCategory(item.slug)}>{item.label} <span>{item.count}</span></button>)}
      </div>
     </div>
     <div className="research-filter" role="group" aria-label="Tags">
      <p>Tags</p>
      <p className="research-filter-note">Selected tags all have to match.</p>
      <div className="research-filter-row">
       {rebuildTagOptions.map(item=><button key={item.slug} type="button" data-rebuild-tag={item.slug} aria-pressed={rebuildTags.includes(item.slug)} onClick={()=>toggleRebuildTag(item.slug)}>{item.label} <span>{item.count}</span></button>)}
      </div>
     </div>
    </div>
    <div className="research-repo-list">
     {visibleRebuilds.map(item=>{
      const original=rebuildOriginalItem(item);
      return <PromptRebuildCard key={item.slug} item={item} href={href} active={item.kind==='mp4'&&openId===null&&openRebuildSlug===null&&previews.active.has(`rebuild:${item.slug}`)} bind={previews.bind} onFail={previews.block} onPlayVideo={()=>setOpenRebuildSlug(item.slug)} onOpenOriginal={original?()=>{setOpenRebuildSlug(null);setOpenId(original.id);}:null}/>;
     })}
    </div>
   </div>}
  </section>
  {openRebuild?<RebuildVideoModal item={openRebuild} href={href} onClose={closeRebuild} onCompareOriginal={rebuildOriginalItem(openRebuild)?()=>{const id=openRebuild.post_id;setOpenRebuildSlug(null);setOpenId(id);}:null}/>:null}
  {open?<SpotlightModal item={open} href={href} onClose={closeOriginal}/>:null}
 </>;
}

const projectNameById=new Map(projects.map(p=>[p.id,p.name]));
const HOME_MASONRY_TABS:{id:GalleryCategory,label:string,unit:string}[]=[
 {id:'all',label:'All',unit:'video cases'},
 {id:'curated',label:'Curated',unit:'curated cases'},
 {id:'rebuilds',label:'Live rebuilds',unit:'live rebuilds'},
 {id:'repos',label:'Open-source',unit:'repositories'},
 {id:'community',label:'Community',unit:'community cases'},
 {id:'stills',label:'Stills & guides',unit:'stills & guides'},
];
const HOME_FRAME_OPTIONS:{id:HomeMasonryFrame,label:string}[]=[
 {id:'all',label:'All'},
 {id:'landscape',label:'16:9'},
 {id:'portrait',label:'9:16'},
 {id:'square',label:'1:1'},
];
const ORIGIN_FILTER_OPTIONS:{id:HomeMasonryOrigin,label:string}[]=[
 {id:'',label:'All'},
 {id:'catalog',label:'Curated'},
 {id:'fable-5-2',label:'Fable 5.2'},
 {id:'gpt-6-3-astra',label:'GPT-6.3 Astra'},
];
const HOME_KIND_SHORTCUTS=[
 {id:'film',unit:'films'},
 {id:'scene',unit:'scenes'},
 {id:'shot',unit:'shot recipes'},
 {id:'preset',unit:'map presets'},
 {id:'style',unit:'visual styles'},
] as const;

function MasonryCaseCard({item,href,active,bind,onFail,onOpen}:{item:UnifiedCase,href:(path?:string)=>string,active:boolean,bind:(id:string,node:HTMLElement|null)=>void,onFail:(id:string)=>void,onOpen:(id:string)=>void}){
 const frame=item.media.frame==='portrait'||item.media.frame==='square'?item.media.frame:'landscape';
 const ratio=Number(caseAspectRatio(item).toFixed(4));
 const poster=item.media.poster?(item.media.poster.startsWith('/')?href(item.media.poster.slice(1)):item.media.poster):'';
 const mediaUrl=item.media.url?(item.media.url.startsWith('/')?href(item.media.url.slice(1)):item.media.url):'';
 const playbackMode=item.media.playback==='direct'?'direct':'no-referrer-fetch';
 const canAutoplay=Boolean(mediaUrl&&item.media.kind==='video'&&(item.media.playback==='direct'||item.media.playback==='no-referrer-fetch'));
 const rb=item.deliverables.rebuild;
 const rp=item.deliverables.repo;
 const sp=item.deliverables.social_post;
 const clock=formatCaseDuration(item);
 const owner=sp?`@${sp.author}`:rp?(rp.repo.split('/')[1]||rp.repo):(item.deliverables.project_id?(projectNameById.get(item.deliverables.project_id)??'Curated'):'Live rebuild');
 const tierBadge=rb?'REBUILD':rp?'REPO':item.tier==='curated'?'SOURCE':null;
 const rawExcerpt=sp?.text?spotlightExcerpt(sp.text):item.summary;
 const excerpt=rawExcerpt&&rawExcerpt.trim().toLowerCase()!==item.title.trim().toLowerCase()?rawExcerpt:'';
 const root=useCallback((node:HTMLElement|null)=>bind(item.id,node),[bind,item.id]);
 return <article ref={root} className="masonry-card spotlight-card" data-case-id={item.id} data-case-tier={item.tier} data-frame={frame}>
  <div className="art-frame">
   <button type="button" className="art-link" style={{aspectRatio:String(ratio)}} aria-label={`Open preview: ${item.title}`} onClick={()=>onOpen(item.id)}>
    {poster?<img className="preview-media preview-poster" src={poster} alt="" loading="lazy" decoding="async"/>:<span className="masonry-fallback" aria-hidden="true">{owner}</span>}
    {active&&canAutoplay?<SpotlightLoopVideo url={mediaUrl} poster={poster} playback={playbackMode} onFail={()=>onFail(item.id)}/>:null}
   </button>
   {tierBadge?<span className={`masonry-tier-badge is-${item.tier}`}>{tierBadge}</span>:null}
   {rb&&rb.kind!=='mp4'?<a className="art-caption" href={href(rb.entry_url.slice(1))} target="_blank" rel="noopener noreferrer">{`Launch ${rb.kind.toUpperCase()}`}</a>
    :rp?<a className="art-caption" href={rp.repo_url} target="_blank" rel="noopener noreferrer">GitHub</a>
    :item.tier==='curated'?<a className="art-caption" href={href(`resources/${item.id}/`)}>Source &amp; guide</a>
    :sp?<a className="art-caption" href={sp.url} target="_blank" rel="noopener noreferrer">Original post</a>
    :null}
  </div>
  <div className="card-body">
   <p className="card-kicker"><span className="card-meta"><span>{owner}</span>{clock?<span className="card-spec">{clock}</span>:null}</span></p>
   <h3><button type="button" className="spotlight-open" onClick={()=>onOpen(item.id)}><span>{item.title}</span><Arrow/></button></h3>
   {excerpt?<p className="masonry-excerpt">{excerpt}</p>:null}
  </div>
 </article>;
}

function HomeMasonryWall({href,measurement}:{href:(path?:string)=>string,measurement:SiteMeasurement}){
 const {trackEvent}=measurement;
 const tabs=useRef(new Map<GalleryCategory,HTMLButtonElement>());
 const wallRef=useRef<HTMLDivElement>(null);
 const sentinelRef=useRef<HTMLDivElement>(null);
 const revealCaseId=useRef<string|null>(null);
 const [browse,setBrowse]=useState(createGalleryBrowseState);
 const [frame,setFrame]=useState<HomeMasonryFrame>('all');
 const [origin,setOrigin]=useState<HomeMasonryOrigin>('');
 const [columns,setColumns]=useState(4);
 const [openCaseId,setOpenCaseId]=useState<string|null>(null);
 const activate=useCallback((category:GalleryCategory)=>{
  revealCaseId.current=null;
  setBrowse(current=>selectGalleryCategory(current,category));
 },[]);
 useEffect(()=>{
  const syncColumns=()=>setColumns(masonryColumnCountForWidth(window.innerWidth));
  syncColumns();
  window.addEventListener('resize',syncColumns,{passive:true});
  return()=>window.removeEventListener('resize',syncColumns);
 },[]);
 useEffect(()=>{
  function syncHash(){
   const category=resolveGalleryHash(window.location.hash);
   if(category)activate(category);
  }
  syncHash();
  window.addEventListener('hashchange',syncHash);
  return()=>window.removeEventListener('hashchange',syncHash);
 },[activate]);
 useEffect(()=>{
  const targetId=revealCaseId.current;
  if(!targetId)return;
  revealCaseId.current=null;
  const cards=wallRef.current?.querySelectorAll<HTMLElement>('[data-case-id]');
  if(!cards)return;
  for(const card of cards){
   if(card.dataset.caseId===targetId){
    card.querySelector<HTMLElement>('h3 button, h3 a')?.focus({preventScroll:true});
    break;
   }
  }
 },[browse]);
 function selectTab(category:GalleryCategory){
  if(category===browse.activeCategory)return;
  activate(category);
  setFrame('all');
  setOrigin('');
  trackEvent('gallery_category_select',{category,placement:'home_gallery'});
  history.replaceState(history.state,'',`#${category}`);
 }
 function selectFrame(nextFrame:HomeMasonryFrame){
  if(nextFrame===frame)return;
  revealCaseId.current=null;
  setFrame(nextFrame);
  setBrowse(current=>({...current,visibleCounts:{...current.visibleCounts,[current.activeCategory]:GALLERY_BATCH_SIZE}}));
 }
 function selectOrigin(nextOrigin:HomeMasonryOrigin){
  if(nextOrigin===origin)return;
  revealCaseId.current=null;
  setOrigin(nextOrigin);
  setBrowse(current=>({...current,visibleCounts:{...current.visibleCounts,[current.activeCategory]:GALLERY_BATCH_SIZE}}));
 }
 function handleTabKey(event:React.KeyboardEvent<HTMLButtonElement>,index:number){
  const last=GALLERY_CATEGORY_IDS.length-1;
  const next=event.key==='ArrowRight'?(index+1)%(last+1):event.key==='ArrowLeft'?(index+last)%(last+1):event.key==='Home'?0:event.key==='End'?last:null;
  if(next===null)return;
  event.preventDefault();
  const category=GALLERY_CATEGORY_IDS[next];
  tabs.current.get(category)?.focus({preventScroll:true});
  selectTab(category);
 }
 const activeItems=homeMasonryCases(browse.activeCategory,frame,origin);
 const visibleCount=browse.visibleCounts[browse.activeCategory];
 const shownCount=Math.min(visibleCount,activeItems.length);
 const hasMore=shownCount<activeItems.length;
 const openCase=openCaseId?(unifiedCaseById.get(openCaseId)??null):null;
 const loadMoreBatch=useCallback((moveFocus:boolean)=>{
  const total=activeItems.length;
  const currentShown=Math.min(visibleCount,total);
  if(currentShown>=total)return;
  if(moveFocus)revealCaseId.current=activeItems[currentShown]?.id??null;
  setBrowse(current=>loadMoreGalleryItems(current,total));
  trackEvent('gallery_load_more',{category:browse.activeCategory,visible_count:Math.min(currentShown+GALLERY_BATCH_SIZE,total),placement:'home_gallery'});
 },[activeItems,browse.activeCategory,trackEvent,visibleCount]);
 useEffect(()=>{
  if(!hasMore||openCase!==null)return;
  const node=sentinelRef.current;
  if(!node)return;
  let triggered=false;
  let frameId=0;
  const trigger=()=>{
   if(triggered)return;
   triggered=true;
   frameId=typeof requestAnimationFrame==='function'
    ?requestAnimationFrame(()=>loadMoreBatch(false))
    :window.setTimeout(()=>loadMoreBatch(false),0);
  };
  const checkNearBottom=()=>{
   const rect=node.getBoundingClientRect();
   if(rect.width===0&&rect.height===0)return;
   if(rect.top<=window.innerHeight+900)trigger();
  };
  const observer=typeof IntersectionObserver==='undefined'
   ?null
   :new IntersectionObserver(entries=>{
    if(entries.some(entry=>entry.isIntersecting))trigger();
   },{rootMargin:'900px 0px'});
  observer?.observe(node);
  window.addEventListener('scroll',checkNearBottom,{passive:true});
  window.addEventListener('resize',checkNearBottom,{passive:true});
  checkNearBottom();
  return()=>{
   observer?.disconnect();
   window.removeEventListener('scroll',checkNearBottom);
   window.removeEventListener('resize',checkNearBottom);
   if(frameId){
    if(typeof cancelAnimationFrame==='function')cancelAnimationFrame(frameId);
    else window.clearTimeout(frameId);
   }
  };
 },[hasMore,openCase,browse.activeCategory,frame,shownCount,columns,loadMoreBatch]);
 const previews=useSpotlightPreviews(openCase===null,`${browse.activeCategory}:${frame}:${origin}:${shownCount}:${columns}`);
 return <section className="motion-index home-wall-stage" id="explore" aria-label="Unified video case wall">
  <div className="wall-toolbar">
   <div className="gallery-navigation" role="tablist" aria-label="Browse video case categories">
    {HOME_MASONRY_TABS.map((tab,index)=>{
     const total=unifiedViewCount(tab.id);
     const selected=browse.activeCategory===tab.id;
     return <button key={tab.id} type="button" role="tab" className="wall-tab" id={`${tab.id}-tab`} aria-controls={tab.id} aria-selected={selected} tabIndex={selected?0:-1} ref={node=>{if(node)tabs.current.set(tab.id,node);else tabs.current.delete(tab.id);}} onClick={()=>selectTab(tab.id)} onKeyDown={event=>handleTabKey(event,index)}>{tab.label} <span>{total.toLocaleString('en-US')}</span></button>;
    })}
   </div>
   <div className="wall-toolbar-end">
    <div className="wall-frame-group wall-origin-group" role="group" aria-label="Filter by source origin">
     {ORIGIN_FILTER_OPTIONS.map(option=><button key={option.id||'all'} type="button" data-origin-filter={option.id} aria-pressed={origin===option.id} onClick={()=>selectOrigin(option.id)}>{option.label}</button>)}
    </div>
    <div className="wall-frame-group" role="group" aria-label="Filter by frame orientation">
     {HOME_FRAME_OPTIONS.map(option=>{
      const count=option.id==='all'?homeMasonryCases(browse.activeCategory,'all',origin).length:homeMasonryCases(browse.activeCategory,option.id,origin).length;
      return <button key={option.id} type="button" data-frame-filter={option.id} aria-pressed={frame===option.id} disabled={option.id!=='all'&&count===0} onClick={()=>selectFrame(option.id)}>{option.label}</button>;
     })}
    </div>
    <a className="wall-library-link" href={href('library/')}>Full library <Arrow/></a>
   </div>
  </div>
  {HOME_MASONRY_TABS.map(tab=>{
   const active=browse.activeCategory===tab.id;
   if(!active)return <section key={tab.id} id={tab.id} className="home-gallery" role="tabpanel" aria-labelledby={`${tab.id}-tab`} hidden tabIndex={-1}/>;
   const visible=activeItems.slice(0,visibleCount);
   const remaining=activeItems.length-visible.length;
   const packed=distributeMasonryColumns(visible,columns);
   return <section key={tab.id} id={tab.id} className="home-gallery" role="tabpanel" aria-labelledby={`${tab.id}-tab`} tabIndex={0}>
    <div className="masonry-wall" data-columns={columns} style={{'--masonry-cols':columns} as React.CSSProperties} ref={wallRef}>
     {packed.map((col,colIndex)=><div key={colIndex} className="masonry-col" data-col={colIndex}>
      {col.map(item=><MasonryCaseCard key={item.id} item={item} href={href} active={openCase===null&&previews.active.has(item.id)} bind={previews.bind} onFail={previews.block} onOpen={setOpenCaseId}/>)}
     </div>)}
    </div>
    <div className="gallery-pagination" ref={sentinelRef} data-masonry-sentinel={remaining>0?'active':'done'}>
     <p className="gallery-progress" role="status" aria-live="polite" aria-atomic="true">{remaining>0?<span className="wall-stream-dot" aria-hidden="true"/>:null}Showing {visible.length.toLocaleString('en-US')} of {activeItems.length.toLocaleString('en-US')} {tab.unit}{remaining>0?' · Auto-loads as you scroll':''}</p>
     {remaining>0?<button type="button" className="button gallery-load-more" onClick={()=>loadMoreBatch(true)}>Load {Math.min(GALLERY_BATCH_SIZE,remaining)} more <span aria-hidden="true">↓</span></button>:<p className="gallery-complete">All {activeItems.length.toLocaleString('en-US')} {tab.unit} shown</p>}
    </div>
   </section>;
  })}
  {openCase?<UnifiedCaseModal item={openCase} href={href} onClose={()=>setOpenCaseId(null)}/>:null}
  <noscript><p className="gallery-lead masonry-noscript">Enable JavaScript to live-preview, filter, and load more cases, or <a href={href('library/')}>browse all {unifiedCases.length.toLocaleString('en-US')} cases in the library</a>.</p></noscript>
 </section>;
}

function HomeBottomRail({href}:{href:(path?:string)=>string}){
 return <section className="home-bottom-rail home-wall-stage" aria-label="Explore by category">
  <div className="bottom-rail-inner">
   <div className="bottom-rail-row">
    <span className="bottom-rail-label">Use cases</span>
    <div className="bottom-rail-pills">
     {collections.map(c=><a key={c.id} className="bottom-rail-pill" href={href(`collections/${c.id}/`)}>{c.name} <span>{c.ids.length}</span></a>)}
    </div>
   </div>
   <div className="bottom-rail-meta">
    <div className="bottom-rail-links">
     {HOME_KIND_SHORTCUTS.map(kind=><a key={kind.id} href={href(`library/?kind=${kind.id}`)}>{kindCount(kind.id)} {kind.unit}</a>)}
     <a href={href('tools/')}>Tools &amp; prompts</a>
     <a href={href('projects/')}>Source projects</a>
    </div>
    <a className="bottom-rail-about" href={href('about/')}>Why we collect <Arrow/></a>
   </div>
  </div>
 </section>;
}

type PageProps={href:(path?:string)=>string,saved:string[],onSave:(id:string)=>void,measurement:SiteMeasurement};
function Intro({label,title,text}:{label:string,title:string,text:string}){return <section className="page-intro"><p className="eyebrow">{label}</p><h1>{title}</h1><p className="intro-copy">{text}</p></section>}
/** Kind, then the measured running time and frame size of the preview file when known. */
function KindMeta({resource}:{resource:Resource}){return <span className="card-meta"><span>{kindNames[resource.kind]}</span>{previewSpecs(resource).map(spec=><span className="card-spec" key={spec}>{spec}</span>)}</span>}
/** The still a browse card rests on: the bundled frame, or the upstream image itself. Null keeps the editorial cover. */
export function coverStill(resource:Resource,href:(path?:string)=>string):{src:string,caption:string}|null{
 const preview=resolvePreview(resource);
 if(preview.degraded)return null;
 const poster=preview.poster?.startsWith('/previews/')?href(preview.poster.slice(1)):preview.poster;
 const src=poster||(preview.mode==='thumb_link'?preview.url:null);
 return src?{src,caption:preview.caption}:null;
}
/** Browse card for the library, use cases, projects, tools and saved list. It shows a still and links to the resource; playback lives on the resource page. */
function ResourceCard({resource:r,href,saved,onSave,caseCount}:{resource:Resource,href:(path?:string)=>string,saved:boolean,onSave:(id:string)=>void,caseCount?:number}){
 const still=coverStill(r,href);
 const isStaticCore=isCore(r)&&!hasMotionPreview(r);
 const primaryStack=r.tags?.stack?.[0];
 const casesHref=isReference(r)&&caseCount&&caseCount>0?(primaryStack?href(`library/?stack=${primaryStack}`):href(`projects/${r.project_id}/`)):null;
 return <article className={`resource-card${isStaticCore?' is-static-core':''}`} data-resource-id={r.id}><div className="art-frame"><a className="art-link" href={href(`resources/${r.id}/`)} tabIndex={-1} aria-hidden="true">{still?<img className="preview-media preview-poster" src={still.src} alt="" loading="lazy" decoding="async"/>:<Visual resource={r}/>}</a><span className="art-caption">{still?(isStaticCore?'STILL PREVIEW':still.caption):'EDITORIAL COVER'}</span></div><div className="card-body"><div className="card-kicker"><KindMeta resource={r}/><button className={`save-button ${saved?'is-saved':''}`} aria-label={`${saved?'Unsave':'Save'} ${r.name}`} aria-pressed={saved} onClick={()=>onSave(r.id)}>{saved?'★':'☆'}</button></div><h3><a href={href(`resources/${r.id}/`)}>{r.name}<Arrow/></a></h3><p>{r.description}</p><div className="card-foot"><span>{projectFor(r).name}</span>{casesHref?<a className="card-cases-link" href={casesHref}>{caseCount} {caseCount===1?'case':'cases'} ↗</a>:<span className="card-reuse-badge">{reusabilityLabel(r)}</span>}</div></div></article>;
}
function CardGrid({items,href,saved,onSave,showCaseCounts=false}:{items:Resource[],href:(path?:string)=>string,saved:string[],onSave:(id:string)=>void,showCaseCounts?:boolean}){return <div className="card-grid">{items.map(r=><ResourceCard key={r.id} resource={r} href={href} saved={saved.includes(r.id)} onSave={onSave} caseCount={showCaseCounts?casesForTool(r).length:undefined}/>)}</div>}
function GroupedPackGrid({items,href,saved,onSave}:{items:Resource[],href:(path?:string)=>string,saved:string[],onSave:(id:string)=>void}){
 const groups=new Map<string,Resource[]>();
 for(const item of items){
  const list=groups.get(item.project_id);
  if(list)list.push(item);
  else groups.set(item.project_id,[item]);
 }
 const entries=[...groups.entries()].sort((a,b)=>b[1].length-a[1].length||projectFor(a[1][0]).name.localeCompare(projectFor(b[1][0]).name));
 return <div className="pack-groups">{entries.map(([projectId,list])=>{
  const p=projects.find(item=>item.id===projectId)!;
  const previewItems=list.slice(0,3);
  const overflow=list.slice(3);
  return <section className="pack-group" key={projectId} data-pack-project={projectId}>
   <header className="pack-group-head">
    <div><h3><a href={href(`projects/${p.id}/`)}>{p.name}<Arrow/></a></h3><span className="pack-group-count">{list.length} {list.length===1?'item':'items'}</span></div>
    <a className="pack-group-link" href={href(`library/?view=all&project=${p.id}`)}>Filter project ↗</a>
   </header>
   <CardGrid items={previewItems} href={href} saved={saved} onSave={onSave}/>
   {overflow.length>0&&<details className="pack-overflow"><summary>Show {overflow.length} more from {p.name}</summary><CardGrid items={overflow} href={href} saved={saved} onSave={onSave}/></details>}
  </section>;
 })}</div>;
}
/** Unified modal for rebuilds, cited open-source repos, and community cases opened from /library/. */
function UnifiedCaseModal({item,href,onClose}:{item:UnifiedCase,href:(path?:string)=>string,onClose:()=>void}){
 const frame=item.media.frame==='portrait'||item.media.frame==='square'?item.media.frame:'landscape';
 const poster=item.media.poster?(item.media.poster.startsWith('/')?href(item.media.poster.slice(1)):item.media.poster):'';
 const rb=item.deliverables.rebuild;
 const rp=item.deliverables.repo;
 const sp=item.deliverables.social_post;
 const mediaUrl=item.media.url?(item.media.url.startsWith('/')?href(item.media.url.slice(1)):item.media.url):'';
 const playbackMode=item.media.playback==='direct'?'direct':'no-referrer-fetch';
 const canPlayVideo=Boolean(mediaUrl&&item.media.kind==='video'&&(item.media.playback==='no-referrer-fetch'||item.media.playback==='direct'));
 const closeButton=useRef<HTMLButtonElement>(null);
 useEffect(()=>{
  function onKey(event:KeyboardEvent){if(event.key==='Escape')onClose();}
  window.addEventListener('keydown',onKey);
  closeButton.current?.focus();
  return()=>window.removeEventListener('keydown',onKey);
 },[onClose]);
 const licensePending=rp&&/unreviewed|待确认|未另审/i.test(rp.license_status);
 return <div className="spotlight-modal" onClick={onClose}>
  <div className="spotlight-modal-dialog" role="dialog" aria-modal="true" aria-labelledby="unified-case-modal-title" data-case-modal={item.id} data-frame={frame} onClick={event=>event.stopPropagation()}>
   <button ref={closeButton} type="button" className="spotlight-modal-close" aria-label="Close" onClick={onClose}>Close</button>
   {(poster||canPlayVideo)&&<div className="spotlight-modal-stage">
    {poster?<img className="preview-media preview-poster" src={poster} alt=""/>:null}
    {canPlayVideo?<SpotlightModalVideo url={mediaUrl} poster={poster} playback={playbackMode}/>:null}
   </div>}
   <div className="spotlight-modal-copy">
    <p className="card-kicker">{`${caseTierLabel(item)}${sp?` · @${sp.author}`:''}`}</p>
    <h2 id="unified-case-modal-title">{item.title}</h2>
    {sp?.created_at_shanghai&&<p><time dateTime={item.created_at}>{sp.created_at_shanghai}</time></p>}
    <p className="spotlight-modal-text">{item.summary}</p>
    {sp?.text&&sp.text!==item.summary&&<p className="spotlight-modal-text unified-modal-post-text">{sp.text}</p>}
    {rp&&<div className="unified-modal-repo-meta">
     <p><strong>Repository:</strong> <External href={rp.repo_url}>{rp.repo}</External></p>
     <p><strong>License status:</strong> {licensePending?'License unreviewed — verify terms in upstream repository.':rp.license_status}</p>
    </div>}
    <div className="spotlight-modal-actions">
     {rb&&rb.kind!=='mp4'?<a className="button primary" href={href(rb.entry_url.slice(1))} target="_blank" rel="noopener noreferrer">{rb.kind==='lilypond'?'Open LilyPond score':'Launch interactive rebuild'}<Arrow/></a>:null}
     {item.tier==='curated'?<a className="button primary" href={href(`resources/${item.id}/`)}>Full detail &amp; reuse notes<Arrow/></a>:null}
     {item.tier==='curated'&&item.deliverables.source_url?<External href={item.deliverables.source_url}>{item.media.kind==='embed'?'Watch on YouTube':'Open original source'}</External>:null}
     {rb?.source_url&&rb.source_url!==rb.entry_url?<a href={href(rb.source_url.slice(1))} target="_blank" rel="noopener noreferrer">{`Source script (${rb.source_files[0]||'code'})`}<Arrow/></a>:null}
     {rp?<External href={rp.repo_url}>{`Open ${rp.repo}`}</External>:null}
     {item.deliverables.project_id?<a href={href(`projects/${item.deliverables.project_id}/`)}>Curated project page<Arrow/></a>:null}
     {sp?<External href={sp.url}>{`Original post by @${sp.author}`}</External>:null}
    </div>
   </div>
  </div>
 </div>;
}

function UnifiedCaseCard({item,href,saved,onSave,onOpenCase}:{item:UnifiedCase,href:(path?:string)=>string,saved:boolean,onSave:(id:string)=>void,onOpenCase:(id:string)=>void}){
 if(item.tier==='curated'){
  const r=resources.find(res=>res.id===item.id);
  if(r)return <ResourceCard resource={r} href={href} saved={saved} onSave={onSave}/>;
 }
 const poster=item.media.poster?(item.media.poster.startsWith('/')?href(item.media.poster.slice(1)):item.media.poster):null;
 const clock=formatCaseDuration(item);
 const rb=item.deliverables.rebuild;
 const rp=item.deliverables.repo;
 const sp=item.deliverables.social_post;
 const caption=rb?'LIVE REBUILD':rp?(poster?'OPEN-SOURCE REPO':'REPO CASE'):'COMMUNITY DEMO';
 const footerOwner=rp?rp.repo:sp?`@${sp.author}`:'Community showcase';
 const footerBadge=rb?`${rb.kind.toUpperCase()} rebuild`:rp?(/unreviewed|待确认|未另审/i.test(rp.license_status)?'License unreviewed':'Check repo license'):item.media.frame==='portrait'?'9:16 Showcase':item.media.frame==='square'?'1:1 Showcase':'Showcase';
 const previewTags=[...(item.tags.stack??[]).slice(0,2),...item.tags.genre.slice(0,1)];
 return <article className="resource-card unified-case-card" data-case-id={item.id} data-case-tier={item.tier}>
  <div className="art-frame">
   <button type="button" className="art-link unified-art-btn" aria-label={`Open case: ${item.title}`} onClick={()=>onOpenCase(item.id)}>
    {poster?<img className="preview-media preview-poster" src={poster} alt="" loading="lazy" decoding="async"/>:<div className="visual visual-dark" aria-hidden="true"><div className="wire-box"><div/><div/><div/></div><span className="dark-label">{rp?rp.repo:'OPEN SOURCE'}</span></div>}
   </button>
   <span className="art-caption">{caption}</span>
  </div>
  <div className="card-body">
   <div className="card-kicker">
    <span className="card-meta"><span>{caseTierLabel(item)}</span>{clock?<span className="card-spec">{clock}</span>:null}</span>
   </div>
   <h3><button type="button" className="unified-open-title" onClick={()=>onOpenCase(item.id)}>{item.title}<Arrow/></button></h3>
   <p>{item.summary}</p>
   {previewTags.length>0&&<div className="card-tag-row" aria-label="Case tags">{previewTags.map(t=><span className="card-tag-chip" key={t}>{formatTagLabel(t)}</span>)}</div>}
   <div className="card-foot"><span>{footerOwner}</span><span className="card-reuse-badge">{footerBadge}</span></div>
  </div>
 </article>;
}

function UnifiedCardGrid({items,href,saved,onSave,onOpenCase}:{items:UnifiedCase[],href:(path?:string)=>string,saved:string[],onSave:(id:string)=>void,onOpenCase:(id:string)=>void}){
 return <div className="card-grid">{items.map(item=><UnifiedCaseCard key={item.id} item={item} href={href} saved={saved.includes(item.id)} onSave={onSave} onOpenCase={onOpenCase}/>)}</div>;
}

function UnifiedGroupedPackGrid({items,limit,href,saved,onSave,onOpenCase}:{items:UnifiedCase[],limit:number,href:(path?:string)=>string,saved:string[],onSave:(id:string)=>void,onOpenCase:(id:string)=>void}){
 const groups=new Map<string,{label:string,projectId?:string,repoUrl?:string,items:UnifiedCase[]}>();
 for(const item of items){
  const key=casePackKey(item);
  let g=groups.get(key);
  if(!g){
   const proj=item.deliverables.project_id?projects.find(p=>p.id===item.deliverables.project_id):undefined;
   const label=proj?.name??item.deliverables.repo?.repo??(item.deliverables.social_post?`@${item.deliverables.social_post.author}`:item.title);
   g={label,projectId:proj?.id,repoUrl:item.deliverables.repo?.repo_url,items:[]};
   groups.set(key,g);
  }
  g.items.push(item);
 }
 const entries=[...groups.entries()].sort((a,b)=>b[1].items.length-a[1].items.length||a[1].label.localeCompare(b[1].label)).slice(0,limit);
 return <div className="pack-groups">{entries.map(([key,group])=>{
  const previewItems=group.items.slice(0,3);
  const overflow=group.items.slice(3);
  return <section className="pack-group" key={key} data-pack-project={group.projectId??key}>
   <header className="pack-group-head">
    <div><h3>{group.projectId?<a href={href(`projects/${group.projectId}/`)}>{group.label}<Arrow/></a>:group.repoUrl?<External href={group.repoUrl}>{group.label}</External>:<span>{group.label}</span>}</h3><span className="pack-group-count">{group.items.length} {group.items.length===1?'case':'cases'}</span></div>
    {group.projectId&&<a className="pack-group-link" href={href(`library/?project=${group.projectId}`)}>Filter project ↗</a>}
   </header>
   <UnifiedCardGrid items={previewItems} href={href} saved={saved} onSave={onSave} onOpenCase={onOpenCase}/>
   {overflow.length>0&&<details className="pack-overflow"><summary>Show {overflow.length} more from {group.label}</summary><UnifiedCardGrid items={overflow} href={href} saved={saved} onSave={onSave} onOpenCase={onOpenCase}/></details>}
  </section>;
 })}</div>;
}

type LibraryFilterState = {q:string,view:string,origin:string,kind:string,project:string,use:string,sort:string,video:string,prompt:string,license:string,redistributable:string,stack:string,genre:string,frame:string,duration:string,reuse:string};
const emptyLibraryFilters: LibraryFilterState = {q:'',view:'all',origin:'',kind:'',project:'',use:'',sort:'featured',video:'',prompt:'',license:'',redistributable:'',stack:'',genre:'',frame:'',duration:'',reuse:''};
const referenceKindSet = new Set(['workflow','generative_prompt','framework','tool','collection']);
const legacyResourceOnlyView = (f: LibraryFilterState) => f.view==='tools'||referenceKindSet.has(f.kind)||f.prompt==='1'||f.reuse==='tool'||f.reuse==='workflow'||f.video==='1'||f.license==='1';

function libraryFiltersFromSearch(search:string): LibraryFilterState {
 const p=new URLSearchParams(search);
 const flag=(key:string)=>p.get(key)==='1'?'1':'';
 const tags=(group:TagFilterGroup)=>unifiedTagQueryValue(group,p.getAll(group).join(','));
 const q=p.get('q')||'';
 const kind=p.get('kind')||'';
 const project=p.get('project')||'';
 const use=p.get('use')||'';
 const prompt=flag('prompt');
 const rawOrigin=p.get('origin')||'';
 const origin=rawOrigin==='catalog'||rawOrigin==='fable-5-2'||rawOrigin==='gpt-6-3-astra'?rawOrigin:'';
 const stack=tags('stack');
 const genre=tags('genre');
 const rawFrame=p.get('frame')||'';
 const frame=rawFrame==='landscape'||rawFrame==='portrait'||rawFrame==='square'?rawFrame:'';
 const rawDuration=p.get('duration')||'';
 const duration=rawDuration==='short'||rawDuration==='medium'||rawDuration==='feature'||rawDuration==='long'?rawDuration:'';
 const rawReuse=p.get('reuse')||'';
 const reuse=['code','rebuild','repo','style','redistributable','tool','workflow'].includes(rawReuse)?rawReuse:'';
 const rawSort=p.get('sort')||'featured';
 const sort=UNIFIED_SORT_OPTIONS.some(o=>o.id===rawSort)?rawSort:(rawSort==='curated'?'featured':'featured');
 const rawView=p.get('view')||'';
 let view='all';
 if(rawView==='tools'||referenceKindSet.has(kind)||prompt==='1'||reuse==='tool'||reuse==='workflow')view='tools';
 else if(rawView==='cases')view='curated';
 else if(UNIFIED_VIEW_IDS.has(rawView))view=rawView;
 return {q,view,origin,kind,project,use,sort,video:flag('video'),prompt,license:flag('license'),redistributable:flag('redistributable'),stack,genre,frame,duration,reuse};
}

function Library({href,saved,onSave,measurement}:PageProps){
 const {trackEvent,getAnalyticsConsent,subscribeAnalytics}=measurement;
 const [filters,setFilters]=useState(emptyLibraryFilters);
 const [visibleCount,setVisibleCount]=useState(LIBRARY_PAGE_SIZE);
 const [openCaseId,setOpenCaseId]=useState<string|null>(null);
 useEffect(()=>{
  function sync(){
   const next=libraryFiltersFromSearch(location.search);
   setFilters(next);
   setVisibleCount(LIBRARY_PAGE_SIZE);
   const params=new URLSearchParams(location.search);
   let changed=false;
   for(const key of ['source','method','fable-5-2','gpt-6-3-astra'])if(params.has(key)){params.delete(key);changed=true;}
   for(const group of ['stack','genre'] as const){
    const raw=params.getAll(group);
    const canonical=raw.length===1?raw[0]:raw.join(',');
    if(canonical!==next[group]){params.delete(group);if(next[group])params.set(group,next[group]);changed=true;}
   }
   if(changed)history.replaceState(null,'',href('library/')+(params.size?'?'+params:''));
  }
  sync();window.addEventListener('popstate',sync);return()=>window.removeEventListener('popstate',sync);
 },[]);
 const searchTimer=useRef<ReturnType<typeof setTimeout>|null>(null);
 const lastSearch=useRef<string|null>(null);
 useEffect(()=>{const unsubscribe=subscribeAnalytics(()=>{if(getAnalyticsConsent()!=='granted'&&searchTimer.current){clearTimeout(searchTimer.current);searchTimer.current=null;}});return()=>{unsubscribe();if(searchTimer.current)clearTimeout(searchTimer.current);};},[]);
 function countResultsFor(next:LibraryFilterState){
  return legacyResourceOnlyView(next)?filterResources({...next,sort:next.sort==='featured'?'curated':next.sort}).length:filterUnifiedCases(next).length;
 }
 function recordSearch(next:LibraryFilterState){
  if(searchTimer.current){clearTimeout(searchTimer.current);searchTimer.current=null;}
  if(getAnalyticsConsent()!=='granted')return;
  const signature=JSON.stringify(next);
  if(signature===lastSearch.current)return;
  lastSearch.current=signature;
  trackEvent('search_results_view',{result_count:countResultsFor(next),query_length:next.q.length,has_query:Boolean(next.q.trim())});
 }
 function pushState(next:LibraryFilterState){
  const p=new URLSearchParams();
  Object.entries(next).forEach(([k,v])=>{
   if(!v)return;
   if(k==='sort'&&v==='featured')return;
   if(k==='view'&&v==='all')return;
   p.set(k,v);
  });
  history.replaceState(null,'',href('library/')+(p.size?'?'+p:''));
 }
 function change(key:keyof LibraryFilterState,value:string){
  const next:LibraryFilterState={...filters,[key]:value} as LibraryFilterState;
  if(key==='kind'&&value&&referenceKindSet.has(value))next.view='tools';
  if(key==='kind'&&value&&!referenceKindSet.has(value)&&next.view==='tools')next.view='all';
  if(key==='view'&&value!=='tools'&&next.kind&&referenceKindSet.has(next.kind))next.kind='';
  setFilters(next);
  setVisibleCount(LIBRARY_PAGE_SIZE);
  pushState(next);
  if(searchTimer.current){clearTimeout(searchTimer.current);searchTimer.current=null;}
  if(key==='q'){
   if(getAnalyticsConsent()==='granted')searchTimer.current=setTimeout(()=>recordSearch(next),600);
  }else trackEvent('filter_resources',{filter_name:key,filter_value:value,result_count:countResultsFor(next)});
 }
 function toggleTag(group:TagFilterGroup,value:string){
  const current=unifiedTagSelection(group,filters[group]);
  const nextValues=current.includes(value)?current.filter(item=>item!==value):[...current,value];
  change(group,unifiedTagQueryValue(group,nextValues.join(',')));
 }
 function clear(){if(searchTimer.current){clearTimeout(searchTimer.current);searchTimer.current=null;}lastSearch.current=null;setFilters(emptyLibraryFilters);setVisibleCount(LIBRARY_PAGE_SIZE);history.replaceState(null,'',href('library/'));trackEvent('filter_resources',{filter_name:'reset',filter_value:'',result_count:unifiedCases.length});}

 const isToolsMode=legacyResourceOnlyView(filters);
 const resourceResult=isToolsMode?filterResources({...filters,sort:filters.sort==='featured'?'curated':filters.sort}):[];
 const unifiedResult=isToolsMode?[]:filterUnifiedCases(filters);
 const isPackSort=!isToolsMode&&filters.sort==='project';
 const packKeysCount=isPackSort?new Set(unifiedResult.map(casePackKey)).size:0;
 const visiblePackLimit=Math.max(12,Math.floor(visibleCount/3));
 const shownPackCount=isPackSort?Math.min(visiblePackLimit,packKeysCount):0;
 const totalResultCount=isToolsMode?resourceResult.length:unifiedResult.length;
 const pagedUnified=unifiedResult.slice(0,visibleCount);
 const remainingUnified=isPackSort?(packKeysCount-shownPackCount):(unifiedResult.length-pagedUnified.length);
 const activeViewMeta=unifiedLibraryTabs.find(v=>v.id===filters.view)??{id:filters.view,label:filters.view==='tools'?'Tools & prompts':'Video cases',summary:'Supporting frameworks, tools, workflows, generative prompts, and curated reference lists.'};
 const allMatchesCount=filters.view==='all'?unifiedResult.length:filterUnifiedCases({...filters,view:'all'}).length;
 const extraOutsideView=isToolsMode?0:allMatchesCount-unifiedResult.length;
 const unitLabel=isToolsMode?'tools & prompts':filters.view==='stills'?'still-preview cases':filters.view==='rebuilds'?'live rebuilds':filters.view==='repos'?'open-source repos':'video cases';
 const openCase=openCaseId?(unifiedCaseById.get(openCaseId)??null):null;
 const catalogOriginCount=unifiedCases.filter(c=>c.origin==='catalog').length;
 const fableOriginCount=unifiedCases.filter(c=>c.origin==='fable-5-2').length;
 const astraOriginCount=unifiedCases.filter(c=>c.origin==='gpt-6-3-astra').length;
 const originCounts:Record<HomeMasonryOrigin,number>={'':unifiedCases.length,catalog:catalogOriginCount,'fable-5-2':fableOriginCount,'gpt-6-3-astra':astraOriginCount};

 return <>
  <Intro label="UNIFIED VIDEO CASE LIBRARY" title="Watch first, then inspect or reuse the code." text={`All ${unifiedCases.length.toLocaleString('en-US')} deduplicated public video cases in one unified library — combining ${libraryViewCount('cases')} curated playable demos, ${unifiedViewCount('rebuilds')} clean-room interactive rebuilds, ${unifiedViewCount('repos')} cited open-source GitHub repos, and ${unifiedViewCount('community').toLocaleString('en-US')} community showcases.`}/>
  <div className="library-views-bar">
   <div className="library-views" role="tablist" aria-label="Library view">
    {unifiedLibraryTabs.map(v=><button key={v.id} type="button" role="tab" data-library-view={v.id} aria-selected={filters.view===v.id} className="research-tab" onClick={()=>change('view',v.id)}>{v.label} <span>{unifiedViewCount(v.id)}</span></button>)}
   </div>
   <a className="library-tools-shortcut" href={href('tools/')}>Open tools hub ({libraryViewCount('tools')}) <Arrow/></a>
  </div>
  <p className="library-view-summary">{activeViewMeta.summary}</p>
  <div className="library-layout">
   <aside className="filters">
    <div className="filter-heading"><h2>FILTER CASES</h2><button onClick={clear}>Reset</button></div>
    <div className="filter-origin-group">
     <span className="filter-origin-label">Source origin</span>
     <div className="origin-pills" role="group" aria-label="Filter by source origin">
      {ORIGIN_FILTER_OPTIONS.map(option=><button key={option.id||'all'} type="button" className="origin-pill" data-origin-filter={option.id} aria-pressed={filters.origin===option.id} onClick={()=>change('origin',option.id)}><span>{option.label}</span> <span className="filter-count">{originCounts[option.id]}</span></button>)}
     </div>
    </div>
    <label>Frame aspect
     <select aria-label="Filter by frame aspect" value={filters.frame} onChange={e=>change('frame',e.target.value)}>
      <option value="">Any aspect</option>
      {frameFilterOptions.map(option=><option key={option.id} value={option.id}>{option.label}</option>)}
     </select>
    </label>
    <label>Duration
     <select aria-label="Filter by duration" value={filters.duration} onChange={e=>change('duration',e.target.value)}>
      <option value="">Any duration</option>
      {durationBuckets.map(bucket=><option key={bucket.id} value={bucket.id}>{bucket.label}</option>)}
     </select>
    </label>
    <label>Deliverable &amp; reuse
     <select aria-label="Filter by reusability" value={filters.reuse} onChange={e=>change('reuse',e.target.value)}>
      <option value="">Any deliverable</option>
      {unifiedReuseOptions.map(level=><option key={level.id} value={level.id}>{level.label}</option>)}
     </select>
    </label>
    <fieldset className="filter-tags"><legend>Tags</legend><p className="tag-filter-note" id="tag-filter-note">Controlled stack and genre vocabulary across all {unifiedCases.length.toLocaleString('en-US')} cases.</p>{unifiedTagVocabulary.groups.map(group=><div className={`tag-group tag-group-${group.id}`} key={group.id}><h3>{group.label}</h3><ul>{group.options.map(option=><li key={option.value}><label><input type="checkbox" name={group.id} value={option.value} checked={unifiedTagSelection(group.id,filters[group.id]).includes(option.value)} onChange={()=>toggleTag(group.id,option.value)}/><span>{formatTagLabel(option.value)}</span><span className="filter-count">{option.count}</span></label></li>)}</ul></div>)}</fieldset>
    <label>What are you making?<select value={filters.use} onChange={e=>change('use',e.target.value)}><option value="">All use cases</option>{collections.map(c=><option key={c.id} value={c.id}>{c.name}</option>)}</select></label>
    <label>Curated project<select value={filters.project} onChange={e=>change('project',e.target.value)}><option value="">All curated projects</option>{projects.map(p=><option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
    <fieldset className="filter-checks"><legend>Inventory notes</legend><label className="filter-inactive"><input type="checkbox" disabled checked={false} onChange={()=>{}} aria-describedby="package-filter-note"/><span>{projectPackageFilter.name}</span><small id="package-filter-note">{projectPackageFilter.reason}</small></label></fieldset>
    <div className="filter-note"><span>TRANSPARENCY</span><p>Curated entries ({catalogOriginCount}) are source-reviewed with verified license metadata. Cited community GitHub repos are labeled honestly where licenses remain unreviewed.</p><a href={href('tools/')}>Browse {libraryViewCount('tools')} tools &amp; prompts →</a></div>
   </aside>
   <div className="library-results">
    <form className="search-box" onSubmit={e=>{e.preventDefault();recordSearch(filters);}} role="search"><svg viewBox="0 0 20 20" width="20" height="20" aria-hidden="true" focusable="false"><circle cx="8.5" cy="8.5" r="6" fill="none" stroke="currentColor" strokeWidth="1.6"/><path d="m13 13 5 5" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round"/></svg><input type="search" aria-label="Search video cases" placeholder="Try shader, Three.js, map, rebuild, creator…" value={filters.q} onChange={e=>change('q',e.target.value)}/></form>
    <div className="results-toolbar"><p aria-live="polite"><b>{totalResultCount.toLocaleString('en-US')}</b> {unitLabel}{filters.q?` for “${filters.q}”`:''}</p><label>Sort<select aria-label="Sort video cases" value={filters.sort} onChange={e=>change('sort',e.target.value)}>{UNIFIED_SORT_OPTIONS.map(option=><option key={option.id} value={option.id}>{option.id==='featured'&&filters.q?'Relevance':option.label}</option>)}</select></label></div>
    {extraOutsideView>0&&(filters.q||filters.origin||filters.project||filters.stack||filters.genre||filters.use)&&<p className="view-overflow-banner"><span>{extraOutsideView.toLocaleString('en-US')} more matching {extraOutsideView===1?'case lives':'cases live'} outside <strong>{activeViewMeta.label}</strong>.</span> <button type="button" className="text-button inline-link-btn" onClick={()=>change('view','all')}>Show all {allMatchesCount.toLocaleString('en-US')} matches →</button></p>}
    {totalResultCount?(isToolsMode?<CardGrid items={resourceResult} href={href} saved={saved} onSave={onSave} showCaseCounts/>:isPackSort?<UnifiedGroupedPackGrid items={unifiedResult} limit={visiblePackLimit} href={href} saved={saved} onSave={onSave} onOpenCase={id=>setOpenCaseId(id)}/>:<UnifiedCardGrid items={pagedUnified} href={href} saved={saved} onSave={onSave} onOpenCase={id=>setOpenCaseId(id)}/>):<div className="empty"><strong>No matching video cases.</strong><p>{extraOutsideView>0?`${extraOutsideView} matching cases exist across other tabs.`:'Try a broader search or remove a filter.'}</p><div className="empty-actions">{extraOutsideView>0&&<button type="button" className="button primary" onClick={()=>change('view','all')}>Show all {allMatchesCount} matches ↗</button>}<button type="button" className="button" onClick={clear}>Clear all filters ↗</button></div></div>}
    {!isToolsMode&&unifiedResult.length>0&&<div className="gallery-pagination">
     <p className="gallery-progress" role="status" aria-live="polite" aria-atomic="true">{isPackSort?`Showing ${shownPackCount.toLocaleString('en-US')} of ${packKeysCount.toLocaleString('en-US')} source packs`:`Showing ${pagedUnified.length.toLocaleString('en-US')} of ${unifiedResult.length.toLocaleString('en-US')} cases`}</p>
     {remainingUnified>0?<button type="button" className="button gallery-load-more" onClick={()=>setVisibleCount(c=>c+LIBRARY_PAGE_SIZE)}>{isPackSort?`Load ${Math.min(12,remainingUnified)} more packs`:`Load ${Math.min(LIBRARY_PAGE_SIZE,remainingUnified)} more cases`} <span aria-hidden="true">↓</span></button>:<p className="gallery-complete">All {unifiedResult.length.toLocaleString('en-US')} matching cases shown</p>}
    </div>}
    <noscript>Enable JavaScript to load additional pages and interactive filters, or browse all <a href={href('tools/')}>supporting tools &amp; prompts</a> and <a href={href('projects/')}>curated source projects</a>.</noscript>
   </div>
  </div>
  {openCase?<UnifiedCaseModal item={openCase} href={href} onClose={()=>setOpenCaseId(null)}/>:null}
 </>;
}
const toolSections = [
 {id:'framework',title:'Frameworks & renderers',summary:'Core rendering engines and video-as-code frameworks behind the curated cases.'},
 {id:'tool',title:'Motion design tools',summary:'Supporting typography, component, and audio libraries that plug into a video timeline.'},
 {id:'workflow',title:'Production workflows',summary:'Agent skills, CLI pipelines, and step-by-step production methods.'},
 {id:'generative_prompt',title:'Generative video prompts',summary:'Copy-paste text-to-video and image-to-video prompts with upstream model labels and verified license notes.'},
 {id:'collection',title:'Related lists',summary:'Companion curated directories for broader video-as-code discovery.'},
] as const;
function ToolsPage({href,saved,onSave}:PageProps){
 const [activeKind,setActiveKind]=useState<string>('');
 const allTools=resources.filter(isReference);
 const visibleSections=activeKind?toolSections.filter(s=>s.id===activeKind):toolSections;
 return <>
  <nav className="breadcrumbs" aria-label="Breadcrumb"><a href={href()}>Home</a><span>/</span><span>Tools &amp; workflows</span></nav>
  <Intro label="BEHIND THE FRAMES" title="Tools, workflows & prompts." text={`The ${allTools.length} supporting frameworks, motion libraries, agent workflows, copyable generative prompts, and related lists separated from the main video-case shelf. Open any entry to inspect its license notes and jump straight to the video cases built with it.`}/>
  <div className="research-tabs" role="group" aria-label="Filter tools by category">
   <button type="button" className="research-tab" aria-pressed={activeKind===''} onClick={()=>setActiveKind('')}>All <span>{allTools.length}</span></button>
   {toolSections.map(section=><button key={section.id} type="button" className="research-tab" aria-pressed={activeKind===section.id} onClick={()=>setActiveKind(activeKind===section.id?'':section.id)}>{section.title} <span>{kindCount(section.id)}</span></button>)}
  </div>
  {visibleSections.map(section=>{
   const items=allTools.filter(r=>r.kind===section.id);
   if(!items.length)return null;
   return <section className="section tool-section" id={`tools-${section.id}`} key={section.id} aria-labelledby={`tools-heading-${section.id}`}>
    <div className="section-heading"><div><p className="eyebrow">{items.length} {items.length===1?'entry':'entries'}</p><h2 id={`tools-heading-${section.id}`}>{section.title}</h2><p className="tool-section-summary">{section.summary}</p></div><a href={href(`library/?view=tools&kind=${section.id}`)}>Filter in library <Arrow/></a></div>
    <CardGrid items={items} href={href} saved={saved} onSave={onSave} showCaseCounts/>
   </section>;
  })}
 </>;
}
const promptPolicyLabels: Record<'full'|'summary_link'|'collection_link', string> = {
 full:'Full copyable prompt',
 summary_link:'Verbatim excerpt (summary link)',
 collection_link:'Collection excerpt',
};
function ResourceDetail({id,href,saved,onSave,measurement}:PageProps&{id:string}){
 const {trackEvent}=measurement;
 const playback=useHomePlayback();
 const r=resources.find(r=>r.id===id)!;const p=projectFor(r);const sources=evidence.filter(s=>r.evidence_ids.includes(s.id));const themes=collectionsFor(r);const [copied,setCopied]=useState(false);const [copyError,setCopyError]=useState('');const [promptCopied,setPromptCopied]=useState(false);const [promptCopyError,setPromptCopyError]=useState('');
 const preview=resolvePreview(r);
 const topLicense=licenseText(r);
 const promptDetails=generativePromptDetails(r);
 const linkedTools=toolsForCase(r);
 const linkedCases=casesForTool(r);
 const specs=previewSpecs(r);
 const stackTags=r.tags?.stack??[];
 const genreTags=r.tags?.genre??[];
 async function copy(){try{await navigator.clipboard.writeText(`${r.name}\n${r.url}\n\n${r.description}\n\nResource type: ${kindNames[r.kind]}. ${kindGuides[r.kind]}\nLicense: ${topLicense||'Check upstream repository'}.\nSource reviewed: ${r.review.reviewed_at}. Render tested: ${r.review.render_tested?'yes':'no'}. Check upstream licenses and dependencies before reuse.`);setCopied(true);setCopyError('');trackEvent('copy_reuse_brief',{...resourceParams(r),placement:'source_panel'});}catch{setCopyError('Clipboard unavailable. Select and copy the source link and reuse notes below.');}}
 async function copyPrompt(){if(!promptDetails)return;try{await navigator.clipboard.writeText(promptDetails.prompt);setPromptCopied(true);setPromptCopyError('');}catch{setPromptCopyError('Clipboard unavailable. Select and copy the prompt text directly.');}}
 const linkedCasePreview=linkedCases.slice(0,6);
 const shownCaseIds=new Set(linkedCasePreview.map(item=>item.id));
 const related=resources.filter(x=>x.id!==r.id&&!shownCaseIds.has(x.id)&&(x.project_id===r.project_id || (isCore(x)&&themes.some(c=>c.ids.includes(x.id))))).slice(0,3);
 const primaryStack=stackTags[0];
 return <><nav className="breadcrumbs" aria-label="Breadcrumb"><a href={href(isReference(r)?'tools/':'library/')}>{isReference(r)?'Tools & workflows':'Library'}</a><span>/</span><a href={href(`projects/${p.id}/`)}>{p.name}</a><span>/</span><span>{r.name}</span></nav><div className="detail-layout"><div className="detail-main"><figure className="detail-art"><PreviewFrame resource={r} href={href} activeId={playback.playback.activeId} playing={playback.playback.playing} onToggle={playback.toggle} onPlayback={playback.onPlayback} onVideo={playback.onVideo} measurement={measurement} placement="resource_detail" hero editorialCaption="EDITORIAL COVER — NOT AN UPSTREAM RENDER"/><figcaption className="detail-credit">{preview.degraded?'An original title card in this site’s own style. It is not a screenshot or an upstream render.':<>{preview.detail} {preview.playable?'Playback starts muted. ':null}Preview license: {preview.license}. {preview.attribution}{preview.url?<> <External href={preview.url} className="preview-source">{upstreamLabel(r)}</External></>:null}</>}</figcaption></figure><div className="detail-title"><span className="tag"><KindMeta resource={r}/></span><h1>{r.name}</h1><p>{r.description}</p>{(stackTags.length>0||genreTags.length>0)&&<div className="detail-tags" aria-label="Resource tags">{stackTags.map(tag=><a key={`stack-${tag}`} className="detail-tag detail-tag-stack" href={href(`library/?stack=${tag}`)}>{formatTagLabel(tag)}</a>)}{genreTags.map(tag=><a key={`genre-${tag}`} className="detail-tag detail-tag-genre" href={href(`library/?genre=${tag}`)}>{formatTagLabel(tag)}</a>)}</div>}</div>{promptDetails&&<section className="prose-block prompt-spec" id="prompt" aria-labelledby="prompt-heading"><div className="prompt-spec-head"><div><p className="eyebrow">{promptPolicyLabels[promptDetails.promptPolicy]}</p><h2 id="prompt-heading">Prompt &amp; model notes</h2></div><button type="button" className="button prompt-copy-btn" onClick={copyPrompt}>{promptCopied?'Prompt copied ✓':'Copy prompt'}</button></div><div className="prompt-meta"><span className="prompt-meta-label">Suggested models</span><div className="detail-tags">{promptDetails.suggestedModels.map(model=><span key={model} className="detail-tag detail-tag-model">{model}</span>)}</div>{promptDetails.aspectRatio&&<span className="prompt-meta-spec">Aspect: {promptDetails.aspectRatio}</span>}{promptDetails.durationHint&&<span className="prompt-meta-spec">Duration hint: {promptDetails.durationHint}</span>}</div><pre className="prompt-block"><code>{promptDetails.prompt}</code></pre>{promptDetails.negativePrompt&&<div className="prompt-negative"><h3>Negative prompt</h3><pre className="prompt-block"><code>{promptDetails.negativePrompt}</code></pre></div>}<span role="status" className="small-status prompt-status">{promptCopied?'Prompt copied to clipboard.':promptCopyError}</span><small>Model labels come from the upstream source and are not a compatibility or render guarantee.{promptDetails.attribution?` Attribution: ${promptDetails.attribution}.`:''}</small></section>}<section className="prose-block"><h2>What you’re reusing</h2><p>{kindGuides[r.kind]}</p>{linkedTools.length>0&&<><h3>Frameworks &amp; tools behind this case</h3><div className="topic-links">{linkedTools.map(tool=><a key={tool.id} href={href(`resources/${tool.id}/`)}>{tool.name} ({kindNames[tool.kind]}) ↗</a>)}<a href={href('tools/')}>All tools &amp; workflows →</a></div></>}{themes.length>0&&<><h3>A good starting point for</h3><div className="topic-links">{themes.map(c=><a key={c.id} href={href(`collections/${c.id}/`)}>{c.name} ↗</a>)}</div><small>Use-case recommendations are editorial assessments.</small></>}</section><section className="prose-block"><h2>Make it your own</h2><ol className="steps"><li><b>Inspect the actual source.</b><p>Open the linked artifact and its project instructions. Check the required runtime, inputs, and upstream terms.</p></li><li><b>Adapt the content and visual direction.</b><p>Share the source link and reuse notes with your AI coding assistant. Describe your idea and ask it to help adapt the copy, data, assets and timing. Use the preview to guide your next changes.</p></li><li><b>Preview, render, and review.</b><p>Follow the upstream render workflow. Check framing, typography, audio, and output before publishing.</p></li></ol></section><section className="prose-block" id="sources"><h2>Review &amp; sources <span className="count-small">{sources.length}</span></h2><p>Source and documentation review is separate from installation and render testing.</p>{sources.map(s=><details key={s.id}><summary>{s.title}<span>{s.checked_at}</span></summary><p>{s.notes}</p><External href={s.url}>Read reviewed source</External></details>)}</section></div><aside className="detail-sidebar"><div className="source-panel"><p className="eyebrow">START WITH THE SOURCE</p><h2>Build on this.</h2><External href={r.url} className="button primary" primaryResource={r.id}>{r.kind==='style'?'Open style specification':r.kind==='collection'?'Open related list':r.kind==='generative_prompt'?'Open upstream prompt':'Open original resource'}</External>{galleryLinks[r.project_id]&&<External href={galleryLinks[r.project_id]} className="button">Upstream demo gallery</External>}<button className="button" onClick={copy}>{copied?'Copied ✓':'Copy reuse brief'}<span aria-hidden="true">⧉</span></button><button className="text-button" aria-pressed={saved.includes(r.id)} onClick={()=>onSave(r.id)}>{saved.includes(r.id)?'★ Saved on this device':'☆ Save for later'}</button><span role="status" className="small-status">{copied?'Source link and reuse notes copied.':copyError}</span><dl><dt>Source project</dt><dd><a href={href(`projects/${p.id}/`)}>{p.name} ↗</a></dd><dt>Resource type</dt><dd>{kindNames[r.kind]}</dd><dt>Reusability</dt><dd>{reusabilityLabel(r)}</dd>{topLicense&&<><dt>Code / resource license</dt><dd className={isConfirmedLicense(topLicense)?undefined:'license-unconfirmed'}>{topLicense}</dd></>}{specs.length>0&&<><dt>Measured preview</dt><dd>{specs.join(' · ')}</dd></>}<dt>Reviewed</dt><dd>{r.review.reviewed_at}</dd><dt>Render tested</dt><dd>{r.review.render_tested?'Yes':'Not tested'}</dd></dl><p className="license-note">Code, footage, fonts, audio, and dependencies retain their own terms. Check upstream licenses for your use.</p></div></aside></div>{linkedCases.length>0&&<section className="section" id="built-with-this"><div className="section-heading"><div><p className="eyebrow">IN PRACTICE</p><h2>Video cases using this stack <span className="count-small">{linkedCases.length}</span></h2></div><a href={href(primaryStack?`library/?view=cases&stack=${primaryStack}`:`projects/${p.id}/`)}>Browse matching cases ↗</a></div><CardGrid items={linkedCasePreview} href={href} saved={saved} onSave={onSave}/></section>}{related.length>0&&<section className="section"><div className="section-heading"><h2>Keep exploring.</h2><a href={href('library/')}>Explore video cases ↗</a></div><CardGrid items={related} href={href} saved={saved} onSave={onSave}/></section>}</>;
}

export function App({path,base='/',measurement=defaultMeasurement}:{path:string,base?:string,measurement?:SiteMeasurement}){
 const {trackEvent,getAnalyticsConsent,subscribeAnalytics}=measurement;
 const route=routeForPath(path,base);const href=(s='')=>base+s;
 const [saved,setSaved]=useState<string[]>([]);const [saveStatus,setSaveStatus]=useState('');
 const [menu,setMenu]=useState(false);
 useEffect(()=>{try{const data=JSON.parse(localStorage.getItem('acv:saved')||'[]');if(Array.isArray(data))setSaved(data.filter((id:unknown)=>typeof id==='string'&&resources.some(r=>r.id===id)));}catch{}document.title=pageMeta(route).title;},[]);
 function toggleSave(id:string){const resource=resources.find(r=>r.id===id);if(!resource)return;const next=saved.includes(id)?saved.filter(s=>s!==id):[...saved,id];setSaved(next);trackEvent(next.includes(id)?'save_resource':'unsave_resource',{...resourceParams(resource),placement:route.type==='resource'?'resource_detail':route.type==='home'?'home_gallery':route.type==='tools'?'tools':route.type==='collection'?'collection':route.type==='project'?'project':route.type==='saved'?'saved':'library'});try{localStorage.setItem('acv:saved',JSON.stringify(next));setSaveStatus(next.includes(id)?'Saved on this device.':'Removed from saved resources.');}catch{setSaveStatus('Saved for this visit. Browser storage is unavailable.');}}
 function CollectionCards(){return <div className="collection-grid">{collections.map((c,i)=><a className="collection-card" key={c.id} href={href(`collections/${c.id}/`)}><span className="collection-num">0{i+1} / {c.ids.length} CASES</span><strong className="collection-symbol">{c.symbol}</strong><h3>{c.name}<Arrow/></h3><p>{c.caption}</p><span className="collection-genres">{c.genres.map(formatTagLabel).join(' · ')}</span></a>)}</div>}
 function Projects(){return <><Intro label="THE PEOPLE & CODE BEHIND THE FRAMES" title="Good work has a source." text="Each project can contain many reusable resources. Explore the selected examples, then continue with the original creators."/><div className="project-list">{projects.map((p,i)=><a href={href(`projects/${p.id}/`)} className="project-row" key={p.id}><span className="project-index">{String(i+1).padStart(2,'0')}</span><div><h2>{p.name}</h2><p>{new URL(p.url).hostname}{'github' in p&&p.github?' / '+p.github.full_name:''}</p></div><span>{(count=>`${count} ${count===1?'resource':'resources'}`)(resources.filter(r=>r.project_id===p.id).length)}</span><Arrow/></a>)}</div></>}
 function About(){return <><Intro label="WHY WE COLLECT" title="Good resources make it easier to begin." text="Awesome Code Video is an independent collection of resources for making videos with AI and code. We curate work, tools and reusable resources to help more people discover this way of creating and find a starting point."/><div className="about-grid"><section className="prose-block"><h2>A new way to bring ideas to life</h2><p>AI coding assistants are opening up new ways to make videos. You can describe a scene, a story or a visual style, work with AI to write the code, and refine the result through previews and feedback.</p><p>We want more people to discover and start making videos with AI and code. Useful examples and methods are spread across project repositories, tool websites and creators’ posts. Collecting and organizing those resources gives people a place to explore what is possible and find a way to begin.</p><h2>What we collect</h2><p>Our focus is resource discovery: videos for inspiration, tools and workflows, open-source projects, shot recipes and visual styles. We connect each resource to its original source and add context about its use and adaptation. Public showcases offer inspiration; the curated library provides resource descriptions, reuse notes and review status.</p><h2>Use the collection</h2><p><a href={href('collections/')}>Browse by use case</a> or <a href={href('library/')}>search the library</a>. Open a resource to compare its purpose, source and reuse notes, then continue with the original project in your own tools. An AI coding assistant can help explain and adapt what you find; follow the project instructions and preview the result.</p><h2>Different starting points</h2><p>The reusable core is films, scenes, shot recipes, map animation presets, and visual styles. Reference and tools — workflows, generative prompts, frameworks, motion tools, and related lists — stay in the same library at a lighter weight. These groups are not new catalog sections. The README still lists films and scenes together.</p>{kindGroups.map(group=><div className={`kind-group-copy kind-group-copy-${group.id}`} key={group.id}><h3>{group.name}</h3>{group.kinds.map(kind=><div className="kind-definition" key={kind.id}><h4>{kind.label}</h4><p>{kindGuides[kind.id]}</p></div>)}</div>)}</section><div><section className="prose-block"><h2>Our selection standard</h2><p>We look for an identifiable source file, example, configuration, implementation recipe, or reusable style specification. A preview alone is not an editable template.</p><p>Descriptions explain the look, the likely use, and the adaptation work. A source review does not promise installation success, render quality, or unrestricted commercial use.</p><p>The collection was researched and drafted with AI assistance. Sources and review dates stay attached to individual resources. The catalog is CC0; upstream materials keep their own licenses.</p><External href={`${repo}/blob/main/docs/selection.md`}>Full selection notes</External></section><section className="prose-block yellow-panel"><h2>Found a good starting point?</h2><p>Suggest a specific resource, tell us what can be reused, and link to its source and terms.</p><External href={`${repo}/issues/new/choose`} className="button primary">Suggest a resource</External><p><External href={`${repo}/blob/main/contributing.md`}>Contribution guidelines</External></p></section><section className="prose-block"><h2>About the covers</h2><p>Where a reviewed preview exists, a card shows it: a still frame from the upstream demo video, or the upstream image or page thumbnail, labeled Upstream demo or Preview. Most stills are bundled with this site; a few images load from their original host. A resource without a reviewed preview gets an original title card labeled Editorial cover. It is not a screenshot, footage, or a verified reproduction. On the homepage and on a resource’s own page, choose Play on an upstream demo to watch it here; the video file loads from its original host only then. Playback starts muted, and the player controls can unmute it. Main-catalog previews are still click-to-play. Fable Spotlight uses muted looping previews after a card enters the viewport. Animated images may move when loaded. A preview is not a local render test.</p><div id="privacy"><h3>Your privacy choices</h3><p>Search runs in your browser. Saved resources and your analytics choice stay on this device. No account is required.</p><p>When optional analytics is available and you accept it, Google Analytics receives page visits and actions such as opening a resource, saving a resource or playing a preview. These events can include resource and project identifiers. Analytics uses cookies to understand visits. We do not send your free-text searches, copied content or saved-resource list to Google.</p><p>You can decline or withdraw analytics through Analytics choices in the footer. Analytics does not load before you accept, and actions taken before acceptance are not replayed. Withdrawing stops future collection; it does not erase data already sent. See <External href="https://policies.google.com/privacy">Google’s privacy policy</External>.</p><p>Preview images and videos may connect to their original providers, which receive normal web request information. Our website host may also keep access logs. These requests are separate from optional analytics. The site does not connect to a rendering service.</p></div></section></div></div></>}
 const page:PageProps={href,saved,onSave:toggleSave,measurement};
 const cards={href,saved,onSave:toggleSave};
 let content:React.ReactNode;
 if(route.type==='home')content=<>
  <section className="brand-hero" aria-labelledby="home-title">
   <div className="brand-hero-copy">
    <p className="eyebrow">An open video case wall</p>
    <h1 id="home-title"><span className="hero-code">AI + code<i>.</i></span><span className="hero-video">Video cases.</span></h1>
    <p className="brand-hero-description">{unifiedCases.length.toLocaleString('en-US')} real videos built with AI and code — curated sources, interactive rebuilds, open-source repos, and community demos. Scroll to preview live, click any frame for source.</p>
    <form className="hero-search" role="search" action={href('library/')} method="get">
     <input type="search" name="q" aria-label="Search video cases" placeholder="Search Remotion, Three.js, shader, rebuild…"/>
     <button type="submit" className="button primary">Search</button>
    </form>
    <div className="hero-quick-tags" aria-label="Popular filters">
     <a href={href('library/?view=rebuilds')}>Live rebuilds</a>
     <a href={href('library/?view=repos')}>Open-source repos</a>
     <a href={href('library/?stack=remotion')}>Remotion</a>
     <a href={href('library/?stack=threejs')}>Three.js</a>
     <a href={href('library/?stack=blender')}>Blender</a>
     <a href={href('library/?genre=product-demo')}>Product demo</a>
     <a href={href('tools/')}>Tools &amp; prompts</a>
    </div>
   </div>
   <figure className="brand-hero-art">
    <HeroMotion/>
    <figcaption>Six-second browser canvas loop — drawn frame by frame, no video file. Drag the playhead.</figcaption>
   </figure>
  </section>
  <section className="collection-signal" aria-label="The collection in numbers">
   <ul className="signal-stats home-wall-stage">
    <li><a className="signal-link" href={href('library/')}><b>{unifiedCases.length.toLocaleString('en-US')}</b><span>video cases</span></a></li>
    <li><a className="signal-link" href={href('library/?view=curated')}><b>{unifiedViewCount('curated')+unifiedViewCount('stills')}</b><span>curated source</span></a></li>
    <li><a className="signal-link" href={href('library/?view=rebuilds')}><b>{unifiedViewCount('rebuilds')}</b><span>live rebuilds</span></a></li>
    <li><a className="signal-link" href={href('library/?view=repos')}><b>{unifiedViewCount('repos')}</b><span>open-source repos</span></a></li>
    <li><a className="signal-link" href={href('tools/')}><b>{libraryViewCount('tools')}</b><span>tools &amp; prompts</span></a></li>
   </ul>
  </section>
  <HomeMasonryWall href={href} measurement={measurement}/>
  <HomeBottomRail href={href}/>
 </>;
else if(route.type==='library')content=<Library {...page}/>;
 else if(route.type==='tools')content=<ToolsPage {...page}/>;
 else if(route.type==='resource')content=<ResourceDetail id={route.id} {...page}/>;
 else if(route.type==='projects')content=<Projects/>;
 else if(route.type==='project'){const p=projects.find(p=>p.id===route.id)!;const items=resources.filter(r=>r.project_id===p.id);const caseItems=items.filter(isCore);const toolItems=items.filter(isReference);content=<><nav className="breadcrumbs" aria-label="Breadcrumb"><a href={href('projects/')}>Projects</a><span>/</span><span>{p.name}</span></nav><Intro label="SOURCE PROJECT" title={p.name} text="Selected reusable video cases and supporting tools from this project, with specific artifact links and review notes."/><div className="page-actions"><External href={p.url} className="button primary">Visit original project</External><a href={href('projects/')}>All projects →</a></div>{caseItems.length>0&&toolItems.length>0?<><section className="section project-subsection"><div className="section-heading"><h2>Video cases <span className="count-small">{caseItems.length}</span></h2></div><CardGrid {...cards} items={caseItems}/></section><section className="section project-subsection"><div className="section-heading"><h2>Tools &amp; prompts <span className="count-small">{toolItems.length}</span></h2></div><CardGrid {...cards} items={toolItems} showCaseCounts/></section></>:<CardGrid {...cards} items={items} showCaseCounts={toolItems.length>0}/>}</>;}
 else if(route.type==='collections')content=<><Intro label="START WITH YOUR STORY" title="A direction for every idea." text="Six use-case collections pairing hand-picked starting points with matching video cases across the catalog. Pick what you want to make first."/><CollectionCards/></>;
 else if(route.type==='collection'){const c=collections.find(c=>c.id===route.id)!;const pinned=c.featuredIds.map(id=>resources.find(r=>r.id===id)!);const rest=c.ids.slice(c.featuredIds.length).map(id=>resources.find(r=>r.id===id)!);content=<><nav className="breadcrumbs" aria-label="Breadcrumb"><a href={href('collections/')}>Use cases</a><span>/</span><span>{c.name}</span></nav><Intro label="CURATED USE CASE" title={c.name} text={c.description}/><div className="collection-banner"><span>{c.symbol}</span><p>{c.caption}</p><b>{c.ids.length} cases · {pinned.length} curated starters</b></div><section className="collection-section"><div className="section-heading"><div><p className="eyebrow">EDITOR PICKS</p><h2>Curated starting points <span className="count-small">{pinned.length}</span></h2></div><a href={href(`library/?use=${c.id}`)}>Filter in library <Arrow/></a></div><CardGrid {...cards} items={pinned}/></section>{rest.length>0&&<section className="section collection-section"><div className="section-heading"><div><p className="eyebrow">MATCHING BY GENRE · {c.genres.map(formatTagLabel).join(' / ')}</p><h2>More {c.name.toLowerCase()} <span className="count-small">{rest.length}</span></h2></div><a href={href(`library/?view=cases&genre=${c.genres.join(',')}`)}>Watch motion cases only <Arrow/></a></div><CardGrid {...cards} items={rest}/></section>}</>;}
 else if(route.type==='spotlight')content=route.id===ASTRA_SPOTLIGHT_ID?<AstraSpotlightPage href={href}/>:<FableSpotlightPage href={href}/>;
 else if(route.type==='spotlight-projects')content=route.id===ASTRA_SPOTLIGHT_ID?<AstraResearchProjectsPage href={href}/>:<FableResearchProjectsPage href={href}/>;
 else if(route.type==='about')content=<About/>;
 else if(route.type==='saved')content=<><Intro label="YOUR SHORTLIST" title="Keep the good stuff." text="Resources you saved in this browser. No account required; clearing browser storage removes this list."/>{saved.length?<CardGrid {...cards} items={resources.filter(r=>saved.includes(r.id))}/>:<div className="empty"><strong>Your next idea is out there.</strong><p>Use the star on a resource to save it here.</p><a className="button primary" href={href('library/')}>Explore the library ↗</a></div>}</>;
 else content=<><Intro label="404 / FRAME NOT FOUND" title="This shot is missing." text="The page may have moved, or the address may be incorrect."/><a className="button primary" href={href('library/')}>Back to the library ↗</a></>;
 function trackLink(event:React.MouseEvent<HTMLDivElement>){
  if(event.defaultPrevented||(event.type==='click'?event.button!==0:event.button!==1))return;
  const anchor=(event.target as Element).closest<HTMLAnchorElement>('a[href]');
  if(!anchor)return;
  const placement=anchor.closest('header')?'header':anchor.closest('footer')?'footer':anchor.closest('.brand-hero')?'hero':anchor.closest('#sources')?'review_sources':anchor.closest('.source-panel')?'source_panel':anchor.closest('.preview-details')?'gallery_preview':anchor.closest('.fable-spotlight')?'home_spotlight':anchor.closest('.research-repos')?'spotlight':anchor.closest('.spotlight-index')?'spotlight':anchor.closest('.featured-gallery')?'home_featured':route.type==='home'?'home_gallery':route.type==='tools'?'tools':route.type==='spotlight'||route.type==='spotlight-projects'?'spotlight':route.type==='resource'?'resource_detail':route.type==='collection'?'collection':route.type==='project'?'project':route.type==='saved'?'saved':route.type==='about'?'about':'library';
  const action=navigationAction(anchor.href,window.location.origin,base,anchor.closest<HTMLElement>('[data-resource-id]')?.dataset.resourceId,anchor.dataset.primaryResource);
  if(!action)return;
  if(action.event==='open_resource'){trackEvent('open_resource',{...resourceParams(action.resource),destination_domain:action.destination_domain,placement});return;}
  if(action.event==='select_resource'){trackEvent('select_resource',{...resourceParams(action.resource),placement});return;}
  if(action.event==='suggest_resource_click'){trackEvent('suggest_resource_click',{destination_domain:action.destination_domain,placement});return;}
  trackEvent('outbound_click',{...(action.resource?resourceParams(action.resource):{}),destination_domain:action.destination_domain,placement});
 }
 return <div className={`site-shell${route.type==='home'?' home-site':''}`} onClick={trackLink} onAuxClick={trackLink}>
  <a className="skip-link" href="#main">Skip to content</a>
  <header className="site-header">
   <a className="brand" href={href()} aria-label="Awesome Code Video home">
    <BrandMark/><span className="brand-wordmark">Awesome Code Video</span>
   </a>
   <button className="menu-toggle" aria-expanded={menu} aria-controls="site-navigation" onClick={()=>setMenu(!menu)}>Menu {menu?'−':'+'}</button>
   <nav id="site-navigation" className={menu?'open':''} aria-label="Main navigation">
    <a aria-current={route.type==='library'?'page':route.type==='resource'&&isCore(resources.find(r=>r.id===route.id)!)?'true':undefined} href={href('library/')}>Library</a>
    <a aria-current={route.type==='collections'?'page':route.type==='collection'?'true':undefined} href={href('collections/')}>Use cases</a>
    <a aria-current={route.type==='tools'?'page':route.type==='resource'&&isReference(resources.find(r=>r.id===route.id)!)?'true':undefined} href={href('tools/')}>Tools</a>
    <a aria-current={route.type==='projects'?'page':route.type==='project'?'true':undefined} href={href('projects/')}>Projects</a>
    <a aria-current={route.type==='about'?'page':undefined} href={href('about/')}>About</a>
   </nav>
   <div className="header-tools">
    <a href={href('saved/')} className="saved-nav" aria-current={route.type==='saved'?'page':undefined} aria-label={`Saved resources (${saved.length})`}>☆<span>{saved.length}</span></a>
    <External href={repo} className="github-link">GitHub</External>
   </div>
  </header>
  <main id="main" className={`main ${route.type==='home'?'home-main':''}`}>{content}</main>
  <footer className="footer">
   <div className="footer-top">
    <a className="brand" href={href()}><BrandMark/><span className="brand-wordmark">Awesome Code Video</span></a>
    <p>Curated resources for<br/>videos made with AI + code.</p>
    <div><a href={href('tools/')}>Tools &amp; workflows ↗</a><a href={href('about/')}>Selection standard ↗</a><External href={`${repo}/issues/new/choose`}>Suggest a resource</External><External href={`${repo}/blob/main/README.zh-CN.md`}>中文清单</External></div>
   </div>
   <div className="footer-bottom"><span>AN INDEPENDENT, OPEN COLLECTION.</span><span>Catalog: CC0 · Upstream materials retain their own terms.</span><External href={repo}>Made to be shared</External></div>
   <PrivacyChoices base={base}/>
  </footer>
  <div className="sr-only" role="status">{saveStatus}</div>
 </div>;
}
