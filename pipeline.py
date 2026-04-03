"""
Vakira Content Pipeline — Main Runner
======================================
Layer 1: Generates and stores exercises in content_pool (Layer 2)
Layer 3 (main app) reads from Layer 2 — never calls this directly

Run modes:
  python pipeline.py seed              # generate everything from scratch
  python pipeline.py seed --skill grammar  # one skill only
  python pipeline.py refill            # top up low-stock combinations
  python pipeline.py stats             # show stock levels

GitHub Actions: runs nightly in refill mode
"""

import asyncio, sys, time, json, argparse
from datetime import datetime
from supabase import create_client
from config import SUPABASE_URL, SUPABASE_SERVICE_KEY, REFILL_THRESHOLD
from generators.lingua_gen import generate_skill, generate_for_combination, CURRICULUM, EX_TYPES, TIERS

db = create_client(SUPABASE_URL, SUPABASE_SERVICE_KEY)

# ── Logging ───────────────────────────────────────────────────────────────────

def log(msg: str):
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}")


async def log_run(run_type: str, skill: str = None, stats: dict = None, error: str = None):
    try:
        db.table("pipeline_run_log").insert({
            "run_type":            run_type,
            "skill":               skill,
            "questions_generated": stats.get("generated", 0) if stats else 0,
            "questions_failed":    stats.get("failed", 0)    if stats else 0,
            "status":              "failed" if error else "done",
            "error":               error,
            "completed_at":        datetime.now().isoformat(),
        }).execute()
    except Exception as e:
        log(f"⚠️ Log write failed: {e}")


# ── Stock check ───────────────────────────────────────────────────────────────

async def get_stock_levels() -> list:
    """Get current question count per combination"""
    try:
        r = db.rpc("get_stock_levels").execute()
        return r.data or []
    except Exception as e:
        log(f"❌ Stock check failed: {e}")
        return []


async def print_stats():
    log("📊 Current stock levels:")
    stocks = await get_stock_levels()

    if not stocks:
        log("  No content in pool yet")
        return

    # Group by skill
    by_skill = {}
    for row in stocks:
        skill = row["skill"]
        if skill not in by_skill:
            by_skill[skill] = {"total": 0, "low": 0}
        by_skill[skill]["total"] += row["count"]
        if row["count"] < REFILL_THRESHOLD:
            by_skill[skill]["low"] += 1

    for skill, data in by_skill.items():
        log(f"  {skill}: {data['total']} questions, {data['low']} low-stock combinations")

    total = sum(r["count"] for r in stocks)
    log(f"\n  TOTAL: {total} questions across {len(stocks)} combinations")


# ── Seed mode ─────────────────────────────────────────────────────────────────

async def seed(skills: list = None):
    """Generate everything from scratch"""
    skills = skills or list(CURRICULUM.keys())
    log(f"🌱 SEED MODE — generating for skills: {skills}")
    log(f"   Target: 300 questions per topic/ex_type combination")
    log(f"   Estimated cost: ${len(skills) * 0.90:.2f}")  # rough estimate

    total_gen, total_fail = 0, 0
    start = time.time()

    for skill in skills:
        log(f"\n{'='*50}")
        log(f"🔧 Skill: {skill.upper()}")
        log(f"{'='*50}")

        try:
            stats = await generate_skill(skill)
            total_gen  += stats["generated"]
            total_fail += stats["failed"]
            log(f"✅ {skill} done: {stats['generated']} generated, {stats['failed']} failed")
            await log_run("seed", skill, stats)
        except Exception as e:
            log(f"❌ {skill} failed: {e}")
            await log_run("seed", skill, error=str(e))

    elapsed = time.time() - start
    log(f"\n{'='*50}")
    log(f"🏁 SEED COMPLETE")
    log(f"   Generated: {total_gen}")
    log(f"   Failed:    {total_fail}")
    log(f"   Time:      {elapsed/60:.1f} minutes")
    log(f"   Success:   {total_gen/(total_gen+total_fail)*100:.1f}%")


# ── Refill mode ───────────────────────────────────────────────────────────────

async def refill():
    """Top up combinations below threshold — runs nightly"""
    log(f"🔄 REFILL MODE — threshold: {REFILL_THRESHOLD} questions")

    stocks    = await get_stock_levels()
    low_stock = [s for s in stocks if s["count"] < REFILL_THRESHOLD]

    if not low_stock:
        log("✅ All combinations fully stocked — nothing to do")
        return

    log(f"📉 Found {len(low_stock)} low-stock combinations")

    total_gen = 0
    for row in low_stock:
        skill    = row["skill"]
        level    = row["level"]
        topic_id = row["topic_id"]
        ex_type  = row["ex_type"]
        tier     = row["tier"]
        current  = row["count"]
        needed   = REFILL_THRESHOLD * 2 - current  # top up to 2x threshold

        # Find topic name
        topic = {"id": topic_id, "name": topic_id.replace("_", " ").title()}
        curriculum = CURRICULUM.get(skill, {}).get(level, [])
        for t in curriculum:
            if t["id"] == topic_id:
                topic = t
                break

        log(f"  Refilling {skill}/{level}/{topic_id}/{ex_type}/tier{tier}: {current}→{current+needed}")
        stats = await generate_for_combination(skill, level, topic, ex_type, tier, target=needed)
        total_gen += stats["generated"]
        await log_run("refill", skill, stats)

    log(f"\n✅ Refill complete — generated {total_gen} questions")


# ── Quality check ─────────────────────────────────────────────────────────────

async def quality_check():
    """Find and report flagged questions"""
    log("🔍 QUALITY CHECK")
    try:
        r = db.table("content_pool")\
            .select("id, skill, topic_id, quality_flag_reason, global_accuracy, total_attempts")\
            .eq("quality_flagged", True)\
            .order("total_attempts", desc=True)\
            .limit(50)\
            .execute()

        flagged = r.data or []
        log(f"  Found {len(flagged)} flagged questions")

        too_easy = [q for q in flagged if q.get("quality_flag_reason") == "too_easy"]
        too_hard = [q for q in flagged if q.get("quality_flag_reason") == "too_hard"]

        log(f"  Too easy: {len(too_easy)}")
        log(f"  Too hard: {len(too_hard)}")

        if flagged:
            log("\n  Top flagged questions:")
            for q in flagged[:5]:
                log(f"    {q['skill']}/{q['topic_id']}: {q['quality_flag_reason']} "
                    f"(accuracy: {q['global_accuracy']:.0%}, attempts: {q['total_attempts']})")

    except Exception as e:
        log(f"❌ Quality check failed: {e}")


# ── Entry point ───────────────────────────────────────────────────────────────

async def main():
    parser = argparse.ArgumentParser(description="Vakira Content Pipeline")
    parser.add_argument("mode", choices=["seed", "refill", "stats", "quality"],
                        help="Operation mode")
    parser.add_argument("--skill", type=str, default=None,
                        help="Skill to process (seed mode only): grammar|vocabulary|pronunciation|storytelling")
    parser.add_argument("--level", type=str, default=None,
                        help="Level to process (seed mode only)")
    args = parser.parse_args()

    log(f"🚀 Vakira Content Pipeline — mode: {args.mode}")
    log(f"   Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

    if args.mode == "seed":
        skills = [args.skill] if args.skill else None
        await seed(skills)

    elif args.mode == "refill":
        await refill()

    elif args.mode == "stats":
        await print_stats()

    elif args.mode == "quality":
        await quality_check()

    log("\n✅ Pipeline done")


if __name__ == "__main__":
    asyncio.run(main())