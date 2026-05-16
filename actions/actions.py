import os, json, chromadb, sys, io
from groq import Groq
from chromadb.utils import embedding_functions
from dotenv import load_dotenv
from rasa_sdk import Action, Tracker
from rasa_sdk.executor import CollectingDispatcher
from rasa_sdk.forms import FormValidationAction
from rasa_sdk.events import SlotSet
from rasa_sdk.types import DomainDict
from typing import Any, Text, Dict, List
from difflib import get_close_matches
import logging
import unicodedata

logger = logging.getLogger(__name__)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from scraper_emploi import get_emploi_image, resoudre_filiere, SOUS_FILIERES, FILIERE_MAPPING
from image_sender import send_image_direct, send_pdf_as_image
from actualites_handler import get_actualites_response
from scraper_formation import chercher_formation, charger_formations
from email_sender import send_student_request_email

# ── Config ─────────────────────────────────────────────────────────────────────
BASE_DIR    = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHROMA_PATH = os.path.join(BASE_DIR, "rag", "chroma_db")
DEPT_JSON   = os.path.join(BASE_DIR, "rag", "departements.json")
FORM_JSON   = os.path.join(BASE_DIR, "rag", "formations.json")
PDF_DIR     = os.path.join(BASE_DIR, "fiches_techniques_pdf")

load_dotenv(os.path.join(BASE_DIR, ".env"))

groq_client = Groq(api_key=os.getenv("GROQ_API_KEY"))

SECTIONS_LIST = (
    "S2: PC1 PC2 PC3 | BG1 BG2 BG3 | MI1 | IA1\n"
    "S4: P4A C4A B4A G4A M4A I4A IA4A\n"
    "S6: P6A C6A B6A B6B B6C G6A M6A I6A EXC6"
)

FORMATIONS_CACHE = None


# ── Utils ──────────────────────────────────────────────────────────────────────
def get_formations():
    global FORMATIONS_CACHE
    if FORMATIONS_CACHE is None:
        FORMATIONS_CACHE = charger_formations(FORM_JSON)
    return FORMATIONS_CACHE


def truncate(text, length=200):
    return text[:length].rsplit(' ', 1)[0] if text else "Non disponible"


def send_error(dispatcher, msg="Erreur interne"):
    dispatcher.utter_message(text=f"❌ {msg}")


def fix_pdf_path(pdf_local):
    """Corrige le chemin relatif du PDF vers chemin absolu"""
    if not pdf_local:
        return ""
    if os.path.isabs(pdf_local) and os.path.exists(pdf_local):
        return pdf_local
    # Chemin relatif → absolu
    abs_path = os.path.join(BASE_DIR, pdf_local)
    if os.path.exists(abs_path):
        return abs_path
    # Chercher juste le nom du fichier dans PDF_DIR
    basename = os.path.basename(pdf_local)
    direct = os.path.join(PDF_DIR, basename)
    if os.path.exists(direct):
        return direct
    return ""


def extraire_mot_cle(texte, mots_dept):
    """Extrait le département/formation depuis une phrase"""
    texte_lower = texte.lower()
    for mot in mots_dept:
        if mot.lower() in texte_lower:
            return mot
    return texte


