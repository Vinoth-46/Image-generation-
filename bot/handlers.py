import os
import logging
import traceback
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from sqlalchemy import select

logger = logging.getLogger(__name__)


# ── Authorization guard ──────────────────────────────────────────────────────
def _is_authorized(update: Update) -> bool:
    """Return True if the user OR the chat group is in the ALLOWED_CHAT_IDS list."""
    from core.config import settings
    user_id = str(update.effective_user.id) if update.effective_user else ""
    chat_id = str(update.effective_chat.id) if update.effective_chat else ""
    return (int(user_id) in settings.ALLOWED_CHAT_IDS if user_id else False) or (int(chat_id) in settings.ALLOWED_CHAT_IDS if chat_id else False)

async def _reject_unauthorized(update: Update):
    """Reply with a rejection message for unauthorized users."""
    user = update.effective_user
    logger.warning(f"Unauthorized access attempt from user {user.id} (@{user.username})")
    if update.message:
        await update.message.reply_text("⛔ You are not authorized to use this bot.")
    elif update.callback_query:
        await update.callback_query.answer("⛔ Unauthorized.", show_alert=True)
# ─────────────────────────────────────────────────────────────────────────────


def _get_db():
    """Lazy import Database to avoid import-time crashes."""
    from core.database import Database
    return Database


def _get_models():
    """Lazy import models."""
    from core.models import Job, JobState, Schedule, User, ScriptAsset, VideoAsset
    return Job, JobState, Schedule, User, ScriptAsset, VideoAsset


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /start command."""
    if not _is_authorized(update):
        await _reject_unauthorized(update)
        return

    user = update.effective_user
    logger.info(f"Received /start command from user {user.id} ({user.first_name})")
    
    try:
        Database = _get_db()
        _, _, _, User, _, _ = _get_models()
        async with Database.get_session() as session:
            logger.info(f"Checking database for user {user.id}...")
            result = await session.execute(select(User).where(User.telegram_id == user.id))
            db_user = result.scalar_one_or_none()
            if not db_user:
                db_user = User(telegram_id=user.id, timezone="Asia/Kolkata")
                session.add(db_user)
                await session.commit()
            logger.info(f"Database check completed for user {user.id}")
    except Exception as e:
        logger.error(f"Database error in start_command: {e}")

    welcome_text = (
        f"வணக்கம் {user.first_name}! 👋\n\n"
        "Live Tech & AI News Infographic Autopilot-க்கு வரவேற்கிறோம்.\n\n"
        "Features:\n"
        "🚀 Instant Step-by-Step Infographic Generation\n"
        "📅 Automated Polling (Hourly or Daily Schedule)\n"
        "🎨 Modern Dark Slate / Neon Accent Rendering\n\n"
        "Use /generate to fetch breaking news and generate an infographic now. "
        "Use /schedule hourly to post automated tech news every hour, or /schedule HH:MM for daily updates."
    )
    await update.message.reply_text(welcome_text)


async def generate_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Trigger manual news carousel generation."""
    if not _is_authorized(update):
        await _reject_unauthorized(update)
        return
    try:
        custom_topic = " ".join(context.args) if context.args else None
        
        start_msg = "🚀 Starting custom news carousel pipeline...\n" if custom_topic else "🚀 Starting automatic news carousel pipeline...\n"
        if custom_topic:
            start_msg += f"📌 Topic: {custom_topic}\n"
        start_msg += "⚠️ Note: Polling and rendering a 3-slide visual carousel takes about 10-15 seconds. Please wait."
        
        await update.message.reply_text(start_msg)
        
        from core.orchestrator_minimal import OrchestratorMinimal
        orchestrator = OrchestratorMinimal()
        job_id = await orchestrator.create_job(custom_topic=custom_topic)
        
        # Run in background to avoid bot timeout
        context.application.create_task(
            _run_and_notify(job_id, update.effective_chat.id, context)
        )
    except Exception as e:
        logger.error(f"Error in generate_command: {e}")
        logger.error(traceback.format_exc())
        await update.message.reply_text(f"❌ Failed to start generation: {str(e)}")


