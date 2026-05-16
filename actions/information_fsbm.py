import json
import os
from playwright.sync_api import sync_playwright
from datetime import datetime

BASE_URL = "https://www.fsbm.ma"
KEY_FIGURES_URL = "https://www.fsbm.ma/key-figures"
OUTPUT_FILE = "fsbm_infos.json"


# ══════════════════════════════════════════════════════════════════
# DONNÉES STATIQUES - Ne changent pas
# ══════════════════════════════════════════════════════════════════

FSBM_STATIC = {
    "faculte": {
        "nom_complet": "Faculté des Sciences Ben M'Sick",
        "sigle": "FSBM",
        "universite": "Université Hassan II de Casablanca",
        "adresse": "Boulevard Driss El Harti, Ben M'sik, Casablanca, Maroc",
        "telephone": "(+212) 6 61 44 24 27",
        "email": "fsbm.contact@univh2c.ma",
        "site_web": "https://www.fsbm.ma",
        "horaires": "Lundi – Samedi : 8h30 – 17h00",
        "facebook": "https://www.facebook.com/UH2M.FSBM",
        "twitter": "https://x.com/uh2c_fsbm",
        "linkedin": "https://www.linkedin.com/showcase/fsbmunivh2c/",
    },
    "scolarite": {
        "email": "scolarite@fsbm.ma",
        "horaires": "Lundi – Jeudi : 9h00 – 15h00",
        "documents": [
            "Attestation d'inscription",
            "Relevé de notes",
            "Attestation de réussite",
            "Diplôme",
            "Equivalence",
            "Transfert de dossier"
        ]
    },
    "portails": {
        "notes": "https://entv26.univh2c.ma/dossierPedago/",
        "elearning": "https://ent.univh2c.ma/uPortal/f/welcome/normal/render.uP",
        "site_officiel": "https://www.fsbm.ma"
    },
    "admission": {
        "licence": "Baccalauréat scientifique (SVT, PC, SM, TMG...)",
        "master": "Licence dans le domaine + dossier de candidature",
        "doctorat": "Master recherche + projet de thèse"
    }
}


def scraper_chiffres_cles():
    """
    Scrape https://www.fsbm.ma/key-figures
    Récupère les statistiques de l'année universitaire
    """
    
    print("\n📊 Scraping des chiffres clés...")
    chiffres = {}
    
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.set_viewport_size({"width": 1920, "height": 1080})
        
        try:
            print(f"  📡 Accès à {KEY_FIGURES_URL}...")
            page.goto(KEY_FIGURES_URL, timeout=30000)
            page.wait_for_timeout(3000)
            print("  ✓ Page chargée")
            
            # ═══════════════════════════════════════════════════════
            # EXTRAIRE LES CHIFFRES - Cartes récapitulatives
            # ═══════════════════════════════════════════════════════
            
            try:
                summary_cards = page.locator(
                    "div[class*='flex'][class*='items-center'][class*='space-x']"
                ).all()
                
                print(f"  📈 {len(summary_cards)} cartes trouvées")
                
                for idx, card in enumerate(summary_cards, 1):
                    try:
                        # Chercher le nombre 
                        value_el = card.locator("h3, div[class*='text-3xl']").first
                        
                        # Chercher le label 
                        label_el = card.locator("p[class*='text-gray']").first
                        
                        if value_el.count() > 0 and label_el.count() > 0:
                            value = value_el.inner_text().strip()
                            label = label_el.inner_text().strip()
                            
                            if value and label:
                                chiffres[label] = value
                                print(f"     ✅ {label}: {value}")
                    except Exception as e:
                        print(f"     ⚠️  Erreur carte {idx}: {str(e)[:50]}")
                        continue
            
            except Exception as e:
                print(f"  ⚠️  Erreur extraction cartes: {e}")
            
            # ═══════════════════════════════════════════════════════
            # EXTRAIRE LES DONNÉES EN LIGNES
            # ═══════════════════════════════════════════════════════
            
            try:
                # Chercher les lignes de données 
                rows = page.locator(
                    "div[class*='flex'][class*='justify-between'][class*='py']"
                ).all()
                
                print(f"  📋 {len(rows)} lignes de données")
                
                for row in rows:
                    try:
                
                        label_el = row.locator("span[class*='font-medium']").first
                        
                      
                        value_el = row.locator(
                            "div[class*='font-semibold'], span[class*='font-semibold']"
                        ).first
                        
                        if label_el.count() > 0 and value_el.count() > 0:
                            label = label_el.inner_text().strip()
                            value = value_el.inner_text().strip()
                            
                            if label and value and label not in chiffres:
                                chiffres[label] = value
                                print(f"     ✅ {label}: {value}")
                    except Exception as e:
                        print(f"     ⚠️  Erreur ligne: {str(e)[:50]}")
                        continue
            
            except Exception as e:
                print(f"  ⚠️  Erreur extraction lignes: {e}")
        
        except Exception as e:
            print(f"  ❌ Erreur page: {e}")
        
        finally:
            browser.close()
    
    print(f"  ✓ {len(chiffres)} chiffres extraits")
    return chiffres