# ══════════════════════════════════════════════════════════════════════════════
# ACTION 1 — Emploi du temps
# ══════════════════════════════════════════════════════════════════════════════
class ActionEnvoyerEmploi(Action):
    def name(self): return "action_envoyer_emploi"

    def run(self, dispatcher: CollectingDispatcher,
            tracker: Tracker, domain: dict) -> list:

        filiere = tracker.get_slot("filiere")
        phone   = tracker.sender_id

        if not filiere:
            text = tracker.latest_message.get("text", "").upper().strip()
            if text in FILIERE_MAPPING:
                filiere = text

        if not filiere:
            dispatcher.utter_message(
                text=f"Pour quelle filière ?\n\n{SECTIONS_LIST}")
            return []

        filiere = resoudre_filiere(filiere)

        if filiere in SOUS_FILIERES:
            dispatcher.utter_message(text=SOUS_FILIERES[filiere])
            return [SlotSet("filiere", None)]

        dispatcher.utter_message(text=f"⏳ Recherche emploi du temps {filiere}...")

        img = get_emploi_image(filiere)

        if img is None:
            dispatcher.utter_message(text=(
                f"❌ Emploi du temps *{filiere}* introuvable.\n"
                f"Vérifie sur: https://www.fsbm.ma\n\n{SECTIONS_LIST}"))
            return [SlotSet("filiere", None)]

        if isinstance(img, bytes):
            img = io.BytesIO(img)

        send_image_direct(
            to=phone,
            img_bytes=img,
            caption=f"📅 Emploi du temps *{filiere}*"
        )

        return [SlotSet("filiere", None)]


# ══════════════════════════════════════════════════════════════════════════════
# ACTION 2 — Fallback RAG + Groq
# ══════════════════════════════════════════════════════════════════════════════
class ActionFallbackGroq(Action):
    def name(self): return "action_fallback_groq"

    _col = None

    @classmethod
    def collection(cls):
        if cls._col is None:
            try:
                ef = embedding_functions.SentenceTransformerEmbeddingFunction(
                    model_name="sentence-transformers/paraphrase-multilingual-mpnet-base-v2")
                client  = chromadb.PersistentClient(path=CHROMA_PATH)
                cls._col = client.get_collection("fsbm", embedding_function=ef)
                print(f"[RAG] {cls._col.count()} docs chargés")
            except Exception as e:
                print(f"[RAG] Erreur chargement: {e}")
        return cls._col

    def run(self, dispatcher: CollectingDispatcher,
            tracker: Tracker, domain: dict) -> list:

        question = tracker.latest_message.get("text", "")
        print(f"[RAG] Question: {question}")

        col      = self.collection()
        contexte = ""
        if col:
            try:
                results  = col.query(query_texts=[question], n_results=5)
                passages = results["documents"][0]
                contexte = "\n\n".join(passages)
                print(f"[RAG] {len(passages)} passages trouvés")
            except Exception as e:
                print(f"[RAG] Query erreur: {e}")

        try:
            system = (
                "Tu es un assistant intelligent de la FSBM Casablanca. "
                "Réponds TOUJOURS en français, max 5 lignes. "
                "Utilise UNIQUEMENT le contexte fourni ci-dessous. "
                "Si on demande le chef/responsable d'un département, donne son nom exact depuis le contexte. "
                "Si on demande l'email d'un département, donne l'email exact depuis le contexte. "
                "Si on demande les filières d'un département, liste-les toutes numérotées. "
                "Si on demande des débouchés ou objectifs, résume en points clés. "
                "Ne donne JAMAIS le contact général de la FSBM si on demande un contact spécifique. "
                "Si le contexte ne contient pas la réponse, dis exactement: 'Je n\'ai pas cette information, consulte www.fsbm.ma'\n\n"
                f"Contexte FSBM:\n{contexte}"
            ) if contexte else (
                "Tu es un assistant intelligent de la FSBM Casablanca. "
                "Réponds TOUJOURS en français, max 3 lignes. "
                "Si tu ne connais pas la réponse, dis: 'Consulte www.fsbm.ma ou contacte fsbm.contact@univh2c.ma'"
            )

            resp    = groq_client.chat.completions.create(
                model="llama-3.3-70b-versatile",
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user",   "content": question},
                ],
                max_tokens=300,
                temperature=0.2,
            )
            reponse = resp.choices[0].message.content.strip()

        except Exception as e:
            print(f"[Groq] Erreur: {e}")
            reponse = "Désolé, erreur serveur. Consulte www.fsbm.ma ou tape Menu."

        dispatcher.utter_message(text=reponse)
        return []


