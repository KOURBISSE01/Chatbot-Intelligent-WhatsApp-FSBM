from dotenv import load_dotenv
load_dotenv()

from flask import Flask, request, send_file, abort
from twilio.twiml.messaging_response import MessagingResponse
from twilio.rest import Client
import requests, os, sys, io

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "actions"))
from image_sender import get_image

app = Flask(__name__)

# ── Variables (lues depuis .env) ───────────────────────────────────────────
RASA_URL     = "http://localhost:5005/webhooks/rest/webhook"
TWILIO_SID   = os.getenv("TWILIO_ACCOUNT_SID")
TWILIO_TOKEN = os.getenv("TWILIO_AUTH_TOKEN")
TWILIO_FROM  = os.getenv("TWILIO_FROM", "whatsapp:+14155238886")
PUBLIC_URL   = os.getenv("PUBLIC_BASE_URL")


# ── Fonction envoi image ────────────────────────────────────────────────────
def send_image_whatsapp(to, key, caption=""):
    image_url = f"{PUBLIC_URL}/image/{key}"
    print(f"[Twilio] Envoi image → {image_url}")
    try:
        Client(TWILIO_SID, TWILIO_TOKEN).messages.create(
            from_=TWILIO_FROM,
            to=to,
            body=caption,
            media_url=[image_url]
        )
        print(f"[OK] Image envoyée → {to}")
    except Exception as e:
        print(f"[ERREUR Twilio] {e}")


# ── Route principale WhatsApp ───────────────────────────────────────────────
@app.route("/bot", methods=["POST"])
def webhook():
    msg   = request.form.get("Body", "").strip()
    phone = request.form.get("From", "")
    resp  = MessagingResponse()

    print(f"[MSG] {phone} → '{msg}'")

    try:
        r = requests.post(
            RASA_URL,
            json={"sender": phone, "message": msg},
            timeout=60
        )
        rasa_messages = r.json()
        print(f"[RASA] {rasa_messages}")

        # ── Collecter tous les textes et les joindre en un seul message ──
        texts = []
        for m in rasa_messages:
            if "text" in m:
                texts.append(m["text"])
            if "custom" in m and "image_key" in m["custom"]:
                send_image_whatsapp(
                    phone,
                    m["custom"]["image_key"],
                    m["custom"].get("caption", "")
                )

        if texts:
            resp.message("\n\n".join(texts))

    except requests.exceptions.Timeout:
        resp.message("⏳ Traitement en cours, réessaie dans quelques secondes.")
    except Exception as e:
        print(f"[ERREUR] {e}")
        resp.message("❌ Erreur serveur. Réessaie.")

    return str(resp)


# ── Route qui sert l'image à Twilio ────────────────────────────────────────
@app.route("/image/<key>", methods=["GET"])
def serve_image(key):
    img_data = get_image(key)
    if img_data is None:
        print(f"[404] Image non trouvée: {key}")
        abort(404)
    return send_file(io.BytesIO(img_data), mimetype="image/png")


if __name__ == "__main__":
    app.run(debug=True, port=5000, threaded=True)