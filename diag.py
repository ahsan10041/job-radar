import json
import os
import re

import requests

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
LINK_RE = re.compile(r"(?:https?:)?//(?:www\.)?rozee\.pk/([a-z0-9%-]+?)-jobs-(\d+)", re.I)

print("=== ROZEE SEARCH")
for url in [
    "https://www.rozee.pk/job/jsearch/q/python%20developer",
    "https://www.rozee.pk/job/jsearch/q/python%20developer/fc/1184",
]:
    try:
        r = requests.get(url, headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"}, timeout=25)
        t = r.text
        print(url, "status", r.status_code, "len", len(t), "final", r.url)
        m = re.search(r"<title>(.*?)</title>", t, re.S)
        print("title:", m.group(1).strip()[:120] if m else None)
        print("link matches:", len(LINK_RE.findall(t.replace("\\/", "/"))), "| 'jobs-' count:", t.count("-jobs-"))
        for kw in ["jobSearch_", "jsonData", "var jobs", "ng-app", "__NEXT_DATA__", "application/json", "cf-chl", "challenge", "captcha", "jid", "permaLink", "title\":"]:
            i = t.find(kw)
            if i >= 0:
                print(f"  [{kw}] @{i}: {t[max(0,i-150):i+250]!r}")
        scripts = re.findall(r"<script[^>]*>(.*?)</script>", t, re.S)
        big = sorted(scripts, key=len, reverse=True)[:3]
        for s in big:
            print("  big script len", len(s), repr(s[:600]))
    except Exception as e:
        print(url, "ERROR", e)

print("=== ROZEE JOB PAGE")
try:
    r = requests.get("https://www.rozee.pk/backend-python-django-developer-lahore-jobs-2003158", headers={"User-Agent": UA}, timeout=25)
    t = r.text
    print("status", r.status_code, "len", len(t))
    m = re.search(r'property="og:title" content="([^"]*)"', t)
    print("og:title:", m.group(1) if m else None)
    for kw in ["Posting Date", "Job Location", "Minimum Experience", "Career Level", "Job Type", "JobPosting"]:
        i = t.find(kw)
        print(f"  [{kw}]", (repr(t[i:i+200]) if i >= 0 else "MISSING"))
except Exception as e:
    print("ERROR", e)

print("=== BAYT PAKISTAN")
try:
    from jobspy import scrape_jobs
    df = scrape_jobs(site_name=["bayt"], search_term="python developer", location="Pakistan", results_wanted=10, hours_old=72, verbose=1)
    print("rows", len(df), "errors", df.attrs.get("errors"))
    if len(df):
        print(df[["title", "company", "location", "date_posted", "job_url"]].head(10).to_string())
except Exception as e:
    print("ERROR", type(e).__name__, e)

print("=== GEMINI MODELS")
try:
    from google import genai
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    names = []
    for m in client.models.list():
        acts = getattr(m, "supported_actions", None) or []
        if "generateContent" in acts:
            names.append(m.name)
    print("\n".join(n for n in names if "flash" in n or "pro" in n))
except Exception as e:
    print("ERROR", type(e).__name__, e)