# ══════════════════════════════════════════════════════════════════════════════
# ACTION 3 — Actualités
# ══════════════════════════════════════════════════════════════════════════════
class ActionAfficherActualites(Action):
    def name(self): return "action_afficher_actualites"

    def run(self, dispatcher: CollectingDispatcher,
            tracker: Tracker, domain: dict) -> list:

        question = tracker.latest_message.get("text", "")
        reponse  = get_actualites_response(question)
        dispatcher.utter_message(text=reponse)
        return []


# ══════════════════════════════════════════════════════════════════════════════
# ACTION 4 — Demande document
# ══════════════════════════════════════════════════════════════════════════════
class ActionSubmitDocumentRequest(Action):
    def name(self) -> Text:
        return "action_envoyer_demande_email"

    def run(self, dispatcher: CollectingDispatcher,
            tracker: Tracker,
            domain: Dict[Text, Any]) -> List[Dict[Text, Any]]:

        nom    = tracker.get_slot("nom_complet")
        apogee = tracker.get_slot("code_apogee")
        doc    = tracker.get_slot("type_document")

        success = send_student_request_email(nom, apogee, doc)

        if success:
            dispatcher.utter_message(text="✅ Votre demande a été envoyée par mail à la scolarité.")
        else:
            dispatcher.utter_message(text="❌ Erreur lors de l'envoi. Réessayez.")

        return [
            SlotSet("nom_complet", None),
            SlotSet("code_apogee", None),
            SlotSet("type_document", None)
        ]


# ══════════════════════════════════════════════════════════════════════════════
# VALIDATION FORMULAIRE
# ══════════════════════════════════════════════════════════════════════════════
class ValidateFormulaireDemandeDocument(FormValidationAction):
    def name(self) -> Text:
        return "validate_formulaire_demande_document"

    def validate_type_document(self, slot_value, dispatcher, tracker, domain):
    # Annulation
            if slot_value.strip().lower() in ["annuler", "cancel", "non", "stop", "quitter"]:
                        dispatcher.utter_message(text="❌ Demande annulée.")
                        return {"type_document": None, "nom_complet": None, "code_apogee": None, "requested_slot": None}
    
            mapping = {
                        "1": "Attestation d'inscription",
                        "2": "Relevé de notes",
                        "3": "Certificat de scolarité",
                        "4": "Convention de stage",
                    }
            valeur = mapping.get(slot_value.strip(), None)
    
    # Chercher par nom
            if not valeur:
                slot_lower = slot_value.lower()
                for k, v in mapping.items():
                        if slot_lower in v.lower():
                            valeur = v
                            break
    
            if not valeur:
                dispatcher.utter_message(
                text="⚠️ Choix invalide. Tapez 1, 2, 3 ou 4 :\n"
                    "1️⃣ Attestation d'inscription\n"
                    "2️⃣ Relevé de notes\n"
                    "3️⃣ Certificat de scolarité\n"
                    "4️⃣ Convention de stage\n\n"
                    "_Tapez 'annuler' pour quitter_"
                )
                return {"type_document": None}
                
            return {"type_document": valeur}

    def validate_nom_complet(self, slot_value, dispatcher, tracker, domain):
        if slot_value.strip().lower() in ["annuler", "cancel", "stop", "quitter"]:
            dispatcher.utter_message(text="❌ Demande annulée.")
            return {"type_document": None, "nom_complet": None, "code_apogee": None}
    
        if slot_value and len(slot_value.strip()) > 2:
            return {"nom_complet": slot_value.strip()}
    
        dispatcher.utter_message(text="⚠️ Veuillez entrer votre nom complet (minimum 3 caractères).")
        return {"nom_complet": None}

    def validate_code_apogee(self, slot_value, dispatcher, tracker, domain):
        if slot_value.strip().lower() in ["annuler", "cancel", "stop", "quitter"]:
            dispatcher.utter_message(text="❌ Demande annulée.")
            return {"type_document": None, "nom_complet": None, "code_apogee": None}
    
        if slot_value and len(slot_value.strip()) > 0:
            return {"code_apogee": slot_value.strip()}
    
        dispatcher.utter_message(text="⚠️ Veuillez entrer votre code APOGEE.")
        return {"code_apogee": None}


