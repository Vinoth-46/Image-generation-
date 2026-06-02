import os
import logging
import traceback
import json
from datetime import datetime
from sqlalchemy import select, update
from core.config import settings
from core.database import Database
from core.database_minimal import is_duplicate, save_news
from core.models import Job, JobState, ScriptAsset, VideoAsset

logger = logging.getLogger(__name__)

class OrchestratorMinimal:
    def __init__(self):
        from engines.news_minimal_engine import NewsMinimalEngine
        from engines.image_minimal_engine import ImageMinimalEngine
        self.news_engine = NewsMinimalEngine()
        self.image_engine = ImageMinimalEngine()

    async def create_job(self, schedule_id=None, planned_date=None, custom_topic=None):
        """Create a new job record in the database for state tracking."""
        async with Database.get_session() as session:
            job = Job(
                schedule_id=schedule_id,
                planned_date=planned_date or datetime.now(),
                state=JobState.SCHEDULED,
                custom_topic=custom_topic
            )
            session.add(job)
            await session.commit()
            await session.refresh(job)
            return job.id

    async def run_pipeline(self, job_id, progress_callback=None):
        """Executes the full minimalist multi-slide news carousel generation and review dispatch.
        
        Args:
            job_id: The job ID to process
            progress_callback: Optional async function(stage_text) for real-time updates
        """
        async def notify(text):
            logger.info(f"Job {job_id}: {text}")
            if progress_callback:
                try:
                    await progress_callback(text)
                except Exception as e:
                    logger.warning(f"Progress callback failed: {e}")

        try:
            # ===== STAGE 1: Dynamic Multi-Region News Polling =====
            await self._update_job_state(job_id, JobState.GENERATING_SCRIPT)
            await notify("🔍 Stage 1/3: Polling breaking global & Tamil Nadu regional updates...")
            
            # Fetch custom topic if any
            async with Database.get_session() as session:
                res_job = await session.execute(select(Job).where(Job.id == job_id))
                job_rec = res_job.scalar_one_or_none()
                custom_topic = job_rec.custom_topic if job_rec else None

            # Generate Tech/Sports/Education/Regional news via Gemini
            news_data = await self.news_engine.generate_full_content(custom_topic=custom_topic)
            if not news_data:
                await notify("❌ Polling failed — Gemini search found no major breaking stories")
                raise Exception("Breaking news search returned no results")
            
            news_title = news_data.get("news_title", "Breaking News")
            category = news_data.get("category", "General")
            region = news_data.get("region", "Global")
            
            # Deduplication Check against SQLite
            if is_duplicate(news_title) and not custom_topic:
                await notify("⚠️ Duplicate news detected. Restarting poll to find a fresh update...")
                # Retry once to get a unique story
                news_data = await self.news_engine.generate_full_content(custom_topic=custom_topic)
                if not news_data or is_duplicate(news_data.get("news_title", "")):
                    await notify("❌ Aborting — no fresh unique stories available this hour")
                    raise Exception("Duplicate story limitation hit")
                news_title = news_data.get("news_title")
                category = news_data.get("category")
                region = news_data.get("region")

            # Store clean metadata in original tables for backwards-compatible Command stats
            combined_desc = json.dumps(news_data)
            async with Database.get_session() as session:
                script_asset = ScriptAsset(
                    job_id=job_id,
                    topic=news_title,
                    script_text=news_data.get("news_summary", ""),
                    title=news_title,
                    description=combined_desc, # JSON slides container
                    hashtags=news_data.get("hashtags", []),
                    thumbnail_text=news_title[:20],
                    similarity_score=0.0
                )
                session.add(script_asset)
                await session.commit()

            await notify(f"📰 News Found: {news_title} [{category} / {region}]")

            # ===== STAGE 2: Minimalist Carousel Card Rendering =====
            await self._update_job_state(job_id, JobState.RENDERING_DRAFT)
            await notify("🎨 Stage 2/3: Rendering minimalist swipeable slides via Pillow...")
            
            slide_paths = self.image_engine.generate_carousel(news_data, job_id)
            if not slide_paths:
                await notify("❌ Rendering failed — no slide images produced")
                raise Exception("Carousel rendering failed")
                
            # Store slide paths as a comma-separated string in original VideoAsset.draft_path
            comma_paths = ",".join(slide_paths)
            async with Database.get_session() as session:
                video_asset = VideoAsset(
                    job_id=job_id,
                    draft_path=comma_paths,
                    aspect_ratio="1:1"
                )
                session.add(video_asset)
                await session.commit()
                
            file_size_kb = sum(os.path.getsize(p) for p in slide_paths) // 1024
            await notify(f"✅ Rendered {len(slide_paths)} slides ({file_size_kb}KB total)")

            # ===== STAGE 3: SQLite Log & Telegram Dispatch =====
            await self._update_job_state(job_id, JobState.AWAITING_APPROVAL)
            await notify("🚀 Stage 3/3: Dispatching preview to Telegram...")
            
            # Check for Auto-Approval
            try:
                async with Database.get_session() as session:
                    from sqlalchemy.orm import selectinload
                    from core.models import User, Schedule
                    
                    res = await session.execute(
                        select(Job).options(
                            selectinload(Job.schedule).selectinload(Schedule.user)
                        ).where(Job.id == job_id)
                    )
                    job = res.scalar_one_or_none()
                    
                    is_auto = False
                    if job and job.schedule and job.schedule.user.approval_mode == "auto":
                        is_auto = True
                    else:
                        res_user = await session.execute(select(User).limit(1))
                        first_user = res_user.scalar_one_or_none()
                        if first_user and first_user.approval_mode == "auto":
                            is_auto = True
                            
                    if is_auto:
                        await notify("⚡ Auto-Post active! Broadcasting carousel album to Telegram channel...")
                        await self.publish_video(job_id)
                        await notify("🎉 Infographic carousel successfully broadcasted!")
                    else:
                        await notify("📊 Swipeable infographic album ready for review!")
            except Exception as e:
                logger.warning(f"Auto-approval check failed: {e}")
                await notify("📊 Swipeable infographic album ready for review!")

            logger.info(f"Job {job_id} processing complete.")
            return True

        except Exception as e:
            logger.error(f"Pipeline failed for job {job_id}: {e}")
            logger.error(traceback.format_exc())
            await self._update_job_state(job_id, JobState.FAILED)
            return False

    async def publish_video(self, job_id):
        """Broadcasts the approved swipeable news carousel album directly to the Telegram chats."""
        from telegram import Bot, InputMediaPhoto
        from core.models import VideoAsset, ScriptAsset
        
        try:
            await self._update_job_state(job_id, JobState.UPLOADING)
            
            async with Database.get_session() as session:
                res_v = await session.execute(
                    select(VideoAsset).where(VideoAsset.job_id == job_id)
                    .order_by(VideoAsset.id.desc()).limit(1)
                )
                video = res_v.scalar_one_or_none()
                if not video or not video.draft_path:
                    raise Exception(f"No image assets found for job {job_id}")

                res_s = await session.execute(
                    select(ScriptAsset).where(ScriptAsset.job_id == job_id)
                    .order_by(ScriptAsset.id.desc()).limit(1)
                )
                script = res_s.scalar_one_or_none()
                if not script:
                    raise Exception(f"No script asset found for job {job_id}")

            # Parse slide paths
            slide_paths = video.draft_path.split(",")
            slide_paths = [p.strip() for p in slide_paths if p.strip() and os.path.exists(p)]
            if not slide_paths:
                raise Exception("No valid slide files found on disk")

            # Parse JSON data for high-conversion Telegram caption
            try:
                data = json.loads(script.description)
                title = data.get("news_title", script.title).upper()
                # Clean brackets for clean header
                title_clean = title.replace("{", "").replace("}", "")
                summary = data.get("news_summary", script.script_text)
                category = data.get("category", "General")
                region = data.get("region", "Global")
                
                # Format detailed slide headlines
                slides_list = data.get("slides", [])
                details_str = ""
                for slide in slides_list:
                    slide_title = slide.get("slide_title", "Details").upper()
                    headline_raw = slide.get("slide_headline", "")
                    headline_clean = headline_raw.replace("{", "").replace("}", "")
                    if headline_clean:
                        details_str += f"\n📌 *{slide_title}*:\n   • {headline_clean}\n"
                
                tags = " ".join(data.get("hashtags", []))
            except Exception:
                title_clean = script.title.upper().replace("{", "").replace("}", "")
                summary = script.script_text
                details_str = ""
                category = "General"
                region = "Global"
                tags = " ".join(script.hashtags or [])

            broadcast_caption = (
                f"⚡ *LATEST NEWS: {title_clean}* ⚡\n\n"
                f"📂 *Category:* {category}  |  📍 *Region:* {region}\n\n"
                f"📝 *Summary:* {summary}\n"
                f"{details_str}\n"
                f"{tags}"
            )

            # Instantiate Bot instance to dispatch photo media album
            bot = Bot(token=settings.TELEGRAM_BOT_TOKEN)
            chat_ids = settings.ALLOWED_CHAT_IDS
            
            # Compile InputMediaPhoto list
            media_group = []
            for idx, path in enumerate(slide_paths):
                # Attach the full descriptive caption strictly to the FIRST photo in the group
                if idx == 0:
                    media_group.append(InputMediaPhoto(
                        media=open(path, "rb"),
                        caption=broadcast_caption,
                        parse_mode="Markdown"
                    ))
                else:
                    media_group.append(InputMediaPhoto(media=open(path, "rb")))

            # Send album to all authorized channels/chats
            for cid in chat_ids:
                try:
                    logger.info(f"Broadcasting swipeable carousel to chat {cid}...")
                    await bot.send_media_group(chat_id=cid, media=media_group)
                except Exception as ce:
                    logger.error(f"Failed broadcasting carousel to chat {cid}: {ce}")
                finally:
                    # Close opened media file streams
                    for m in media_group:
                        try:
                            m.media.close()
                        except:
                            pass

            # Save headline to SQLite local database to guarantee it won't be repeated
            save_news(script.title, category, region)

            # Save final broadcast status in Postgres
            async with Database.get_session() as session:
                await session.execute(
                    update(VideoAsset).where(VideoAsset.job_id == job_id).values(final_path="Telegram Album Broadcast (Done)")
                )
                await session.commit()

            await self._update_job_state(job_id, JobState.UPLOADED)
            logger.info(f"Minimalist Carousel broadcasted successfully for job {job_id}")
            
            # Disk space cleanup
            self._cleanup_old_outputs(job_id)
            return True

        except Exception as e:
            logger.error(f"Broadcast failed for job {job_id}: {e}")
            await self._update_job_state(job_id, JobState.FAILED)
            raise e

    def _cleanup_old_outputs(self, current_job_id, keep_last=15):
        """Remove old slide assets to prevent local disk exhaustion."""
        import glob
        try:
            all_files = glob.glob(os.path.join(settings.OUTPUT_DIR, "*_slide_*.png"))
            
            job_ids = set()
            for f in all_files:
                basename = os.path.basename(f)
                parts = basename.split("_", 1)
                if parts[0].isdigit():
                    job_ids.add(int(parts[0]))
            
            sorted_ids = sorted(job_ids, reverse=True)
            ids_to_keep = set(sorted_ids[:keep_last])
            try:
                ids_to_keep.add(int(current_job_id))
            except (ValueError, TypeError):
                pass
            
            deleted_count = 0
            for f in all_files:
                basename = os.path.basename(f)
                parts = basename.split("_", 1)
                if parts[0].isdigit() and int(parts[0]) not in ids_to_keep:
                    try:
                        os.remove(f)
                        deleted_count += 1
                    except Exception:
                        pass
            
            if deleted_count > 0:
                logger.info(f"Disk cleanup: deleted {deleted_count} old slide images (keeping last {keep_last})")
        except Exception as e:
            logger.warning(f"Disk cleanup failed (non-fatal): {e}")

    async def _update_job_state(self, job_id, state: JobState):
        """Helper to update job state in database."""
        async with Database.get_session() as session:
            await session.execute(
                update(Job).where(Job.id == job_id).values(state=state)
            )
            await session.commit()
            logger.info(f"Job {job_id} state updated to {state.value}")
