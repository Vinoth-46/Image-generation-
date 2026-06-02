import os
import logging
import re
import requests
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from core.config import settings
from datetime import datetime

logger = logging.getLogger(__name__)

class ImageMinimalEngine:
    def __init__(self):
        # Locate pre-installed bold font
        self.font_path = os.path.join(settings.ASSETS_DIR, "fonts", "NotoSans-Bold.ttf")
        if not os.path.exists(self.font_path):
            logger.warning(f"Font NotoSans-Bold.ttf not found at {self.font_path}. Using system default.")
            self.font_path = None

    def _load_font(self, size):
        """Helper to load standard bold fonts with fallback."""
        if self.font_path:
            try:
                return ImageFont.truetype(self.font_path, size)
            except Exception as e:
                logger.warning(f"Failed to load NotoSans font: {e}")
        return ImageFont.load_default()

    def wrap_text(self, text, font, max_width, draw):
        """Standard word wrapping helper."""
        if not text:
            return []
        words = text.split()
        lines = []
        current_line = []
        
        for word in words:
            test_line = " ".join(current_line + [word])
            try:
                bbox = draw.textbbox((0, 0), test_line, font=font)
                w = bbox[2] - bbox[0]
            except Exception:
                w = draw.textlength(test_line, font=font)
            
            if w <= max_width:
                current_line.append(word)
            else:
                if current_line:
                    lines.append(" ".join(current_line))
                    current_line = [word]
                else:
                    lines.append(word)
                    current_line = []
        if current_line:
            lines.append(" ".join(current_line))
        return lines

    def _get_theme(self, brand: str, category: str) -> dict:
        """Resolve background, text, and accent color scheme based on brand or category."""
        brand_clean = str(brand).strip().lower() if brand else ""
        cat_clean = str(category).strip().lower() if category else ""
        
        # Base deep dark panel color for high-contrast cover cards
        theme = {
            "bg": (9, 9, 14, 255),            # Deep Navy-Black
            "card_bg": (20, 20, 30, 255),      # Indigo-Slate Card
            "text": (255, 255, 255, 255),      # White
            "text_muted": (148, 163, 184, 255), # Slate-400 (#94a3b8)
            "accent": (255, 42, 95, 255),      # Neon Pink/Crimson (#ff2a5f)
            "border": (30, 41, 59, 255),
            "logo_type": "default"
        }
        
        # 1. Tech/AI Theme: Electric Cyan Accents
        if "perplexity" in brand_clean or "technology" in cat_clean:
            theme.update({
                "accent": (0, 242, 254, 255),      # Neon Cyan (#00f2fe)
                "logo_type": "perplexity" if "perplexity" in brand_clean else "default"
            })
            
        # 2. Airtel Theme: Pure Crimson Red Accents
        elif "airtel" in brand_clean:
            theme.update({
                "accent": (211, 47, 47, 255),      # Airtel Crimson (#d32f2f)
                "logo_type": "airtel"
            })
            
        # 3. Tamil Nadu News Theme: Bright Vermillion Orange Accents
        elif "tamil" in cat_clean or "tamilnadu" in cat_clean:
            theme.update({
                "accent": (249, 115, 22, 255),     # Orange (#f97316)
                "logo_type": "tamilnadu"
            })
            
        # 4. Sports / Education Theme: Vibrant Golden Accents
        elif "sports" in cat_clean or "education" in cat_clean:
            theme.update({
                "accent": (234, 179, 8, 255),      # Gold (#eab308)
                "logo_type": "sports" if "sports" in cat_clean else "education"
            })
            
        return theme

    def _draw_logo(self, draw, x, y, theme_type, accent_color, scale=2.0):
        """Programmatically draws a beautiful vector icon based on brand theme."""
        x = float(x)
        y = float(y)
        w4 = int(4 * scale)
        w3 = int(3 * scale)
        w2 = int(2 * scale)
        if theme_type == "airtel":
            draw.ellipse([x + 10*scale, y + 10*scale, x + 70*scale, y + 70*scale], outline=accent_color, width=w4)
            draw.arc([x + 25*scale, y + 25*scale, x + 55*scale, y + 55*scale], start=0, end=180, fill=accent_color, width=w4)
        elif theme_type == "perplexity":
            draw.polygon([
                (x + 40*scale, y + 10*scale), (x + 48*scale, y + 32*scale), (x + 70*scale, y + 40*scale), 
                (x + 48*scale, y + 48*scale), (x + 40*scale, y + 70*scale), (x + 32*scale, y + 48*scale), 
                (x + 10*scale, y + 40*scale), (x + 32*scale, y + 32*scale)
            ], fill=accent_color)
        elif theme_type == "tamilnadu":
            draw.line([(x + 10*scale, y + 70*scale), (x + 70*scale, y + 70*scale)], fill=accent_color, width=w3)
            draw.line([(x + 20*scale, y + 70*scale), (x + 25*scale, y + 25*scale)], fill=accent_color, width=w3)
            draw.line([(x + 60*scale, y + 70*scale), (x + 55*scale, y + 25*scale)], fill=accent_color, width=w3)
            draw.line([(x + 23*scale, y + 55*scale), (x + 57*scale, y + 55*scale)], fill=accent_color, width=w2)
            draw.line([(x + 24*scale, y + 40*scale), (x + 56*scale, y + 40*scale)], fill=accent_color, width=w2)
            draw.line([(x + 25*scale, y + 25*scale), (x + 55*scale, y + 25*scale)], fill=accent_color, width=w3)
            draw.polygon([(x + 30*scale, y + 25*scale), (x + 40*scale, y + 10*scale), (x + 50*scale, y + 25*scale)], fill=accent_color)
        else:
            draw.regular_polygon(((x + 40*scale, y + 40*scale), int(25 * scale)), n_sides=4, rotation=45, fill=accent_color)

    def draw_highlighted_text(self, draw, text, font, start_x, start_y, max_width, theme, scale=2.0):
        """Parses braces {} and renders words inline, dynamically coloring highlighted terms.
        
        Handles precise word-by-word rendering and auto-wrapping.
        """
        # Tokenize by checking curly braces
        tokens = []
        pattern = re.compile(r'\{([^{}]+)\}|([^{}]+)')
        for match in pattern.finditer(text):
            highlighted, normal = match.groups()
            if highlighted:
                # Add each word in the highlighted block as highlighted
                for w in highlighted.split():
                    tokens.append((w, True))
            elif normal:
                # Add normal words
                for w in normal.split():
                    tokens.append((w, False))

        current_x = start_x
        current_y = start_y
        
        # Measure space width
        try:
            space_bbox = draw.textbbox((0, 0), " ", font=font)
            space_width = space_bbox[2] - space_bbox[0]
        except Exception:
            space_width = draw.textlength(" ", font=font)
            
        line_height = font.size + int(15 * scale)  # Cohesive spacing between rows
        
        for word, highlight in tokens:
            color = theme["accent"] if highlight else (255, 255, 255, 255)
            
            # Measure word
            try:
                w_bbox = draw.textbbox((0, 0), word, font=font)
                w_width = w_bbox[2] - w_bbox[0]
            except Exception:
                w_width = draw.textlength(word, font=font)
                
            # Wrap word if it exceeds panel boundaries
            if current_x + w_width > max_width:
                current_x = start_x
                current_y += line_height
                
            draw.text((current_x, current_y), word, font=font, fill=color)
            current_x += w_width + space_width

    def _download_stock_photo(self, query: str) -> str:
        """Query Pexels or Pixabay APIs to fetch the best context-relevant photo."""
        if not query:
            return None
            
        import hashlib
        q_hash = hashlib.md5(query.strip().lower().encode('utf-8')).hexdigest()
        temp_dir = settings.TEMP_DIR
        os.makedirs(temp_dir, exist_ok=True)
        photo_path = os.path.join(temp_dir, f"stock_{q_hash}.jpg")
        
        # Check cache
        if os.path.exists(photo_path) and os.path.getsize(photo_path) > 0:
            logger.info(f"Using cached stock photo for query: '{query}'")
            return photo_path
            
        query_encoded = requests.utils.quote(query)
        
        # 1. Attempt Pexels Search API
        if settings.PEXELS_API_KEY:
            try:
                headers = {"Authorization": settings.PEXELS_API_KEY}
                url = f"https://api.pexels.com/v1/search?query={query_encoded}&per_page=1"
                resp = requests.get(url, headers=headers, timeout=10)
                if resp.status_code == 200:
                    data = resp.json()
                    photos = data.get("photos", [])
                    if photos:
                        img_url = photos[0].get("src", {}).get("large") or photos[0].get("src", {}).get("original")
                        if img_url:
                            logger.info(f"Downloading Pexels context image: {img_url}")
                            img_resp = requests.get(img_url, timeout=15)
                            if img_resp.status_code == 200:
                                with open(photo_path, "wb") as f:
                                    f.write(img_resp.content)
                                return photo_path
            except Exception as pe:
                logger.warning(f"Pexels image search failed: {pe}")
                
        # 2. Attempt Pixabay Fallback Search API
        if settings.PIXABAY_API_KEY:
            try:
                url = f"https://pixabay.com/api/?key={settings.PIXABAY_API_KEY}&q={query_encoded}&image_type=photo&per_page=3"
                resp = requests.get(url, timeout=10)
                if resp.status_code == 200:
                    data = resp.json()
                    hits = data.get("hits", [])
                    if hits:
                        img_url = hits[0].get("largeImageURL") or hits[0].get("webformatURL")
                        if img_url:
                            logger.info(f"Downloading Pixabay context image: {img_url}")
                            img_resp = requests.get(img_url, timeout=15)
                            if img_resp.status_code == 200:
                                with open(photo_path, "wb") as f:
                                    f.write(img_resp.content)
                                return photo_path
            except Exception as pbe:
                logger.warning(f"Pixabay image search failed: {pbe}")
                
        return None

    def generate_carousel(self, news_data: dict, job_id: int) -> list:
        """Generates premium 4K quality vertical highlighted infographic cards with downloaded stock photos.
        
        Args:
            news_data: Dict with keys 'category', 'region', 'brand_involved', 'news_title', 'news_summary', 'visual_query', 'slides', 'hashtags'
            job_id: The job ID
        Returns:
            list[str]: File paths to generated PNG slides
        """
        scale = 2.0  # Double resolution scaling for 4K crisp high fidelity rendering
        width, height = int(1080 * scale), int(1350 * scale)
        brand = news_data.get("brand_involved", "None")
        category = news_data.get("category", "General")
        region = news_data.get("region", "Global")
        visual_query = news_data.get("visual_query", "")
        
        # Load theme palette
        theme = self._get_theme(brand, category)
        
        generated_paths = []
        slides_data = news_data.get("slides", [])
        
        # 1. GENERATE SLIDE 1 (High-Impact Cover Card with Context Photo)
        img1 = Image.new("RGBA", (width, height), theme["bg"])
        draw1 = ImageDraw.Draw(img1)
        
        # Load Typography (scaled font sizes)
        font_badge = self._load_font(int(18 * scale))
        font_headline = self._load_font(int(52 * scale))  # Massive high-impact 104px bold font
        font_footer = self._load_font(int(16 * scale))
        
        # Category/Region Badge at top left
        badge_text = f"⚡ {str(category).upper()}  •  📍 {str(region).upper()}"
        draw1.rounded_rectangle(
            [int(50 * scale), int(40 * scale), int(450 * scale), int(80 * scale)],
            radius=int(8 * scale),
            fill=(theme["accent"][0], theme["accent"][1], theme["accent"][2], 40),
            outline=theme["accent"],
            width=int(1 * scale)
        )
        draw1.text(
            (int(70 * scale), int(50 * scale)),
            badge_text,
            font=font_badge,
            fill=theme["accent"]
        )
        
        # Draw Brand Logo
        self._draw_logo(draw1, width - int(130 * scale), int(20 * scale), theme["logo_type"], theme["accent"], scale=scale)
        
        # Draw COVER Headline (large mixed color wrapped text)
        headline = news_data.get("news_title", "Breaking Update")
        self.draw_highlighted_text(
            draw=draw1,
            text=headline,
            font=font_headline,
            start_x=int(50 * scale),
            start_y=int(120 * scale),
            max_width=int(1030 * scale),
            theme=theme,
            scale=scale
        )
        
        # Context Photo Section (bottom panel)
        photo_path = self._download_stock_photo(visual_query)
        photo_loaded = False
        
        if photo_path and os.path.exists(photo_path):
            try:
                stock_img = Image.open(photo_path).convert("RGBA")
                # Scale targets to 4K resolution (2160 x 1620)
                target_w, target_h = int(1080 * scale), int(810 * scale)
                w_pct = target_w / float(stock_img.size[0])
                h_pct = target_h / float(stock_img.size[1])
                photo_scale = max(w_pct, h_pct)
                
                resized_size = (int(stock_img.size[0] * photo_scale) + 1, int(stock_img.size[1] * photo_scale) + 1)
                stock_img = stock_img.resize(resized_size, Image.Resampling.LANCZOS)
                
                left = (stock_img.size[0] - target_w) / 2
                top = (stock_img.size[1] - target_h) / 2
                cropped_img = stock_img.crop((left, top, left + target_w, top + target_h))
                
                # Paste cropped stock photo onto bottom panel of Cover Card
                img1.paste(cropped_img, (0, int(540 * scale)), cropped_img)
                photo_loaded = True
            except Exception as e:
                logger.error(f"Failed to paste downloaded stock photo: {e}")
                
        if not photo_loaded:
            # Fallback graphic background (Sleek abstract gradient cards block)
            fallback_gradient = Image.new("RGBA", (width, int(810 * scale)))
            fb_draw = ImageDraw.Draw(fallback_gradient)
            accent = theme["accent"]
            for y_fb in range(int(810 * scale)):
                ratio = y_fb / float(810 * scale)
                r = int(theme["bg"][0] + (accent[0] - theme["bg"][0]) * 0.15 * ratio)
                g = int(theme["bg"][1] + (accent[1] - theme["bg"][1]) * 0.15 * ratio)
                b = int(theme["bg"][2] + (accent[2] - theme["bg"][2]) * 0.15 * ratio)
                fb_draw.line([(0, y_fb), (width, y_fb)], fill=(r, g, b, 255))
            img1.paste(fallback_gradient, (0, int(540 * scale)))
            
        # Draw smooth overlay alpha blending gradient at boundary (y = 1080 to 1280)
        bg_col = theme["bg"]
        blend_length = int(100 * scale)
        for g_i in range(blend_length):
            alpha = int(255 * (1.0 - (g_i / float(blend_length))))
            draw1.line([(0, int(540 * scale) + g_i), (width, int(540 * scale) + g_i)], fill=(bg_col[0], bg_col[1], bg_col[2], alpha))
            
        # Draw Cover pagination
        total_slides = len(slides_data) + 1
        footer_y = height - int(50 * scale)
        if total_slides > 1:
            pagination_text = f"SWIPE FOR HIGHLIGHTS  👉  [ 1 / {total_slides} ]"
        else:
            pagination_text = f"📍 {str(region).upper()}  •  [ 1 / 1 ]"
        draw1.text((int(50 * scale), footer_y), pagination_text, font=font_footer, fill=(255, 255, 255, 220))
        
        # Save Cover Slide
        path_cover = os.path.join(settings.OUTPUT_DIR, f"{job_id}_slide_01.png")
        img1.save(path_cover, "PNG")
        generated_paths.append(path_cover)
        
        # 2. GENERATE REMAINING SLIDES (Editorial detail cards styled EXACTLY like Slide 1)
        for idx, slide in enumerate(slides_data):
            slide_num = idx + 2
            
            img_slide = Image.new("RGBA", (width, height), theme["bg"])
            draw_slide = ImageDraw.Draw(img_slide)
            
            # Badge
            badge_text = f"⚡ {str(category).upper()}  •  📍 {str(region).upper()}"
            draw_slide.rounded_rectangle(
                [int(50 * scale), int(40 * scale), int(450 * scale), int(80 * scale)],
                radius=int(8 * scale),
                fill=(theme["accent"][0], theme["accent"][1], theme["accent"][2], 40),
                outline=theme["accent"],
                width=int(1 * scale)
            )
            draw_slide.text(
                (int(70 * scale), int(50 * scale)),
                badge_text,
                font=font_badge,
                fill=theme["accent"]
            )
            
            # Logo
            self._draw_logo(draw_slide, width - int(130 * scale), int(20 * scale), theme["logo_type"], theme["accent"], scale=scale)
            
            # Headline (with braces highlights)
            slide_headline = slide.get("slide_headline") or slide.get("slide_title") or "Highlight Detail"
            self.draw_highlighted_text(
                draw=draw_slide,
                text=slide_headline,
                font=font_headline,
                start_x=int(50 * scale),
                start_y=int(120 * scale),
                max_width=int(1030 * scale),
                theme=theme,
                scale=scale
            )
            
            # Context Photo section
            slide_visual_query = slide.get("visual_query") or visual_query
            photo_path = self._download_stock_photo(slide_visual_query)
            photo_loaded = False
            
            if photo_path and os.path.exists(photo_path):
                try:
                    stock_img = Image.open(photo_path).convert("RGBA")
                    target_w, target_h = int(1080 * scale), int(810 * scale)
                    w_pct = target_w / float(stock_img.size[0])
                    h_pct = target_h / float(stock_img.size[1])
                    photo_scale = max(w_pct, h_pct)
                    
                    resized_size = (int(stock_img.size[0] * photo_scale) + 1, int(stock_img.size[1] * photo_scale) + 1)
                    stock_img = stock_img.resize(resized_size, Image.Resampling.LANCZOS)
                    
                    left = (stock_img.size[0] - target_w) / 2
                    top = (stock_img.size[1] - target_h) / 2
                    cropped_img = stock_img.crop((left, top, left + target_w, top + target_h))
                    
                    img_slide.paste(cropped_img, (0, int(540 * scale)), cropped_img)
                    photo_loaded = True
                except Exception as e:
                    logger.error(f"Failed to paste downloaded stock photo on slide {slide_num}: {e}")
                    
            if not photo_loaded:
                # Fallback gradient
                fallback_gradient = Image.new("RGBA", (width, int(810 * scale)))
                fb_draw = ImageDraw.Draw(fallback_gradient)
                accent = theme["accent"]
                for y_fb in range(int(810 * scale)):
                    ratio = y_fb / float(810 * scale)
                    r = int(theme["bg"][0] + (accent[0] - theme["bg"][0]) * 0.15 * ratio)
                    g = int(theme["bg"][1] + (accent[1] - theme["bg"][1]) * 0.15 * ratio)
                    b = int(theme["bg"][2] + (accent[2] - theme["bg"][2]) * 0.15 * ratio)
                    fb_draw.line([(0, y_fb), (width, y_fb)], fill=(r, g, b, 255))
                img_slide.paste(fallback_gradient, (0, int(540 * scale)))
                
            # Smooth overlay alpha blending
            for g_i in range(blend_length):
                alpha = int(255 * (1.0 - (g_i / float(blend_length))))
                draw_slide.line([(0, int(540 * scale) + g_i), (width, int(540 * scale) + g_i)], fill=(bg_col[0], bg_col[1], bg_col[2], alpha))
                
            # Pagination footer
            pagination_text = f"📍 {str(region).upper()}  •  [ {slide_num} / {total_slides} ]"
            
            if slide_num == total_slides:
                pagination_text = f"🎉 FINISHED  •  [ {slide_num} / {total_slides} ]"
                
            draw_slide.text((int(50 * scale), footer_y), pagination_text, font=font_footer, fill=(255, 255, 255, 220))
            
            # Save slide
            path_slide = os.path.join(settings.OUTPUT_DIR, f"{job_id}_slide_0{slide_num}.png")
            img_slide.save(path_slide, "PNG")
            generated_paths.append(path_slide)
            
        logger.info(f"Successfully generated {len(generated_paths)} high-impact carousel cards.")
        return generated_paths

if __name__ == "__main__":
    # Command line layout verification
    import sys
    sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
    from dotenv import load_dotenv
    load_dotenv()
    
    engine = ImageMinimalEngine()
    test_ipl = {
        "category": "Sports",
        "region": "Ahmedabad",
        "brand_involved": "BCCI",
        "news_title": "{90,014} was the {attendance} in Ahmedabad for the {2026 IPL final} between {GT} and {RCB}!",
        "news_summary": "Fans packed the stadium to witness a historic clash between GT and RCB in the grand finale of the 2026 IPL cricket championship.",
        "visual_query": "cricket stadium audience",
        "slides": [
            {
                "slide_title": "Grand Match Crowd",
                "points": [
                    "Ahmedabad stadium recorded near-capacity attendance with massive fan engagement.",
                    "Both GT and RCB supporters created an electric atmosphere throughout the final."
                ]
            }
        ],
        "hashtags": ["#ipl2026", "#rcb", "#gt", "#cricketnews"]
    }
    
    p = engine.generate_carousel(test_ipl, 777)
    print(f"Generated high impact test slides: {p}")