# ══════════════════════════════════════════════════════════════════════════════
# ACTION 5 — Chercher une formation + envoyer PDF comme image
# ══════════════════════════════════════════════════════════════════════════════
class ActionChercherFormation(Action):
    def name(self) -> str:
        return "action_chercher_formation"

    def run(self, dispatcher, tracker, domain):
        try:
            user_query = tracker.latest_message.get("text", "")
            phone = tracker.sender_id

            # Utiliser l'entité extraite par Rasa en priorité
            formation_entity = tracker.get_slot("formation_selectionnee")

            formations = get_formations()
            titres = [f['titre'] for f in formations]
            depts  = list(set(f['departement'] for f in formations))

               # Chercher d'abord par entité Rasa, puis par phrase complète
            result = None
            if formation_entity:
                    result = chercher_formation(formation_entity)

            if not result:
                result = chercher_formation(user_query) 

            if not result:
                # Fuzzy search sur titres
                match = get_close_matches(user_query, titres, n=1, cutoff=0.4)
                if match:
                    result = chercher_formation(match[0])

            if not result:
                # Chercher par mots dans la phrase
                for mot in user_query.lower().split():
                    if len(mot) > 3:
                        match = get_close_matches(mot, [t.lower() for t in titres], n=1, cutoff=0.6)
                        if match:
                            idx = [t.lower() for t in titres].index(match[0])
                            result = chercher_formation(titres[idx])
                            if result:
                                break

            if not result:
                dispatcher.utter_message(
                    text=f"❌ Formation '{user_query}' non trouvée.\n"
                         f"Essaie: Informatique, Biologie, Chimie, Physique..."
                )
                return []

            formation = result['formation']
            pdf_local = fix_pdf_path(formation.get('pdf_local', ''))
            pdf_existe = os.path.exists(pdf_local) if pdf_local else False

            reponse = (
                f"📚 *{formation['titre']}*\n"
                f"📌 Type: {formation['type']}\n"
                f"🏛️ Département: {formation['departement']}\n"
                f"👤 Responsable: {formation['responsable'] or 'Non disponible'}\n"
                f"📧 Email: {formation.get('email_responsable') or 'Non disponible'}\n\n"
                f"📝 {truncate(formation['description'])}\n\n"
                f"🎯 Objectifs: {truncate(formation['objectifs'])}\n\n"
                f"💼 Débouchés: {truncate(formation['debouches'])}\n\n"
                f"🔗 {formation['lien']}"
            )
            dispatcher.utter_message(text=reponse)

            # Envoyer PDF comme image PNG
            if pdf_existe:
                dispatcher.utter_message(text="⏳ Chargement de la fiche technique...")
                success = send_pdf_as_image(
                    to=phone,
                    pdf_path=pdf_local,
                    caption=f"📄 Fiche technique — {formation['titre']}"
                )
                if not success and formation.get('pdf_url'):
                    dispatcher.utter_message(text=f"📄 Fiche: {formation['pdf_url']}")
            elif formation.get('pdf_url'):
                dispatcher.utter_message(text=f"📄 Fiche: {formation['pdf_url']}")

            return [SlotSet("formation_selectionnee", formation['titre'])]

        except Exception as e:
            logger.error(e)
            send_error(dispatcher)
            return []


