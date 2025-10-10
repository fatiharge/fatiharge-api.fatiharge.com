import os
from fastapi import FastAPI, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session
from fastapi.middleware.cors import CORSMiddleware

import models
import schemas
import crud
from database import SessionLocal, engine
import mail_service
import httpx
import re
import urllib.parse
from typing import Optional

models.Base.metadata.create_all(bind=engine)

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Herhangi bir kaynaktan gelen istekleri kabul et
    allow_credentials=True,
    allow_methods=["*"],  # Tüm HTTP metotlarına izin ver
    allow_headers=["*"],  # Tüm başlıklara izin ver
)

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@app.get("/")
def hello_world():
    return {"message": "Hello, World!"}


@app.post("/contacts/", response_model=schemas.Contact)
async def create_contact_endpoint(contact: schemas.ContactCreate, db: Session = Depends(get_db)):
    try:
        RECIPIENT_EMAIL = os.getenv("RECIPIENT_EMAIL")
        body = f"""
         A new contact has been added:

         Name: {contact.name}
         Email: {contact.mail}
         Phone: {contact.phone}
         Subject: {contact.subject}
         Message: 
         {contact.message}
         """
        await mail_service.send_email(
            recipient=RECIPIENT_EMAIL,
            subject=f"New Contact Information - {contact.subject}",
            body=body,
        )
    except Exception as e:
        print(f"create_contact_endpoint: {str(e)}")

    return crud.create_contact(db=db, contact=contact)


SPOTIFY_TRACK_RE = re.compile(r"https?://open\.spotify\.com/track/([A-Za-z0-9]+)")
OEMBED_ENDPOINT = "https://open.spotify.com/oembed"

def build_query(title: Optional[str], author: Optional[str]) -> str:
    t = (title or "").strip()
    a = (author or "").strip()
    if a and t:
        return f"{a} - {t}"
    return t or a or ""

async def fetch_oembed(spotify_url: str) -> dict:
    params = {"url": spotify_url}
    headers = {
        "Accept": "application/json",
        "User-Agent": "Mozilla/5.0",
    }
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.get(OEMBED_ENDPOINT, params=params, headers=headers)
        if r.status_code == 404:
            raise HTTPException(status_code=404, detail="Spotify içeriği bulunamadı.")
        r.raise_for_status()
        return r.json()

@app.get("/sy")
async def redirect_spotify_to_ytmusic(url: str = Query(..., description="Spotify track URL")):

    if not SPOTIFY_TRACK_RE.match(url):
        raise HTTPException(
            status_code=400,
            detail="Geçerli bir Spotify track URL verin (örn. https://open.spotify.com/track/...).",
        )


    try:
        data = await fetch_oembed(url)
    except httpx.HTTPStatusError as ex:
        raise HTTPException(status_code=502, detail="Spotify oEmbed erişilemedi: %s" % ex.response.status_code)
    except Exception:
        raise HTTPException(status_code=502, detail="Spotify oEmbed yanıtı alınamadı.")

    title = data.get("title")
    author = data.get("author_name")

    q = build_query(title, author)
    if not q:
        q = url

    ytm_search_url = "https://music.youtube.com/search?q=" + urllib.parse.quote(q)
    return Response(status_code=302, headers={"Location": ytm_search_url})
