import json
import os
import re
import pdfplumber

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FORM_JSON = os.path.join(BASE_DIR,"rag","formations.json")
PDF_DIR   = os.path.join(BASE_DIR ,"fiches_techniques_pdf")


def fix_pdf_path(pdf_local):
    if not pdf_local:
        return ""
    if os.path.isabs(pdf_local) and os.path.exists(pdf_local):
        return pdf_local
    abs_path = os.path.join(BASE_DIR, pdf_local)
    if os.path.exists(abs_path):
        return abs_path
    basename = os.path.basename(pdf_local)
    direct = os.path.join(PDF_DIR, basename)
    if os.path.exists(direct):
        return direct
    return ""


def extraire_texte_pdf(pdf_path):
    """Extrait tout le texte du PDF"""
    try:
        texte = ""
        with pdfplumber.open(pdf_path) as pdf:
            for page in pdf.pages:
                t = page.extract_text()
                if t:
                    texte += t + "\n"
        return texte
    except Exception as e:
        print(f"  ⚠️ Erreur extraction: {e}")
        return ""


def extraire_section(texte, debut_mots, fin_mots):
    """Extrait une section entre deux mots-clés"""
    texte_upper = texte.upper()
    
    start = -1
    for mot in debut_mots:
        idx = texte_upper.find(mot.upper())
        if idx != -1:
            start = idx + len(mot)
            break
    
    if start == -1:
        return ""
    
    end = len(texte)
    for mot in fin_mots:
        idx = texte_upper.find(mot.upper(), start)
        if idx != -1 and idx < end:
            end = idx
    
    section = texte[start:end].strip()
    # Nettoyer
    section = re.sub(r'\n{3,}', '\n\n', section)
    section = section.strip()
    return section[:800]  # Max 800 chars


def extraire_info_pdf(texte):
    """Extrait email, objectifs, débouchés depuis le texte"""
    result = {
        "email_responsable": "",
        "objectifs": "",
        "debouches": "",
        "description": ""
    }
    
    # Email
    email_match = re.search(r'E\.?MAIL\s*:?\s*([a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,})', texte, re.IGNORECASE)
    if email_match:
        result["email_responsable"] = email_match.group(1).strip()
    
    # Objectifs
    objectifs = extraire_section(
        texte,
        ["OBJECTIFS\n", "OBJECTIF\n", "OBJECTIFS "],
        ["DÉBOUCHÉS", "DEBOUCHES", "COMPÉTENCES", "COMPETENCES", "PROGRAMME", "CONDITIONS"]
    )
    if objectifs:
        result["objectifs"] = objectifs
    
    # Débouchés
    debouches = extraire_section(
        texte,
        ["DÉBOUCHÉS DE LA FORMATION\n", "DÉBOUCHÉS\n", "DEBOUCHES\n", "DÉBOUCHÉS "],
        ["CONDITIONS D'ACCÈS", "CONDITIONS D'ACCES", "PROGRAMME", "PARTENAIRES", "FIN"]
    )
    if debouches:
        result["debouches"] = debouches
    
    # Description (premiers paragraphes après le titre)
    desc = extraire_section(
        texte,
        ["PRÉSENTATION\n", "PRESENTATION\n", "DESCRIPTION\n"],
        ["OBJECTIFS", "DÉBOUCHÉS", "COMPÉTENCES"]
    )
    if desc:
        result["description"] = desc
    
    return result


def update_formations():
    print("="*60)
    print("UPDATE FORMATIONS — Extraction PDF")
    print("="*60)
    
    if not os.path.exists(FORM_JSON):
        print(f"❌ {FORM_JSON} non trouvé!")
        return
    
    with open(FORM_JSON, 'r', encoding='utf-8') as f:
        data = json.load(f)
    
    formations = data.get('formations', [])
    print(f"\n📚 {len(formations)} formations à traiter\n")
    
    updated = 0
    
    for i, formation in enumerate(formations):
        titre = formation['titre']
        pdf_local = fix_pdf_path(formation.get('pdf_local', ''))
        
        print(f"[{i+1}/{len(formations)}] {titre[:45]}...")
        
        if not pdf_local:
            print(f"  ⚠️ Pas de PDF")
            continue
        
        texte = extraire_texte_pdf(pdf_local)
        if not texte:
            print(f"  ⚠️ PDF vide ou illisible")
            continue
        
        info = extraire_info_pdf(texte)
        
        # Mettre à jour seulement si vide ou amélioration
        changed = False
        
        if  info["email_responsable"]:
            formation["email_responsable"] = info["email_responsable"]
            changed = True
            print(f"  📧 Email: {info['email_responsable']}")
        
        if info["objectifs"] and (not formation.get("objectifs") or formation["objectifs"] == ""):
            formation["objectifs"] = info["objectifs"]
            changed = True
            print(f"  🎯 Objectifs: {info['objectifs'][:60]}...")
        
        if info["debouches"] and (not formation.get("debouches") or formation["debouches"] == ""):
            formation["debouches"] = info["debouches"]
            changed = True
            print(f"  💼 Débouchés: {info['debouches'][:60]}...")
        
        if info["description"] and (not formation.get("description") or formation["description"] == "" or formation["description"] == "Type de Formation"):
            formation["description"] = info["description"]
            changed = True
            print(f"  📝 Description: {info['description'][:60]}...")
        
        if changed:
            updated += 1
            print(f"  ✅ Mis à jour")
        else:
            print(f"  ℹ️ Déjà rempli ou rien trouvé")
    
    # Sauvegarder
    with open(FORM_JSON, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    
    print(f"\n{'='*60}")
    print(f"✅ {updated}/{len(formations)} formations mises à jour")
    print(f"💾 Sauvegardé → {FORM_JSON}")
    print("="*60)
    print("\n⚠️  N'oublie pas de relancer: python rag/build_index.py")


if __name__ == "__main__":
    update_formations()