# ══════════════════════════════════════════════════════════════════════════════
# ACTION 6 — Formations par département (avec toutes les filières listées)
# ══════════════════════════════════════════════════════════════════════════════
class ActionFormationsParDepartement(Action):
    def name(self) -> str:
        return "action_formations_departement"

    def run(self, dispatcher, tracker, domain):
        try:
            texte = tracker.get_slot("departement") or tracker.latest_message.get("text", "")

            formations = get_formations()
            if not formations:
                send_error(dispatcher, "Aucune donnée. Lance: python rag/build_index.py")
                return []

            # Extraire le mot-clé département depuis la phrase
            depts_dispo = list(set(f['departement'] for f in formations))
            mots_cles   = ["informatique", "biologie", "chimie", "physique",
                           "géologie", "geologie", "mathématiques", "mathematiques",
                           "communication", "humanités", "humanites"]

            dept_trouve = None
            texte_lower = texte.lower()

            # Chercher mot-clé dans la phrase
            for mot in mots_cles:
                if mot in texte_lower:
                    match = get_close_matches(mot, [d.lower() for d in depts_dispo], n=1, cutoff=0.4)
                    if match:
                        idx = [d.lower() for d in depts_dispo].index(match[0])
                        dept_trouve = depts_dispo[idx]
                        break

            # Fuzzy search sur toute la phrase si pas trouvé
            if not dept_trouve:
                match = get_close_matches(texte, depts_dispo, n=1, cutoff=0.3)
                if match:
                    dept_trouve = match[0]

            if not dept_trouve:
                dispatcher.utter_message(
                    text=f"❌ Département non trouvé dans: '{texte}'\n"
                         f"Essaie: Informatique, Biologie, Chimie, Physique, Géologie, Mathématiques"
                )
                return []

            formations_dept = [f for f in formations if dept_trouve in f['departement']]
            licences = [f for f in formations_dept if 'LICENCE' in f['type'].upper()]
            masters  = [f for f in formations_dept if 'MASTER'  in f['type'].upper()]

            reponse = f"📚 *{dept_trouve}*\n"
            reponse += f"📊 {len(formations_dept)} formations disponibles\n\n"

            if licences:
                reponse += "🎓 *Licences:*\n"
                for i, f in enumerate(licences, 1):
                    pdf_icon = "📄" if f.get('pdf_local') else "📖"
                    reponse += f"{pdf_icon} {i}. {f['titre']}\n"
                    if f.get('responsable'):
                        reponse += f"   👤 {f['responsable']}\n"

            if masters:
                reponse += "\n🎓 *Masters:*\n"
                for i, f in enumerate(masters, 1):
                    pdf_icon = "📄" if f.get('pdf_local') else "📖"
                    reponse += f"{pdf_icon} {i}. {f['titre']}\n"
                    if f.get('responsable'):
                        reponse += f"   👤 {f['responsable']}\n"

            reponse += "\n💡 _Tape le nom d'une filière pour voir sa fiche + PDF_"

            dispatcher.utter_message(text=reponse)
            return [SlotSet("departement", None)]

        except Exception as e:
            logger.error(e)
            send_error(dispatcher)
            return []


# ══════════════════════════════════════════════════════════════════════════════
# ACTION 7 — Lister départements
# ══════════════════════════════════════════════════════════════════════════════
class ActionListerDepartements(Action):
    def name(self) -> str:
        return "action_lister_departements"

    def run(self, dispatcher, tracker, domain):
        try:
            if not os.path.exists(DEPT_JSON):
                send_error(dispatcher, "Lance d'abord: python rag/build_index.py")
                return []

            with open(DEPT_JSON, 'r', encoding='utf-8') as f:
                data = json.load(f)

            departements = data if isinstance(data, list) else data.get("departements", [])

            reponse = "🏛️ *Départements FSBM*\n\n"
            for i, dept in enumerate(departements, 1):
                nb_filieres = len(dept.get('filieres', []))
                chef = dept.get('chef', 'N/A')
                email = dept.get('email', '')
                reponse += f"{i}. *{dept['nom']}*\n"
                reponse += f"   👤 Chef: {chef}\n"
                if email:
                    reponse += f"   📧 {email}\n"
                reponse += f"   📚 {nb_filieres} filières\n\n"

            reponse += "💡 _Tape 'filières en [département]' pour voir les formations_"
            dispatcher.utter_message(text=reponse)
            return []

        except Exception as e:
            logger.error(e)
            send_error(dispatcher)
            return []


