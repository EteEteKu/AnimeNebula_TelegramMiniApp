from pathlib import Path
from typing import Any
import math
import re

import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sklearn.metrics.pairwise import cosine_similarity

ROOT = Path(__file__).resolve().parent.parent
DATA_PATH = ROOT / "data" / "anime_processed.pkl"
STATIC_PATH = Path(__file__).resolve().parent / "static"

app = FastAPI(
    title="AnimeNebula API",
    description="Telegram Mini App для поиска аниме и подбора похожих тайтлов.",
    version="1.0.0",
)

class SimilarRequest(BaseModel):
    anime_id: int
    limit: int = Field(default=12, ge=1, le=30)
    min_similarity: float = Field(default=0.25, ge=0.0, le=1.0)

def clean(value: Any):
    if value is None:
        return None
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating, float)):
        return float(value) if math.isfinite(float(value)) else None
    if pd.isna(value) if not isinstance(value, (list, tuple, set, dict, np.ndarray)) else False:
        return None
    return value

def display_name(row: pd.Series) -> str:
    english = str(row.get("English name", "")).strip()
    original = str(row.get("Name", "Unknown")).strip()
    return original if not english or english.upper() == "UNKNOWN" else english

def anime_payload(anime_id: int, row: pd.Series, similarity: float | None = None):
    result = {
        "anime_id": int(anime_id),
        "name": display_name(row),
        "image_url": clean(row.get("Image URL")),
        "genres": clean(row.get("Genres")) or "Жанры не указаны",
        "episodes": clean(row.get("Episodes")),
        "score": clean(row.get("Score")),
        "type": clean(row.get("Type")),
        "synopsis": clean(row.get("Synopsis")),
    }
    if similarity is not None:
        result["total_sim"] = round(float(similarity), 4)
    return result

if not DATA_PATH.exists():
    raise RuntimeError(f"Не найден датасет: {DATA_PATH}")

# Датасет загружается один раз при старте приложения.
DATAFRAME = pd.read_pickle(DATA_PATH)
required = {"Name", "English name", "Genres", "Image URL", "embedding", "Genres_set"}
missing = required - set(DATAFRAME.columns)
if missing:
    raise RuntimeError(f"В датасете отсутствуют колонки: {', '.join(sorted(missing))}")

# Векторы приводятся к единой матрице один раз, а не при каждом запросе.
EMBEDDINGS = np.vstack(DATAFRAME["embedding"].apply(
    lambda value: np.asarray(value, dtype=np.float32)
).values)
EMBEDDINGS_NORM = np.linalg.norm(EMBEDDINGS, axis=1, keepdims=True)
EMBEDDINGS = EMBEDDINGS / np.maximum(EMBEDDINGS_NORM, 1e-12)
ANIME_IDS = DATAFRAME.index.to_numpy()

def normalize_title(value: str) -> str:
    return re.sub(r"[^\\w]+", " ", str(value).casefold(), flags=re.UNICODE).strip()

def related_titles(title_a: str, title_b: str) -> bool:
    a, b = normalize_title(title_a).split(), normalize_title(title_b).split()
    if not a or not b:
        return False
    common = 0
    for word_a, word_b in zip(a, b):
        if word_a != word_b:
            break
        common += 1
    return common >= 2 and common >= min(len(a), len(b)) / 2

def genre_similarity(genres_a, genres_b) -> float:
    a = set(genres_a) if isinstance(genres_a, (set, list, tuple)) else set()
    b = set(genres_b) if isinstance(genres_b, (set, list, tuple)) else set()
    union = a | b
    return len(a & b) / len(union) if union else 0.0

@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC_PATH / "index.html")

app.mount("/static", StaticFiles(directory=STATIC_PATH), name="static")

@app.get("/api/health")
def health():
    return {"status": "ok", "anime_count": int(len(DATAFRAME))}

@app.get("/api/anime/search")
def search_anime(anime_name: str = Query(min_length=2, max_length=100),
                 limit: int = Query(default=8, ge=1, le=20)):
    query = anime_name.casefold().strip()
    if not query:
        return {"found": []}
    popularity = DATAFRAME["Popularity"] if "Popularity" in DATAFRAME else pd.Series(0, index=DATAFRAME.index)
    order = popularity.sort_values(ascending=True).index
    found = []
    for anime_id in order:
        row = DATAFRAME.loc[anime_id]
        names = [row.get("Name", ""), row.get("English name", ""), row.get("Other name", "")]
        if any(query in str(name).casefold() for name in names if name is not None):
            found.append(anime_payload(int(anime_id), row))
            if len(found) >= limit:
                break
    return {"search_name": anime_name, "found": found}

@app.post("/api/anime/similar")
def similar_anime(request: SimilarRequest):
    try:
        target_pos = int(np.where(ANIME_IDS == request.anime_id)[0][0])
    except (IndexError, ValueError):
        raise HTTPException(status_code=404, detail="Аниме с таким ID не найдено")

    target_row = DATAFRAME.loc[request.anime_id]
    desc_scores = EMBEDDINGS @ EMBEDDINGS[target_pos]
    candidates = []
    for pos, candidate_id in enumerate(ANIME_IDS):
        candidate_id = int(candidate_id)
        if candidate_id == request.anime_id:
            continue
        row = DATAFRAME.loc[candidate_id]
        if related_titles(str(target_row["Name"]), str(row["Name"])):
            continue
        genre_score = genre_similarity(target_row["Genres_set"], row["Genres_set"])
        score = 0.7 * float(desc_scores[pos]) + 0.3 * genre_score
        if score >= request.min_similarity:
            candidates.append((score, candidate_id, row))

    candidates.sort(key=lambda item: item[0], reverse=True)
    results = [anime_payload(anime_id, row, score)
               for score, anime_id, row in candidates[:request.limit]]
    return {"anime_id": request.anime_id, "similar": results}

@app.get("/api/anime/{anime_id}")
def anime_details(anime_id: int):
    if anime_id not in DATAFRAME.index:
        raise HTTPException(status_code=404, detail="Аниме не найдено")
    return anime_payload(anime_id, DATAFRAME.loc[anime_id])
