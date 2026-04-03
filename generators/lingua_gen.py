"""
Lingua question generator
Generates questions for all skill/level/topic/ex_type/tier combinations
"""

import asyncio, json, time, re
from openai import AsyncOpenAI
from supabase import create_client
from config import (
    OPENAI_API_KEY, SUPABASE_URL, SUPABASE_SERVICE_KEY,
    LLM_MODEL, BATCH_SIZE, REQUESTS_PER_MINUTE
)
from generators.prompts import build_generation_prompt, get_tags_for_combination
from generators.validators import validate_batch

# ── Clients ───────────────────────────────────────────────────────────────────
openai  = AsyncOpenAI(api_key=OPENAI_API_KEY)
db      = create_client(SUPABASE_URL, SUPABASE_SERVICE_KEY)

# ── Curriculum (must match backend/lingua.py) ─────────────────────────────────
CURRICULUM = {
    "grammar": {
        "basic":       [
            {"id": "pos",       "name": "Parts of Speech"},
            {"id": "sentences", "name": "Sentence Basics"},
            {"id": "tenses_b",  "name": "Core Tenses"},
            {"id": "articles",  "name": "Articles & Determiners"},
            {"id": "sva",       "name": "Subject-Verb Agreement"},
        ],
        "lower_int":   [
            {"id": "tenses_li", "name": "All 9 Tenses"},
            {"id": "sent_types","name": "Sentence Types"},
            {"id": "modals",    "name": "Modal Verbs"},
            {"id": "questions", "name": "Questions & Negatives"},
            {"id": "prep_ext",  "name": "Prepositions"},
        ],
        "intermediate":[
            {"id": "voice",     "name": "Active & Passive Voice"},
            {"id": "reported",  "name": "Reported Speech"},
            {"id": "clauses",   "name": "Clauses"},
            {"id": "cond",      "name": "All Conditionals"},
            {"id": "gerunds",   "name": "Gerunds & Infinitives"},
            {"id": "compare",   "name": "Comparisons"},
        ],
        "upper_int":   [
            {"id": "adv_mod",   "name": "Advanced Modals"},
            {"id": "mix_cond",  "name": "Mixed Conditionals"},
            {"id": "inversion", "name": "Inversion"},
            {"id": "emphasis",  "name": "Emphasis Structures"},
            {"id": "rel_cl",    "name": "Relative Clauses"},
            {"id": "discourse", "name": "Discourse Markers"},
        ],
        "master":      [
            {"id": "register",  "name": "Style & Register"},
            {"id": "pragmat",   "name": "Pragmatics"},
            {"id": "idioms",    "name": "Idiomatic Expressions"},
            {"id": "fluency",   "name": "Advanced Fluency"},
            {"id": "err_corr",  "name": "Error Correction"},
            {"id": "spoken",    "name": "Spoken Grammar"},
        ],
    },
    "vocabulary": {
        "basic":       [
            {"id": "daily_words",  "name": "Daily Life Words"},
            {"id": "action_verbs", "name": "Common Action Verbs"},
            {"id": "describing",   "name": "Describing Words"},
            {"id": "numbers_time", "name": "Numbers & Time"},
            {"id": "greetings",    "name": "Greetings & Phrases"},
        ],
        "lower_int":   [
            {"id": "office_vocab", "name": "Office & Work"},
            {"id": "food_cooking", "name": "Food & Cooking"},
            {"id": "travel",       "name": "Travel & Directions"},
            {"id": "emotions",     "name": "Feelings & Emotions"},
            {"id": "shopping",     "name": "Shopping & Money"},
        ],
        "intermediate":[
            {"id": "biz_vocab",    "name": "Business Vocabulary"},
            {"id": "tech_words",   "name": "Technology Words"},
            {"id": "collocations", "name": "Word Collocations"},
            {"id": "phrasal_v",    "name": "Phrasal Verbs"},
            {"id": "synonyms",     "name": "Synonyms & Antonyms"},
        ],
        "upper_int":   [
            {"id": "academic",     "name": "Academic Vocabulary"},
            {"id": "idioms_adv",   "name": "Idioms in Context"},
            {"id": "formal_vocab", "name": "Formal Expressions"},
            {"id": "nuance",       "name": "Nuanced Meaning"},
            {"id": "power_words",  "name": "Power Words"},
        ],
        "master":      [
            {"id": "rhetoric",     "name": "Rhetorical Devices"},
            {"id": "cultural_ref", "name": "Cultural References"},
            {"id": "register",     "name": "Register & Style"},
            {"id": "wordplay",     "name": "Wordplay & Wit"},
            {"id": "rare_words",   "name": "Rare & Powerful Words"},
        ],
    },
}

EX_TYPES = ["fill_blank", "error_spot", "quick_fire", "voice_practice"]
TIERS    = [1, 2, 3]
LEVELS   = ["basic", "lower_int", "intermediate", "upper_int", "master"]