# ══════════════════════════════════════════════════════════════════════════════
# ACTION 8 — Obtenir PDF
# ══════════════════════════════════════════════════════════════════════════════
class ActionObtenirPDF(Action):
    def name(self) -> str:
        return "action_obtenir_pdf"

    def run(self, dispatcher, tracker, domain):
        try:
            formation_titre = tracker.get_slot("formation_selectionnee")
            phone = tracker.sender_id

            if not formation_titre:
                dispatcher.utter_message(text="Pour quelle formation veux-tu la fiche ?")
                return []

            result = chercher_formation(formation_titre)

            if not result:
                send_error(dispatcher, "Formation non trouvée.")
                return []

            formation = result['formation']
            pdf_local = fix_pdf_path(formation.get('pdf_local', ''))
            pdf_existe = os.path.exists(pdf_local) if pdf_local else False

            if pdf_existe:
                dispatcher.utter_message(text="⏳ Chargement de la fiche technique...")
                success = send_pdf_as_image(
                    to=phone,
                    pdf_path=pdf_local,
                    caption=f"📄 Fiche technique — {formation['titre']}"
                )
                if not success and formation.get('pdf_url'):
                    dispatcher.utter_message(text=f"📄 Fiche: {formation['pdf_url']}")
            elif formation.get('pdf_url'):
                dispatcher.utter_message(
                    text=f"📄 *{formation['titre']}*\n🔗 {formation['pdf_url']}"
                )
            else:
                dispatcher.utter_message(
                    text=f"❌ Pas de fiche disponible.\n🔗 {formation['lien']}"
                )
            return []

        except Exception as e:
            logger.error(e)
            send_error(dispatcher)
            return []


# ══════════════════════════════════════════════════════════════════
# FONCTIONS UTILES
# ══════════════════════════════════════════════════════════════════

def _charger_fsbm() -> dict:
    """Charge fsbm_infos.json depuis le dossier rag/"""
    base_dir = os.path.dirname(os.path.abspath(__file__))
    # Cherche dans rag/ (même niveau que actions/)
    json_path = os.path.join(base_dir, "..", "rag", "fsbm_infos.json")
    json_path = os.path.normpath(json_path)

    if not os.path.exists(json_path):
        # Fallback : même dossier que actions.py
        json_path = os.path.join(base_dir, "fsbm_infos.json")

    if not os.path.exists(json_path):
        return {}

    with open(json_path, "r", encoding="utf-8") as f:
        return json.load(f)


FSBM = _charger_fsbm()


# ══════════════════════════════════════════════════════════════════
# ACTION 9 — Contact général
# ══════════════════════════════════════════════════════════════════

class ActionInfoContactFSBM(Action):
    """
    Intent déclencheur : demander_contact_fsbm
    Exemples : "contact FSBM", "téléphone faculté", "email FSBM",
               "adresse de la faculté", "horaires d'ouverture"
    """

    def name(self) -> Text:
        return "action_info_contact_fsbm"

    def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: Dict[Text, Any],
    ) -> List[Dict[Text, Any]]:

        f = FSBM.get("faculte", {})

        if not f:
            dispatcher.utter_message(
                text="❌ Informations de contact non disponibles pour le moment."
            )
            return []

        message = (
            f"📞 *Contact — {f.get('nom_complet', 'FSBM')}*\n\n"
            f"📍 *Adresse :* {f.get('adresse', 'N/A')}\n"
            f"📱 *Téléphone :* {f.get('telephone', 'N/A')}\n"
            f"📧 *Email :* {f.get('email', 'N/A')}\n"
            f"⏰ *Horaires :* {f.get('horaires', 'N/A')}\n\n"
            f"🌐 *Site web :* {f.get('site_web', 'N/A')}\n"
            f"📘 *Facebook :* {f.get('facebook', 'N/A')}\n"
            f"🔗 *LinkedIn :* {f.get('linkedin', 'N/A')}"
        )

        dispatcher.utter_message(text=message)
        return []


