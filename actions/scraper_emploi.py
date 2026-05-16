
import io, os, re, time, requests, pdfplumber
from pdf2image import convert_from_bytes
from concurrent.futures import ThreadPoolExecutor
from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(BASE_DIR, ".env"))

# URL de la page qui contient le lien emploi du temps
NEWS_URL = "https://www.fsbm.ma/news/64b24cc0-d7e2-4585-9c05-b38306745672"

# Cache mémoire 2h
_cache = {"pdf_bytes": None, "pdf_url": None, "ts": 0}
TTL    = 7200  # 2 heures

# MAPPING : noms simplifiés → noms réels dans le PDF
# ══════════════════════════════════════════════════════════════════
# Mapping noms complets → abréviations PDF
FILIERE_MAPPING = {
    "P6A":  ["P6P1", "P6P2", "P6P3", "P6P4"],
    "C6A":  ["C6P1", "C6P2"],
    "B6A":  ["B6P1"],
    "B6B":  ["B6P2"],
    "B6C":  ["B6P3"],
    "G6A":  ["G6P1"],
    "M6A":  ["M6P1"],
    "I6A":  ["I6P1", "I6P2"],
    "B4A":  ["B SC4", "BSC4"],
    "G4A":  ["G SC4", "GSC4"],
    "PC1":  ["PC1"], "PC2": ["PC2"], "PC3": ["PC3"],
    "BG1":  ["BG1"], "BG2": ["BG2"], "BG3": ["BG3"],
    "MI1":  ["MI1"], "IA1": ["IA1"],
    "P4A":  ["P4A"], "C4A": ["C4A"],
    "M4A":  ["M4A"], "I4A": ["I4A"], "IA4A": ["IA4A"],
    "EXC6": ["EXC6", "EXCELLENCE"],
    "P6P1": ["P6P1"], "P6P2": ["P6P2"],
    "P6P3": ["P6P3"], "P6P4": ["P6P4"],
    "C6P1": ["C6P1"], "C6P2": ["C6P2"],
    "I6P1": ["I6P1"], "I6P2": ["I6P2"],
    "B6P1": ["B6P1"], "B6P2": ["B6P2"],
    "B6P3": ["B6P3"], "G6P1": ["G6P1"],
    "M6P1": ["M6P1"],
}

SOUS_FILIERES = {
    "P6A": (
        "Quelle filière Physique S6 ?\n"
        "• *P6P1* → Electronique & Télécoms\n"
        "• *P6P2* → Mécanique Énergétique\n"
        "• *P6P3* → Physique & Ingénierie Matériaux\n"
        "• *P6P4* → Physique Appliquée"
    ),
    "C6A": (
        "Quelle filière Chimie S6 ?\n"
        "• *C6P1* → Génie des Matériaux\n"
        "• *C6P2* → Procédés Analytiques et Industriels"
    ),
    "I6A": (
        "Quelle filière Info S6 ?\n"
        "• *I6P1* → Développement Informatique\n"
        "• *I6P2* → Administration Réseaux et Systèmes"
    ),
}
NOM_COMPLET_MAPPING = {
    # Mots-clés → filiere interne
    "physique chimie":           "PC1",
    "physique-chimie":           "PC1",
    "tronc commun physique":     "PC1",
    "biologie geologie":         "BG1",
    "biologie géologie":         "BG1",
    "mathematiques informatique":"MI1",
    "mathématiques informatique":"MI1",
    "math info":                 "MI1",
    "informatique appliquee":    "IA1",
    "informatique appliquée":    "IA1",
    "physique s4":               "P4A",
    "tronc commun physique s4":  "P4A",
    "chimie s4":                 "C4A",
    "biologie s4":               "B4A",
    "geologie s4":               "G4A",
    "géologie s4":               "G4A",
    "mathematiques s4":          "M4A",
    "mathématiques s4":          "M4A",
    "informatique s4":           "I4A",
    "electronique telecom":      "P6P1",
    "électronique télécom":      "P6P1",
    "mecanique energetique":     "P6P2",
    "mécanique énergétique":     "P6P2",
    "ingenierie materiaux":      "P6P3",
    "ingénierie matériaux":      "P6P3",
    "physique appliquee":        "P6P4",
    "physique appliquée":        "P6P4",
    "genie materiaux":           "C6P1",
    "génie matériaux":           "C6P1",
    "procedes analytiques":      "C6P2",
    "procédés analytiques":      "C6P2",
    "biosciences appliquees":    "B6A",
    "sciences biomedicales":     "B6A",
    "biomédicales":              "B6A",
    "biotechnologie production": "B6B",
    "gestion environnement":     "B6C",
    "geosciences":               "G6A",
    "géosciences":               "G6A",
    "analyse mathematique":      "M6A",
    "analyse mathématique":      "M6A",
    "developpement informatique":"I6P1",
    "développement informatique":"I6P1",
    "administration reseaux":    "I6P2",
    "administration réseaux":    "I6P2",
    "excellence":                "EXC6",
    "intelligence artificielle": "EXC6",
}


