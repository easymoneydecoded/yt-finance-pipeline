"""
tiktok_stats.py - Resumen de los videos de TikTok (via Zernio) para comparar espanol e ingles.

Solo lee. Uso: ZERNIO_API_KEY=... python tiktok_stats.py   (o el workflow tiktok-stats.yml)
Los Shorts en espanol llevan los hashtags #bolsa/#inversion (shorts_queue.HASHTAGS_ES).
"""
import json
import os
import statistics as st
from collections import Counter

import requests

KEY = os.environ["ZERNIO_API_KEY"].strip()
H = {"Authorization": f"Bearer {KEY}"}


def get(path: str, **params) -> dict:
    r = requests.get(f"https://zernio.com/api/v1{path}", headers=H, params=params, timeout=60)
    r.raise_for_status()
    return r.json()


def lista(d):
    if isinstance(d, list):
        return d
    for k in ("posts", "data", "items", "results"):
        if isinstance(d.get(k), list):
            return d[k]
    return []


def num(x, *keys):
    for k in keys:
        v = x
        for p in k.split("."):
            v = v.get(p) if isinstance(v, dict) else None
        if isinstance(v, (int, float)):
            return v
    return None


posts, page = [], 1
while page <= 5:
    d = get("/analytics", limit=100, page=page)
    got = lista(d)
    posts += got
    if len(got) < 100:
        break
    page += 1

tt = [p for p in posts if "tiktok" in json.dumps(p.get("platform") or p.get("platforms") or p).lower()]
print(f"posts: {len(posts)}  tiktok: {len(tt)}")
if tt:
    ej = tt[0]
    print("CLAVES:", sorted(ej.keys()))
    pass

filas = []
for p in tt:
    cap = str(p.get("content") or p.get("caption") or "")
    lang = "es" if "#bolsa" in cap or "#inversion" in cap else "en"
    a = p.get("analytics") or p.get("metrics") or p
    fecha = str(p.get("publishedAt") or p.get("createdAt") or p.get("scheduledFor") or "")[:10]
    views = num(a, "views", "videoViews", "plays", "impressions") or 0
    watch = num(a, "averageWatchTime", "avgWatchTime", "average_time_watched", "averageTimeWatched")
    if watch is None and num(a, "igReelsAvgWatchTime") is not None:   # Zernio lo da en milisegundos
        watch = round(num(a, "igReelsAvgWatchTime") / 1000, 1)
    curva = a.get("retentionCurve") or {}
    r3 = curva.get("3")
    comp = num(a, "completionRate", "fullVideoWatchedRate", "full_video_watched_rate")
    likes = num(a, "likes") or 0
    foll = num(a, "newFollowers", "followers", "follows")
    paises = a.get("audienceCountries") or p.get("audienceCountries") or []
    if isinstance(paises, dict):
        paises = [{"country": k, "percentage": v} for k, v in paises.items()]
    top = []
    for c in paises[:4] if isinstance(paises, list) else []:
        if isinstance(c, dict):
            top.append(f"{c.get('country') or c.get('code')}:{c.get('percentage') or c.get('value')}")
    filas.append({"fecha": fecha, "lang": lang, "views": views, "watch": watch, "comp": comp, "likes": likes,
                  "foll": foll, "r3": r3, "dur": num(a, "videoDurationSeconds"), "top": " ".join(map(str, top)), "cap": cap[:50].replace("\n", " ")})

filas.sort(key=lambda f: f["fecha"])
for f in filas:
    print(f"{f['fecha']} {f['lang']} views={f['views']:>6} watch={f['watch']} r3s={f['r3']} dur={f['dur']} comp={f['comp']} likes={f['likes']} "
          f"foll={f['foll']} | {f['top']} | {f['cap']}")

for lang in ("en", "es"):
    g = [f for f in filas if f["lang"] == lang]
    if not g:
        continue
    v = [f["views"] for f in g]
    w = [f["watch"] for f in g if f["watch"] is not None]
    r3 = [f["r3"] for f in g if isinstance(f["r3"], (int, float))]
    if r3:
        print(f"   {lang}: siguen a los 3 s de media: {st.mean(r3):.0%}")
    paises = Counter()
    for f in g:
        for t in f["top"].split():
            c, _, pct = t.partition(":")
            try:
                paises[c] += float(pct)
            except ValueError:
                pass
    print(f"\n== {lang}: {len(g)} videos, vistas total {sum(v)}, media {st.mean(v):.0f}, mediana {st.median(v):.0f}, "
          f"max {max(v)}; watch medio {st.mean(w):.1f} s" if w else f"\n== {lang}: {len(g)} videos, vistas {sum(v)}")
    print("   paises (suma de % de los top 4 por video):", paises.most_common(6))

try:
    acc = get("/accounts")
    for a in lista(acc) or acc.get("accounts", []):
        if "tiktok" in json.dumps(a).lower():
            print("\nCUENTA:", {k: a.get(k) for k in ("username", "followers", "followersCount", "following", "likes")})
except Exception as e:
    print("cuentas:", e)
