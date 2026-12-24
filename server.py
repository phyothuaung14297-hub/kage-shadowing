"""KAGE V5: resumable 30-minute Gemini lesson prototype; server-side key only."""
import json, os, re, math, time, threading
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs
ROOT=Path(__file__).resolve().parent
ID=re.compile(r'[A-Za-z0-9_-]{11}\Z')
CACHE={}; LOCK=threading.Lock(); SLOT=threading.BoundedSemaphore(1)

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
MODEL=os.getenv('GEMINI_MODEL','gemini-3.5-flash-lite')

KANJI=re.compile(r'[\u3400-\u9fff々〆]')
HIRAGANA=re.compile(r'[ぁ-ゖー]+\Z')

def safe_ruby(text, parts):
    # Only model-provided contextual readings, and only for actual kanji-containing spans.
    if not isinstance(parts,list) or any(not isinstance(x,dict) or not isinstance(x.get('text'),str) for x in parts):return [{'text':text,'reading':''}]
    if ''.join(x['text'] for x in parts)!=text:return [{'text':text,'reading':''}]
    out=[]
    for x in parts:
        t=x['text'];r=x.get('reading','')
        if not isinstance(r,str) or not KANJI.search(t) or not HIRAGANA.fullmatch(r) or len(r)>60:r=''
        out.append({'text':t,'reading':r})
    return out

def clean_ai_cues(obj,start=0,end=300):
    if not isinstance(obj,dict) or not isinstance(obj.get('cues'),list):raise ValueError('Invalid AI lesson')
    length=end-start
    if type(obj.get('processed_until')) not in (int,float) or not math.isfinite(obj['processed_until']) or not length-1<=obj['processed_until']<=length+1:raise ValueError('Incomplete AI interval; retry this part')
    cues=[];bad=0
    for c in obj['cues']:
        try:
            a,b=float(c['start']),float(c['end']);t=c['text'].strip();mm=c['mm'].strip()
            if not (math.isfinite(a) and math.isfinite(b) and 0<=a<b<=length+.5 and a<length and t and mm and len(t)<=500 and len(mm)<=1500 and re.search(r'[\u3040-\u30ff\u3400-\u9fff]',t) and re.search(r'[\u1000-\u109f]',mm)):raise ValueError('invalid cue')
            if mm.endswith(('…','...','....')) and not t.endswith(('…','...')):raise ValueError('possible truncated translation')
            cues.append({'start':round(start+a,3),'end':round(min(end,start+b),3),'text':t,'mm':mm,'ruby':safe_ruby(t,c.get('ruby'))})
        except (TypeError,ValueError,KeyError,AttributeError):bad+=1
    if bad:raise ValueError('Incomplete AI translation or timing; retry this part')
    cues.sort(key=lambda c:c['start'])
    for i,c in enumerate(cues[:-1]):c['end']=min(c['end'],cues[i+1]['start'])
    if any(c['end']-c['start']<.1 for c in cues):raise ValueError('Invalid AI timing; retry this part')
    if len(cues)>300:raise ValueError('Incomplete AI output; too many lines')
    if cues and obj.get('no_japanese_speech') is True:raise ValueError('Invalid AI silence flag')
    if not cues and obj.get('no_japanese_speech') is not True:raise ValueError('No Japanese/Burmese lines returned')
    if cues and cues[-1]['end']<end-25 and obj.get('tail_silence') is not True:raise ValueError('Incomplete AI interval; missing end of segment')
    return cues