# ══════════════════════════════════════════════════════════════════
# ACTION 10 — Scolarité
# ══════════════════════════════════════════════════════════════════

class ActionInfoScolarite(Action):
    """
    Intent déclencheur : demander_info_scolarite
    Exemples : "contact scolarité", "email scolarité", "horaires scolarité",
               "comment obtenir une attestation", "documents administratifs"
    """

    def name(self) -> Text:
        return "action_info_scolarite"

    def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: Dict[Text, Any],
    ) -> List[Dict[Text, Any]]:

        s = FSBM.get("scolarite", {})

        if not s:
            dispatcher.utter_message(
                text="❌ Informations scolarité non disponibles."
            )
            return []

        docs = "\n".join(f"   • {d}" for d in s.get("documents", []))

        message = (
            f"🎓 *Service Scolarité — FSBM*\n\n"
            f"📧 *Email :* {s.get('email', 'N/A')}\n"
            f"⏰ *Horaires :* {s.get('horaires', 'N/A')}\n\n"
            f"📄 *Documents disponibles :*\n{docs}\n\n"
            f"💡 _Pour faire une demande de document, tapez_ *je veux une attestation*"
        )

        dispatcher.utter_message(text=message)
        return []


# ══════════════════════════════════════════════════════════════════
# ACTION 3 — Portails en ligne
# ══════════════════════════════════════════════════════════════════

class ActionInfoPortails(Action):
    """
    Intent déclencheur : demander_portails
    Exemples : "portail notes", "voir mes notes", "e-learning", "espace étudiant",
               "accéder à mes résultats", "lien plateforme"
    """

    def name(self) -> Text:
        return "action_info_portails"

    def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: Dict[Text, Any],
    ) -> List[Dict[Text, Any]]:

        p = FSBM.get("portails", {})

        if not p:
            dispatcher.utter_message(
                text="❌ Liens portails non disponibles."
            )
            return []

        message = (
            f"💻 *Portails en ligne — FSBM*\n\n"
            f"📊 *Consulter mes notes :*\n{p.get('notes', 'N/A')}\n\n"
            f"📚 *Plateforme E-learning :*\n{p.get('elearning', 'N/A')}\n\n"
            f"🌐 *Site officiel :*\n{p.get('site_officiel', 'N/A')}"
        )

        dispatcher.utter_message(text=message)
        return []


# ══════════════════════════════════════════════════════════════════
# ACTION 4 — Conditions d'admission
# ══════════════════════════════════════════════════════════════════

class ActionInfoAdmission(Action):
    """
    Intent déclencheur : demander_admission
    Exemples : "comment s'inscrire", "conditions d'admission", "s'inscrire en master",
               "accès en licence", "comment intégrer la FSBM", "inscription doctorat"
    """

    def name(self) -> Text:
        return "action_info_admission"

    def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: Dict[Text, Any],
    ) -> List[Dict[Text, Any]]:

        a = FSBM.get("admission", {})

        if not a:
            dispatcher.utter_message(
                text="❌ Informations d'admission non disponibles."
            )
            return []

        message = (
            f"📝 *Conditions d'admission — FSBM*\n\n"
            f"🎓 *Licence :*\n{a.get('licence', 'N/A')}\n\n"
            f"📘 *Master :*\n{a.get('master', 'N/A')}\n\n"
            f"🔬 *Doctorat :*\n{a.get('doctorat', 'N/A')}\n\n"
            f"📧 _Pour plus d'infos : {FSBM.get('faculte', {}).get('email', 'fsbm.contact@univh2c.ma')}_"
        )

        dispatcher.utter_message(text=message)
        return []


