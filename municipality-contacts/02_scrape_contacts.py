"""
Scraper de contatos das prefeituras municipais.

Estrategia:
1. Tenta padroes deterministicos de URL: <slug>.<uf>.gov.br, prefeituradeX, etc.
2. Visita home + paginas de contato/gabinete/secretarios
3. Extrai telefones, e-mails, redes sociais via regex
4. Tenta achar nome do prefeito
"""
import csv
import re
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

HERE = Path(__file__).parent
INPUT = HERE / "municipios_camila.csv"
OUTPUT = HERE / "contatos_brutos.csv"

UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0 Safari/537.36"
)
HEADERS = {"User-Agent": UA, "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8"}

PHONE_RE = re.compile(
    r"(?:\+?55\s*)?\(?\s*(\d{2})\s*\)?[\s\-\.]*(\d{4,5})[\s\-\.]*(\d{4})"
)
EMAIL_RE = re.compile(r"[\w\.\-+]+@[\w\.\-]+\.[A-Za-z]{2,}")
WHATSAPP_RE = re.compile(r"wa\.me/(\d+)|api\.whatsapp\.com/send\?phone=(\d+)")

CONTACT_HINTS = [
    "contato", "fale-conosco", "fale_conosco", "faleconosco",
    "gabinete", "ouvidoria", "secretari", "prefeito", "transparencia",
    "telefone", "endereco", "acesso-a-informacao", "estrutura",
]


def slugify(s: str, sep: str = "") -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    s = re.sub(r"[^\w\s-]", "", s)
    return re.sub(r"\s+", sep, s.strip().lower())


def candidate_urls(municipio: str, uf: str) -> list[str]:
    s = slugify(municipio)        # naosanto
    sd = slugify(municipio, "-")  # nao-santo
    su = slugify(municipio, "_")
    uf_l = uf.lower()
    cands = []
    for host in [
        f"{s}.{uf_l}.gov.br",
        f"www.{s}.{uf_l}.gov.br",
        f"{sd}.{uf_l}.gov.br",
        f"www.{sd}.{uf_l}.gov.br",
        f"{su}.{uf_l}.gov.br",
        f"prefeitura{s}.{uf_l}.gov.br",
        f"prefeiturade{s}.{uf_l}.gov.br",
        f"www.prefeitura{s}.{uf_l}.gov.br",
        f"www.prefeiturade{s}.{uf_l}.gov.br",
        f"pm{s}.{uf_l}.gov.br",
        f"www.pm{s}.{uf_l}.gov.br",
        f"prefeituradomunicipiode{s}.{uf_l}.gov.br",
        f"{s}.{uf_l}.leg.br",  # camara, fallback
    ]:
        cands.append(f"https://{host}")
    return cands


def head_ok(url: str, sess: requests.Session) -> bool:
    try:
        r = sess.get(url, headers=HEADERS, timeout=15, allow_redirects=True)
        return r.ok and "text/html" in r.headers.get("Content-Type", "").lower()
    except Exception:
        return False


def fetch(url: str, sess: requests.Session) -> str | None:
    try:
        r = sess.get(url, headers=HEADERS, timeout=25, allow_redirects=True)
        if r.ok and "text/html" in r.headers.get("Content-Type", "").lower():
            return r.text
    except Exception:
        return None
    return None


def search_via_ddg(municipio: str, uf: str, sess: requests.Session) -> str | None:
    """Fallback: DuckDuckGo Lite (mais permissivo)."""
    try:
        q = f"prefeitura municipal de {municipio} {uf} site oficial"
        r = sess.get(
            "https://lite.duckduckgo.com/lite/",
            params={"q": q},
            headers=HEADERS,
            timeout=20,
        )
        soup = BeautifulSoup(r.text, "lxml")
        for a in soup.find_all("a", href=True):
            href = a["href"]
            if href.startswith("//duckduckgo.com/l/"):
                from urllib.parse import unquote, parse_qs, urlparse as up
                qs = parse_qs(up(href).query)
                if "uddg" in qs:
                    href = unquote(qs["uddg"][0])
            host = urlparse(href).netloc.lower()
            if host.endswith(".gov.br") and uf.lower() in host:
                if any(b in host for b in ["camara", "leg.br", "tcm", "tce."]):
                    continue
                return f"https://{host}"
    except Exception:
        return None
    return None


def find_official_site(municipio: str, uf: str, sess: requests.Session) -> str | None:
    for url in candidate_urls(municipio, uf):
        if head_ok(url, sess):
            return url
    # fallback search
    return search_via_ddg(municipio, uf, sess)


def discover_pages(base_url: str, sess: requests.Session) -> list[str]:
    """Encontra paginas internas relevantes (contato, gabinete, etc)."""
    html = fetch(base_url, sess)
    if not html:
        return []
    soup = BeautifulSoup(html, "lxml")
    found = {base_url}
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if href.startswith("#") or href.startswith("javascript:"):
            continue
        full = urljoin(base_url, href)
        if urlparse(full).netloc != urlparse(base_url).netloc:
            continue
        low = full.lower()
        if any(h in low for h in CONTACT_HINTS):
            found.add(full)
    return list(found)[:10]


