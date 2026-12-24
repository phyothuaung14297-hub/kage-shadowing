"""KAGE: YouTube-only best-effort native captions; no paid service or keys."""
import json, os, re, math, time, threading
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs
ROOT=Path(__file__).resolve().parent
ID=re.compile(r'[A-Za-z0-9_-]{11}\Z')
CACHE={}; LOCK=threading.Lock(); SLOT=threading.BoundedSemaphore(2)

def normalize(items):
    cues=[]
    for x in items:
        try:
            a=float(x.start); b=a+float(x.duration); text=' '.join(x.text.split())
        except (ValueError,TypeError,AttributeError): continue
        if math.isfinite(a) and math.isfinite(b) and a>=0 and b>a and text:
            cues.append({'start':round(a,3),'end':round(b,3),'text':text})
    cues.sort(key=lambda x:x['start'])
    for i,c in enumerate(cues[:-1]):
        if cues[i+1]['start']>c['start']:c['end']=min(c['end'],cues[i+1]['start'])
    return [c for c in cues if c['end']-c['start']>=.1][:3000]

def native(video_id):
    # Only request captions that are available and permitted; never bypass access restrictions.
    from youtube_transcript_api import YouTubeTranscriptApi
    track=YouTubeTranscriptApi().list(video_id).find_transcript(['ja','ja-JP'])
    cues=normalize(track.fetch())
    if not cues:raise ValueError('No timestamped Japanese captions')
    try:
        from pykakasi import kakasi
        kks=kakasi()
        for c in cues:c['ruby']=[{'text':x['orig'],'reading':x['hira']} for x in kks.convert(c['text'])]
    except Exception:pass
    # Use YouTube-provided translation only, if the track offers it. Match timestamps, not indices.
    if track.is_translatable and any(x.get('language_code')=='my' for x in track.translation_languages):
        try:
            translated=normalize(track.translate('my').fetch())
            by_time={round(x['start'],2):x['text'] for x in translated}
            for c in cues:
                mm=by_time.get(round(c['start'],2))
                if mm:c['mm']=mm
        except Exception:pass
    return {'mode':'captions','cues':cues}

def lesson(video_id):
    if not ID.fullmatch(video_id):return 400,{'mode':'error','error':'Invalid YouTube ID'}
    # Optional operator switch: only use where caption extraction is authorized.
    if os.getenv('ENABLE_NATIVE_CAPTIONS','0')!='1':return 200,{'mode':'clips','reason':'Native caption extraction not configured'}
    with LOCK:
        cached=CACHE.get(video_id)
        if cached and cached[0]>time.monotonic():return 200,cached[1]
    if not SLOT.acquire(blocking=False):return 200,{'mode':'clips','reason':'Caption service busy'}
    try:
        try: result=native(video_id)
        except Exception as e:
            result={'mode':'clips','reason':'Japanese captions unavailable','code':type(e).__name__}
            print('Caption unavailable:',type(e).__name__,flush=True)
        with LOCK:
            if len(CACHE)>=64:CACHE.pop(next(iter(CACHE)))
            CACHE[video_id]=(time.monotonic()+(1800 if result['mode']=='captions' else 120),result)
        return 200,result
    finally:SLOT.release()

class Handler(BaseHTTPRequestHandler):
    def respond(self,status,body,typ):
        self.send_response(status);self.send_header('Content-Type',typ);self.send_header('Content-Length',str(len(body)));self.send_header('X-Content-Type-Options','nosniff');self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(body)
    def j(self,status,data):self.respond(status,json.dumps(data,ensure_ascii=False).encode(),'application/json; charset=utf-8')
    def do_GET(self):
        u=urlparse(self.path)
        if u.path in ('/','/index.html'):self.respond(200,(ROOT/'index.html').read_bytes(),'text/html; charset=utf-8')
        elif u.path=='/api/health':self.j(200,{'ok':True,'native_caption_extraction':os.getenv('ENABLE_NATIVE_CAPTIONS','0')=='1'})
        elif u.path=='/api/lesson':self.j(*lesson(parse_qs(u.query).get('id',[''])[0]))
        else:self.j(404,{'error':'Not found'})
if __name__=='__main__':ThreadingHTTPServer(('0.0.0.0',int(os.getenv('PORT','8765'))),Handler).serve_forever()