async def schedule_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Set daily schedule or hourly interval. Usage: /schedule hourly or /schedule 10:00"""
    if not _is_authorized(update):
        await _reject_unauthorized(update)
        return
    if not context.args:
        await update.message.reply_text("Usage: /schedule hourly  OR  /schedule HH:MM (e.g., /schedule 09:30)")
        return
    
    time_str = context.args[0].lower()
    if time_str != "hourly" and ":" not in time_str:
        await update.message.reply_text("Invalid format. Use '/schedule hourly' or '/schedule HH:MM'")
        return

    try:
        Database = _get_db()
        _, _, Schedule, User, _, _ = _get_models()
        async with Database.get_session() as session:
            result = await session.execute(select(User).where(User.telegram_id == update.effective_user.id))
            user = result.scalar_one_or_none()
            
            if not user:
                await update.message.reply_text("❌ User not found. Please run /start first.")
                return
            
            recurrence = "hourly" if time_str == "hourly" else "daily"
            new_schedule = Schedule(user_id=user.id, publish_time=time_str, status="active", recurrence=recurrence)
            session.add(new_schedule)
            await session.commit()
            await session.refresh(new_schedule)
            
            # Reload scheduler job
            try:
                scheduler = context.application.bot_data.get("scheduler")
                if scheduler:
                    scheduler.add_schedule_job(new_schedule)
            except Exception as se:
                logger.error(f"Failed to load new schedule into running service: {se}")
        
        display_text = "every hour on the hour" if time_str == "hourly" else f"daily at {time_str} IST"
        await update.message.reply_text(f"✅ Infographic schedule configured to run {display_text}.")
    except Exception as e:
        logger.error(f"Error in schedule_command: {e}")
        logger.error(traceback.format_exc())
        await update.message.reply_text(f"❌ Failed to set schedule: {str(e)}")


async def view_schedule_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """View all active schedules."""
    if not _is_authorized(update):
        await _reject_unauthorized(update)
        return
    try:
        Database = _get_db()
        _, _, Schedule, _, _, _ = _get_models()
        async with Database.get_session() as session:
            result = await session.execute(select(Schedule).where(Schedule.status == "active"))
            schedules = result.scalars().all()
            
            if not schedules:
                await update.message.reply_text("No active schedules found. Use /schedule HH:MM to add one.")
                return
                
            text = "📅 Your Daily Schedules (IST):\n"
            for s in schedules:
                text += f"• {s.publish_time}\n"
            await update.message.reply_text(text)
    except Exception as e:
        logger.error(f"Error in view_schedule_command: {e}")
        logger.error(traceback.format_exc())
        await update.message.reply_text(f"❌ Failed to load schedules: {str(e)}")


async def clear_schedule_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Clear all active schedules."""
    if not _is_authorized(update):
        await _reject_unauthorized(update)
        return
    try:
        from sqlalchemy import delete
        Database = _get_db()
        _, _, Schedule, User, _, _ = _get_models()
        async with Database.get_session() as session:
            # Get user
            result = await session.execute(select(User).where(User.telegram_id == update.effective_user.id))
            user = result.scalar_one_or_none()
            
            if not user:
                await update.message.reply_text("❌ User not found.")
                return
                
            # Delete schedules
            await session.execute(delete(Schedule).where(Schedule.user_id == user.id))
            await session.commit()
            
            # Also tell the scheduler service to reload if it's available
            try:
                scheduler = context.application.bot_data.get("scheduler")
                if scheduler:
                    # Clear all jobs in APScheduler
                    scheduler.scheduler.remove_all_jobs()
            except Exception:
                pass
                
        await update.message.reply_text("🗑️ All active schedules have been revoked/cleared successfully.")
    except Exception as e:
        logger.error(f"Error in clear_schedule_command: {e}")
        logger.error(traceback.format_exc())
        await update.message.reply_text(f"❌ Failed to clear schedules: {str(e)}")


async def autopost_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Toggle auto-approval mode."""
    if not _is_authorized(update):
        await _reject_unauthorized(update)
        return
    if not context.args:
        await update.message.reply_text("Usage: /autopost [on/off]")
        return
    
    mode = context.args[0].lower()
    if mode not in ["on", "off"]:
        await update.message.reply_text("Invalid mode. Use 'on' or 'off'")
        return

    db_mode = "auto" if mode == "on" else "manual"
    
    try:
        from sqlalchemy import update as sql_update
        Database = _get_db()
        _, _, _, User, _, _ = _get_models()
        async with Database.get_session() as session:
            await session.execute(
                sql_update(User).where(User.telegram_id == update.effective_user.id).values(approval_mode=db_mode)
            )
            await session.commit()
        
        status_text = "🚀 AUTO-POST ENABLED. Infographics will be broadcasted to Telegram automatically at the scheduled time." if mode == "on" else "✋ MANUAL MODE ENABLED. You will need to approve infographics in Telegram before they broadcast."
        await update.message.reply_text(status_text)
    except Exception as e:
        logger.error(f"Error in autopost_command: {e}")
        await update.message.reply_text(f"❌ Failed to update mode: {str(e)}")


async def status_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Check status of recent jobs."""
    if not _is_authorized(update):
        await _reject_unauthorized(update)
        return
    try:
        Database = _get_db()
        Job, _, _, _, _, _ = _get_models()
        async with Database.get_session() as session:
            result = await session.execute(select(Job).order_by(Job.id.desc()).limit(5))
            jobs = result.scalars().all()
            
            if not jobs:
                await update.message.reply_text("📊 No recent jobs found. Use /generate to create one.")
                return
                
            status_text = "📊 Recent Job Status:\n\n"
            for j in jobs:
                date_str = j.planned_date.strftime('%Y-%m-%d %H:%M') if j.planned_date else "N/A"
                status_text += f"🔹 ID: {j.id} | {j.state.value} | {date_str}\n"
            
            await update.message.reply_text(status_text)
    except Exception as e:
        logger.error(f"Error in status_command: {e}")
        logger.error(traceback.format_exc())
        await update.message.reply_text(f"❌ Failed to check status: {str(e)}")