def ai_lesson(video_id,start=0,end=300):
    key=os.getenv('GEMINI_API_KEY','').strip()
    if not key:raise ValueError('AI key not configured')
    now=time.monotonic()
    with LOCK:
        while REQUESTS and REQUESTS[0]<now-86400:REQUESTS.popleft()
        if len(REQUESTS)>=12:raise ValueError('Daily demo limit reached (12 segment requests)')
        REQUESTS.append(now)
    prompt=('For Japanese shadowing, analyze the entire supplied clipped interval from beginning to end, not just the beginning. '
            'Transcribe audible Japanese faithfully, using short natural sentence or clause units (roughly 2–12 seconds), with start/end decimal seconds RELATIVE TO CLIP START (0). '
            'Translate each complete unit into natural Burmese, preserving the whole meaning; never truncate or summarize. Do not invent speech. Omit unclear speech. '
            'For ruby, split each Japanese sentence into exact original text spans in order; annotate only kanji-containing spans with contextual hiragana readings based on the spoken audio. '
            'For kana, katakana, punctuation or uncertain readings, reading must be empty. Do not alter original text. For example 今日は meaning today uses きょう for 今日, は remains plain; greetings can have a different reading. '
            'processed_until is the number of seconds actually analyzed, not a guessed target. tail_silence is true only if the rest of the clip after the final cue contains no intelligible Japanese. no_japanese_speech is true only if no intelligible Japanese was heard anywhere in this clip. Return JSON only.')
    span={'type':'OBJECT','properties':{'text':{'type':'STRING'},'reading':{'type':'STRING'}},'required':['text','reading']}
    schema={'type':'OBJECT','properties':{'processed_until':{'type':'NUMBER'},'tail_silence':{'type':'BOOLEAN'},'no_japanese_speech':{'type':'BOOLEAN'},'cues':{'type':'ARRAY','items':{'type':'OBJECT','properties':{'start':{'type':'NUMBER'},'end':{'type':'NUMBER'},'text':{'type':'STRING'},'mm':{'type':'STRING'},'ruby':{'type':'ARRAY','items':span}},'required':['start','end','text','mm','ruby']}}},'required':['processed_until','tail_silence','no_japanese_speech','cues']}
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
    if not isinstance(video_id,str) or not ID.fullmatch(video_id):return 400,{'mode':'error','error':'Invalid YouTube ID'}
    if type(start) is not int or type(end) is not int or start<0 or start%300 or not start<end<=min(start+300,1800):return 400,{'mode':'error','error':'Invalid interval'}
    cache_key=(video_id,start,end)
    with LOCK:
        cached=CACHE.get(cache_key)
        if cached and cached[0]>time.monotonic():return 200,cached[1]
    if not os.getenv('GEMINI_API_KEY'):return 503,{'mode':'error','error':'AI service not configured','retryable':False}
    if not SLOT.acquire(blocking=False):return 503,{'mode':'error','error':'AI service busy','retryable':True}
    try:
        # Recheck cache after taking the single-flight slot.
        with LOCK:
            cached=CACHE.get(cache_key)
            if cached and cached[0]>time.monotonic():return 200,cached[1]
        try:result=ai_lesson(video_id,start,end)
        except Exception as e:
            msg=str(e) if isinstance(e,ValueError) else 'AI connection unavailable'
            safe=msg if msg.startswith(('Gemini HTTP ','Daily demo','No Japanese','Incomplete AI','AI key','Invalid AI')) else 'AI connection unavailable' if isinstance(e,(TimeoutError,urllib.error.URLError)) else 'AI lesson unavailable'
            retryable=any(safe==f'Gemini HTTP {n}' for n in (500,502,503,504)) or safe.startswith(('Incomplete AI','Invalid AI','No Japanese')) or isinstance(e,(TimeoutError,urllib.error.URLError))
            code=429 if safe.startswith('Daily demo') or safe=='Gemini HTTP 429' else 403 if safe in ('Gemini HTTP 401','Gemini HTTP 403') else 503 if retryable else 422
            print('Lesson failed:',video_id,start,end,safe,flush=True)
            # Never cache failures; only the failed interval needs another request.
            return code,{'mode':'error','error':safe,'retryable':retryable}
        with LOCK:
            if len(CACHE)>=128:CACHE.pop(next(iter(CACHE)))
            CACHE[cache_key]=(time.monotonic()+86400,result)
        return 200,result
    finally:SLOT.release()


class Handler(BaseHTTPRequestHandler):
    def respond(self,status,body,typ):
        self.send_response(status);self.send_header('Content-Type',typ);self.send_header('Content-Length',str(len(body)));self.send_header('X-Content-Type-Options','nosniff');self.send_header('Cache-Control','no-store');self.end_headers()
        try:self.wfile.write(body)
        except (BrokenPipeError,ConnectionResetError):pass
    def j(self,status,data):self.respond(status,json.dumps(data,ensure_ascii=False).encode(),'application/json; charset=utf-8')
    def do_GET(self):
        u=urlparse(self.path)
        if u.path in ('/','/index.html'):self.respond(200,(ROOT/'index.html').read_bytes(),'text/html; charset=utf-8')
        elif u.path=='/api/health':self.j(200,{'ok':True,'version':'5.1','max_video_seconds':1800,'gemini_configured':bool(os.getenv('GEMINI_API_KEY'))})
        elif u.path=='/api/lesson':
            q=parse_qs(u.query)
            try:start=int(q.get('start',['0'])[0]);end=int(q.get('end',['300'])[0])
            except ValueError:self.j(400,{'mode':'error','error':'Invalid interval'});return
            self.j(*lesson(q.get('id',[''])[0],start,end))
        else:self.j(404,{'error':'Not found'})
if __name__=='__main__':ThreadingHTTPServer(('0.0.0.0',int(os.getenv('PORT','8765'))),Handler).serve_forever()
