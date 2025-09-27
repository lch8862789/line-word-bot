# scheduler_daily.py
# Broadcast to subscribers at a fixed time. Works with LINE v3 by injecting push_func.
import logging
from datetime import datetime
from apscheduler.schedulers.background import BackgroundScheduler
import subscriptions

try:
    from word_providers import get_daily_text
except Exception:
    def get_daily_text():
        return "早安！這是每天 9 點的自動推播 🌞"

def start_daily_scheduler(*, push_func, timezone="Australia/Melbourne", hour=9, minute=0, job_id="daily_9am_push"):
    scheduler = BackgroundScheduler(timezone=timezone)

    def _job():
        ids = subscriptions.all_ids()
        if not ids:
            logging.info("No subscribers; skip push.")
            return
        text = get_daily_text()
        ok, fail = 0, 0
        for sub_id in ids:
            try:
                push_func(sub_id, text)
                ok += 1
            except Exception as e:
                logging.exception("Failed to push to %s: %s", sub_id, e)
                fail += 1
        logging.info("Daily push done at %s: ok=%d, fail=%d", datetime.now().isoformat(), ok, fail)

    scheduler.add_job(_job, "cron", hour=hour, minute=minute, id=job_id, replace_existing=True)
    scheduler.start()
    logging.info("Daily scheduler started for %02d:%02d (%s), job_id=%s", hour, minute, timezone, job_id)
    return scheduler
