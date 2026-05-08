import os
from dotenv import load_dotenv

load_dotenv()

def get_azure_openai_config():
    config = {
        'api_key': os.getenv("AZURE_OPENAI_API_KEY"),
        'endpoint': os.getenv("AZURE_OPENAI_ENDPOINT"),
        'api_version': os.getenv("AZURE_OPENAI_API_VERSION"),
        'deployment_name': os.getenv("AZURE_OPENAI_DEPLOYMENT_NAME"),
        'embedding_deployment': os.getenv("AZURE_OPENAI_EMBEDDING_DEPLOYMENT"),
    }
    required_vars = ['api_key', 'endpoint', 'api_version', 'deployment_name']
    missing_vars = [key for key in required_vars if not config[key]]
    if missing_vars:
        raise ValueError(f"Missing Azure OpenAI environment variables: {', '.join(missing_vars)}")
    return config

def get_historical_search_config():
    config = {
        'api_key': os.getenv("AZURE_OPENAI_API_KEY"),
        'endpoint': os.getenv("AZURE_OPENAI_ENDPOINT"),
        'api_version': os.getenv("AZURE_OPENAI_API_VERSION"),
        'deployment_name': os.getenv("AZURE_OPENAI_DEPLOYMENT_NAME"),
        'embedding_deployment': os.getenv("AZURE_OPENAI_EMBEDDING_DEPLOYMENT", "text-embedding-3-small"),
        'search_key': os.getenv("HIST_SEARCH_API_KEY"),
        'search_endpoint': os.getenv("HIST_SEARCH_ENDPOINT"),
        'search_chunks_index': os.getenv("HIST_SEARCH_INDEX_NAME"),
    }
    required_vars = ['api_key', 'endpoint', 'api_version', 'deployment_name', 'search_key', 'search_endpoint', 'search_chunks_index']
    missing_vars = [key for key in required_vars if not config[key]]
    if missing_vars:
        raise ValueError(f"Missing Azure OpenAI environment variables: {', '.join(missing_vars)}")
    return config

def get_golden_search_config():
    config = {
        'api_key': os.getenv("AZURE_OPENAI_API_KEY"),
        'endpoint': os.getenv("AZURE_OPENAI_ENDPOINT"),
        'api_version': os.getenv("AZURE_OPENAI_API_VERSION"),
        'deployment_name': os.getenv("AZURE_OPENAI_DEPLOYMENT_NAME"),
        'embedding_deployment': os.getenv("AZURE_OPENAI_EMBEDDING_DEPLOYMENT", "text-embedding-3-small"),
        'search_key': os.getenv("HIST_SEARCH_API_KEY"),
        'search_endpoint': os.getenv("HIST_SEARCH_ENDPOINT"),
        'search_index_name': os.getenv("GOLD_SEARCH_INDEX_NAME"),
    }
    required_vars = ['api_key', 'endpoint', 'api_version', 'deployment_name', 'search_key', 'search_endpoint', 'search_index_name']
    missing_vars = [key for key in required_vars if not config[key]]
    if missing_vars:
        raise ValueError(f"Missing Azure OpenAI environment variables: {', '.join(missing_vars)}")
    return config

def get_api_key():
    return get_azure_openai_config()['api_key']

# ── Blob storage ──────────────────────────────────────────────────────────────

def get_local_blob_connection_string() -> str:
    """
    Returns the blob connection string for the region this backend is deployed in.
    Used for all user template operations (upload / delete / list).
    """
    conn_str = os.getenv("AZURE_STORAGE_CONNECTION_STRING")
    if not conn_str:
        raise ValueError("Missing environment variable: AZURE_STORAGE_CONNECTION_STRING")
    return conn_str


def get_jurisdiction_blob_connection_string(jurisdiction: str) -> str:
    """
    Returns the blob connection string for the given jurisdiction.
    Used only for platform template reads.

    Required env vars (set on BOTH deployments):
        AZURE_STORAGE_CONNECTION_STRING_INDIA
        AZURE_STORAGE_CONNECTION_STRING_AUSTRALIA
    """
    key = f"AZURE_STORAGE_CONNECTION_STRING_{jurisdiction.upper()}"
    conn_str = os.getenv(key)
    if not conn_str:
        raise ValueError(
            f"Missing environment variable: {key}. "
            f"Ensure it is set on this deployment for jurisdiction '{jurisdiction}'."
        )
    return conn_str