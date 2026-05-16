import json
import os
import requests
from pathlib import Path
from playwright.sync_api import sync_playwright
from datetime import datetime
from urllib.parse import urlparse

BASE_URL = "https://www.fsbm.ma"
OUTPUT_FILE = "formations.json"
PDF_FOLDER = "fiches_techniques_pdf"

# Créer dossier PDFs
Path(PDF_FOLDER).mkdir(exist_ok=True)


def scraper_formations(departements_json="departements.json"):
    """
    Scrape les formations à partir des liens dans departements.json
    Récupère:
    - Description
    - Objectifs
    - Débouchés
    - Responsable + email
    - PDF/Fiche technique
    """
    
    print("\n" + "="*60)
    print("SCRAPER FORMATIONS & FICHES TECHNIQUES")
    print("="*60)
    
    # Charger les départements
    if not os.path.exists(departements_json):
        print(f" {departements_json} non trouvé!")
        print("   Lancez d'abord: python scraper-departement.py")
        return []
    
    with open(departements_json, 'r', encoding='utf-8') as f:
        data = json.load(f)
        departements = data if isinstance(data, list) else data.get('departements', [])
    
    print(f"\nChargement de {len(departements)} départements...")
    
    formations = []
    
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.set_viewport_size({"width": 1920, "height": 1080})
        
        total_filieres = sum(len(d['filieres']) for d in departements)
        current = 0
        
        for dept in departements:
            print(f"\n  {dept['nom']}")
            
            for filiere in dept['filieres']:
                current += 1
                lien = filiere['lien']
                titre = filiere['titre']
                
                print(f"  [{current}/{total_filieres}] 📖 {titre[:40]}...")
                
                try:
                    # Accéder à la page formation
                    page.goto(lien, timeout=30000)
                    page.wait_for_timeout(2000)
                    
                    formation = {
                        "id": f"form_{current}",
                        "titre": titre,
                        "type": filiere['type'],
                        "departement": dept['nom'],
                        "responsable": filiere['responsable'],
                        "lien": lien,
                        "description": "",
                        "objectifs": "",
                        "debouches": "",
                        "email_responsable": "",
                        "pdf_url": "",
                        "pdf_local": "",
                        "scraped_at": datetime.now().isoformat()
                    }
                    
                    # ═══════════════════════════════════════════════════════
                    # DESCRIPTION
                    # ═══════════════════════════════════════════════════════
                    try:
                        desc_el = page.locator(
                            "main p.text-gray-600, main p.leading-relaxed"
                        ).first
                        
                        if desc_el.count() > 0:
                            formation["description"] = desc_el.inner_text().strip()
                    except:
                        pass
                    
                    # ═══════════════════════════════════════════════════════
                    # TEXTE COMPLET (pour extraire objectifs/débouchés)
                    # ═══════════════════════════════════════════════════════
                    try:
                        main_el = page.locator("main").first
                        
                        if main_el.count() > 0:
                            texte_complet = main_el.inner_text()
                            
                            # Objectifs
                            if "objectif" in texte_complet.lower():
                                idx = texte_complet.lower().find("objectif")
                                formation["objectifs"] = texte_complet[idx:idx+500].strip()
                            
                            # Débouchés
                            if "débouché" in texte_complet.lower():
                                idx = texte_complet.lower().find("débouché")
                                formation["debouches"] = texte_complet[idx:idx+500].strip()
                    except:
                        pass
                    
                    # ═══════════════════════════════════════════════════════
                    # EMAIL RESPONSABLE
                    # ═══════════════════════════════════════════════════════
                    try:
                        email_el = page.locator(
                            "aside a[href^='mailto:'], "
                            "a[href^='mailto:'][class*='text-blue']"
                        ).first
                        
                        if email_el.count() > 0:
                            href = email_el.get_attribute("href") or ""
                            formation["email_responsable"] = href.replace("mailto:", "").strip()
                    except:
                        pass
                    
                    # ═══════════════════════════════════════════════════════
                    # PDF/FICHE TECHNIQUE
                    # ═══════════════════════════════════════════════════════
                    try:
                        # Chercher iframe PDF (le plus courant)
                        iframe_pdf = page.locator(
                            "iframe[src*='.pdf'], "
                            "iframe[src*='supabase'], "
                            "embed[src*='.pdf']"
                        ).first
                        
                        if iframe_pdf.count() > 0:
                            src = iframe_pdf.get_attribute("src") or ""
                            
                            if src and ".pdf" in src.lower():
                                formation["pdf_url"] = src
                                
                                # Télécharger le PDF
                                pdf_local = telecharger_pdf(src, titre, current)
                                if pdf_local:
                                    formation["pdf_local"] = pdf_local
                                    print(f"     ✅ PDF téléchargé")
                    except:
                        pass
                    
                    formations.append(formation)
                    
                except Exception as e:
                    print(f"     ⚠️  Erreur: {str(e)[:50]}")
                    continue
        
        browser.close()
    
    print("\n" + "="*60)
    print(f" Scraping terminé!")
    print(f"{len(formations)} formations")
    pdf_count = len([f for f in formations if f['pdf_local']])
    print(f"{pdf_count} PDFs téléchargés")
    print("="*60 + "\n")
    
    return formations


