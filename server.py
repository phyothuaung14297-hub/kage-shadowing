"""KAGE V4.1: segmented 30-minute Gemini lesson prototype; server-side key only."""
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

import urllib.request, urllib.error
from collections import deque
REQUESTS=deque()
MODEL='gemini-3.5-flash-lite'

def clean_ai_cues(obj, start=0, end=300):
    cues=[]
    if not isinstance(obj,dict) or not isinstance(obj.get('cues'),list):raise ValueError('Invalid AI lesson')
    for c in obj['cues']:
        try:
            a,b=float(c['start']),float(c['end']);t=c['text'].strip();mm=c['mm'].strip()
            if math.isfinite(a) and math.isfinite(b) and 0<=a<b<=end-start+0.5 and t and mm and re.search(r'[\u3040-\u30ff\u3400-\u9fff]',t) and re.search(r'[\u1000-\u109f]',mm):cues.append({'start':round(start+a,3),'end':round(min(end,start+b),3),'text':t,'mm':mm})
        except (TypeError,ValueError,KeyError,AttributeError):continue
    cues.sort(key=lambda c:c['start'])
    for i,c in enumerate(cues[:-1]):c['end']=min(c['end'],cues[i+1]['start'])
    cues=[c for c in cues if c['end']-c['start']>=.1][:300]
    if not cues:raise ValueError('No Japanese/Burmese lines returned')
    try:
        from pykakasi import kakasi
        kks=kakasi()
        for c in cues:c['ruby']=[{'text':x['orig'],'reading':x['hira']} for x in kks.convert(c['text'])]
    except ImportError:pass
    return cues

def ai_lesson(video_id,start=0,end=300):
    key=os.getenv('GEMINI_API_KEY','').strip()
    if not key:raise ValueError('AI key not configured')
    now=time.monotonic()
    with LOCK:
        while REQUESTS and REQUESTS[0]<now-86400:REQUESTS.popleft()
        if len(REQUESTS)>=12:raise ValueError('Daily demo limit reached (12 segment requests)')
        REQUESTS.append(now)
    prompt=('For Japanese language shadowing, analyze only the provided video. For the supplied clipped interval ONLY, transcribe audible Japanese in short natural sentences with start and end times in decimal seconds RELATIVE TO THE BEGINNING OF THIS CLIP (0 is the clip start), and translate each sentence faithfully into Burmese (Myanmar). Do not invent speech, timing or translations. Omit unclear speech. If no access or no Japanese return an empty cues array. Return JSON only.')
    schema={'type':'OBJECT','properties':{'cues':{'type':'ARRAY','items':{'type':'OBJECT','properties':{'start':{'type':'NUMBER'},'end':{'type':'NUMBER'},'text':{'type':'STRING'},'mm':{'type':'STRING'}},'required':['start','end','text','mm']}}},'required':['cues']}
    data={'contents':[{'parts':[{'fileData':{'fileUri':'https://www.youtube.com/watch?v='+video_id},'videoMetadata':{'startOffset':str(start)+'s','endOffset':str(end)+'s'}},{'text':prompt}]}],'generationConfig':{'temperature':0,'maxOutputTokens':16384,'responseMimeType':'application/json','responseSchema':schema}}
    req=urllib.request.Request('https://generativelanguage.googleapis.com/v1beta/models/'+MODEL+':generateContent',data=json.dumps(data).encode(),headers={'x-goog-api-key':key,'Content-Type':'application/json'},method='POST')
    try:
        with urllib.request.urlopen(req,timeout=90) as f:out=json.load(f)
    except urllib.error.HTTPError as e:raise ValueError('Gemini HTTP '+str(e.code)) from None
    candidate=(out.get('candidates') or [{}])[0]
    if candidate.get('finishReason')!='STOP':raise ValueError('Incomplete AI output')
    obj=json.loads(''.join(p.get('text','') for p in candidate.get('content',{}).get('parts',[]) if not p.get('thought')))
    return {'mode':'captions','source':'gemini','approximate':True,'coverage_seconds':end,'segment_start':start,'segment_end':end,'cues':clean_ai_cues(obj,start,end)}


def lesson(video_id,start=0,end=300):
    if not ID.fullmatch(video_id):return 400,{'mode':'error','error':'Invalid YouTube ID'}
    if not isinstance(start,int) or not isinstance(end,int) or start<0 or start%300 or not start<end<=min(start+300,1800):return 400,{'mode':'error','error':'Invalid interval'}
    cache_key=(video_id,start,end)
    if not os.getenv('GEMINI_API_KEY'):return 200,{'mode':'error','error':'AI service not configured'}
    with LOCK:
        cached=CACHE.get(cache_key)
        if cached and cached[0]>time.monotonic():return 200,cached[1]
    if not SLOT.acquire(blocking=False):return 503,{'mode':'error','error':'AI service busy'}
    try:
        try: result=ai_lesson(video_id,start,end)
        except Exception as e:
            result={'mode':'error','error':str(e) if isinstance(e,ValueError) and str(e).startswith(('Gemini HTTP ','Daily demo','No Japanese','Incomplete AI','AI key','Invalid AI')) else 'AI lesson unavailable','code':type(e).__name__}
            print('Caption unavailable:',type(e).__name__,flush=True)
        with LOCK:
            if len(CACHE)>=64:CACHE.pop(next(iter(CACHE)))
            CACHE[cache_key]=(time.monotonic()+(1800 if result['mode']=='captions' else 120),result)
        return 200,result
    finally:SLOT.release()

class Handler(BaseHTTPRequestHandler):
    def respond(self,status,body,typ):
        self.send_response(status);self.send_header('Content-Type',typ);self.send_header('Content-Length',str(len(body)));self.send_header('X-Content-Type-Options','nosniff');self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(body)
    def j(self,status,data):self.respond(status,json.dumps(data,ensure_ascii=False).encode(),'application/json; charset=utf-8')
    def do_GET(self):
        u=urlparse(self.path)
        if u.path in ('/','/index.html'):self.respond(200,(ROOT/'index.html').read_bytes(),'text/html; charset=utf-8')
        elif u.path=='/api/health':self.j(200,{'ok':True,'version':'4.1','max_video_seconds':1800,'gemini_configured':bool(os.getenv('GEMINI_API_KEY'))})
        elif u.path=='/api/lesson':
            q=parse_qs(u.query)
            try:start=int(q.get('start',['0'])[0]);end=int(q.get('end',['300'])[0])
            except ValueError:self.j(400,{'mode':'error','error':'Invalid interval'});return
            self.j(*lesson(q.get('id',[''])[0],start,end))
        else:self.j(404,{'error':'Not found'})
if __name__=='__main__':ThreadingHTTPServer(('0.0.0.0',int(os.getenv('PORT','8765'))),Handler).serve_forever()
