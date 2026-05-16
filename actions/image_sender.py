from dotenv import load_dotenv
load_dotenv()

import os
import io
import requests
from twilio.rest import Client

TWILIO_SID   = os.getenv("TWILIO_ACCOUNT_SID")
TWILIO_TOKEN = os.getenv("TWILIO_AUTH_TOKEN")
TWILIO_FROM  = os.getenv("TWILIO_FROM", "whatsapp:+14155238886")

twilio_client = Client(TWILIO_SID, TWILIO_TOKEN)

IMAGE_DIR = "/home/korbix/Desktop/s6/pfe/fsbm/static/images"
os.makedirs(IMAGE_DIR, exist_ok=True)


def upload_image(data: bytes) -> str | None:
    """
    Essaie plusieurs services d'upload gratuits jusqu'à ce qu'un marche.
    Retourne l'URL publique de l'image.
    """

    # Service 1 : transfer.sh
    try:
        print(f"[transfer.sh] Upload ({len(data)//1024} KB)...")
        response = requests.put(
            "https://transfer.sh/emploi.png",
            data=data,
            headers={"Content-Type": "image/png", "Max-Days": "1"},
            timeout=30
        )
        if response.status_code == 200:
            url = response.text.strip()
            print(f"[transfer.sh] ✅ URL: {url}")
            return url
        else:
            print(f"[transfer.sh] ❌ {response.status_code}")
    except Exception as e:
        print(f"[transfer.sh] ❌ {e}")

    # Service 2 : tmpfiles.org
    try:
        print(f"[tmpfiles] Upload...")
        response = requests.post(
            "https://tmpfiles.org/api/v1/upload",
            files={"file": ("emploi.png", io.BytesIO(data), "image/png")},
            timeout=30
        )
        if response.status_code == 200:
            url = response.json().get("data", {}).get("url", "")
            if url:
                url = url.replace("tmpfiles.org/", "tmpfiles.org/dl/")
                print(f"[tmpfiles] ✅ URL: {url}")
                return url
        print(f"[tmpfiles] ❌ {response.status_code}")
    except Exception as e:
        print(f"[tmpfiles] ❌ {e}")

    # Service 3 : catbox.moe
    try:
        print(f"[Catbox] Upload...")
        response = requests.post(
            "https://catbox.moe/user/api.php",
            data={"reqtype": "fileupload"},
            files={"fileToUpload": ("emploi.png", io.BytesIO(data), "image/png")},
            timeout=30
        )
        if response.status_code == 200 and response.text.startswith("https"):
            url = response.text.strip()
            print(f"[Catbox] ✅ URL: {url}")
            return url
        print(f"[Catbox] ❌ {response.status_code}: {response.text[:100]}")
    except Exception as e:
        print(f"[Catbox] ❌ {e}")

    print("❌ Tous les services d'upload ont échoué")
    return None


def send_image_direct(to: str, img_bytes, caption: str = "") -> bool:
    """
    Upload l'image sur un service gratuit → envoie l'URL via Twilio WhatsApp.
    """
    if not to.startswith("whatsapp:"):
        to = f"whatsapp:{to}"

    try:
        if hasattr(img_bytes, 'read'):
            img_bytes.seek(0)
            data = img_bytes.read()
        else:
            data = img_bytes

        image_url = upload_image(data)

        if not image_url:
            twilio_client.messages.create(
                from_=TWILIO_FROM,
                to=to,
                body=caption + "\n\n⚠️ Image non disponible. Consulte fsbm.ma"
            )
            return False

        twilio_client.messages.create(
            from_=TWILIO_FROM,
            to=to,
            body=caption,
            media_url=[image_url]
        )
        print(f"[Twilio] ✅ Image envoyée → {to}")
        return True

    except Exception as e:
        print(f"[ERREUR] {e}")
        return False


def send_pdf_as_image(to: str, pdf_path: str, caption: str = "") -> bool:
    """
    Convertit un PDF local en PNG (page 1) et l'envoie sur WhatsApp.
    Utilisé pour les fiches techniques des formations.
    """
    try:
        from pdf2image import convert_from_path

        print(f"[PDF→PNG] Conversion: {pdf_path}")

        if not os.path.exists(pdf_path):
            print(f"[PDF→PNG] ❌ Fichier non trouvé: {pdf_path}")
            return False

        # Convertir page 1 en PNG (dpi=150 = bon compromis qualité/taille)
        pages = convert_from_path(pdf_path, dpi=150, first_page=1, last_page=1)

        if not pages:
            print("[PDF→PNG] ❌ Aucune page extraite")
            return False

        # Convertir en bytes
        img_bytes = io.BytesIO()
        pages[0].save(img_bytes, format='PNG')
        img_bytes.seek(0)

        print(f"[PDF→PNG] ✅ Conversion réussie")

        # Envoyer via send_image_direct
        return send_image_direct(to=to, img_bytes=img_bytes, caption=caption)

    except ImportError:
        print("[PDF→PNG] ❌ pdf2image non installé: pip install pdf2image")
        return False
    except Exception as e:
        print(f"[PDF→PNG] ❌ Erreur: {e}")
        return False


def store_image(filiere: str, img_bytes) -> str:
    if hasattr(img_bytes, 'seek'):
        img_bytes.seek(0)
    key = filiere.upper().replace(" ", "_")
    path = os.path.join(IMAGE_DIR, f"{key}.png")
    with open(path, "wb") as f:
        if hasattr(img_bytes, 'read'):
            f.write(img_bytes.read())
        else:
            f.write(img_bytes)
    print(f"[image] Sauvegardée → {path}")
    return path


def get_image(key: str):
    path = os.path.join(IMAGE_DIR, f"{key.upper()}.png")
    if os.path.exists(path):
        with open(path, "rb") as f:
            return f.read()
    return None