"""
Question generation prompts — trait-tagged, exam-agnostic
Each question gets tags instead of hardcoded exam names
"""

# ── Trait tag definitions ─────────────────────────────────────────────────────
# These map to user_content_traits in DB
# No exam names — traits are universal

TRAIT_MAP = {
    # Question format traits
    "error_spotting":     "Find the error in the sentence",
    "fill_blank":         "Fill in the blank",
    "reading_comp":       "Reading comprehension",
    "one_word_sub":       "One word substitution",
    "idioms":             "Idioms and phrases",
    "para_jumble":        "Jumbled sentences/paragraphs",
    "synonyms_antonyms":  "Synonyms and antonyms",
    "cloze_test":         "Cloze test (fill multiple blanks)",
    "sentence_improve":   "Sentence improvement",
    "word_usage":         "Correct word usage",
    "conversational":     "Conversational practice",
    "spoken_practice":    "Speaking exercise",

    # Context traits
    "competitive":        "Competitive exam style question",
    "formal":             "Formal English register",
    "professional":       "Professional communication",
    "casual":             "Casual/conversational",

    # Grammar traits
    "subject_verb":       "Subject-verb agreement",
    "tenses":             "Tense usage",
    "articles":           "Article usage (a/an/the)",
    "prepositions":       "Preposition usage",
    "voice":              "Active/passive voice",
    "reported_speech":    "Direct/indirect speech",

    # Vocabulary traits
    "formal_vocab":       "Formal vocabulary",
    "academic_vocab":     "Academic vocabulary",
    "phrasal_verbs":      "Phrasal verbs",
    "collocations":       "Word collocations",
}


def get_tier_instruction(tier: int) -> str:
    return {
        1: "EASY — basic level, straightforward, common everyday English, suitable for beginners",
        2: "MEDIUM — intermediate level, requires understanding of rules, suitable for regular learners",
        3: "HARD — advanced level, tricky options, nuanced differences, suitable for competitive exam prep",
    }[tier]


def get_tags_for_combination(skill: str, topic_id: str, ex_type: str, tier: int) -> list:
    """Derive appropriate trait tags for a question combination"""
    tags = []

    # Ex type tags
    type_tag_map = {
        "fill_blank":     ["fill_blank", "grammar"],
        "error_spot":     ["error_spotting", "competitive", "formal"],
        "quick_fire":     ["fill_blank", "competitive"],
        "voice_practice": ["spoken_practice", "conversational"],
    }
    tags.extend(type_tag_map.get(ex_type, []))

    # Topic tags
    topic_tag_map = {
        "articles":    ["articles", "grammar"],
        "sva":         ["subject_verb", "grammar", "error_spotting"],
        "tenses_b":    ["tenses", "grammar"],
        "tenses_li":   ["tenses", "grammar", "competitive"],
        "modals":      ["grammar", "formal"],
        "voice":       ["voice", "grammar", "competitive"],
        "reported":    ["reported_speech", "grammar", "competitive"],
        "idioms_adv":  ["idioms", "competitive", "vocabulary"],
        "phrasal_v":   ["phrasal_verbs", "vocabulary"],
        "collocations":["collocations", "vocabulary", "competitive"],
        "academic":    ["academic_vocab", "formal", "competitive"],
        "formal_vocab":["formal_vocab", "competitive", "professional"],
        "synonyms":    ["synonyms_antonyms", "competitive", "vocabulary"],
        "one_word_sub":["one_word_sub", "competitive", "vocabulary"],
        "reading_comp":["reading_comp", "competitive", "formal"],
        "para_jumble": ["para_jumble", "competitive"],
        "cloze_test":  ["cloze_test", "competitive"],
    }
    tags.extend(topic_tag_map.get(topic_id, []))

    # Tier 3 always gets competitive tag (hardest = exam level)
    if tier == 3 and "competitive" not in tags:
        tags.append("competitive")

    # Skill tags
    if skill == "vocabulary":
        tags.append("vocabulary")
    elif skill == "pronunciation":
        tags.append("spoken_practice")
    elif skill == "storytelling":
        tags.extend(["conversational", "spoken_practice"])

    return list(set(tags))  # deduplicate


def build_generation_prompt(
    skill: str, level: str, topic_name: str,
    topic_id: str, ex_type: str, tier: int,
    batch_size: int = 10,
    used_questions: list = None,
) -> str:
    """Build LLM prompt to generate a batch of questions"""

    tier_instruction = get_tier_instruction(tier)
    tags = get_tags_for_combination(skill, topic_id, ex_type, tier)

    # Ex type instructions
    ex_type_instructions = {
        "fill_blank": """Fill in the blank questions.
- Sentence with ONE blank (marked as ___)
- 4 options (A/B/C/D), only one correct
- Indian professional/student context in sentences
- Competitive exam style when tier=3""",

        "error_spot": """Error spotting questions (COMPETITIVE EXAM STYLE).
- Give a sentence divided into 4 segments (A)(B)(C)(D) + (E) No error
- Exactly ONE segment has a grammatical error
- Error should be subtle for tier 2/3 — obvious for tier 1
- Format: "Identify the error: The boy (A) / along with his friends (B) / were playing (C) / in the ground. (D) / No error (E)"
- Common Indian English errors preferred""",

        "quick_fire": """Quick fire questions — short and fast.
- Simple one-line question
- 4 short options (A/B/C/D)
- Can be answered in under 10 seconds
- Great for vocabulary and grammar rules""",

        "voice_practice": """Voice practice prompts — open ended speaking.
- A situation or topic to speak about
- No fixed answer — evaluating fluency
- Relevant to Indian professional/student life
- No options needed (null)
- Answer field: key points to cover""",
    }

    avoid_str = ""
    if used_questions:
        avoid_str = f"""
AVOID repeating these questions (already in bank):
{chr(10).join(f'- {q}' for q in used_questions[:10])}
"""

    return f"""You are a question bank generator for Indian English learners.
Generate exactly {batch_size} questions for:

Skill: {skill.upper()}
Topic: {topic_name}
Exercise Type: {ex_type}
Difficulty: {tier_instruction}
Level: {level}

Question Type Instructions:
{ex_type_instructions.get(ex_type, ex_type_instructions['fill_blank'])}

INDIAN CONTEXT RULES:
- Use Indian names (Rahul, Priya, Amit, Sneha, Rajesh)
- Use Indian locations (Mumbai, Delhi office, Bangalore tech park)
- Use Indian professional contexts (IT company, bank, government office)
- Include common Indian English errors as wrong options
- Explanations should mention "Indian learners often..."
{avoid_str}

QUALITY RULES:
- Each question must be unambiguously correct
- Wrong options must be plausible (not obviously wrong)
- Explanation must be clear and educational
- Tip must be specific and memorable

Return ONLY a JSON array of exactly {batch_size} objects:
[
  {{
    "question": "Full question text",
    "options": ["A) ...", "B) ...", "C) ...", "D) ..."],
    "answer": "A) ...",
    "explanation": "Why this is correct — 2-3 sentences",
    "tip": "Quick tip for Indian learners",
    "example_extra": "One more example using same rule"
  }},
  ...
]

For voice_practice: options = null, answer = "Key points: ..."
Output ONLY the JSON array. No markdown, no explanation."""