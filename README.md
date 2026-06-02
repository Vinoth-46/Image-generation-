# ⚡ Instagram & Telegram 4K Editorial News Infographic Carousel Autopilot

A high-performance, fully automated pipeline designed to poll live breaking news (global tech, sports, education, and regional Tamil Nadu district updates) using Google Search Grounding, generate structured infographics, download unique stock photos via Pexels/Pixabay, render them at double 4K portrait quality (`2160 x 2700` pixels), and deliver swipeable media albums directly to Telegram.

Specifically optimized for **Instagram feed optimization (4:5 Portrait Ratio)** to maximize organic search discoverability, user feed retention, and crisp high-fidelity visual presentation.

---

## ✨ Features & Architecture

### 1. 🤖 AI Grounded News Search Engine
* **Google Search Grounding:** Dynamically queries Google Search via Gemini API (`gemini-2.5-flash`) to fetch live, real-time breaking news stories.
* **Tamil Nadu District Focus:** Prioritizes policy, civilization, education, and infrastructure news for major TN districts (Chennai, Coimbatore, Madurai, Trichy, Salem, Vellore, Tirunelveli, etc.) while filtering out ordinary minor news.
* **0% Headline Repetition:** Integrates a self-contained local SQLite database (`news_minimal.db`) to log successfully published headlines and guarantee zero duplicate runs.
* **5-Model Fallback Chain:** Automatically rotates Gemini API keys and rolls back through robust models (`gemini-2.5-flash` ➔ `gemini-2.0-flash` ➔ `gemini-2.5-flash-preview` ➔ `gemini-2.0-flash-lite` ➔ `gemini-2.5-pro`) to eliminate quota limitations.

### 2. 🎨 4K Premium Editorial Visuals
* **4:5 Portrait Standard:** Standardized canvas dimensions at **`2160 x 2700` pixels** (Double high resolution scaling from `1080x1350`) to dominate vertical screen real estate on modern mobile feeds.
* **Word-by-Word Color Highlighting:** Gemini wraps high-impact terms (numbers, brands, entities) in curly braces `{}`. The custom text drawing engine (`draw_highlighted_text`) tokenizes, wraps, and renders them in vibrant theme accent colors while keeping standard text in solid white.
* **Dynamic Stock Photo Panel:** Downloads unique context-relevant vertical or landscape photos for **each slide** via Pexels/Pixabay, center-crops them to `2160 x 1620`, and pastes them onto the bottom panel.
* **Seamless Alpha Blending Gradient:** Blends the deep navy typography top panel and the stock photo bottom panel with a smooth overlay alpha gradient to guarantee readability and premium aesthetics.
* **Dynamic Vector Emblem Branding:** Programmatically constructs brand vector logos:
  * **Airtel:** Pure Crimson Red accents with programmatically drawn vector emblem.
  * **Perplexity:** Electric Neon Cyan accents with programmatically drawn star emblem.
  * **Tamil Nadu News:** Vermillion Orange accents with programmatically drawn Gopuram temple-spire emblem.
  * **Sports & Education:** Soft sand backgrounds with vibrant gold highlights.

### 3. 🧹 Deduplication & Cache Storage
* **SQLite Zero-Config:** Tracks successfully broadcasted headlines inside local `news_minimal.db` database.
* **Hashed Disk Caching:** Performs MD5 hashing on query strings (`temp/stock_{md5_hash}.jpg`) to cache downloaded stock images locally, bypassing API quotas and accelerating rendering.

### 4. 💬 Interactive Telegram Control Bot
* **Auto-Polling Scheduler:** Integrated with APScheduler to automatically poll for news, render 4K cards, and broadcast every hour.
* **Interactive Plain-Text Requests:** Message the bot directly with *any natural plain text topic* (e.g. `Madras High Court Ruling on school guidelines`) and it immediately recognizes it as a custom news event to generate a card.
* **Cohesive Swipe Albums:** Sends preview slides as a media group (album) followed by a separate control message with inline buttons (`🚀 Approve & Broadcast`, `🔄 Regenerate`).
* **Tap-to-Copy Clipboard Blocks:** Sends a separate code-blocked plain text summary of the carousel for quick sharing on mobile devices.

---

## 🛠️ Installation & Setup

### Prerequisites
* Python 3.10+
* **Pre-installed System Fonts:** Custom bold NotoSans and NotoSansTamil fonts placed in `assets/fonts/`.

### Setup Instructions
1. **Clone the repository:**
   ```bash
   git clone https://github.com/Vinoth-46/Image-generation-.git
   cd Image-generation-
   ```

2. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

3. **Configure Environment Variables:**
   Create a `.env` file in the root folder based on this structure:
   ```env
   # API Keys
   PEXELS_API_KEY=your_pexels_key
   PIXABAY_API_KEY=your_pixabay_key
   GEMINI_API_KEY=key_1,key_2,key_3 # Support multiple rotated keys
   
   # Telegram
   TELEGRAM_BOT_TOKEN=your_bot_token
   TELEGRAM_CHAT_ID=user_id_1,user_id_2 # Authorized telegram user IDs
   
   # Database (for standard scheduled jobs tracking)
   POSTGRES_URL=postgresql+asyncpg://postgres:pass@host:port/dbname
   ```

4. **Initialize Database Tables:**
   ```bash
   python -c "import asyncio; from core.database import init_db; asyncio.run(init_db())"
   ```

---

## 🚀 Running the Bot & Pipeline

### Run Telegram Bot
To start the Telegram daemon locally:
```bash
python -m bot.main
```

### Direct Infographic Generation Test
To test the news polling, image downloads, and 4K slide rendering directly in your terminal:
```bash
python scratch/test_generate_minimal.py
```
This script queries Google Search, downloads/crops stock photos, renders high-fidelity vertical 4K cards with mixed-color typography in the `outputs/` folder, and dispatches a review message to your Telegram account.

---

## 📂 Project Structure
```
├── assets/
│   └── fonts/                     # Custom NotoSans bold TTF fonts
├── bot/
│   ├── main.py                    # Telegram bot initialization
│   └── handlers.py                # Commands (/generate, plain-text request handlers)
├── core/
│   ├── config.py                  # System config schema
│   ├── database.py                # PostgreSQL connection
│   ├── database_minimal.py        # SQLite deduplication helpers
│   ├── models.py                  # Database tables (Job, ScriptAsset, etc.)
│   └── orchestrator_minimal.py    # News carousel generation lifecycle
├── engines/
│   ├── news_minimal_engine.py     # Gemini Google Search News Grounding
│   └── image_minimal_engine.py    # 4K vertical highlighted Pillow drawer
├── outputs/                       # Rendered 4K PNG slide cards
├── scratch/                       # Stability verification scripts
├── temp/                          # Hashed stock photo cache
└── utils/                         # Helper utilities
```

---

## 📝 License
This project is licensed under the MIT License.
