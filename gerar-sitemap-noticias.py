#!/usr/bin/env python3
"""Google News readiness for tambauonline.com.br (static site).

- Injects NewsArticle JSON-LD into noticias/*.html when missing, using the
  headline, description, canonical URL, image and the visible publication
  date already on the page (author shown on the page: Tambaú Online).
- Regenerates sitemap-noticias.xml with only articles from the last 48 hours
  (by the visible publication date) and sitemap.xml with all public pages.
Run from the site root. Safe to run repeatedly (idempotent).
"""
import glob
import html
import json
import os
import re
from datetime import date, datetime, time, timedelta, timezone
from xml.sax.saxutils import escape

BASE = "https://tambauonline.com.br"
MESES = {"janeiro": 1, "fevereiro": 2, "março": 3, "abril": 4, "maio": 5,
         "junho": 6, "julho": 7, "agosto": 8, "setembro": 9, "outubro": 10,
         "novembro": 11, "dezembro": 12}


def article_data(path):
    s = open(path, encoding="utf-8").read()
    m = re.search(r'class="meta".*?(\d{1,2}) de (\w+) de (\d{4})', s, re.S)
    if not m:
        return None
    pub = date(int(m.group(3)), MESES[m.group(2)], int(m.group(1)))
    title = re.search(r'<h1>(.*?)</h1>', s, re.S)
    desc = re.search(r'<meta name="description" content="([^"]*)"', s)
    canon = re.search(r'<link rel="canonical" href="([^"]*)"', s)
    img = re.search(r'<figure>\s*<img[^>]*src="([^"]*)"', s)
    return {
        "path": path, "html": s, "date": pub,
        "title": html.unescape(re.sub(r"<[^>]+>", "", title.group(1))).strip() if title else "",
        "desc": html.unescape(desc.group(1)) if desc else "",
        "url": canon.group(1) if canon else f"{BASE}/{path}",
        "image": (BASE + "/noticias/" + img.group(1)).replace("/noticias/../", "/") if img else "",
    }


def inject_jsonld(a):
    if "application/ld+json" in a["html"]:
        return False
    data = {
        "@context": "https://schema.org",
        "@type": "NewsArticle",
        "headline": a["title"],
        "description": a["desc"],
        "url": a["url"],
        "mainEntityOfPage": a["url"],
        "datePublished": a["date"].isoformat() + "T12:00:00-03:00",
        "dateModified": a["date"].isoformat() + "T12:00:00-03:00",
        "author": {"@type": "Organization", "name": "Tambaú Online",
                   "url": BASE + "/sobre.html"},
        "publisher": {"@type": "Organization", "name": "Tambaú Online",
                      "url": BASE + "/",
                      "logo": {"@type": "ImageObject",
                               "url": BASE + "/assets/apple-touch-icon-v2.png"}},
        "inLanguage": "pt-BR",
    }
    if a["image"]:
        data["image"] = [a["image"]]
    block = ('<script type="application/ld+json">\n'
             + json.dumps(data, ensure_ascii=False, indent=1)
             + "\n</script>\n")
    new = a["html"].replace("</head>", block + "</head>", 1)
    open(a["path"], "w", encoding="utf-8").write(new)
    return True


def main():
    articles = [a for a in (article_data(p) for p in sorted(glob.glob("noticias/*.html"))) if a]
    changed = sum(1 for a in articles if inject_jsonld(a))
    # last 48 hours: publication moment = visible date at midday (page shows no time)
    now = datetime.now(timezone(timedelta(hours=-3)))
    recent = [a for a in articles
              if datetime.combine(a["date"], time(12, 0),
                                  tzinfo=timezone(timedelta(hours=-3)))
              >= now - timedelta(hours=48)]
    recent.sort(key=lambda a: a["date"], reverse=True)

    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"',
           '        xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">']
    for a in recent:
        out += ["  <url>",
                f"    <loc>{escape(a['url'])}</loc>",
                "    <news:news>",
                "      <news:publication>",
                "        <news:name>Tambaú Online</news:name>",
                "        <news:language>pt</news:language>",
                "      </news:publication>",
                f"      <news:publication_date>{a['date'].isoformat()}T12:00:00-03:00</news:publication_date>",
                f"      <news:title>{escape(a['title'])}</news:title>",
                "    </news:news>",
                "  </url>"]
    out.append("</urlset>")
    open("sitemap-noticias.xml", "w", encoding="utf-8").write("\n".join(out) + "\n")

    pages = ["index.html", "sobre.html", "contato.html", "privacidade.html",
             "eventos.html", "empregos.html", "servicos.html", "empresas.html",
             "tempo.html"] + [a["path"] for a in articles]
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for p in pages:
        loc = BASE + "/" if p == "index.html" else f"{BASE}/{p}"
        out += ["  <url>", f"    <loc>{escape(loc)}</loc>", "  </url>"]
    out.append("</urlset>")
    open("sitemap.xml", "w", encoding="utf-8").write("\n".join(out) + "\n")

    open("robots.txt", "w", encoding="utf-8").write(
        "User-agent: *\nAllow: /\n\n"
        f"Sitemap: {BASE}/sitemap.xml\n"
        f"Sitemap: {BASE}/sitemap-noticias.xml\n")
    print(f"artigos={len(articles)} jsonld_injetado={changed} "
          f"no_sitemap_noticias_48h={len(recent)}")


if __name__ == "__main__":
    main()
