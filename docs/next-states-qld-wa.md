# Next: finish Queensland and Western Australia (January 2027)

**Status (29 Dec 2026):** every state and territory is on the map. QLD and WA are there with only their
city areas from Google (Perth; Brisbane / Gold Coast / Sunshine Coast; Townsville; Cairns), plus all their
OpenStreetMap stores; the site says "cities only so far" for them (`PARTIAL_STATES` in `site/app.js`).
The city run found 212 QLD and 83 WA Google stores and used 543 requests; December ended at 4,596 of 5,000.

**Why it waits:** Google gives 5,000 free Places Text Search requests a month, and December is used up.
The regional QLD + WA cells need 2,975 first-page searches, about 3,100-3,500 requests in all, which fits
in January's free 5,000. `fetch_google.py` stops by itself at 5,000 in a month (`MONTHLY_CAP`), counting
months in US Pacific time like Google does, so a run can't go past the free allowance.

## Steps

1. **Check this month's usage first** (should be ~0 in a new month). From Git Bash:

   ```sh
   export CLOUDSDK_PYTHON="/c/Users/maxcr/AppData/Local/Google/Cloud SDK/google-cloud-sdk/platform/bundledpython/python.exe"
   curl -s -G "https://monitoring.googleapis.com/v3/projects/gofoo-516012/timeSeries" \
     -H "Authorization: Bearer $(gcloud auth print-access-token)" \
     --data-urlencode 'filter=metric.type="serviceruntime.googleapis.com/api/request_count" AND resource.type="consumed_api" AND resource.labels.service="places.googleapis.com"' \
     --data-urlencode "interval.startTime=2027-01-01T08:00:00Z" \
     --data-urlencode "interval.endTime=$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
     --data-urlencode "aggregation.alignmentPeriod=2678400s" \
     --data-urlencode "aggregation.perSeriesAligner=ALIGN_SUM" \
     --data-urlencode "aggregation.crossSeriesReducer=REDUCE_SUM"
   ```

   (gcloud 469 crashes on the system Python 3.14; `CLOUDSDK_PYTHON` points it at its bundled Python.
   The Places key lives in project `gofoo-516012`.) The script's own count is in
   `data/raw/google/usage.json` (`months`).

2. **Fetch the rest from Google:** `python scripts/fetch_google.py` (without `--cities-only`). Everything
   already searched comes from the cache. If it pauses at the monthly cap, run it again next month.

3. **Rebuild the site's stores:** `python scripts/fetch_stores.py --input data/raw/overpass.json`
   (set `PYTHONIOENCODING=utf-8` if the console chokes on a store name).

4. **Mark QLD and WA complete:** empty `PARTIAL_STATES` in `site/app.js` (the "cities only so far" note
   then disappears), and update the comment on `SITE_STATES` in `scripts/fetch_stores.py`.

5. Regenerate the preview (`python scripts/make_preview.py`), run `python -m pytest tests -q`, check QLD
   and WA in the browser (`python -m http.server 8765 -d site`), then commit and push (a push to main
   redeploys maxcraig.me). Delete this file and the README line that links to it.

Already done (no need to repeat): OSM stores for QLD/WA (`data/raw/overpass_qld.json`, `overpass_wa.json`),
their suburbs, and their outlines clipped to OSM coastline (`data/raw/coastline_qld.json`, `coastline_wa.json`;
`COASTLINES` in `scripts/build_outline.py`). The raw files are not in git: if they are missing, the Overpass
queries are in `scripts/fetch_stores.py` (`state_query`) and the `build_outline.py` docstring; Python can't
verify the Overpass certificates on this machine, so fetch them with curl.
