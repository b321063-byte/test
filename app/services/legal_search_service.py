import os
import re
import logging
from typing import Optional
from dotenv import load_dotenv
from azure.search.documents import SearchClient
from azure.search.documents.models import VectorizedQuery
from azure.core.credentials import AzureKeyCredential
from sentence_transformers import SentenceTransformer
from pathlib import Path

load_dotenv()
logger = logging.getLogger(__name__)

MODEL_DIR = (
    Path(__file__).resolve().parent.parent
    / "open_source_models"
    / "all_minilm_l6_v2_dir"
)

if not MODEL_DIR.exists():
    raise FileNotFoundError(
        f"Embedding model directory not found: {MODEL_DIR}\n"
        "Make sure 'all-minilm_l6_v2_dir' is inside app/open_source_models/"
    )

model = SentenceTransformer(str(MODEL_DIR))

# Jurisdiction-based client factory
class _MasterDBClientFactory:
    """Manages jurisdiction-specific Azure Search clients for MasterDB."""
    _clients: dict = {}

    @staticmethod
    def _get_jurisdiction_key(jurisdiction: Optional[str]) -> str:
        """Normalize jurisdiction to valid key."""
        if not jurisdiction:
            raise ValueError(
                "Jurisdiction is required. Must be 'india' or 'australia'."
            )
        j = jurisdiction.lower().strip()
        if j not in ["india", "australia"]:
            raise ValueError(
                f"Invalid jurisdiction '{jurisdiction}'. Must be 'india' or 'australia'."
            )
        return j

    @classmethod
    def get_client(
        cls,
        jurisdiction: Optional[str]
    ) -> SearchClient:
        """Get or create Azure Search client for the given jurisdiction."""
        j = cls._get_jurisdiction_key(jurisdiction)

        if j in cls._clients:
            return cls._clients[j]

        if j == "india":
            endpoint = os.getenv("MASTERDB_SEARCH_ENDPOINT_INDIA")
            api_key = os.getenv("MASTERDB_SEARCH_KEY_INDIA")
            index_name = os.getenv("MASTERDB_INDEX_NAME_INDIA")
        elif j == "australia":
            endpoint = os.getenv("MASTERDB_SEARCH_ENDPOINT_AU")
            api_key = os.getenv("MASTERDB_SEARCH_KEY_AU")
            index_name = os.getenv("MASTERDB_INDEX_NAME_AU")

        if not all([endpoint, api_key, index_name]):
            raise RuntimeError(
                f"Missing Azure Search credentials for jurisdiction '{j}'. "
                f"Check MASTERDB_SEARCH_ENDPOINT_{j.upper()}, "
                f"MASTERDB_SEARCH_KEY_{j.upper()}, "
                f"MASTERDB_INDEX_NAME_{j.upper()} env vars."
            )

        logger.info(
            "MasterDBClientFactory: initializing client for jurisdiction '%s' "
            "(endpoint=%s, index=%s)",
            j, endpoint, index_name
        )

        client = SearchClient(
            endpoint=endpoint,
            index_name=index_name,
            credential=AzureKeyCredential(api_key)
        )

        cls._clients[j] = client
        return client

def extract_top_k(query, default_k=5, max_k=20):
    query = query.lower()

    patterns = [
        r"top\s+(\d+)",
        r"list\s+(?:top\s+)?(\d+)",
        r"give\s+(?:me\s+)?(\d+)",
        r"show\s+(?:me\s+)?(\d+)",
        r"provide\s+(\d+)"
    ]

    for pattern in patterns:
        match = re.search(pattern, query)
        if match:
            k = int(match.group(1))
            return min(k, max_k)

    return default_k

def hybrid_search(
    user_query: str,
    query_embedding: list,
    jurisdiction: str,
    top_k: Optional[int] = None,
    use_filters: bool = True
):
    """Hybrid search across MasterDB for a given jurisdiction.
    
    Args:
        user_query: The user's search query string
        query_embedding: The embedding vector for the query
        jurisdiction: 'india' or 'australia'
        top_k: Number of top results to return (default extracted from query)
        use_filters: Whether to extract and apply filters from query (default True)
    
    Returns:
        List of search results
    
    Raises:
        ValueError: If jurisdiction is invalid
        RuntimeError: If credentials are missing
    """
    if top_k is None:
        top_k = extract_top_k(user_query)

    print(f"Using top_k = {top_k}")
    print(f"Searching jurisdiction: {jurisdiction}")

    # Get jurisdiction-specific client
    search_client = _MasterDBClientFactory.get_client(jurisdiction)

    if jurisdiction.lower().strip() == "india":
        search_fields = ["act"]
        vector_field = "embedding"
    elif jurisdiction.lower().strip() == "australia":
        search_fields = ["text"]
        vector_field = "embedding"
    else:
        raise ValueError(f"Unsupported jurisdiction: {jurisdiction}")

    filters, clean_query = extract_filters(user_query)
    azure_filter = build_azure_filter(filters)

    search_text = clean_query if clean_query else user_query

    vector_query = VectorizedQuery(
        vector=query_embedding,
        k_nearest_neighbors=top_k,
        fields=vector_field
    )

    results = search_client.search(
        search_text=search_text,
        search_fields=search_fields,
        vector_queries=[vector_query],
        filter=azure_filter if use_filters else None,
        top=top_k
    )

    output = []

    for r in results:
        output.append({
            "id": r["id"],
            "act": r.get("act"),
            "jurisdiction": r.get("jurisdiction"),
            "doc_id": r.get("doc_id"),
            "date": r.get("date"),
            "translated": r.get("translated"),
            "score": r.get("@search.score"),
            "text": r.get("text")
        })

    print(f"📄 Retrieved documents: {len(output)}")

    return output

