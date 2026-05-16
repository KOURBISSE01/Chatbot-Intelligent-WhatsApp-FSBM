import os
import smtplib
from email.message import EmailMessage
from dotenv import load_dotenv

# Charger les variables du fichier .env
load_dotenv()

def send_student_request_email(nom, apogee, document):
    mail_user = os.getenv("MAIL_USERNAME")
    mail_pw = os.getenv("MAIL_PASSWORD")
    mail_dest = os.getenv("UNIVERSITY_EMAIL")

    msg = EmailMessage()
    msg.set_content(f"""
    Bonjour,
    
    Une nouvelle demande de document a été soumise :
    - Nom Complet : {nom}
    - Code APOGEE : {apogee}
    - Document : {document}
    """)

    msg['Subject'] = f"Demande Document - {nom} ({apogee})"
    msg['From'] = mail_user
    msg['To'] = mail_dest

    try:
        # Configuration pour Gmail (port 465)
        with smtplib.SMTP_SSL('smtp.gmail.com', 465) as smtp:
            smtp.login(mail_user, mail_pw)
            smtp.send_message(msg)
        return True
    except Exception as e:
        print(f"Erreur d'envoi : {e}")
        return False