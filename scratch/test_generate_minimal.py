import asyncio
import os
import sys
import logging

# Ensure absolute imports work from the repository root
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from core.database import init_db
from core.orchestrator_minimal import OrchestratorMinimal

# Set up clean logging to stdout so we can watch the progress live
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)]
)

async def main():
    logger = logging.getLogger("test_generate_minimal")
    logger.info("Initializing database connection...")
    await init_db()
    
    orch = OrchestratorMinimal()
    
    # We choose a highly priority Tamil Nadu district news topic to test the rendering specifically
    topic = "Madurai Bench of Madras High Court gives major ruling on educational guidelines"
    logger.info(f"Creating test job for topic: '{topic}'")
    job_id = await orch.create_job(custom_topic=topic)
    logger.info(f"Created Job #{job_id}. Running the minimalist news carousel pipeline...")
    
    try:
        # Run the full pipeline (Web search -> Pillows Card rendering -> Preview status update)
        success = await orch.run_pipeline(job_id)
        if success:
            logger.info(f"🎉 Success! Minimalist news pipeline completed successfully for Job #{job_id}!")
        else:
            logger.error(f"❌ Pipeline failed during execution of Job #{job_id}")
    except Exception as e:
        logger.error(f"❌ Pipeline crashed: {e}", exc_info=True)

if __name__ == "__main__":
    asyncio.run(main())