def get_embedding(text: str):
    return model.encode(text).tolist()

STATE_KEYWORDS = {

    # -------- STATES -------
    "andhra pradesh": "Andhra Pradesh",
    "arunachal pradesh": "Arunachal Pradesh",
    "assam": "Assam",
    "bihar": "Bihar",
    "chhattisgarh": "Chhattisgarh",
    "goa": "Goa",
    "gujarat": "Gujurat",
    "haryana": "Haryana",
    "himachal pradesh": "Himachal Pradesh",
    "jharkhand": "Jharkhand",
    "karnataka": "Karnataka",
    "kerala": "Kerala",
    "madhya pradesh": "Madhya Pradesh",
    "maharashtra": "Maharashtra",
    "manipur": "Manipur",
    "meghalaya": "Meghalaya",
    "mizoram": "Mizoram",
    "nagaland": "Nagaland",
    "odisha": "Odisha",
    "orissa": "Odisha",
    "punjab": "Punjab",
    "rajasthan": "Rajasthan",
    "sikkim": "Sikkim",
    "tamil nadu": "Tamil Nadu",
    "telangana": "Telangana",
    "tripura": "Tripura",
    "uttar pradesh": "Uttar Pradesh",
    "uttarakhand": "Uttarakhand",
    "west bengal": "West Bengal",

    # -------- UNION TERRITORIES --------
    "delhi": "Delhi",
    "new delhi": "Delhi",
    "jammu and kashmir": "Jammu and Kashmir",
    "ladakh": "Ladakh",
    "puducherry": "Puducherry",
    "pondicherry": "Puducherry",
    "chandigarh": "Chandigarh",

    "andaman and nicobar": "Andaman and Nicobar Islands",
    "andaman & nicobar": "Andaman and Nicobar Islands",

    "dadra and nagar haveli": "Dadra and Nagar Haveli and Daman and Diu",
    "daman and diu": "Dadra and Nagar Haveli and Daman and Diu",
    "dadra & nagar haveli": "Dadra and Nagar Haveli and Daman and Diu",

    "lakshadweep": "Lakshadweep",

    # -------- CENTRAL --------
    "india": "India",
    "central": "India",
    "union of india": "India",
    "central government": "India",
}

def normalize(text: str):
    text = text.lower()
    text = re.sub(r"[_\-]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text

def extract_filters(query: str):

    q = normalize(query)
    filters = {}

    detected_state = None

    for state in sorted(STATE_KEYWORDS, key=len, reverse=True):
        if re.search(rf"\b{re.escape(state)}\b", q):
            detected_state = STATE_KEYWORDS[state]
            q = re.sub(rf"\b{re.escape(state)}\b", "", q)
            break

    filters["jurisdiction"] = detected_state if detected_state else "India"

    year_match = re.search(r"\b(19|20)\d{2}\b", q)

    if year_match:
        year = year_match.group()

        # STRICT AFTER
        if re.search(r"\b(after|post|later than|beyond|newer than)\b", q):
            filters["date_op"] = "gt"
            filters["date"] = year

        # SINCE / FROM
        elif re.search(r"\b(since|from)\b", q):
            filters["date_op"] = "ge"
            filters["date"] = year

        # STRICT BEFORE
        elif re.search(r"\b(before|earlier than|older than|pre)\b", q):
            filters["date_op"] = "lt"
            filters["date"] = year

        # UPTO / TILL
        elif re.search(r"\b(till|upto|up to)\b", q):
            filters["date_op"] = "le"
            filters["date"] = year

        # EXACT YEAR
        else:
            filters["date_from"] = year
            filters["date_to"] = year

        q = re.sub(rf"\b{year}\b", "", q)

    q = re.sub(r"\s+", " ", q).strip()

    return filters, q

def build_azure_filter(filters):

    parts = []

    # Jurisdiction
    if filters.get("jurisdiction"):
        parts.append(
            f"jurisdiction eq '{filters['jurisdiction']}'"
        )

    # Operator-based date filtering
    if filters.get("date_op") and filters.get("date"):
        parts.append(
            f"(date {filters['date_op']} '{filters['date']}')"
        )

    # Exact year range
    elif filters.get("date_from") and filters.get("date_to"):
        parts.append(
            f"(date ge '{filters['date_from']}' and date le '{filters['date_to']}')"
        )

    return " and ".join(parts) if parts else None