# ══════════════════════════════════════════════════════════════════
# ACTION 5 — Chiffres clés
# ══════════════════════════════════════════════════════════════════
class ActionChiffresCles(Action):
    """
    Intent déclencheur : demander_chiffres_fsbm
    Exemples : "combien d'étudiants à la FSBM", "nombre de filières"
    """

    def name(self) -> Text:
        return "action_chiffres_cles"

    def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: Dict[Text, Any],
    ) -> List[Dict[Text, Any]]:

        chiffres = FSBM.get("chiffres_cles", {})

        if not chiffres:
            dispatcher.utter_message(
                text="❌ Chiffres clés non disponibles pour le moment."
            )
            return []

        # ✅ Récupérer l'entité extraite par Rasa NLU
        entite_demandee = tracker.get_slot("chiffre_demande")

        # Debug
        print("="*60)
        print("[DEBUG CHIFFRES CLÉS]")
        print(f"Question: {tracker.latest_message.get('text')}")
        print(f"Slot brut: '{entite_demandee}' (type: {type(entite_demandee)})")
        print(f"Slot repr: {repr(entite_demandee)}")
        
        # Mapping entité → clé JSON
        mapping = {
            "étudiants": "Étudiants inscrits",
            "etudiants": "Étudiants inscrits",
            "eleves": "Étudiants inscrits",
            "élèves": "Étudiants inscrits",
            "filières": "Filières proposées",
            "filieres": "Filières proposées",
            "formations": "Filières proposées",
            "programmes": "Filières proposées",
            "enseignants": "Enseignants-chercheurs",
            "enseignants-chercheurs": "Enseignants-chercheurs",
            "profs": "Enseignants-chercheurs",
            "professeurs": "Enseignants-chercheurs",
            "laboratoires": "Laboratoires de recherche",
            "labos": "Laboratoires de recherche",
            "centres de recherche": "Laboratoires de recherche",
            "années d'existence": "Années d'existence",
            "annees d'existence": "Années d'existence",
            "années": "Années d'existence",
            "annees": "Années d'existence",
            "age": "Années d'existence",
        }

        # Chercher la clé correspondante
        cle_json = None
        if entite_demandee:
            # Normalisation COMPLÈTE
            entite_clean = entite_demandee.strip().lower()
            # Normaliser Unicode (é → e + ´)
            entite_normalized = unicodedata.normalize('NFD', entite_clean)
            entite_normalized = ''.join(c for c in entite_normalized if unicodedata.category(c) != 'Mn')
            
            print(f"Nettoyé: '{entite_clean}'")
            print(f"Normalisé: '{entite_normalized}'")
            
            # Chercher avec ET sans accents
            cle_json = mapping.get(entite_clean)
            
            if not cle_json:
                cle_json = mapping.get(entite_normalized)
            
            # Si toujours pas trouvé, chercher substring dans les clés JSON
            if not cle_json:
                for k in chiffres.keys():
                    k_normalized = unicodedata.normalize('NFD', k.lower())
                    k_normalized = ''.join(c for c in k_normalized if unicodedata.category(c) != 'Mn')
                    
                    if entite_normalized in k_normalized or entite_clean in k.lower():
                        cle_json = k
                        print(f"Match trouvé par substring: {k}")
                        break

        print(f"Clé JSON trouvée: {cle_json}")
        print("="*60)

        # ✅ Réponse CIBLÉE si entité détectée
        if cle_json and cle_json in chiffres:
            valeur = chiffres[cle_json]
            f = FSBM.get("faculte", {})

            message = (
                f"📊 *{f.get('nom_complet', 'FSBM')}*\n\n"
                f"📌 {cle_json} : *{valeur}*"
            )

            dispatcher.utter_message(text=message)
            return [SlotSet("chiffre_demande", None)]

        # ✅ TOUS les chiffres si pas d'entité
        lignes = "\n".join(f"   📌 *{k} :* {v}" for k, v in chiffres.items())

        f = FSBM.get("faculte", {})
        message = (
            f"📊 *Chiffres clés — {f.get('nom_complet', 'FSBM')}*\n"
            f"_{f.get('universite', '')}_ \n\n"
            f"{lignes}"
        )

        dispatcher.utter_message(text=message)
        return [SlotSet("chiffre_demande", None)]