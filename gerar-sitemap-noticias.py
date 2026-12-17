#!/usr/bin/env python3
"""Google News readiness for tambauonline.com.br (static site).

- Injects NewsArticle JSON-LD into noticias/*.html when missing, using the
  headline, description, canonical URL, image and the visible publication
  date already on the page (author shown on the page: Tambaú Online).
- Regenerates sitemap-noticias.xml with only articles from the last 48 hours
  (by the visible publication date) and sitemap.xml with all public pages,
  each with a real <lastmod>: articles use the later of the visible
  publication date and the NewsArticle dateModified on the page (never the
  regeneration date); fixed pages use the file's modification date.
Run from the site root. Safe to run repeatedly (idempotent).
IMPORTANT: run in BOTH copies (site-github with .jpg/.png assets and
site-github-publicacao with .svg assets) and publish ONLY the
site-github-publicacao copy to gh-pages; publishing site-github HTML
breaks every image (assets there are .svg only).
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
    mod = re.search(r'"dateModified":\s*"(\d{4}-\d{2}-\d{2})', s)
    lastmod = max(pub, date.fromisoformat(mod.group(1))) if mod else pub
    return {
        "path": path, "html": s, "date": pub, "lastmod": lastmod,
        "title": html.unescape(re.sub(r"<[^>]+>", "", title.group(1))).strip() if title else "",
        "desc": html.unescape(desc.group(1)) if desc else "",
        "url": canon.group(1) if canon else f"{BASE}/{path}",
        "image": (BASE + "/noticias/" + img.group(1)).replace("/noticias/../", "/") if img else "",
    }


def og_image_url(a):
    """Absolute JPG 1200x630 for social previews (WhatsApp/Facebook do not
    render .svg og:image). Assets on gh-pages are .svg (UTF-8 snapshot), so
    own-domain JPG at assets/social/<slug>.jpg (binary upload to gh-pages;
    weserv third-party URL was rejected by WhatsApp preview, 16/12/2026).
    New article: generate assets/social/<slug>.jpg 1200x630 and upload it."""
    slug = os.path.splitext(os.path.basename(a["path"]))[0]
    return f"{BASE}/assets/social/{slug}.jpg"


def inject_og(a):
    if 'images.weserv.nl' in a["html"]:  # migrate old third-party og:image
        new = re.sub(r"https://images\.weserv\.nl/\?url=[^\"']+", og_image_url(a), a["html"])
        open(a["path"], "w", encoding="utf-8").write(new)
        a["html"] = new
        return True
    if 'property="og:image"' in a["html"]:
        return False
    og = og_image_url(a)
    if not og:
        return False
    meta = (f'<meta property="og:image" content="{og}">\n'
            '<meta property="og:image:width" content="1200">\n'
            '<meta property="og:image:height" content="630">\n'
            '<meta property="og:image:type" content="image/jpeg">\n'
            '<meta name="twitter:card" content="summary_large_image">\n'
            f'<meta name="twitter:image" content="{og}">\n')
    new = a["html"].replace('<link rel="canonical"', meta + '<link rel="canonical"', 1)
    if new == a["html"]:
        new = a["html"].replace("</head>", meta + "</head>", 1)
    open(a["path"], "w", encoding="utf-8").write(new)
    a["html"] = new
    return True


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
                               "url": BASE + "/assets/apple-touch-icon-v2." + ("svg" if os.path.exists("assets/apple-touch-icon-v2.svg") else "png")}},
        "inLanguage": "pt-BR",
    }
    if a["image"]:
        data["image"] = [og_image_url(a) or a["image"]]
    block = ('<script type="application/ld+json">\n'
             + json.dumps(data, ensure_ascii=False, indent=1)
             + "\n</script>\n")
    new = a["html"].replace("</head>", block + "</head>", 1)
    open(a["path"], "w", encoding="utf-8").write(new)
    return True


def main():
    articles = [a for a in (article_data(p) for p in sorted(glob.glob("noticias/*.html"))) if a]
    changed = sum(1 for a in articles if inject_og(a))
    changed += sum(1 for a in articles if inject_jsonld(a))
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

    fixed = ["index.html", "sobre.html", "contato.html", "privacidade.html",
             "eventos.html", "empregos.html", "servicos.html", "empresas.html",
             "tempo.html"]
    tz = timezone(timedelta(hours=-3))
    entries = [(BASE + "/" if p == "index.html" else f"{BASE}/{p}",
                datetime.fromtimestamp(os.path.getmtime(p), tz).date())
               for p in fixed]
    entries += [(a["url"], a["lastmod"]) for a in articles]
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for loc, lastmod in entries:
        out += ["  <url>", f"    <loc>{escape(loc)}</loc>",
                f"    <lastmod>{lastmod.isoformat()}</lastmod>", "  </url>"]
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