def telecharger_pdf(url, titre, idx):
    """
    Télécharge le PDF et le sauvegarde localement
    Retourne le chemin local si succès, None sinon
    """
    
    if not url or not url.startswith('http'):
        return None
    
    try:
        headers = {'User-Agent': 'Mozilla/5.0 (compatible; FSBM-Bot/1.0)'}
        response = requests.get(url, timeout=20, headers=headers, verify=False)
        response.raise_for_status()
        
        # Vérifier que c'est un PDF
        if response.headers.get('content-type', '').find('pdf') == -1 and response.content[:4] != b'%PDF':
            return None
        
        # Générer nom fichier
        nom_fichier = f"{idx:03d}_{titre[:40].replace(' ', '_')}.pdf"
        chemin_local = os.path.join(PDF_FOLDER, nom_fichier)
        
        # Sauvegarder
        with open(chemin_local, 'wb') as f:
            f.write(response.content)
        
        return chemin_local
    
    except Exception as e:
        print(f"     ⚠️  Erreur PDF: {str(e)[:50]}")
        return None


def sauvegarder_json(formations):
    """Sauvegarde les formations en JSON"""
    
    output = {
        "timestamp": datetime.now().isoformat(),
        "source": BASE_URL,
        "total_formations": len(formations),
        "pdf_folder": PDF_FOLDER,
        "formations": formations
    }
    
    with open(OUTPUT_FILE, 'w', encoding='utf-8') as f:
        json.dump(output, f, ensure_ascii=False, indent=2)
    
    print(f"Données sauvegardées → {OUTPUT_FILE}")
    print(f"   JSON: {os.path.getsize(OUTPUT_FILE) / 1024:.1f} KB")
    print(f"   PDFs: {PDF_FOLDER}/")


def afficher_resume(formations):
    """Affiche un résumé des formations"""
    
    print("\n" + "="*60)
    print(" RÉSUMÉ DES FORMATIONS")
    print("="*60 + "\n")
    
    # Grouper par département
    by_dept = {}
    for f in formations:
        dept = f['departement']
        if dept not in by_dept:
            by_dept[dept] = []
        by_dept[dept].append(f)
    
    for dept, forms in sorted(by_dept.items()):
        print(f" {dept}")
        
        licences = [f for f in forms if 'Licence' in f['type']]
        masters = [f for f in forms if 'Master' in f['type']]
        
        if licences:
            print(f" Licences ({len(licences)}):")
            for f in licences:
                pdf_icon = "📄" if f['pdf_local'] else "  "
                print(f"     {pdf_icon} {f['titre']}")
        
        if masters:
            print(f"  🎓 Masters ({len(masters)}):")
            for f in masters:
                pdf_icon = "📄" if f['pdf_local'] else "  "
                print(f"     {pdf_icon} {f['titre']}")
        
        print()
    
    # Statistiques
    pdf_count = len([f for f in formations if f['pdf_local']])
    print("="*60)
    print(f"Statistiques:")
    print(f"  Total formations: {len(formations)}")
    print(f"  Fiches PDF: {pdf_count}/{len(formations)}")
    print(f"  Taux: {pdf_count/len(formations)*100:.1f}%")
    print("="*60 + "\n")


def charger_formations(json_file="formations.json"):
    """Charge les formations depuis le JSON"""
    
    if not os.path.exists(json_file):
        return []
    
    with open(json_file, 'r', encoding='utf-8') as f:
        data = json.load(f)
        return data.get('formations', [])


def chercher_formation(nom_filiere):
    formations = charger_formations(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "rag", "formations.json"))
    nom_lower = nom_filiere.lower().strip()
    
    # 1. Match exact
    for f in formations:
        if f['titre'].lower().strip() == nom_lower:
            return {
                "formation": f,
                "pdf_existe": os.path.exists(f['pdf_local']) if f['pdf_local'] else False
            }
    
    # 2. Match contenu (nom dans titre)
    for f in formations:
        if nom_lower in f['titre'].lower():
            return {
                "formation": f,
                "pdf_existe": os.path.exists(f['pdf_local']) if f['pdf_local'] else False
            }
    
    # 3. Match partiel (tous les mots doivent matcher)
    mots = [m for m in nom_lower.split() if len(m) > 2]
    for f in formations:
        titre_lower = f['titre'].lower()
        if mots and all(mot in titre_lower for mot in mots):
            return {
                "formation": f,
                "pdf_existe": os.path.exists(f['pdf_local']) if f['pdf_local'] else False
            }
    
    # 4. Match partiel souple (au moins un mot)
    for f in formations:
        titre_lower = f['titre'].lower()
        if any(mot in titre_lower for mot in mots if len(mot) > 4):
            return {
                "formation": f,
                "pdf_existe": os.path.exists(f['pdf_local']) if f['pdf_local'] else False
            }
    
    return None

if __name__ == "__main__":
    # Scraper
    formations = scraper_formations()
    
    if formations:
        # Afficher résumé
        afficher_resume(formations)
        
        # Sauvegarder JSON
        sauvegarder_json(formations)
        
        print("\n✨ Terminé!")
        print(f"   📚 Données: formations.json")
        print(f"   📁 PDFs: {PDF_FOLDER}/")
        print(f"\n💡 Usage:")
        print(f"   from scraper-formation import chercher_formation")
        print(f"   result = chercher_formation('informatique')")
        print(f"   if result:")
        print(f"       formation = result['formation']")
        print(f"       pdf = result['pdf_existe']")
    else:
        print("\n❌ Aucune donnée scrapée")
        print("   Vérifiez que departements.json existe")