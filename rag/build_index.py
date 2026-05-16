import json, re, os, sys, time, chromadb,sys
from chromadb.utils import embedding_functions
from playwright.sync_api import sync_playwright
from dotenv import load_dotenv
from groq import Groq


sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "actions"))

from scraper_departements import scraper_departements
from scraper_formation import scraper_formations

BASE_DIR    = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAG_DIR     = os.path.dirname(os.path.abspath(__file__))
JSON_PATH         = os.path.join(RAG_DIR, "actualites.json")
DEPT_JSON_PATH    = os.path.join(RAG_DIR, "departements.json")
FORM_JSON_PATH    = os.path.join(RAG_DIR, "formations.json")
CHROMA_PATH       = os.path.join(RAG_DIR, "chroma_db")

load_dotenv(os.path.join(BASE_DIR, ".env"))

groq_client = Groq(api_key=os.getenv("GROQ_API_KEY"))

CATEGORIES_CONNUES = [
    "Campus", "Recherche", "Services",
    "Événements", "Partenariat", "Réussite Étudiante"
]


# ══════════════════════════════════════════════════════════════
# GROQ — Résumé actualité
# ══════════════════════════════════════════════════════════════
def generer_resume(titre: str, description: str) -> str:
    try:
        prompt = f"""Tu es un assistant de la Faculté des Sciences Ben M'Sick (FSBM).
Génère un résumé court (2-3 phrases maximum) en français pour cette actualité :

Titre: {titre}
Description: {description}

Résumé clair et informatif pour les étudiants :"""

        response = groq_client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[{"role": "user", "content": prompt}],
            max_tokens=150,
            temperature=0.3
        )
        resume = response.choices[0].message.content.strip()
        print(f"    📝 Résumé: {resume[:60]}...")
        return resume
    except Exception as e:
        print(f"    ⚠️  Erreur Groq: {e}")
        return description


# ══════════════════════════════════════════════════════════════
# SCRAPER ACTUALITÉS
# ══════════════════════════════════════════════════════════════
def scraper_page(page, liens_vus: set) -> list[dict]:
    actualites = []
    cartes = page.locator("a[href*='/news/']").all()
    for carte in cartes:
        try:
            href = carte.get_attribute("href")
            if not href or href in liens_vus:
                continue
            liens_vus.add(href)
            url = ("https://www.fsbm.ma" + href
                   if not href.startswith("http") else href)
            texte = page.evaluate("""
                (element) => {
                    let el = element;
                    for (let i = 0; i < 6; i++) {
                        if (el.parentElement) {
                            el = el.parentElement;
                            let lines = el.innerText.split('\\n')
                                .filter(l => l.trim().length > 0);
                            if (lines.length >= 3) break;
                        }
                    }
                    return el.innerText;
                }
            """, carte.element_handle())
            if not texte:
                continue
            lignes = [l.strip() for l in texte.splitlines() if l.strip()]
            lignes = [l for l in lignes if l not in ["Lire Plus →", "Lire Plus", "→", "PDF"]]
            titre = date = categorie = description = ""
            for ligne in lignes:
                if re.match(r"\d{2}/\d{2}/\d{4}", ligne):
                    date = ligne
                elif ligne in CATEGORIES_CONNUES:
                    categorie = ligne
                elif len(ligne) > 15 and not titre:
                    titre = ligne
                elif len(ligne) > 15 and titre and not description:
                    description = ligne
            if titre:
                resume = generer_resume(titre, description)
                time.sleep(0.5)
                actualites.append({
                    "titre": titre, "categorie": categorie,
                    "date": date, "description": description,
                    "resume": resume, "lien": url,
                })
                print(f"    ✅ {titre[:65]}")
        except Exception as e:
            print(f"      {e}")
    return actualites


def get_nombre_pages(page) -> int:
    try:
        boutons = page.locator("ul li a").all()
        numeros = [int(b.inner_text().strip()) for b in boutons if b.inner_text().strip().isdigit()]
        if numeros:
            nb = max(numeros)
            print(f"  {nb} pages détectées")
            return nb
    except Exception as e:
        print(f"  Pagination non détectée: {e}")
    return 1


def scraper_toutes_actualites() -> list[dict]:
    print("\n📰 Scraping actualités fsbm.ma/news...")
    toutes, liens_vus = [], set()

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        print("\n  → Page 1...")
        page.goto("https://www.fsbm.ma/news", timeout=30000)
        page.wait_for_timeout(6000)
        nb_pages = get_nombre_pages(page)
        res = scraper_page(page, liens_vus)
        toutes.extend(res)
        print(f"  → Page 1 : {len(res)} actualités")

        for num in range(2, nb_pages + 1):
            try:
                print(f"\n  → Page {num}...")
                page.locator("ul li a").filter(has_text=str(num)).first.click()
                page.wait_for_timeout(5000)
                res = scraper_page(page, liens_vus)
                toutes.extend(res)
                print(f"  → Page {num} : {len(res)} actualités")
            except Exception as e:
                try:
                    page.goto(f"https://www.fsbm.ma/news?page={num}", timeout=15000)
                    page.wait_for_timeout(5000)
                    res = scraper_page(page, liens_vus)
                    toutes.extend(res)
                except:
                    pass
        browser.close()

    print(f"\n  📰 Total : {len(toutes)} actualités")
    return toutes


