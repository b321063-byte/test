from aiohttp import Payload
from fastapi import APIRouter, Query, HTTPException, Depends
from typing import List, Optional
import json, re
from app.middlewares.auth import get_current_user
from app.services.legal_search_service import get_embedding, hybrid_search
import time


router = APIRouter()

@router.post("/")
async def get_masterdb(
    query: str,
    jurisdiction: str = Query(default="india", description="'india' or 'australia'"),
    current_user = Depends(get_current_user)
    ):
    try:
        start = time.time()

        print(f"Query from user {current_user['id']}: {query} (jurisdiction={jurisdiction})")
        embedding = get_embedding(query)

        results = hybrid_search(query, embedding, jurisdiction=jurisdiction)

        end = time.time()

        return {
            "query": query,
            "jurisdiction": jurisdiction,
            "num_results": len(results),
            "search_time_sec": round(end - start, 3),
            "results": results,
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))