def resoudre_filiere(filiere: str) -> str:
    
    f = filiere.lower().strip()

    # Chercher dans le mapping noms complets
    for nom, abrev in NOM_COMPLET_MAPPING.items():
        if nom in f or f in nom:
            print(f"  🔄 '{filiere}' → '{abrev}'")
            return abrev

    # Sinon retourner tel quel (déjà une abréviation)
    return filiere.upper().strip()

# ══════════════════════════════════════════════════════════════════
# ÉTAPE 1 : Trouver et télécharger le PDF (Playwright sync)
# ══════════════════════════════════════════════════════════════════

def _trouver_et_telecharger_pdf() -> bytes | None:
    """
    Utilise Playwright sync pour :
    1. Ouvrir la page news
    2. Cliquer sur span 'Voir Emploi du temps'
    3. Intercepter l'URL du PDF dans le viewer
    4. Télécharger le PDF
    """
    from playwright.sync_api import sync_playwright

    print(f"  📡 Ouverture: {NEWS_URL}")
    pdf_urls = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context()
        page    = context.new_page()

        # Intercepter toutes les requêtes pour attraper l'URL du PDF
        def on_request(request):
            url = request.url
            if (url.lower().endswith(".pdf") or
                    ("pdf" in url.lower() and
                     any(k in url.lower() for k in
                         ["emploi", "edt", "timetable", "section"]))):
                print(f"  🔗 PDF intercepté: {url}")
                pdf_urls.append(url)

        page.on("request", on_request)

        try:
            # ── Ouvrir la page ────────────────────────────────────
            page.goto(NEWS_URL, timeout=30000)
            page.wait_for_timeout(4000)

            # ── Méthode 1 : chercher <a href=".pdf"> ─────────────
            liens = page.locator("a[href*='.pdf']").all()
            for lien in liens:
                href = lien.get_attribute("href") or ""
                url  = ("https://www.fsbm.ma" + href
                        if not href.startswith("http") else href)
                print(f"  ✅ <a> PDF: {url}")
                pdf_urls.append(url)

            # ── Méthode 2 : cliquer sur <span> "Emploi du temps" ─
            print("  🔍 Cherche span 'Emploi du temps'...")
            spans = page.locator("span").all()
            for span in spans:
                try:
                    texte = span.inner_text().strip()
                    if "emploi du temps" in texte.lower():
                        print(f"  ✅ Span trouvé: '{texte}'")
                        span.click()
                        page.wait_for_timeout(5000)

                        # Chercher <a href=".pdf"> apparus après le clic
                        nouveaux = page.locator("a[href*='.pdf']").all()
                        for lien in nouveaux:
                            href = lien.get_attribute("href") or ""
                            url  = ("https://www.fsbm.ma" + href
                                    if not href.startswith("http") else href)
                            if url not in pdf_urls:
                                print(f"  ✅ PDF après clic: {url}")
                                pdf_urls.append(url)

                        # Chercher iframe/embed PDF
                        for sel in ["iframe[src*='.pdf']",
                                    "embed[src*='.pdf']",
                                    "object[data*='.pdf']"]:
                            els = page.locator(sel).all()
                            for el in els:
                                src = (el.get_attribute("src") or
                                       el.get_attribute("data") or "")
                                if src:
                                    url = ("https://www.fsbm.ma" + src
                                           if not src.startswith("http")
                                           else src)
                                    print(f"  ✅ PDF iframe: {url}")
                                    pdf_urls.append(url)

                        # Chercher bouton Télécharger dans le viewer
                        for sel_dl in [
                            "button[aria-label*='élécharger']",
                            "button[aria-label*='ownload']",
                            "button[title*='élécharger']",
                            "a[download]",
                            "[class*='download']",
                        ]:
                            try:
                                btn = page.locator(sel_dl).first
                                if btn.is_visible(timeout=2000):
                                    print(f"  🔘 Bouton DL: {sel_dl}")
                                    btn.click()
                                    page.wait_for_timeout(3000)
                                    break
                            except Exception:
                                continue

                        break
                except Exception:
                    continue

            # ── Méthode 3 : scraper dans le HTML brut ────────────
            html = page.content()

            # URLs PDF directes dans le HTML
            matches = re.findall(
                r'https?://[^\s"\'<>]+\.pdf[^\s"\'<>]*',
                html, re.IGNORECASE
            )
            for m in matches:
                if m not in pdf_urls:
                    print(f"  ✅ PDF dans HTML: {m}")
                    pdf_urls.append(m)

            # data-url ou href contenant pdf
            data_matches = re.findall(
                r'(?:href|src|data-url|data-href)=["\']'
                r'([^"\']+\.pdf[^"\']*)["\']',
                html, re.IGNORECASE
            )
            for m in data_matches:
                url = ("https://www.fsbm.ma" + m
                       if not m.startswith("http") else m)
                if url not in pdf_urls:
                    print(f"  ✅ PDF data-attr: {url}")
                    pdf_urls.append(url)

        except Exception as e:
            print(f"  ⚠️  Erreur Playwright: {e}")
        finally:
            browser.close()

    # ── Télécharger le premier PDF valide trouvé ──────────────────
    if not pdf_urls:
        print("  ⚠️  Aucune URL PDF trouvée")
        return None

    headers = {"User-Agent": "Mozilla/5.0 (compatible; FSBM-Bot/1.0)"}
    for url in pdf_urls:
        try:
            print(f"  📥 Téléchargement: {url}")
            r = requests.get(url, timeout=30, headers=headers)
            r.raise_for_status()
            # Vérifier signature PDF
            if r.content[:4] == b'%PDF':
                print(f"  ✅ PDF valide ({len(r.content)//1024} KB)")
                return r.content
            else:
                print(f"  ⚠️  Pas un PDF valide: {url}")
        except Exception as e:
            print(f"  ⚠️  Erreur téléchargement {url}: {e}")
            continue

    print("  ⚠️  Aucun PDF valide téléchargé")
    return None


