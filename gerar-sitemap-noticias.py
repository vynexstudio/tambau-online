#!/usr/bin/env python3
"""Google News readiness for tambauonline.com.br (static site).

- Injects NewsArticle JSON-LD into noticias/*.html when missing, using the
  headline, description, canonical URL, image and the visible publication
  date already on the page (author shown on the page: Tambaú Online).
- Normalizes every article: byline "Por Tambaú Online" (author is the
  portal itself until Wanderson's journalist registration comes out;
  no personal name), NewsArticle author Organization with the home URL,
  and a "Leia também" block with 3 image cards (same editoria first,
  most recent first; fills with the most recent of other editorias).
- Refreshes JobPosting JSON-LD in empregos.html and Event JSON-LD in
  eventos.html from the VAGAS/EVENTOS arrays already shown on those
  pages, using only real data from the arrays (job without a disclosed
  city and past/expired items are left out; no invented salary, date
  or time).
- Normalizes every page to the web interface guidelines (16/12/2026):
  theme-color, skip link, :focus-visible, prefers-reduced-motion,
  touch-action, text-wrap:balance on titles, real width/height on every
  <img> (no layout shift), loading="lazy" below the fold and
  fetchpriority="high" only on the home main highlight / article hero,
  and "…" instead of "..." in visible text.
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
    imgtag = re.search(r'<figure>\s*(<img[^>]*>)', s)
    def _attr(name):
        m = re.search(r'\b' + name + r'="([^"]*)"', imgtag.group(1)) if imgtag else None
        return html.unescape(m.group(1)) if m else ""
    img_w = int(_attr("width")) if _attr("width").isdigit() else 1200
    img_h = int(_attr("height")) if _attr("height").isdigit() else 800
    mod = re.search(r'"dateModified":\s*"(\d{4}-\d{2}-\d{2})', s)
    lastmod = max(pub, date.fromisoformat(mod.group(1))) if mod else pub
    dp = re.search(r'"datePublished":\s*"(\d{4}-\d{2}-\d{2})', s)
    et = re.search(r'class="etiqueta[^"]*">([^<]+)<', s)
    return {
        "path": path, "html": s, "date": pub, "lastmod": lastmod,
        "slug": os.path.splitext(os.path.basename(path))[0],
        "published": date.fromisoformat(dp.group(1)) if dp else pub,
        "editoria": et.group(1).split("•")[0].strip() if et else "",
        "title": html.unescape(re.sub(r"<[^>]+>", "", title.group(1))).strip() if title else "",
        "desc": html.unescape(desc.group(1)) if desc else "",
        "url": canon.group(1) if canon else f"{BASE}/{path}",
        "image": (BASE + "/noticias/" + img.group(1)).replace("/noticias/../", "/") if img else "",
        "img_src": img.group(1) if img else "",
        "img_alt": _attr("alt"), "img_w": img_w, "img_h": img_h,
        "img_arte": "arte" in _attr("class").split(),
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
                   "url": BASE + "/"},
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


MESES_NOME = {v: k for k, v in MESES.items()}


def fmt_data_pt(d):
    return f"{d.day} de {MESES_NOME[d.month]} de {d.year}"


def leia_tambem_block(a, articles):
    """3 internal links as image cards (17/12/2026): real photo/art of the
    related article, editoria and title. Same editoria first (most recent
    first), then the most recent of other editorias. Art with text and
    portrait/square images use object-fit:contain on a neutral background
    (never cropped); landscape photos use cover with a high focal point."""
    others = [x for x in articles if x["slug"] != a["slug"]]
    same = sorted([x for x in others if x["editoria"] and x["editoria"] == a["editoria"]],
                  key=lambda x: x["published"], reverse=True)
    rest = sorted([x for x in others if x not in same],
                  key=lambda x: x["published"], reverse=True)
    picks = (same + rest)[:3]
    if not picks:
        return ""
    def card(x):
        contain = x.get("img_arte") or x.get("img_h", 0) >= x.get("img_w", 1)
        fit = "contain" if contain else "cover"
        pos = "center" if contain else "center 25%"
        foto = ""
        if x.get("img_src"):
            foto = (f'<span class="lt-foto"><img loading="lazy" '
                    f'width="{x["img_w"]}" height="{x["img_h"]}" '
                    f'src="{escape(x["img_src"], {chr(34): "&quot;"})}" '
                    f'alt="{escape(x["img_alt"] or x["title"], {chr(34): "&quot;"})}" '
                    f'style="object-fit:{fit};object-position:{pos}"></span>')
        return (f'<li><a class="lt-card" href="{x["slug"]}.html">{foto}'
                f'<span class="lt-corpo"><span class="lt-editoria">'
                f'{escape(x["editoria"])}</span>'
                f'<span class="lt-titulo">{escape(x["title"])}</span>'
                f'<span class="lt-data">{fmt_data_pt(x["published"])}</span>'
                f'</span></a></li>')
    items = "".join(card(x) for x in picks)
    css = ("<style>"
           ".leia-tambem .lt-grade{display:grid;gap:14px;list-style:none;margin:0;padding:0;"
           "grid-template-columns:repeat(auto-fit,minmax(180px,1fr))}"
           ".leia-tambem .lt-card{display:flex;flex-direction:column;height:100%;background:#fff;"
           "border:1px solid #e3e9f1;border-radius:14px;overflow:hidden;text-decoration:none;"
           "box-shadow:0 2px 10px rgba(3,27,60,.08)}"
           ".leia-tambem .lt-foto{display:block;aspect-ratio:16/10;background:#eef2f7;overflow:hidden}"
           ".leia-tambem .lt-foto img{width:100%;height:100%;display:block}"
           ".leia-tambem .lt-corpo{display:flex;flex-direction:column;gap:5px;padding:12px 14px 14px}"
           ".leia-tambem .lt-editoria{font-size:.72rem;font-weight:800;letter-spacing:.09em;"
           "text-transform:uppercase;color:var(--red)}"
           ".leia-tambem .lt-titulo{font-size:1rem;line-height:1.3;font-weight:800;color:var(--navy);"
           "text-wrap:balance}"
           ".leia-tambem .lt-data{font-size:.82rem;color:#5b6b7d}"
           "@media(max-width:640px){.leia-tambem .lt-grade{grid-template-columns:1fr}"
           ".leia-tambem .lt-card{flex-direction:row;align-items:stretch}"
           ".leia-tambem .lt-foto{flex:0 0 118px;aspect-ratio:auto;align-self:stretch}"
           ".leia-tambem .lt-corpo{justify-content:center;padding:12px 14px}"
           ".leia-tambem .lt-titulo{font-size:.98rem}}"
           "</style>")
    return ('<!-- leia-tambem: cards com imagem; mesma editoria primeiro -->\n'
            '<aside class="leia-tambem" style="margin-top:28px;border-top:3px solid var(--red);padding-top:16px">'
            + css +
            '<h2 style="font-size:1.15rem;margin:0 0 12px;color:var(--navy)">Leia também</h2>'
            f'<ul class="lt-grade">{items}</ul></aside>\n'
            '<!-- /leia-tambem -->\n    ')


def normalize_article(a, articles):
    """Byline, author URL and Leia também. Idempotent; writes only on change."""
    s = a["html"]
    # NewsArticle author = portal itself, home URL (no personal name yet)
    s = s.replace('"url": "https://tambauonline.com.br/sobre.html"',
                  '"url": "https://tambauonline.com.br/"')
    # visible byline next to the date already in .meta
    s = s.replace("<span>Tambaú Online</span>", "<span>Por Tambaú Online</span>")
    # updated article without a visible publication date gains one
    if "Atualizado em" in s and "Publicado em" not in s:
        s = re.sub(r'(<div class="meta">\s*)(<span>Atualizado em)',
                   r'\1<span>Publicado em ' + fmt_data_pt(a["published"]) + r'</span>\2',
                   s, count=1)
    block = leia_tambem_block(a, articles)
    if block:
        if "<!-- leia-tambem" in s:
            s = re.sub(r"<!-- leia-tambem.*?<!-- /leia-tambem -->\n    ",
                       block.replace("\\", "\\\\"), s, count=1, flags=re.S)
        else:
            s = re.sub(r'(<div class="compartilhar"[^>]*>)',
                       lambda m: block + m.group(1), s, count=1)
    if s != a["html"]:
        open(a["path"], "w", encoding="utf-8").write(s)
        a["html"] = s
        return True
    return False


def parse_js_array(html_text, varname):
    m = re.search(r"var " + varname + r"\s*=\s*", html_text)
    if not m:
        return None
    data, _ = json.JSONDecoder().raw_decode(html_text[m.end():])
    return data


def upsert_jsonld(page, marker, payload):
    """Insert or replace one JSON-LD block identified by id=marker."""
    if not os.path.exists(page):
        return False
    s = open(page, encoding="utf-8").read()
    block = (f'<script type="application/ld+json" id="{marker}">\n'
             + json.dumps(payload, ensure_ascii=False, indent=1)
             + "\n</script>\n")
    pat = re.compile(r'<script type="application/ld\+json" id="' + marker +
                     r'">.*?</script>\n', re.S)
    new = pat.sub(block.replace("\\", "\\\\"), s, count=1) if pat.search(s) \
        else s.replace("</head>", block + "</head>", 1)
    if new != s:
        open(page, "w", encoding="utf-8").write(new)
        return True
    return False


def build_jobpostings(today):
    """JobPosting per visible job, only with real data from VAGAS.
    Jobs whose city the source did not disclose stay out (no invented
    location); expired deadlines stay out too."""
    if not os.path.exists("empregos.html"):
        return [], []
    vagas = parse_js_array(open("empregos.html", encoding="utf-8").read(), "VAGAS") or []
    out, skipped = [], []
    for v in vagas:
        if "Tambaú" not in (v.get("cidade") or ""):
            skipped.append(v["cargo"] + " (" + v["empresa"] + "): cidade não divulgada")
            continue
        valid = None
        m = re.search(r"(?:[Pp]razo[^.]*?|inscrições só) até (\d{2})/(\d{2})/(\d{4})",
                      v.get("resumo", ""))
        if m:
            valid = date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
            if valid < today:
                skipped.append(v["cargo"] + " (" + v["empresa"] + "): prazo vencido")
                continue
        desc = v.get("resumo", "")
        if v.get("fonte"):
            desc += " Fonte: " + v["fonte"] + "."
        if v.get("link"):
            desc += " Candidatura: " + v["link"]
        addr = {"@type": "PostalAddress", "addressLocality": "Tambaú",
                "addressRegion": "SP", "addressCountry": "BR"}
        rua = re.search(r"\(([^()]*,\s*\d+),\s*Tambaú", v.get("resumo", ""))
        if rua:
            addr["streetAddress"] = rua.group(1)
        job = {
            "@context": "https://schema.org", "@type": "JobPosting",
            "title": v["cargo"], "description": desc,
            "datePosted": v["data"],
            "hiringOrganization": {"@type": "Organization", "name": v["empresa"]},
            "jobLocation": {"@type": "Place", "address": addr},
            "url": BASE + "/empregos.html", "directApply": False,
            "identifier": {"@type": "PropertyValue", "name": v["empresa"],
                           "value": v["empresa"] + " - " + v["cargo"]},
        }
        if valid:
            job["validThrough"] = valid.isoformat() + "T23:59:59-03:00"
        if "Aprendizagem" in (v.get("tipo") or ""):
            job["employmentType"] = "INTERN"
        elif "final de semana" in (v.get("tipo") or ""):
            job["employmentType"] = "PART_TIME"
        n = re.search(r"\((\d+) vagas\)", v["cargo"])
        if n:
            job["totalJobOpenings"] = int(n.group(1))
        out.append(job)
    return out, skipped


def build_events(now):
    """Event per visible agenda item, one entry per day it happens.
    Past days drop out on each run; no time is invented when the agenda
    does not confirm one (date only)."""
    if not os.path.exists("eventos.html"):
        return [], []
    eventos = parse_js_array(open("eventos.html", encoding="utf-8").read(), "EVENTOS") or []
    today = now.date()
    out, skipped = [], []
    for e in eventos:
        inicio = date.fromisoformat(e["inicio"])
        fim = date.fromisoformat(e["fim"])
        if fim < today:
            skipped.append(e["titulo"] + ": já passou")
            continue
        quando = e.get("quando", "")
        h_ini = h_fim = None
        m = re.search(r"das (\d{1,2})h(\d{2})? às (\d{1,2})h(\d{2})?", quando)
        if m:
            h_ini = (int(m.group(1)), int(m.group(2) or 0))
            h_fim = (int(m.group(3)), int(m.group(4) or 0))
        else:
            m = re.search(r"(?:a partir das|às) (\d{1,2})h(\d{2})?", quando)
            if m:
                h_ini = (int(m.group(1)), int(m.group(2) or 0))
        dias = re.search(r"Dias ([\d, e]+) de", quando)
        if dias:
            days = []
            for d in re.findall(r"\d+", dias.group(1)):
                day = date(inicio.year, inicio.month, int(d))
                if day < inicio:
                    day = date(inicio.year + (inicio.month == 12),
                               inicio.month % 12 + 1, int(d))
                days.append(day)
        elif fim > inicio:
            days = [inicio + timedelta(days=i)
                    for i in range((fim - inicio).days + 1)]
        else:
            days = [inicio]
        onde = e.get("onde", "Tambaú/SP")
        addr = {"@type": "PostalAddress", "addressLocality": "Tambaú",
                "addressRegion": "SP", "addressCountry": "BR"}
        rua = re.match(r"(.+?,\s*\d+),", onde)
        if rua and "Tambaú" in onde:
            addr["streetAddress"] = rua.group(1)
        for day in days:
            if day < today:
                continue
            if h_ini:
                start = datetime(day.year, day.month, day.day, *h_ini,
                                 tzinfo=timezone(timedelta(hours=-3)))
                end = (datetime(day.year, day.month, day.day, *h_fim,
                                tzinfo=timezone(timedelta(hours=-3)))
                       if h_fim else None)
                if (end or start) < now:
                    continue
                start_s = start.isoformat()
                end_s = end.isoformat() if end else None
            else:
                start_s, end_s = day.isoformat(), None
            ev = {
                "@context": "https://schema.org", "@type": "Event",
                "name": e["titulo"],
                "description": (e.get("resumo", "") + " " + quando + ".").strip(),
                "startDate": start_s,
                "eventStatus": "https://schema.org/EventScheduled",
                "eventAttendanceMode": "https://schema.org/OfflineEventAttendanceMode",
                "location": {"@type": "Place",
                             "name": onde.split(" (")[0], "address": addr},
                "url": BASE + "/" + e["link"] if e.get("link") else BASE + "/eventos.html",
            }
            if end_s:
                ev["endDate"] = end_s
            if e.get("foto"):
                ev["image"] = [BASE + "/" + e["foto"]]
            if re.search(r"gratu[ií]t", (e["titulo"] + " " + e.get("resumo", "")), re.I):
                ev["offers"] = {"@type": "Offer", "price": "0",
                                "priceCurrency": "BRL",
                                "availability": "https://schema.org/InStock",
                                "url": BASE + "/eventos.html"}
            out.append(ev)
    return out, skipped



WEB_CSS = """
/* img-height-auto 16/12: atributo height nao pode virar altura fixa */
img{height:auto}
/* web-guidelines 16/12/2026: foco visível, skip link, movimento reduzido */
.skip-link{position:absolute;left:16px;top:-64px;z-index:1000;background:var(--red,#d81f26);color:#fff;padding:10px 16px;border-radius:0 0 8px 8px;font-weight:700;text-decoration:none}
.skip-link:focus{top:0}
:focus-visible{outline:3px solid var(--red,#d81f26);outline-offset:2px}
a,button,input,select,textarea,label,[tabindex]{touch-action:manipulation}
h1,h2,h3{text-wrap:balance}
@media (prefers-reduced-motion: reduce){
  html{scroll-behavior:auto}
  *,*::before,*::after{transition:none!important;animation:none!important}
}
"""


def image_size(path):
    """Real (width, height) of a local image file, or None."""
    try:
        with open(path, "rb") as fh:
            head = fh.read(65536)
    except OSError:
        return None
    if head[:4] == b"\x89PNG":
        return (int.from_bytes(head[16:20], "big"),
                int.from_bytes(head[20:24], "big"))
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return (int.from_bytes(head[6:8], "little"),
                int.from_bytes(head[8:10], "little"))
    if head[:2] == b"\xff\xd8":  # JPEG: scan for a start-of-frame marker
        i = 2
        while i + 9 < len(head):
            if head[i] != 0xFF:
                i += 1
                continue
            marker = head[i + 1]
            if marker in (0xC0, 0xC1, 0xC2):
                return (int.from_bytes(head[i + 7:i + 9], "big"),
                        int.from_bytes(head[i + 5:i + 7], "big"))
            if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD9:
                i += 2
                continue
            i += 2 + int.from_bytes(head[i + 2:i + 4], "big")
        return None
    text = head.decode("utf-8", "ignore")  # SVG
    m = re.search(r'<svg[^>]*\bwidth="(\d+(?:\.\d+)?)"[^>]*\bheight="(\d+(?:\.\d+)?)"', text)
    if m:
        return int(float(m.group(1))), int(float(m.group(2)))
    m = re.search(r'viewBox="[\d.\- ]*?\s(\d+(?:\.\d+)?)\s+(\d+(?:\.\d+)?)"', text)
    if m:
        return int(float(m.group(1))), int(float(m.group(2)))
    return None


def normalize_web(path):
    """Web interface guidelines, idempotent. Layout untouched."""
    s = open(path, encoding="utf-8").read()
    orig = s
    # theme-color: navy of the topbar
    if 'name="theme-color"' not in s:
        s = re.sub(r'(<meta name="viewport"[^>]*>)',
                   r'\1\n<meta name="theme-color" content="#031b3c">',
                   s, count=1)
    # shared CSS once, at the end of the first <style>
    if "web-guidelines 16/12/2026" not in s and "</style>" in s:
        s = s.replace("</style>", WEB_CSS + "</style>", 1)
    # img height:auto (pages normalized before this rule existed):
    # without it, the height attribute becomes a fixed CSS height and
    # square icons render as tall ovals. Idempotent via the marker.
    if "img-height-auto 16/12" not in s and "</style>" in s:
        s = s.replace("</style>",
                      "\n/* img-height-auto 16/12 */\nimg{height:auto}\n</style>", 1)
    # skip link to the main content (reuse the main id when there is one)
    main = re.search(r"<main\b[^>]*>", s)
    if main:
        mid = re.search(r'\bid="([^"]+)"', main.group(0))
        if not mid:
            s = s.replace(main.group(0),
                          main.group(0)[:-1] + ' id="conteudo" tabindex="-1">', 1)
            target = "conteudo"
        else:
            target = mid.group(1)
            if "tabindex" not in main.group(0):
                s = s.replace(main.group(0),
                              main.group(0)[:-1] + ' tabindex="-1">', 1)
        if 'class="skip-link"' not in s:
            s = re.sub(r"(<body[^>]*>)",
                       r'\1\n<a class="skip-link" href="#' + target +
                       '">Pular para o conteúdo</a>', s, count=1)
    # images: real width/height, lazy below the fold, priority on the hero
    is_article = path.startswith("noticias/")
    state = {"hero_done": False}

    def fix_img(m):
        tag = m.group(0)
        src = re.search(r'\bsrc="([^"]+)"', tag)
        if not src:  # JS-filled template (eventos): aspect-ratio CSS covers it
            if 'loading=' not in tag:
                tag = tag.replace("<img", '<img loading="lazy"', 1)
            return tag
        url = src.group(1)
        if not url.startswith(("http://", "https://", "data:")):
            local = os.path.normpath(os.path.join(os.path.dirname(path), url))
            size = image_size(local)
            if not size:  # same asset under another extension in this copy
                for alt in glob.glob(os.path.splitext(local)[0] + ".*"):
                    size = image_size(alt)
                    if size:
                        break
            if size and 'width=' not in tag:
                tag = tag.replace("<img", f'<img width="{size[0]}" height="{size[1]}"', 1)
        is_logo = "logo" in url
        is_hero = (not is_logo and not state["hero_done"]
                   and (path == "index.html" or is_article))
        if is_hero:
            state["hero_done"] = True
            tag = re.sub(r'\sloading="lazy"', "", tag)
            if "fetchpriority=" not in tag:
                tag = tag.replace("<img", '<img fetchpriority="high"', 1)
        elif not is_logo and "loading=" not in tag:
            tag = tag.replace("<img", '<img loading="lazy"', 1)
        return tag

    s = re.sub(r"<img\b[^>]*>", fix_img, s)
    # visible ellipsis (loading texts), never URLs or code
    s = re.sub(r"(?<=[\wáéíóúâêôãõç])\.\.\.(?=<)", "…", s)
    if s != orig:
        open(path, "w", encoding="utf-8").write(s)
        return True
    return False


def main():
    articles = [a for a in (article_data(p) for p in sorted(glob.glob("noticias/*.html"))) if a]
    pages = (["index.html", "sobre.html", "contato.html", "privacidade.html",
              "eventos.html", "empregos.html", "servicos.html", "empresas.html",
              "tempo.html", "especialistas.html", "anuncie.html"] + sorted(glob.glob("noticias/*.html")))
    changed = sum(1 for p in pages if os.path.exists(p) and normalize_web(p))
    for a in articles:
        a["html"] = open(a["path"], encoding="utf-8").read()
    changed += sum(1 for a in articles if inject_og(a))
    changed += sum(1 for a in articles if inject_jsonld(a))
    changed += sum(1 for a in articles if normalize_article(a, articles))
    now_sp = datetime.now(timezone(timedelta(hours=-3)))
    jobs, jobs_skipped = build_jobpostings(now_sp.date())
    if jobs:
        changed += upsert_jsonld("empregos.html", "seo-jobposting", jobs)
    events, events_skipped = build_events(now_sp)
    if events:
        changed += upsert_jsonld("eventos.html", "seo-event", events)
    for note in jobs_skipped + events_skipped:
        print("fora do JSON-LD:", note)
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
             "tempo.html", "especialistas.html", "anuncie.html"]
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
    print(f"artigos={len(articles)} alteracoes={changed} vagas_jsonld={len(jobs)} "
          f"eventos_jsonld={len(events)} no_sitemap_noticias_48h={len(recent)}")


if __name__ == "__main__":
    main()