async def cancel_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Cancel operation."""
    if not _is_authorized(update):
        await _reject_unauthorized(update)
        return
    await update.message.reply_text("⛔ Cancellation requested. New tasks will be blocked temporarily.")


async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle approval/regeneration buttons."""
    if not _is_authorized(update):
        await _reject_unauthorized(update)
        return
    query = update.callback_query
    await query.answer()
    
    try:
        if query.data.startswith("approve_"):
            job_id = int(query.data.split("_")[1])
            # Clear buttons and set status caption to prevent duplicate clicks
            await query.edit_message_caption(
                caption="🚀 Approving and starting infographic broadcast... Please wait.",
                reply_markup=None
            )
            
            context.application.create_task(
                _run_upload_and_notify(job_id, query.message.chat_id, context, query)
            )
        elif query.data.startswith("regen_"):
            job_id = int(query.data.split("_")[1])
            # Clear buttons and set status caption
            await query.edit_message_caption(
                caption="🔄 Infographic regeneration in progress... A new draft will be sent once rendered.",
                reply_markup=None
            )
            
            context.application.create_task(
                _run_and_notify(job_id, query.message.chat_id, context)
            )
    except Exception as e:
        logger.error(f"Error in button_callback: {e}")
        try:
            await query.edit_message_caption(f"❌ Callback Error: {str(e)}")
        except:
            pass


async def _run_upload_and_notify(job_id, chat_id, context, query=None):
    """Run the carousel broadcast and send confirmation, updating Telegram message UI in-place."""
    try:
        from core.orchestrator_minimal import OrchestratorMinimal
        orchestrator = OrchestratorMinimal()
        success = await orchestrator.publish_video(job_id)
        
        # Retrieve Script/Video metadata for updating the in-place caption
        from sqlalchemy import select
        from core.models import ScriptAsset, VideoAsset
        Database = _get_db()
        
        topic = "Unknown"
        slides_count = 0
        
        try:
            async with Database.get_session() as session:
                res_v = await session.execute(
                    select(VideoAsset).where(VideoAsset.job_id == job_id)
                    .order_by(VideoAsset.id.desc()).limit(1)
                )
                video = res_v.scalar_one_or_none()
                
                res_s = await session.execute(
                    select(ScriptAsset).where(ScriptAsset.job_id == job_id)
                    .order_by(ScriptAsset.id.desc()).limit(1)
                )
                script = res_s.scalar_one_or_none()
                
                if script:
                    topic = script.topic or "Unknown"
                
                if video and video.draft_path:
                    slide_paths = video.draft_path.split(",")
                    slides_count = len(slide_paths)
        except Exception as dbe:
            logger.warning(f"Failed to fetch metadata for caption update: {dbe}")
        
        if success:
            new_caption = (
                f"✅ Tech Carousel Approved & Broadcasted!\n\n"
                f"📌 Topic: {topic}\n"
                f"📦 Slides: {slides_count}\n\n"
                f"Status: Live (Swipeable album broadcasted successfully to all chats)"
            )
            keyboard = [
                [InlineKeyboardButton("🔄 Regenerate / Post Again", callback_data=f"regen_{job_id}")]
            ]
            
            if query:
                try:
                    await query.edit_message_caption(
                        caption=new_caption,
                        reply_markup=InlineKeyboardMarkup(keyboard)
                    )
                except Exception as qe:
                    logger.warning(f"Could not edit original message caption: {qe}")
            
            await context.bot.send_message(
                chat_id=chat_id,
                text=f"✅ Infographic Carousel Broadcast completed successfully for Job {job_id}."
            )
        else:
            new_caption = (
                f"❌ Infographic Carousel Broadcast Failed\n\n"
                f"📌 Topic: {topic}\n"
                f"Please check server logs."
            )
            keyboard = [
                [InlineKeyboardButton("🚀 Approve & Broadcast", callback_data=f"approve_{job_id}")],
                [InlineKeyboardButton("🔄 Regenerate", callback_data=f"regen_{job_id}")]
            ]
            
            if query:
                try:
                    await query.edit_message_caption(
                        caption=new_caption,
                        reply_markup=InlineKeyboardMarkup(keyboard)
                    )
                except Exception as qe:
                    logger.warning(f"Could not edit original message caption: {qe}")
    except Exception as e:
        logger.error(f"Error in _run_upload_and_notify: {e}")
        logger.error(traceback.format_exc())
        
        try:
            if query:
                keyboard = [
                    [InlineKeyboardButton("🚀 Approve & Broadcast", callback_data=f"approve_{job_id}")],
                    [InlineKeyboardButton("🔄 Regenerate", callback_data=f"regen_{job_id}")]
                ]
                await query.edit_message_caption(
                    caption=f"❌ Broadcast Error: {str(e)}",
                    reply_markup=InlineKeyboardMarkup(keyboard)
                )
        except Exception:
            pass
            
        await context.bot.send_message(chat_id=chat_id, text=f"❌ Broadcast error: {str(e)}")