# Rate limiter
_last_call = 0.0
_min_gap   = 60.0 / REQUESTS_PER_MINUTE

async def _rate_limit():
    global _last_call
    elapsed = time.time() - _last_call
    if elapsed < _min_gap:
        await asyncio.sleep(_min_gap - elapsed)
    _last_call = time.time()

# ── Core generation ───────────────────────────────────────────────────────────

async def generate_batch(
    skill: str, level: str, topic: dict,
    ex_type: str, tier: int,
    count: int = BATCH_SIZE,
    used_questions: list = None,
) -> list:
    """Generate a batch of questions via LLM"""
    await _rate_limit()

    prompt = build_generation_prompt(
        skill=skill, level=level,
        topic_name=topic["name"], topic_id=topic["id"],
        ex_type=ex_type, tier=tier,
        batch_size=count,
        used_questions=used_questions,
    )

    try:
        resp = await openai.chat.completions.create(
            model=LLM_MODEL,
            messages=[
                {"role": "system", "content":
                    "You are a question bank generator. "
                    "Output ONLY a valid JSON array. "
                    "No markdown, no explanation, no prose."},
                {"role": "user", "content": prompt},
            ],
            temperature=0.8,   # some variety
            max_tokens=4000,
        )
        raw = resp.choices[0].message.content.strip()
        # Clean markdown fences
        raw = re.sub(r"```json|```", "", raw).strip()
        # Ensure starts with [
        if not raw.startswith("["):
            idx = raw.find("[")
            if idx != -1: raw = raw[idx:]
        # Ensure ends with ]
        if not raw.endswith("]"):
            idx = raw.rfind("]")
            if idx != -1: raw = raw[:idx+1]

        return json.loads(raw)

    except Exception as e:
        print(f"    ❌ LLM error: {e}")
        return []


async def insert_questions(
    questions: list, skill: str, level: str,
    topic: dict, ex_type: str, tier: int
) -> int:
    """Insert validated questions into content_pool"""
    tags = get_tags_for_combination(skill, topic["id"], ex_type, tier)
    rows = []
    for q in questions:
        rows.append({
            "skill":       skill,
            "level":       level,
            "topic_id":    topic["id"],
            "topic_name":  topic["name"],
            "ex_type":     ex_type,
            "tier":        tier,
            "question":    q["question"],
            "options":     q.get("options"),
            "answer":      q["answer"],
            "explanation": q["explanation"],
            "tip":         q.get("tip", ""),
            "example_extra": q.get("example_extra", ""),
            "tags":        tags,
            "generated_by": "pipeline",
        })

    if not rows: return 0
    try:
        db.table("content_pool").insert(rows).execute()
        return len(rows)
    except Exception as e:
        print(f"    ❌ DB insert error: {e}")
        return 0


async def generate_for_combination(
    skill: str, level: str, topic: dict,
    ex_type: str, tier: int,
    target: int = 100,
) -> dict:
    """
    Generate `target` questions for one combination.
    Generates in batches, validates each batch.
    Returns stats dict.
    """
    generated, failed = 0, 0
    batches_needed = (target + BATCH_SIZE - 1) // BATCH_SIZE

    print(f"  📝 {skill}/{level}/{topic['id']}/{ex_type}/tier{tier} → {target} questions")

    # Get existing questions to avoid duplication
    existing = []
    try:
        r = db.table("content_pool")\
            .select("question")\
            .eq("skill", skill).eq("level", level)\
            .eq("topic_id", topic["id"]).eq("ex_type", ex_type)\
            .eq("tier", tier)\
            .limit(20).execute()
        existing = [row["question"][:80] for row in (r.data or [])]
    except: pass

    for batch_num in range(batches_needed):
        remaining = target - generated
        if remaining <= 0: break
        batch_size = min(BATCH_SIZE, remaining)

        raw_questions = await generate_batch(
            skill, level, topic, ex_type, tier,
            count=batch_size, used_questions=existing,
        )

        valid, invalid = validate_batch(raw_questions, ex_type)
        inserted = await insert_questions(valid, skill, level, topic, ex_type, tier)

        generated += inserted
        failed    += len(invalid)
        existing  += [q["question"][:80] for q in valid]

        print(f"    Batch {batch_num+1}: {inserted} valid, {len(invalid)} failed")

    return {"generated": generated, "failed": failed}


async def generate_skill(skill: str, levels: list = None) -> dict:
    """Generate all combinations for one skill"""
    levels    = levels or LEVELS
    curriculum = CURRICULUM.get(skill, {})
    total_gen, total_fail = 0, 0

    for level in levels:
        topics = curriculum.get(level, [])
        for topic in topics:
            for ex_type in EX_TYPES:
                for tier in TIERS:
                    target = 100  # 100 per tier = 300 per combination
                    stats  = await generate_for_combination(
                        skill, level, topic, ex_type, tier, target
                    )
                    total_gen  += stats["generated"]
                    total_fail += stats["failed"]

    return {"generated": total_gen, "failed": total_fail}