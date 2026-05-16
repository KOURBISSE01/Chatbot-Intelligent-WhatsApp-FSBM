import json
import os
import re
from playwright.sync_api import sync_playwright
from datetime import datetime

BASE_URL = "https://www.fsbm.ma"
OUTPUT_FILE = "departements.json"

def scraper_departements():
    print("\n" + "="*60)
    print("SCRAPER DEPARTEMENTS - FSBM")
    print("="*60)
    
    departements = []
    
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        
        page = browser.new_page(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
        )
        
        page.set_viewport_size({"width": 1920, "height": 1080})
        
        try:
            print(f"\n📡 Accès à {BASE_URL}/departments...")
            page.goto(f"{BASE_URL}/departments", timeout=30000)
            
            page.wait_for_selector("[role='tab']")
            print("✓ Page chargée")
            
            tabs = page.locator("[role='tab']")
            count = tabs.count()
            
            print(f"\n {count} départements trouvés\n")
            
            for idx in range(count):
                try:
                    tab = tabs.nth(idx)
                    dept_nom = tab.inner_text().strip()
                    
                    print(f"[{idx+1}/{count}] 🔍 {dept_nom}")
                    
                    # Récupérer l'ID du panel via aria-controls
                    panel_id = tab.get_attribute("aria-controls")
                    
                    tab.click()
                    page.wait_for_timeout(1500)
                    
                    # Attendre avec JS — évite le problème des : dans l'ID CSS
                    page.wait_for_function(
                        f"document.getElementById('{panel_id}')?.getAttribute('data-state') === 'active'",
                        timeout=15000
                    )
                    
                    # Sélectionner le panel par attribut id (accepte les : contrairement à #id)
                    panel = page.locator(f"[id='{panel_id}']")
                    
                    dept_data = {
                        "id": f"dept_{idx+1}",
                        "nom": dept_nom,
                        "chef": "",
                        "email": "",
                        "filieres": [],
                        "scraped_at": datetime.now().isoformat()
                    }
                    
                    # CHEF
                    try:
                        chef_el = panel.locator("a[href*='/faculty/']").first
                        if chef_el.count() > 0:
                            dept_data["chef"] = chef_el.inner_text().strip()
                            print(f"  👤 Chef: {dept_data['chef']}")
                    except:
                        print("  ⚠️ Chef non trouvé")
                    
                    # EMAIL
                    try:
                        email_el = panel.locator("a[href^='mailto:']").first
                        if email_el.count() > 0:
                            email_href = email_el.get_attribute("href") or ""
                            dept_data["email"] = email_href.replace("mailto:", "").strip()
                            print(f"  📧 Email: {dept_data['email']}")
                    except:
                        print("  ⚠️ Email non trouvé")
                    
                    # FILIÈRES
                    try:
                        cartes = panel.locator("a[href*='/formation/']")
                        nb_filieres = cartes.count()
                        
                        print(f"  📚 {nb_filieres} filières détectées")
                        
                        for f_idx in range(nb_filieres):
                            try:
                                carte = cartes.nth(f_idx)
                                href = carte.get_attribute("href") or ""
                                
                                parent = carte.locator(
                                    "xpath=ancestor::div[contains(@class,'rounded-lg')]"
                                ).first
                                
                                # titre
                                titre_el = parent.locator("h3").first
                                titre = titre_el.inner_text().strip() if titre_el.count() > 0 else "Unknown"
                                
                                # type
                                type_el = parent.locator(".rounded-full, [class*='badge']").first
                                type_f = type_el.inner_text().strip() if type_el.count() > 0 else "Licence"
                                
                                # responsable (regex)
                                resp_text = parent.inner_text()
                                responsable = ""
                                match = re.search(r"Responsable:\s*(.+)", resp_text)
                                if match:
                                    responsable = match.group(1).strip()
                                
                                lien = href if href.startswith("http") else (BASE_URL + href)
                                
                                filiere = {
                                    "titre": titre,
                                    "type": type_f,
                                    "responsable": responsable,
                                    "lien": lien
                                }
                                
                                dept_data["filieres"].append(filiere)
                                print(f"     ✅ {type_f} - {titre[:40]}")
                                
                            except Exception as e:
                                print(f"     ⚠️ Erreur filière {f_idx+1}: {str(e)[:50]}")
                    
                    except Exception as e:
                        print(f"  ⚠️ Erreur scraping filières: {e}")
                    
                    departements.append(dept_data)
                    print(f"  ✓ {len(dept_data['filieres'])} filières indexées\n")
                
                except Exception as e:
                    print(f"  ⚠️ Erreur onglet {idx+1}: {e}\n")
        
        except Exception as e:
            print(f"\n❌ Erreur page: {e}")
        
        finally:
            browser.close()
    
    print("="*60)
    print("Scraping terminé!")
    print(f" {len(departements)} départements")
    total_filieres = sum(len(d['filieres']) for d in departements)
    print(f"  {total_filieres} filières")
    print("="*60 + "\n")
    
    return departements