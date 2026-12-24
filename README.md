# KAGE V5.1 — audited reliability update

Replace **index.html and server.py together** in the existing KAGE GitHub repository. The existing requirements, Render commands, and GEMINI_API_KEY environment variable continue to work. No new paid dependency or API key is required. Keep Google billing disabled to avoid charges. The application cap remains 12 generation attempts per rolling 24 hours per server process; provider quotas can be lower and this cap resets on restart. Free tier is not an availability guarantee.

- 30-minute maximum, 5-minute segments; two bounded retry attempts for transient errors; 429 stops generation. Failed intervals are not cached on the server. Continue retries only missing intervals, including earlier gaps. Browser cache (up to eight videos), bookmark/history/resume are device-local, not account sync. Browser data clearing removes them.
- AI returns contextual ruby spans; only valid kana readings on kanji-containing spans are shown; malformed readings are omitted. Translation is prompted for complete units and structurally validated, not independently verified. End coverage checks are heuristic, not proof that all audio was transcribed.
- Mobile sticky player and current-line strip, +/-0.5s timing, continuous playback default. Very short/landscape viewports use normal scrolling so controls remain accessible. Words opens an external Jisho dictionary; no inline Burmese definitions. Record uses browser permission and a live waveform; audio can be replayed during that session, no automated pronunciation scoring.
- CC fallback plays YouTube's own CC if present, not a separate extracted transcript. Embed-disabled videos cannot be played in-app; open on YouTube or select another video. Sample button uses the previously tested YUYU URL; no guarantee of availability or free AI quota.

Tests: `python -m unittest -v test_server.py`. Browser checks used a mocked player, API responses and storage on Chromium; actual YouTube/Gemini end-to-end not verified. Use the Render dashboard to confirm latest deploy, then test on a real permitted video.

## V5.1 audit
- Invalid/corrupt cached segments are fetched again; failed storage writes show a notice. Old video requests are canceled client-side on navigation. Pending microphone permission is invalidated when switching video.
- Network timeouts are eligible for bounded retry; authentication/quota errors stop unnecessary requests.
- Final Your Turn interval resumes playback if no next cue is available. Late AI output does not override an existing manual playback position.
- 19 backend tests passed (`python -m unittest test_server test_edge_cases`). Two Chromium mock-player test scripts passed (`python test_browser_fixture.py`, `python test_browser_edges.py`). Actual local HTTP routes checked; Python and JavaScript syntax checks passed.
- No live Gemini/YouTube test has been performed for this release. The 12-call rolling process limit includes retry attempts and is not the same as the provider quota.
