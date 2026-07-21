import logging 
import threading 
from collections.abc import Callable 
from app.config import settings 
from app.jobs.discover import refresh_discovery_candidates, run_discovery
from app.jobs.ingest import run_ingestion

logger = logging.getLogger(__name__)
_stop_event = threading.Event()
_threads: list[threading.Thread] = []


# Runs `job` immediately (so data is current right after boot instead of waiting a
# full interval), then again every interval_seconds until stop() is called. One bad
# run is logged and skipped, not fatal to the loop - same isolation pattern the jobs
# themselves already use per-symbol/per-source.
def _run_periodically(name: str, job: Callable[[], None], interval_seconds: float) -> None:
    while True:
        try:
            job()
        except Exception:
            logger.exception("Scheduled job %s failed", name)
        
        # Stop event.wait returns false if timer runs out and loop again for job 
        # returns true if _stop_event.set() is called and hence ends the bg process
        if _stop_event.wait(interval_seconds):
            return
        

# Starts one background thread per job. Called once from the FastAPI lifespan (see
# main.py). The API stays responsive while these run because each job opens its own
# DB session and does its own network calls on its own thread, never the event loop.
def start() -> None: 
    if not settings.scheduler_enabled: 
        logger.info("Scheduler is disabled")
        return 
    
    jobs: list[tuple[str, Callable[[], None], float]] = [
        ("ingest", run_ingestion, settings.ingest_interval_minutes * 60),
        ("discover", run_discovery, settings.discovery_interval_minutes * 60),
        ("refresh_candidates", refresh_discovery_candidates, settings.discovery_refresh_interval_minutes * 60)
    ]

    for name, job, interval_seconds in jobs: 
        thread = threading.Thread(
            target=_run_periodically, args=(name, job, interval_seconds), name=f"scheduler-{name}", daemon=True
        )
        thread.start()
        _threads.append(thread)
    
    logger.info("Scheduler started: %s", ", ".join(name for name, _, _ in jobs))

def stop() -> None: 
    _stop_event.set()