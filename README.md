<div align="center">

# 💬 Chatbot Intelligent WhatsApp — FSBM

**Assistant conversationnel pour la vie universitaire (FSBM)**

🎓 *Projet de Fin d'Études (PFE) — Faculté des Sciences Ben M'Sik*

</div>

## 📌 Description

Développement d'un **chatbot WhatsApp** basé sur **Rasa**, couplé à un pipeline **RAG** (Retrieval-Augmented Generation) s'appuyant sur **ChromaDB** et **Groq**. Le chatbot répond aux **questions académiques** et **automatise la récupération d'informations** sur la vie universitaire (formations, départements, actualités, emplois...).

## 🎯 Objectifs

- Répondre aux questions fréquentes des étudiants sur la **FSBM**
- **Automatiser la récupération** d'informations universitaires validées
- Combiner un **assistant de dialogue** (Rasa) avec un **moteur RAG** génératif (Groq)
- Maintenir une **base de connaissances** à jour via des scrappers

## 🛠️ Technologies

| Brique | Technologies |
|--------|--------------|
| **Assistant** | Rasa (NLU, stories, rules, actions) |
| **RAG / Stockage** | ChromaDB, sentence-transformers |
| **LLM / Génération** | **Groq API** |
| **Messagerie** | WhatsApp + Flask + Twilio |
| **Scraping** | BeautifulSoup, Selenium |
| **Docs** | pdfplumber, pdf2image |

## 🚀 Structure du dépôt

| Chemin | Rôle |
|--------|------|
| `config.yml` | Configuration Rasa |
| `domain.yml` | Domaine (intents, entities, slots, responses) |
| `data/nlu.yml` / `stories.yml` / `rules.yml` | Données d'entraînement NLU & dialogues |
| `actions/` | Custom actions (scrapers, envoi email/image, infos FSBM, actualités) |
| `rag/` | Pipeline RAG : index, nettoyage, mise à jour (formations, départements, actualités) |
| `webhook.py` | Webhook d'intégration WhatsApp |
| `endpoints.yml` | Endpoints Rasa (action server) |

## 🚀 Démarrage rapide

```bash
# 1. Installer les dépendances (voir biblio.txt)
pip install rasa==3.6.20 rasa-sdk==3.6.2
pip install flask twilio python-dotenv groq
pip install requests beautifulsoup4 selenium
pip install chromadb sentence-transformers
pip install pdfplumber pdf2image

# 2. Entraîner le modèle Rasa
rasa train

# 3. Lancer le serveur d'actions
rasa run actions --port 5055
```

## 📂 Données

Les réponses s'appuient sur un jeu de données structuré :
- `rag/formations.json` — les formations proposées
- `rag/departements.json` — les départements
- `rag/fsbm_infos.json` — informations générales
- `rag/actualites.json` — actualités de la faculté
- `rag/description_fsbm.txt` — présentation

---

*Projet de Fin d'Études réalisé dans le cadre d'un mentorat sur les solutions conversationales intelligentes.*