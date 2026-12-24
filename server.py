"""KAGE local application. Run: python server.py"""
import os, json, re, html, urllib.request, urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs, urlencode
ROOT = Path(__file__).resolve().parent

def add_reading(cues):
    try:
        import pykakasi
        kks = pykakasi.kakasi()
        for cue in cues:
            cue['ruby'] = [{'text': part['orig'], 'reading': part['hira']} for part in kks.convert(cue['text'])]
    except ImportError:
        pass
    return cues

def transcript(video_id):
    from youtube_transcript_api import YouTubeTranscriptApi
    result = YouTubeTranscriptApi().fetch(video_id, languages=['ja','ja-JP'])
    cues = [{'start': float(x.start), 'end': float(x.start+x.duration), 'text': x.text} for x in result if x.duration > 0 and x.text.strip()]
    return {'language': result.language_code, 'cues': add_reading(cues)}

def translate(texts):
    if os.getenv('ENABLE_PUBLIC_TRANSLATION','0') != '1':
        raise ValueError('Public translation is disabled until the operator configures a quota-protected API.')
    key = os.environ.get('GOOGLE_TRANSLATE_API_KEY')
    if not key:
        raise ValueError('Set GOOGLE_TRANSLATE_API_KEY on your local server to enable translation.')
    url = 'https://translation.googleapis.com/language/translate/v2?' + urlencode({'key':key})
    body = json.dumps({'q':texts,'source':'ja','target':'my','format':'text'},ensure_ascii=False).encode()
    req = urllib.request.Request(url, data=body, headers={'Content-Type':'application/json'}, method='POST')
    try:
        with urllib.request.urlopen(req,timeout=35) as response:
            result=json.load(response)
    except urllib.error.HTTPError as e:
        raise ValueError('Google Translate API returned HTTP '+str(e.code)) from None
    return [html.unescape(t['translatedText']) for t in result['data']['translations']]

class Handler(BaseHTTPRequestHandler):
    def json_response(self, data, status=200):
        body=json.dumps(data,ensure_ascii=False).encode('utf-8')
        self.send_response(status); self.send_header('Content-Type','application/json; charset=utf-8'); self.send_header('Cache-Control','no-store'); self.send_header('Content-Length',str(len(body))); self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        u=urlparse(self.path)
        if u.path in ('/','/index.html'):
            body=(ROOT/'index.html').read_bytes(); self.send_response(200); self.send_header('Content-Type','text/html; charset=utf-8'); self.send_header('Content-Length',str(len(body))); self.end_headers(); self.wfile.write(body); return
        if u.path=='/api/health':
            self.json_response({'ok':True,'translation_configured':bool(os.environ.get('GOOGLE_TRANSLATE_API_KEY')) and os.getenv('ENABLE_PUBLIC_TRANSLATION','0') == '1'}); return
        if u.path=='/api/transcript':
            video_id=parse_qs(u.query).get('id',[''])[0]
            if not re.fullmatch(r'[A-Za-z0-9_-]{11}',video_id): self.json_response({'error':'Invalid YouTube ID'},400); return
            try: self.json_response(transcript(video_id))
            except ImportError: self.json_response({'error':'Install requirements.txt to enable auto captions.'},503)
            except Exception as e: self.json_response({'error':f'{type(e).__name__}: Japanese captions unavailable. Import a transcript manually.'},422)
            return
        self.json_response({'error':'Not found'},404)
    def do_POST(self):
        if self.path!='/api/translate': self.json_response({'error':'Not found'},404); return
        try:
            size=int(self.headers.get('Content-Length','0'))
            if not 0<size<=100000: raise ValueError('Invalid request size')
            texts=json.loads(self.rfile.read(size)).get('texts')
            if not isinstance(texts,list) or not 0<len(texts)<=40 or any(not isinstance(x,str) or not 0<len(x)<=4000 for x in texts): raise ValueError('Invalid translation batch')
            self.json_response({'translations':translate(texts)})
        except ValueError as e: self.json_response({'error':str(e)},400)
        except Exception as e: self.json_response({'error':'Translation service unavailable ('+type(e).__name__+').'},502)

if __name__=='__main__':
    port=int(os.getenv('PORT','8765'))
    print(f'KAGE is running at http://localhost:{port}',flush=True)
    ThreadingHTTPServer((os.getenv('HOST','0.0.0.0'),port),Handler).serve_forever()
