#!/usr/bin/env python3
"""Bundle static upstream preview images. Requires Pillow and curl.

Animated GIF/WebP previews keep their upstream URL; the gallery uses a small
local still, so loading the gallery does not depend on upstream image hosts.
"""
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
from pathlib import Path
import subprocess
from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[1]

def capture(resource):
    source = resource['preview']['url']
    cache = ROOT / '.cache/image-previews' / hashlib.sha256(source.encode()).hexdigest()
    cache.parent.mkdir(parents=True, exist_ok=True)
    if not cache.exists():
        partial = cache.with_suffix('.'+resource['id']+'.part')
        subprocess.run(['curl','-fsSL','--retry','2','--continue-at','-','--connect-timeout','15','--max-time','180','-o',str(partial),source],check=True,capture_output=True,timeout=600)
        partial.replace(cache)
    with Image.open(cache) as original:
        frames = getattr(original, 'n_frames', 1)
        frame = int((frames-1)*.4)
        original.seek(frame)
        image = ImageOps.exif_transpose(original).convert('RGB')
        image.thumbnail((640,640))
        path = ROOT / 'web/public/previews' / (resource['id']+'.webp')
        image.save(path,'WEBP',quality=82)
    return dict(resource_id=resource['id'],source_url=source,poster='/previews/'+path.name,
                source_sha256=hashlib.sha256(cache.read_bytes()).hexdigest(),frame_index=frame,frame_count=frames,
                poster_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                license=resource['preview']['license'],attribution=resource['preview']['attribution'])

def main():
    cases_path = ROOT / 'data/cases.json'
    tools_path = ROOT / 'data/tools.json'
    prov_path = ROOT / 'data/media-provenance.json'
    cases_doc = json.loads(cases_path.read_text())
    tools = json.loads(tools_path.read_text())
    prov = json.loads(prov_path.read_text()) if prov_path.exists() else {}

    targets = []
    for c in cases_doc['items']:
        if c.get('tier') == 'curated' and c.get('media', {}).get('kind') == 'thumb_link':
            m = c['media']
            targets.append({
                'id': c['id'],
                'preview': {'url': m['url'], 'license': m.get('license', c.get('license', '')), 'attribution': m.get('attribution', c.get('attribution', ''))},
                '_set_poster': lambda post, obj=m: obj.__setitem__('poster', post),
            })
    for r in tools:
        if r.get('preview', {}).get('kind') == 'thumb_link':
            p = r['preview']
            targets.append({
                'id': r['id'],
                'preview': p,
                '_set_poster': lambda post, obj=p: obj.__setitem__('poster', post),
            })

    records = {r['resource_id']: r for r in prov.get('image_posters', [])}
    failed = []
    with ThreadPoolExecutor(max_workers=12) as pool:
        jobs = {pool.submit(capture, r): r for r in targets}
        for job in as_completed(jobs):
            r = jobs[job]
            try:
                record = job.result()
                records[r['id']] = record
                r['_set_poster'](record['poster'])
                print('OK', r['id'], flush=True)
            except Exception as error:
                failed.append(r['id'])
                print('FAILED', r['id'], str(error), flush=True)
    prov['image_posters'] = sorted(records.values(), key=lambda r: r['resource_id'])
    prov_path.write_text(json.dumps(prov, ensure_ascii=False, indent=2) + '\n')
    cases_path.write_text(json.dumps(cases_doc, ensure_ascii=False, indent=2) + '\n')
    tools_path.write_text(json.dumps(tools, ensure_ascii=False, indent=2) + '\n')
    print('Completed', len(targets) - len(failed), '/', len(targets), flush=True)
    if failed:
        raise SystemExit(1)

if __name__=='__main__':main()