# ══════════════════════════════════════════════════════════════════
# ÉTAPE 2 : Trouver la page de la section dans le PDF
# ══════════════════════════════════════════════════════════════════

def _trouver_page_section(pdf_bytes: bytes, filiere: str) -> int | None:
    filiere = filiere.upper().strip()
    
    # Récupérer les variantes depuis le mapping
    variantes = FILIERE_MAPPING.get(filiere, [filiere])
    print(f"  🔍 Cherche {filiere} → variantes: {variantes}")

    try:
        with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
            print(f"  📄 PDF: {len(pdf.pages)} pages")
            for i, page in enumerate(pdf.pages):
                texte = (page.extract_text() or "").upper()
                header = "\n".join(texte.split("\n")[:5])
                
                for variante in variantes:
                    v = variante.upper()
                    if v in header or v in texte:
                        print(f"  ✅ {filiere} → page {i+1} (variante: '{variante}')")
                        return i

    except Exception as e:
        print(f"  ⚠️ Erreur: {e}")

    print(f"  ⚠️ {filiere} non trouvé")
    return None


# ══════════════════════════════════════════════════════════════════
# ÉTAPE 3 : Convertir page PDF → image PNG
# ══════════════════════════════════════════════════════════════════

def _page_vers_png(pdf_bytes: bytes, num_page: int) -> io.BytesIO | None:
    """Convertit une page PDF en image PNG."""
    try:
        images = convert_from_bytes(
            pdf_bytes,
            first_page=num_page + 1,
            last_page=num_page + 1,
            dpi=200,
        )
        buf = io.BytesIO()
        images[0].save(buf, format="PNG")
        buf.seek(0)
        print(f"  ✅ PNG généré (page {num_page+1})")
        return buf
    except Exception as e:
        print(f"  ⚠️  Erreur pdf2image: {e}")
        return None


# ══════════════════════════════════════════════════════════════════
# LOGIQUE PRINCIPALE (sync — appelée dans un thread)
# ══════════════════════════════════════════════════════════════════

def _get_emploi_sync(filiere: str) -> io.BytesIO | None:
    """Pipeline complet — exécuté dans un thread séparé."""
    filiere = filiere.upper().strip()
    print(f"\n📅 Emploi du temps: {filiere}")

    # Utiliser le cache PDF si disponible
    if _cache["pdf_bytes"] and time.time() - _cache["ts"] < TTL:
        print("  ♻️  Cache PDF utilisé (2h)")
        pdf_bytes = _cache["pdf_bytes"]
    else:
        pdf_bytes = _trouver_et_telecharger_pdf()
        if not pdf_bytes:
            return None
        _cache.update({
            "pdf_bytes": pdf_bytes,
            "ts":        time.time()
        })

    # Trouver la page de la section
    num_page = _trouver_page_section(pdf_bytes, filiere)
    if num_page is None:
        return None

    # Convertir en PNG
    return _page_vers_png(pdf_bytes, num_page)


# ══════════════════════════════════════════════════════════════════
# FONCTION PUBLIQUE — Compatible Rasa (asyncio)
# ThreadPoolExecutor isole Playwright du event loop asyncio
# ══════════════════════════════════════════════════════════════════

def get_emploi_image(filiere: str) -> io.BytesIO | None:
    """
    Point d'entrée principal — compatible Rasa asyncio.
    Playwright sync tourne dans un thread séparé.
    """
    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(_get_emploi_sync, filiere)
        try:
            return future.result(timeout=90)  # 90s max
        except Exception as e:
            print(f"  ⚠️  Timeout ou erreur thread: {e}")
            return None


# ══════════════════════════════════════════════════════════════════
# TEST DIRECT
# ══════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    print("🧪 Test scraper emploi FSBM")
    print("=" * 45)

    filieres_test = ["PC1", "PC2", "BG1", "EXC6"]
    for filiere in filieres_test:
        print(f"\n── Test {filiere} ──")
        img = get_emploi_image(filiere)
        if img:
            path = os.path.join(BASE_DIR, f"test_{filiere}.png")
            with open(path, "wb") as f:
                f.write(img.read())
            print(f"✅ Sauvegardé: {path}")
        else:
            print(f"❌ Échec pour {filiere}")
        print()