# ══════════════════════════════════════════════════════════════
# SCRAPER DÉPARTEMENTS
# ══════════════════════════════════════════════════════════════
def scraper_departements_local() -> list[dict]:
    print("\n🏛️  Scraping départements fsbm.ma/departments...")

    # Si déjà scrappé aujourd'hui → utiliser le cache
    if os.path.exists(DEPT_JSON_PATH):
        with open(DEPT_JSON_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        depts = data if isinstance(data, list) else data.get("departements", [])
        if depts:
            print(f"  ♻️  Cache utilisé → {len(depts)} départements")
            return depts

    try:
        sys.path.insert(0, RAG_DIR)
        
        departements = scraper_departements()
        with open(DEPT_JSON_PATH, "w", encoding="utf-8") as f:
            json.dump({"departements": departements}, f, ensure_ascii=False, indent=2)
        print(f"  ✅ {len(departements)} départements scrapés")
        return departements
    except Exception as e:
        print(f"  ⚠️  Erreur scraping départements: {e}")
        return []


# ══════════════════════════════════════════════════════════════
# SCRAPER FORMATIONS
# ══════════════════════════════════════════════════════════════
def scraper_formations_local() -> list[dict]:
    print("\n Scraping formations fsbm.ma...")

    if os.path.exists(FORM_JSON_PATH):
        with open(FORM_JSON_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        forms = data if isinstance(data, list) else data.get("formations", [])
        if forms:
            print(f"   Cache utilisé → {len(forms)} formations")
            return forms

    try:
        sys.path.insert(0, RAG_DIR)
        
        formations = scraper_formations(DEPT_JSON_PATH)
        with open(FORM_JSON_PATH, "w", encoding="utf-8") as f:
            json.dump({"formations": formations}, f, ensure_ascii=False, indent=2)
        print(f"   {len(formations)} formations scrapées")
        return formations
    except Exception as e:
        print(f"    Erreur scraping formations: {e}")
        return []


# ══════════════════════════════════════════════════════════════
# INDEXATION CHROMADB — Tout en un
# ══════════════════════════════════════════════════════════════
def indexer_tout(actualites: list, departements: list, formations: list):
    print(f"\n🗄️  Indexation ChromaDB...")

    client = chromadb.PersistentClient(path=CHROMA_PATH)
    ef = embedding_functions.SentenceTransformerEmbeddingFunction(
        model_name="sentence-transformers/paraphrase-multilingual-mpnet-base-v2")

    try:
        client.delete_collection("fsbm")
        print("  Ancienne collection supprimée")
    except:
        pass

    col = client.create_collection("fsbm", embedding_function=ef)
    docs, ids = [], []

    # 1. Actualités
    for i, actu in enumerate(actualites):
        texte = f"{actu.get('titre','')} {actu.get('resume', actu.get('description',''))} {actu.get('categorie','')}".strip()
        if texte:
            docs.append(texte)
            ids.append(f"actu_{i}")

    # 2. Départements
    for i, dept in enumerate(departements):
        filieres_txt = " ".join([f.get("titre", "") for f in dept.get("filieres", [])])
        texte = f"Département {dept.get('nom','')} Chef: {dept.get('chef','')} Email: {dept.get('email','')} Filières: {filieres_txt}".strip()
        if texte:
            docs.append(texte)
            ids.append(f"dept_{i}")

    # 3. Formations
    for i, form in enumerate(formations):
        texte = f"{form.get('titre','')} {form.get('type','')} {form.get('departement','')} {form.get('description','')} {form.get('objectifs','')} {form.get('debouches','')}".strip()
        if texte:
            docs.append(texte)
            ids.append(f"form_{i}")

    print(f"  {len(docs)} documents total ({len(actualites)} actualités + {len(departements)} départements + {len(formations)} formations)")

    succes = 0
    for doc, id_ in zip(docs, ids):
        try:
            col.upsert(documents=[doc], ids=[id_])
            succes += 1
        except Exception as e:
            print(f"  ⚠️  Erreur: {e}")

    print(f"  {succes}/{len(docs)} documents indexés dans ChromaDB")
    return col


# ══════════════════════════════════════════════════════════════
# MAIN
# ══════════════════════════════════════════════════════════════
def build_index():
    print("\nBuild Index FSBM — RAG + Rasa")
    print("=" * 50)

    # 1. Actualités
    actualites = scraper_toutes_actualites()
    if not actualites:
        print("Aucune actualité — vérifie ta connexion")
        sys.exit(1)
    with open(JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(actualites, f, ensure_ascii=False, indent=2)
    print(f"\n💾 Actualités JSON → {JSON_PATH}")

    # 2. Départements
    departements = scraper_departements_local()

    # 3. Formations
    formations = scraper_formations_local()

    # 4. Indexer tout dans ChromaDB
    col = indexer_tout(actualites, departements, formations)

    # 5. Test
    print("\n🔍 Test RAG :")
    for q in ["événement campus", "département informatique", "licence biologie"]:
        r = col.query(query_texts=[q], n_results=1)
        ext = r["documents"][0][0][:80] if r["documents"][0] else "rien"
        print(f"  '{q}' → {ext}...")

    print("\n✅ Build Index terminé !")


if __name__ == "__main__":
    build_index()