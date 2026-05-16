"""
rag/text_cleaner.py
────────────────────
Nettoyage du texte brut scrapé avant indexation ChromaDB
Plus le texte est propre → meilleur embedding → meilleure précision RAG
"""
import re
import unicodedata


# ══════════════════════════════════════════════════════════════════
# NETTOYAGES DE BASE
# ══════════════════════════════════════════════════════════════════

def supprimer_html(texte: str) -> str:
    """Supprime les balises HTML résiduelles."""
    texte = re.sub(r'<[^>]+>', ' ', texte)
    texte = re.sub(r'&nbsp;', ' ', texte)
    texte = re.sub(r'&amp;', '&', texte)
    texte = re.sub(r'&lt;', '<', texte)
    texte = re.sub(r'&gt;', '>', texte)
    texte = re.sub(r'&quot;', '"', texte)
    return texte


def supprimer_css_js(texte: str) -> str:
    """Supprime les classes CSS Tailwind et le code JS."""
    # Classes CSS type "flex items-center space-x-2 text-sm..."
    texte = re.sub(
        r'\b(?:flex|grid|hidden|block|inline|items|justify|space|text|bg|'
        r'py|px|pt|pb|pl|pr|mt|mb|ml|mr|my|mx|w|h|min|max|rounded|shadow|'
        r'border|hover|focus|ring|offset|transition|cursor|pointer|opacity|'
        r'overflow|z|fixed|absolute|relative|sticky|top|bottom|left|right|'
        r'font|tracking|leading|whitespace|break|truncate|line|clamp|'
        r'sm:|md:|lg:|xl:)\S*',
        ' ', texte
    )
    # Classes avec tirets et chiffres (ex: "mt-4", "text-sm", "w-full")
    texte = re.sub(r'\b[a-z]+-\d+\b', ' ', texte)
    # Enlever les classes entre guillemets
    texte = re.sub(r'class="[^"]*"', ' ', texte)
    texte = re.sub(r"class='[^']*'", ' ', texte)
    return texte


def supprimer_urls(texte: str, garder_domaine: bool = True) -> str:
    """
    Supprime ou simplifie les URLs.
    garder_domaine=True → garde juste le domaine
    """
    if garder_domaine:
        texte = re.sub(
            r'https?://(?:www\.)?([a-zA-Z0-9.-]+)(?:/[^\s]*)?',
            r'\1', texte
        )
    else:
        texte = re.sub(r'https?://\S+', ' ', texte)
    return texte


def supprimer_caracteres_speciaux(texte: str) -> str:
    """Supprime les caractères non utiles pour le RAG."""
    # Garder lettres, chiffres, ponctuation française utile
    texte = re.sub(r'[^\w\s\.,;:!?()«»\'\-/\@]', ' ', texte)
    # Supprimer séquences de symboles répétés
    texte = re.sub(r'[-_=*]{2,}', ' ', texte)
    # Supprimer les UUIDs (ex: "64b24cc0-d7e2-4585-9c05-b38306745672")
    texte = re.sub(
        r'\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b',
        ' ', texte, flags=re.IGNORECASE
    )
    return texte


def normaliser_espaces(texte: str) -> str:
    """Normalise les espaces et sauts de ligne."""
    # Remplacer tabulations par espace
    texte = texte.replace('\t', ' ')
    # Plusieurs espaces → un seul
    texte = re.sub(r' {2,}', ' ', texte)
    # Plus de 2 sauts de ligne → 2 max
    texte = re.sub(r'\n{3,}', '\n\n', texte)
    # Supprimer espaces en début/fin de chaque ligne
    lignes = [l.strip() for l in texte.splitlines()]
    # Supprimer lignes vides consécutives
    lignes_propres = []
    precedente_vide = False
    for ligne in lignes:
        if not ligne:
            if not precedente_vide:
                lignes_propres.append("")
            precedente_vide = True
        else:
            lignes_propres.append(ligne)
            precedente_vide = False
    return "\n".join(lignes_propres).strip()


def normaliser_unicode(texte: str) -> str:
    """Normalise les caractères unicode (accents, etc.)."""
    # NFC : forme canonique composée (é = é, pas e + accent)
    texte = unicodedata.normalize('NFC', texte)
    return texte


def supprimer_lignes_courtes(texte: str, min_chars: int = 3) -> str:
    """Supprime les lignes trop courtes (navigation, boutons...)."""
    lignes = texte.splitlines()
    lignes_filtrees = [
        l for l in lignes
        if len(l.strip()) >= min_chars or not l.strip()
    ]
    return "\n".join(lignes_filtrees)


def supprimer_mots_navigation(texte: str) -> str:
    """Supprime les mots de navigation répétitifs."""
    mots_nav = [
        "Voir Formation", "Voir Plus", "Lire Plus",
        "Suivant", "Précédent", "Next", "Previous",
        "Accueil", "ACCUEIL", "Menu", "MENU",
        "→", "←", "▶", "◀", "»", "«",
        "Retour", "Fermer", "Close",
    ]
    for mot in mots_nav:
        texte = texte.replace(mot, " ")
    return texte


# ══════════════════════════════════════════════════════════════════
# NETTOYAGES SPÉCIFIQUES FSBM
# ══════════════════════════════════════════════════════════════════