def construire_fsbm_complet():
    """
    Combine les données statiques et dynamiques
    Retourne un dictionnaire complet avec toutes les infos FSBM
    """
    
    print("\n" + "="*60)
    print("🏛️  SCRAPER FSBM - INFORMATIONS COMPLÈTES")
    print("="*60)
    
  
    chiffres_cles = scraper_chiffres_cles()
    
  
    fsbm_complet = {
        "timestamp": datetime.now().isoformat(),
        "source": BASE_URL,
        "statique": FSBM_STATIC,
        "chiffres_cles": chiffres_cles,
        "chiffres_disponibles": len(chiffres_cles) > 0
    }
    
    print("\n" + "="*60)
    print("✅ Scraping terminé!")
    print(f"   📊 {len(chiffres_cles)} chiffres clés")
    print("="*60 + "\n")
    
    return fsbm_complet


def sauvegarder_json(fsbm_data):
    """Sauvegarde les infos FSBM en JSON"""
    
    with open(OUTPUT_FILE, 'w', encoding='utf-8') as f:
        json.dump(fsbm_data, f, ensure_ascii=False, indent=2)
    
    print(f"💾 Données sauvegardées → {OUTPUT_FILE}")
    print(f"   Taille: {os.path.getsize(OUTPUT_FILE) / 1024:.1f} KB")


def afficher_resume(fsbm_data):
    """Affiche un résumé des infos FSBM"""
    
    print("\n" + "="*60)
    print("📋 RÉSUMÉ - FSBM")
    print("="*60)
    
    # Infos générales
    f = fsbm_data['statique']['faculte']
    print(f"\n🏛️  {f['nom_complet']}")
    print(f"   📍 {f['adresse']}")
    print(f"   📞 {f['telephone']}")
    print(f"   📧 {f['email']}")
    print(f"   🌐 {f['site_web']}")
    print(f"   ⏰ {f['horaires']}")
    
    # Scolarité
    s = fsbm_data['statique']['scolarite']
    print(f"\n📚 Scolarité")
    print(f"   📧 {s['email']}")
    print(f"   ⏰ {s['horaires']}")
    print(f"   Documents: {', '.join(s['documents'][:3])}...")
    
    # Portails
    p = fsbm_data['statique']['portails']
    print(f"\n💻 Portails en ligne")
    print(f"   Notes: {p['notes'][:50]}...")
    print(f"   E-learning: {p['elearning'][:50]}...")
    
    # Admission
    a = fsbm_data['statique']['admission']
    print(f"\n📝 Conditions d'admission")
    print(f"   Licence: {a['licence'][:50]}...")
    print(f"   Master: {a['master'][:50]}...")
    print(f"   Doctorat: {a['doctorat'][:50]}...")
    
    # Chiffres clés
    if fsbm_data['chiffres_disponibles']:
        print(f"\n📊 Chiffres clés")
        for label, value in list(fsbm_data['chiffres_cles'].items())[:5]:
            print(f"   {label}: {value}")
        if len(fsbm_data['chiffres_cles']) > 5:
            print(f"   ... et {len(fsbm_data['chiffres_cles']) - 5} autres")
    
    print("\n" + "="*60 + "\n")


def charger_fsbm_json(json_file=OUTPUT_FILE):
    """Charge les infos FSBM depuis le JSON"""
    
    if not os.path.exists(json_file):
        return None
    
    with open(json_file, 'r', encoding='utf-8') as f:
        return json.load(f)


def obtenir_info_fsbm(clé):
    """
    Récupère une information spécifique de FSBM
    Exemples:
      obtenir_info_fsbm("email")
      obtenir_info_fsbm("telephone")
      obtenir_info_fsbm("site_web")
    """
    
    fsbm = charger_fsbm_json()
    
    if not fsbm:
        return None
    
    # Chercher dans les données statiques
    statique = fsbm.get('statique', {})
    

    for section in statique.values():
        if isinstance(section, dict):
            if clé in section:
                return section[clé]
        elif isinstance(section, list):
            if clé in section:
                return section[clé]
    
    return None


def afficher_contact():
    """Affiche les infos de contact principales"""
    
    fsbm = charger_fsbm_json()
    
    if not fsbm:
        print("❌ Fichier JSON non trouvé")
        return
    
    f = fsbm['statique']['faculte']
    
    print("\n" + "="*60)
    print("📞 CONTACT FSBM")
    print("="*60)
    print(f"Telephone: {f['telephone']}")
    print(f"Email: {f['email']}")
    print(f"Adresse: {f['adresse']}")
    print(f"Horaires: {f['horaires']}")
    print("="*60 + "\n")


if __name__ == "__main__":
  
    fsbm_data = construire_fsbm_complet()
    
    if fsbm_data['chiffres_cles'] or fsbm_data['statique']:
        # Afficher résumé
        afficher_resume(fsbm_data)
        
        # Sauvegarder JSON
        sauvegarder_json(fsbm_data)
        
        print("✨ Terminé!")
        print(f"   📋 Infos FSBM: fsbm_infos.json")
        print(f"\n💡 Usage:")
        print(f"   from scraper-fsbm import charger_fsbm_json, obtenir_info_fsbm")
        print(f"   fsbm = charger_fsbm_json()")
        print(f"   email = obtenir_info_fsbm('email')")
        print(f"   print(email)  # → 'fsbm.contact@univh2c.ma'")
    else:
        print("\n❌ Aucune donnée scrapée")
