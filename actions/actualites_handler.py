import json
import os
import re

BASE_DIR  = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JSON_PATH = os.path.join(BASE_DIR, "rag", "actualites.json")

# Mots à ignorer lors du filtrage
STOP_WORDS = {
    "donne", "voir", "liste", "les", "des", "pour", "quoi", "avec",
    "dans", "sur", "que", "qui", "actualite", "actualites", "news",
    "fsbm", "possible", "concernant", "dernières", "derniers", "show",
    "affiche", "donne", "moi", "veux", "veut", "cherche", "trouver"
}


def charger_actualites() -> list:
    """Charge les actualités depuis le fichier JSON."""
    try:
        with open(JSON_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        print(f"[ACTU] Fichier non trouvé: {JSON_PATH}")
        return []
    except Exception as e:
        print(f"[ACTU] Erreur chargement: {e}")
        return []


def extraire_nombre(question: str) -> int:
    """Extrait le nombre d'actualités demandé dans la question. Par défaut 5."""
    match = re.search(r'\b(\d+)\b', question)
    if match:
        n = int(match.group(1))
        return max(1, min(n, 20))
    return 5


def extraire_mots_cles(question: str) -> list:
    """Extrait les mots-clés pertinents de la question."""
    question_sans_chiffres = re.sub(r'\b\d+\b', '', question)
    mots = question_sans_chiffres.lower().split()
    mots_cles = [
        mot for mot in mots
        if len(mot) > 3 and mot not in STOP_WORDS
    ]
    print(f"[ACTU] Mots-clés: {mots_cles}")
    return mots_cles


def filtrer_actualites(actualites: list, mots_cles: list, nombre: int) -> list:
    """Filtre les actualités par mots-clés et limite au nombre demandé."""
    if not mots_cles:
        return actualites[:nombre]

    filtrées = []
    for actu in actualites:
        texte = (
            actu.get("titre", "") + " " +
            actu.get("resume", actu.get("description", "")) + " " +
            actu.get("categorie", "")
        ).lower()
        if any(mot in texte for mot in mots_cles):
            filtrées.append(actu)

    return filtrées[:nombre] if filtrées else actualites[:nombre]


def formater_actualites(actualites: list, mots_cles: list, nombre: int) -> str:
    """Formate les actualités pour WhatsApp."""
    if not actualites:
        return "😕 Aucune actualité disponible."

    if mots_cles:
        header = f"🔍 *Résultats pour '{' '.join(mots_cles)}'* ({len(actualites)} résultats)\n\n"
    else:
        header = f"📢 *Dernières actualités FSBM ({len(actualites)}):*\n\n"

    reponse = header
    for i, actu in enumerate(actualites, 1):
        reponse += f"*{i}. {actu.get('titre', '')}*\n"
        if actu.get("date"):
            reponse += f"📅 {actu['date']}\n"
        if actu.get("categorie"):
            reponse += f"🏷️ {actu['categorie']}\n"

        # ← Afficher résumé Groq si disponible, sinon description classique
        if actu.get("description"):
                reponse += f"📝 {actu['description'][:200]}\n"
        if actu.get("resume"):
                reponse += f"🤖 {actu['resume'][:200]}\n"
        if actu.get("lien"):
                reponse += f"🔗 {actu['lien']}\n"

    reponse += "0️⃣ ↩ Retour"
    return reponse


def get_actualites_response(question: str) -> str:
    """
    Fonction principale — appelée depuis actions.py
    Retourne la réponse formatée selon la question.
    """
    actualites = charger_actualites()
    if not actualites:
        return "😕 Actualités non disponibles.\nLance: python rag/build_index.py"

    nombre    = extraire_nombre(question)
    mots_cles = extraire_mots_cles(question)
    filtrées  = filtrer_actualites(actualites, mots_cles, nombre)

    mots_affichés = mots_cles if filtrées != actualites[:nombre] else []

    return formater_actualites(filtrées, mots_affichés, nombre)