def extraire_contenu_utile(texte: str) -> str:
    """
    Pour les pages de filières FSBM :
    Garde seulement les sections utiles pour le RAG.
    """
    sections_utiles = []

    # Chercher les sections clés
    patterns = {
        "description": r"(?:Description|Présentation)\s*[:\n](.*?)(?=\n[A-Z]|\Z)",
        "objectifs":   r"(?:Objectifs?|OBJECTIFS?)\s*[:\n](.*?)(?=\n[A-Z]|\Z)",
        "debouches":   r"(?:Débouchés?|DÉBOUCHÉS?|Insertion)\s*[:\n](.*?)(?=\n[A-Z]|\Z)",
        "cible":       r"(?:Cible|PUBLIC|Admission)\s*[:\n](.*?)(?=\n[A-Z]|\Z)",
    }

    for nom, pattern in patterns.items():
        match = re.search(pattern, texte, re.DOTALL | re.IGNORECASE)
        if match:
            contenu = match.group(1).strip()[:400]
            sections_utiles.append(f"{nom.upper()} : {contenu}")

    if sections_utiles:
        return "\n\n".join(sections_utiles)
    return texte[:800]  # fallback : 800 premiers caractères


# ══════════════════════════════════════════════════════════════════
# PIPELINE COMPLET
# ══════════════════════════════════════════════════════════════════

def nettoyer_texte(texte: str,
                   mode: str = "complet") -> str:
    """
    Pipeline de nettoyage principal.

    mode="complet"  → nettoyage maximal (pour indexation RAG)
    mode="léger"    → nettoyage minimal (pour affichage WhatsApp)
    """
    if not texte:
        return ""

    # Étape 1 : Unicode
    texte = normaliser_unicode(texte)

    # Étape 2 : Supprimer HTML
    texte = supprimer_html(texte)

    # Étape 3 : Supprimer CSS/JS (mode complet seulement)
    if mode == "complet":
        texte = supprimer_css_js(texte)

    # Étape 4 : Supprimer mots de navigation
    texte = supprimer_mots_navigation(texte)

    # Étape 5 : Simplifier URLs
    texte = supprimer_urls(texte, garder_domaine=True)

    # Étape 6 : Caractères spéciaux
    if mode == "complet":
        texte = supprimer_caracteres_speciaux(texte)

    # Étape 7 : Normaliser espaces
    texte = normaliser_espaces(texte)

    # Étape 8 : Supprimer lignes trop courtes
    texte = supprimer_lignes_courtes(texte, min_chars=5)

    return texte.strip()


def nettoyer_pour_rag(texte: str) -> str:
    """
    Nettoyage optimisé pour l'indexation RAG.
    Extrait les sections importantes.
    """
    texte = nettoyer_texte(texte, mode="complet")
    texte = extraire_contenu_utile(texte)
    return texte


def nettoyer_pour_whatsapp(texte: str, max_chars: int = 300) -> str:
    """
    Nettoyage léger pour affichage WhatsApp.
    Garde le texte lisible et court.
    """
    texte = nettoyer_texte(texte, mode="léger")
    # Tronquer intelligemment (à la phrase)
    if len(texte) > max_chars:
        texte = texte[:max_chars]
        # Couper à la dernière phrase complète
        dernier_point = max(
            texte.rfind('.'),
            texte.rfind('!'),
            texte.rfind('?')
        )
        if dernier_point > max_chars // 2:
            texte = texte[:dernier_point + 1]
        else:
            texte = texte + "..."
    return texte


# ══════════════════════════════════════════════════════════════════
# TEST
# ══════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    # Exemple de texte brut scrappé (avec tout le bruit)
    texte_brut = """
    <div class="flex items-center space-x-2 text-sm font-medium">
    Filière : BCG - SCIENCES DE L'ENVIRONNEMENT
    Spécialité : Gestion de l'Environnement   
    </div>
    
    OBJECTIFS
    La formation de Licence en Gestion de l'Environnement propose un ruban de modules 
    disciplinaires visant à faire acquérir aux étudiants des connaissances globales.
    - Ecologie des écosystèmes naturels, hydrobiologie
    - Outils d'évaluation des impacts anthropiques
    
    Voir Formation → Lire Plus → Next → Previous
    
    DÉBOUCHÉS DE LA FORMATION
    Le titulaire est assimilé à un technicien supérieur.
    Laboratoires publics (LPEE, INSP, SRM, etc.)
    
    class="rounded-lg border bg-card text-card-foreground shadow-sm h-full"
    https://www.fsbm.ma/formation/64b24cc0-d7e2-4585-9c05-b38306745672
    """

    print("=" * 50)
    print("TEXTE BRUT:")
    print(texte_brut[:200])

    print("\n" + "=" * 50)
    print("APRÈS NETTOYAGE COMPLET (pour RAG):")
    propre = nettoyer_pour_rag(texte_brut)
    print(propre)

    print("\n" + "=" * 50)
    print("APRÈS NETTOYAGE LÉGER (pour WhatsApp):")
    whatsapp = nettoyer_pour_whatsapp(texte_brut)
    print(whatsapp)