"""
Content Pipeline Config
Reads same .env as main app — no duplication
"""
import os
from dotenv import load_dotenv

# load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), "../.env"))
load_dotenv()

SUPABASE_URL         = os.getenv("SUPABASE_URL", "")
SUPABASE_SERVICE_KEY = os.getenv("SUPABASE_SERVICE_KEY", "")
OPENAI_API_KEY       = os.getenv("OPENAI_API_KEY", "")
LLM_MODEL            = os.getenv("PIPELINE_MODEL", "gpt-4o-mini")  # cheap model for generation

# Generation targets
QUESTIONS_PER_COMBINATION = 300   # per skill/level/topic/ex_type/tier
TIER_SPLIT = {1: 100, 2: 100, 3: 100}  # 100 each tier

# Refill threshold — regenerate when stock drops below this
REFILL_THRESHOLD = 20

# Batch size — how many questions to generate per LLM call
# Larger = cheaper (fewer API calls) but more failure risk
BATCH_SIZE = 10

# Rate limiting
REQUESTS_PER_MINUTE = 20