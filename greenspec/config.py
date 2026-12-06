import os

# Server secrets (GOOGLE_API_KEY, ...) live in greenspec/.env, which is gitignored and
# excluded from Docker images. Real environment variables (Docker/K8s secrets, CI) win
# over the file. Tests set GREENSPEC_LOAD_DOTENV=false so a developer's key is never used.
if os.environ.get("GREENSPEC_LOAD_DOTENV", "true").lower() != "false":
    from dotenv import load_dotenv

    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"), override=False)

# --- Directory Configuration ---
_BASE_DIR = os.path.dirname(os.path.dirname(__file__))

MARKDOWN_DIR = os.path.join(_BASE_DIR, "markdown_docs")
PARENT_STORE_PATH = os.path.join(_BASE_DIR, "parent_store")
QDRANT_DB_PATH = os.path.join(_BASE_DIR, "qdrant_db")

# --- GreenSpec Data ---
_APP_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("GREENSPEC_DATA_DIR", os.path.join(_APP_DIR, "data"))
CLEAN_DIR = os.environ.get("GREENSPEC_CLEAN_DIR", os.path.join(DATA_DIR, "clean"))
RAW_DATASET_PATH = os.path.join(_BASE_DIR, "master_environmental_dataset.csv")
KNOWLEDGE_DIR = os.environ.get("GREENSPEC_KNOWLEDGE_DIR", os.path.join(_BASE_DIR, "knowledge"))
BASELINE_MODEL = "GPT-5 (high)"

# --- Qdrant Configuration ---
CHILD_COLLECTION = "document_child_chunks"
SPARSE_VECTOR_NAME = "sparse"

# --- Model Configuration ---
DENSE_MODEL = "Qwen/Qwen3-Embedding-0.6B"
SPARSE_MODEL = "Qdrant/bm25"
# Chat model provider: "gemini" (default, needs GOOGLE_API_KEY in the server environment)
# or "ollama" (local). The key itself is read only in rag_agent/llm.py, never stored here.
LLM_PROVIDER = os.environ.get("LLM_PROVIDER", "gemini")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
# The Gemini key lives in a file, never in an environment variable that `docker inspect`
# would show: greenspec/secrets/google_api_key locally, /run/secrets/google_api_key in Docker.
GOOGLE_API_KEY_FILE = os.environ.get("GOOGLE_API_KEY_FILE", os.path.join(_APP_DIR, "secrets", "google_api_key"))
LLM_TIMEOUT_S = float(os.environ.get("LLM_TIMEOUT_S", "60"))
LLM_MAX_RETRIES = int(os.environ.get("LLM_MAX_RETRIES", "2"))
# Gemini calls per minute this process may make (one chat turn makes several). 15 fits the
# free tier; raise it on a paid tier, 0 = no client-side limit.
GEMINI_RPM = int(os.environ.get("GEMINI_RPM", "15"))
LLM_MODEL = os.environ.get("LLM_MODEL", "granite4.1:8b")  # Ollama model
OLLAMA_BASE_URL = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434")
JUDGE_MODEL = "ministral-3:3b-instruct-2512-q8_0"
LLM_TEMPERATURE = 0
LLM_SEED = 42

# --- Retrieval Configuration ---
RETRIEVAL_SCORE_THRESHOLD = 0.4
DEFAULT_RETRIEVAL_K = 7
CHILD_CHUNK_SEPARATOR = "\n\n<CHILD_CHUNK_BOUNDARY>\n\n"

# --- Agent Configuration ---
MAX_TOOL_CALLS = 8
MAX_ITERATIONS = 10
GRAPH_RECURSION_LIMIT = 50
MAIN_HISTORY_MESSAGES_TO_KEEP = 4
BASE_TOKEN_THRESHOLD = 2000
TOKEN_GROWTH_FACTOR = 0.9

# --- Terminal Execution Logging ---
EXECUTION_LOGGING_ENABLED = False
EXECUTION_LOG_MAX_CHARS = 1200
EXECUTION_LOG_USE_COLOR = True

# --- Text Splitter Configuration ---
CHILD_CHUNK_SIZE = 500
CHILD_CHUNK_OVERLAP = 100
MIN_PARENT_SIZE = 2000
MAX_PARENT_SIZE = 4000
HEADERS_TO_SPLIT_ON = [
    ("#", "H1"),
    ("##", "H2"),
    ("###", "H3")
]

# --- Langfuse Observability ---
LANGFUSE_ENABLED = os.environ.get("LANGFUSE_ENABLED", "false").lower() == "true"
LANGFUSE_PUBLIC_KEY = os.environ.get("LANGFUSE_PUBLIC_KEY", "")
LANGFUSE_SECRET_KEY = os.environ.get("LANGFUSE_SECRET_KEY", "")
LANGFUSE_BASE_URL = os.environ.get("LANGFUSE_BASE_URL", "http://localhost:3000")