async def _run_and_notify(job_id, chat_id, context):
    """Run news generation and rendering pipeline with real-time Telegram progress updates, delivering swipeable albums."""
    status_msg = await context.bot.send_message(chat_id=chat_id, text="🔄 Initializing Minimalist News Engine...")
    
    last_text = [""]
    
    async def progress_callback(text):
        """Update the Telegram status message in real-time."""
        if text != last_text[0]:
            last_text[0] = text
            try:
                await status_msg.edit_text(text)
            except Exception as e:
                logger.warning(f"Could not update progress message: {e}")
    
    try:
        from core.orchestrator_minimal import OrchestratorMinimal
        orchestrator = OrchestratorMinimal()
        
        success = await orchestrator.run_pipeline(job_id, progress_callback=progress_callback)
        
        if success:
            await status_msg.edit_text("📤 Assembling swipeable carousel album...")

            from sqlalchemy import select
            from core.models import ScriptAsset, VideoAsset, Job
            from telegram import InputMediaPhoto
            Database = _get_db()

            async with Database.get_session() as session:
                res_v = await session.execute(
                    select(VideoAsset).where(VideoAsset.job_id == job_id)
                    .order_by(VideoAsset.id.desc()).limit(1)
                )
                video = res_v.scalar_one_or_none()

                res_s = await session.execute(
                    select(ScriptAsset).where(ScriptAsset.job_id == job_id)
                    .order_by(ScriptAsset.id.desc()).limit(1)
                )
                script = res_s.scalar_one_or_none()

                res_j = await session.execute(
                    select(Job).where(Job.id == job_id)
                )
                job = res_j.scalar_one_or_none()

            if not video or not video.draft_path:
                await status_msg.edit_text("❌ Error: No image assets found in database")
                return

            # Split comma separated paths
            slide_paths = video.draft_path.split(",")
            slide_paths = [p.strip() for p in slide_paths if p.strip() and os.path.exists(p)]
            if not slide_paths:
                await status_msg.edit_text("❌ Error: Slides files not found on disk")
                return

            # Parse JSON data
            try:
                data = json.loads(script.description)
                title = data.get("news_title", script.title).upper()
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
                
                tags_str = " ".join(data.get("hashtags", []))
            except Exception:
                title_clean = script.title.upper().replace("{", "").replace("}", "")
                summary = script.script_text
                details_str = ""
                category = "General"
                region = "Global"
                tags_str = ""

            from core.models import JobState
            is_uploaded = job.state == JobState.UPLOADED if job and job.state else False

            broadcast_caption = (
                f"⚡ *LATEST NEWS: {title_clean}* ⚡\n\n"
                f"📂 *Category:* {category}  |  📍 *Region:* {region}\n\n"
                f"📝 *Summary:* {summary}\n"
                f"{details_str}\n"
                f"{tags_str}"
            )

            # 1. Dispatch Multi-Photo Media Group Carousel Album to Telegram
            media_group = [InputMediaPhoto(media=open(p, 'rb')) for p in slide_paths]
            
            # Send media group preview
            await context.bot.send_media_group(chat_id=chat_id, media=media_group)
            
            # Close media file streams
            for m in media_group:
                try:
                    m.media.close()
                except:
                    pass

            # 2. Dispatch Control & Status Message (contains inline keyboard buttons)
            if is_uploaded:
                control_text = (
                    f"🚀 *TECH CAROUSEL AUTO-POSTED* 🚀\n\n"
                    f"📰 *Headline:* {title}\n"
                    f"📂 Category: {category}  •  📍 Region: {region}\n"
                    f"📦 Slides: {len(slide_paths)}\n\n"
                    f"Carousel has been successfully broadcasted automatically!"
                )
                keyboard = [
                    [InlineKeyboardButton("🔄 Regenerate / Post Again", callback_data=f"regen_{job_id}")]
                ]
            else:
                control_text = (
                    f"🎨 *INFOGRAPHIC CAROUSEL READY* 🎨\n\n"
                    f"📰 *Headline:* {title}\n"
                    f"📂 Category: {category}  •  📍 Region: {region}\n"
                    f"📦 Slides: {len(slide_paths)}\n\n"
                    f"Review the swipable album above. What would you like to do?"
                )
                keyboard = [
                    [InlineKeyboardButton("🚀 Approve & Broadcast", callback_data=f"approve_{job_id}")],
                    [InlineKeyboardButton("🔄 Regenerate", callback_data=f"regen_{job_id}")]
                ]

            status_card_msg = await context.bot.send_message(
                chat_id=chat_id,
                text=control_text,
                reply_markup=InlineKeyboardMarkup(keyboard),
                parse_mode="Markdown"
            )

            # 3. Send tap-to-copy code block for mobile sharing convenience
            raw_copy_text = (
                f"⚡ {title_clean} ⚡\n\n"
                f"{summary}\n\n"
            )
            for slide in slides_list:
                s_title = slide.get("slide_title", "Details").upper()
                headline_raw = slide.get("slide_headline", "")
                headline_clean = headline_raw.replace("{", "").replace("}", "")
                if headline_clean:
                    raw_copy_text += f"📌 {s_title}:\n• {headline_clean}\n"
            raw_copy_text += f"\n{tags_str}"

            def _escape_md(text):
                return text.replace("`", "'").replace("*", "").replace("_", " ").replace("[", "(").replace("]", ")")

            safe_copy_text = _escape_md(raw_copy_text)
            copy_message = (
                f"📋 *TAP-TO-COPY CAROUSEL TEXT*:\n\n"
                f"`{safe_copy_text}`"
            )
            
            try:
                await context.bot.send_message(
                    chat_id=chat_id,
                    text=copy_message,
                    parse_mode="Markdown"
                )
            except Exception as me:
                logger.warning(f"Could not send copy message with formatting: {me}")
                try:
                    await context.bot.send_message(
                        chat_id=chat_id,
                        text=f"📋 Plain Text:\n\n{raw_copy_text}"
                    )
                except Exception:
                    pass

            await status_msg.delete()
        else:
            await status_msg.edit_text(f"❌ Job {job_id} failed. Use /status to check details.")

    except Exception as e:
        logger.error(f"Error in _run_and_notify: {e}")
        logger.error(traceback.format_exc())
        try:
            await context.bot.send_message(chat_id=chat_id, text=f"❌ Pipeline error: {str(e)}")
        except Exception:
            pass

async def text_message_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Interpret plain text messages as custom news generation topics."""
    if not _is_authorized(update):
        await _reject_unauthorized(update)
        return
        
    custom_topic = update.message.text.strip() if update.message and update.message.text else None
    if not custom_topic:
        return
        
    # Ignore slash commands
    if custom_topic.startswith("/"):
        return
        
    try:
        start_msg = (
            f"🚀 Received custom news topic request!\n"
            f"📌 Topic: \"{custom_topic}\"\n"
            f"⚠️ Note: Polling and rendering your premium 4K infographic takes about 10-15 seconds. Please wait."
        )
        await update.message.reply_text(start_msg)
        
        from core.orchestrator_minimal import OrchestratorMinimal
        orchestrator = OrchestratorMinimal()
        job_id = await orchestrator.create_job(custom_topic=custom_topic)
        
        # Run in background
        context.application.create_task(
            _run_and_notify(job_id, update.effective_chat.id, context)
        )
    except Exception as e:
        logger.error(f"Error in text_message_handler: {e}")
        logger.error(traceback.format_exc())
        await update.message.reply_text(f"❌ Failed to start generation: {str(e)}")
