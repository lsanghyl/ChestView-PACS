import os
import requests

from dotenv import load_dotenv
from firebase_admin import auth
from services.database import initialize_firebase

from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

API_KEY = os.getenv("FIREBASE_API_KEY")

API_KEY = os.getenv("FIREBASE_API_KEY")
BASE_URL = "https://identitytoolkit.googleapis.com/v1"


def auth_request(endpoint, email, password):
    if not API_KEY:
        raise RuntimeError("Firebase API 키가 설정되지 않았습니다.")

    url = f"{BASE_URL}/accounts:{endpoint}"

    payload = {
        "email": email,
        "password": password,
        "returnSecureToken": True
    }

    response = requests.post(
        url,
        params={"key": API_KEY},
        json=payload,
        timeout=10
    )

    data = response.json()

    if not response.ok:
        message = data.get("error", {}).get(
            "message", "AUTH_ERROR"
        )
        raise ValueError(message)

    return data


def register(email, password):
    return auth_request("signUp", email, password)


def login(email, password):
    return auth_request("signInWithPassword", email, password)


def verify_token(id_token):
    initialize_firebase()

    return auth.verify_id_token(
        id_token,
        check_revoked=True,
        clock_skew_seconds=5
    )