def extract_contacts(html: str) -> dict:
    soup = BeautifulSoup(html, "lxml")
    text = soup.get_text(" ", strip=True)
    phones = set()
    for m in PHONE_RE.finditer(text):
        ddd, p1, p2 = m.groups()
        # filtra DDDs validos brasileiros (11-99)
        if 11 <= int(ddd) <= 99:
            phones.add(f"({ddd}) {p1}-{p2}")
    emails = set(m.group(0).lower() for m in EMAIL_RE.finditer(text))
    emails = {
        e for e in emails
        if not any(bad in e for bad in [".png", ".jpg", ".gif", "wixpress",
                                         "@2x", "sentry", "wordpress", "u003e"])
        and len(e) < 80
    }
    whats = set()
    for a in soup.find_all("a", href=True):
        m = WHATSAPP_RE.search(a["href"])
        if m:
            num = m.group(1) or m.group(2)
            whats.add(num)
    socials = {}
    for a in soup.find_all("a", href=True):
        href = a["href"].lower()
        for net in ["instagram.com", "facebook.com", "twitter.com", "linkedin.com",
                    "youtube.com", "tiktok.com"]:
            if net in href and net not in socials:
                socials[net] = a["href"]
    return {
        "phones": phones,
        "emails": emails,
        "whatsapp": whats,
        "socials": socials,
    }


def find_mayor_name(html: str) -> str | None:
    soup = BeautifulSoup(html, "lxml")
    text = soup.get_text(" ", strip=True)
    # Busca padroes "Prefeito: Nome Sobrenome"
    patterns = [
        r"Prefeit[oa](?:\s+Municipal)?[:\-]\s*([A-ZÁÉÍÓÚÂÊÔÃÕÇ][\wÁÉÍÓÚÂÊÔÃÕÇáéíóúâêôãõç\.\-]+(?:\s+[A-ZÁÉÍÓÚÂÊÔÃÕÇ][\wÁÉÍÓÚÂÊÔÃÕÇáéíóúâêôãõç\.\-]+){1,4})",
        r"([A-ZÁÉÍÓÚÂÊÔÃÕÇ][\wÁÉÍÓÚÂÊÔÃÕÇáéíóúâêôãõç\.\-]+(?:\s+[A-ZÁÉÍÓÚÂÊÔÃÕÇ][\wÁÉÍÓÚÂÊÔÃÕÇáéíóúâêôãõç\.\-]+){1,4})\s*[\-–]\s*Prefeit[oa]",
    ]
    for p in patterns:
        m = re.search(p, text)
        if m:
            n = m.group(1).strip()
            if 6 < len(n) < 60:
                return n
    return None


def process_municipio(uf: str, nome: str) -> dict:
    sess = requests.Session()
    out = {
        "uf": uf,
        "municipio": nome,
        "site_oficial": "",
        "telefones": "",
        "emails": "",
        "whatsapp": "",
        "instagram": "",
        "facebook": "",
        "youtube": "",
        "linkedin": "",
        "prefeito_provavel": "",
        "paginas_visitadas": "",
        "obs": "",
    }
    site = find_official_site(nome, uf, sess)
    if not site:
        out["obs"] = "site oficial nao encontrado automaticamente"
        return out
    out["site_oficial"] = site

    pages = discover_pages(site, sess)
    out["paginas_visitadas"] = " | ".join(pages)
    all_phones, all_emails, all_whats, all_socials = set(), set(), set(), {}
    mayor = None
    for url in pages:
        html = fetch(url, sess)
        if not html:
            continue
        data = extract_contacts(html)
        all_phones |= data["phones"]
        all_emails |= data["emails"]
        all_whats |= data["whatsapp"]
        for k, v in data["socials"].items():
            all_socials.setdefault(k, v)
        if not mayor:
            mayor = find_mayor_name(html)
        time.sleep(0.2)

    out["telefones"] = " | ".join(sorted(all_phones))
    out["emails"] = " | ".join(sorted(all_emails))
    out["whatsapp"] = " | ".join(sorted(all_whats))
    out["instagram"] = all_socials.get("instagram.com", "")
    out["facebook"] = all_socials.get("facebook.com", "")
    out["youtube"] = all_socials.get("youtube.com", "")
    out["linkedin"] = all_socials.get("linkedin.com", "")
    out["prefeito_provavel"] = mayor or ""
    return out


def main():
    rows = []
    with open(INPUT, encoding="utf-8") as f:
        rd = csv.DictReader(f)
        for r in rd:
            rows.append((r["uf"], r["municipio"]))

    print(f"Processando {len(rows)} municipios...")
    results = []
    with ThreadPoolExecutor(max_workers=12) as ex:
        futs = {ex.submit(process_municipio, uf, n): (uf, n) for uf, n in rows}
        for i, fut in enumerate(as_completed(futs), 1):
            uf, n = futs[fut]
            try:
                res = fut.result(timeout=180)
                results.append(res)
                tel = "OK" if res["telefones"] else "--"
                em = "OK" if res["emails"] else "--"
                site = "OK" if res["site_oficial"] else "X"
                print(f"[{i:2d}/{len(rows)}] {uf} {n:35s} site={site} tel={tel} email={em}")
            except Exception as e:
                print(f"[{i:2d}/{len(rows)}] {uf} {n}: FAIL {e}")
                results.append({"uf": uf, "municipio": n, "obs": f"erro: {e}"})

    results.sort(key=lambda r: (r["uf"], r["municipio"]))
    fieldnames = [
        "uf", "municipio", "site_oficial", "telefones", "emails", "whatsapp",
        "instagram", "facebook", "youtube", "linkedin", "prefeito_provavel",
        "paginas_visitadas", "obs",
    ]
    with open(OUTPUT, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for r in results:
            w.writerow({k: r.get(k, "") for k in fieldnames})
    # Stats
    n_site = sum(1 for r in results if r.get("site_oficial"))
    n_tel = sum(1 for r in results if r.get("telefones"))
    n_em = sum(1 for r in results if r.get("emails"))
    print(f"\nResumo: site={n_site}/{len(results)}  tel={n_tel}/{len(results)}  email={n_em}/{len(results)}")
    print(f"Resultados em: {OUTPUT}")


if __name__ == "__main__":
    main()
