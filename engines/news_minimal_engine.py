import asyncio
import logging
import json
import re
from google import genai
from google.genai import types
from core.config import settings

logger = logging.getLogger(__name__)

class NewsMinimalEngine:
    def __init__(self):
        # Support multiple keys separated by comma
        self.api_keys = [k.strip() for k in settings.GEMINI_API_KEY.split(",") if k.strip()]
        self.current_key_index = 0
        self.client = genai.Client(
            api_key=self.api_keys[0],
            http_options={'api_version': 'v1beta'}
        )
        # Default fast capabilities model
        self.model_name = 'gemini-2.5-flash'
        logger.info(f"Initialized NewsMinimalEngine with {len(self.api_keys)} keys. Model: {self.model_name}")

    def _rotate_key(self):
        """Switch to the next available API key in case of rate limits."""
        if len(self.api_keys) > 1:
            self.current_key_index = (self.current_key_index + 1) % len(self.api_keys)
            new_key = self.api_keys[self.current_key_index]
            self.client = genai.Client(
                api_key=new_key,
                http_options={'api_version': 'v1beta'}
            )
            logger.info(f"🔄 Rotated to Gemini API Key #{self.current_key_index + 1}")
            return True
        return False

    async def _generate_content(self, prompt, max_retries=3):
        """Query Gemini API with retries, key rotation, and fallbacks."""
        models_to_try = [
            'gemini-2.5-flash',
            'gemini-2.0-flash',
            'gemini-2.5-flash-preview-05-20',
            'gemini-2.0-flash-lite',
            'gemini-2.5-pro'
        ]
        
        for model in models_to_try:
            for attempt in range(max_retries):
                try:
                    response = await asyncio.wait_for(
                        asyncio.to_thread(
                            self.client.models.generate_content,
                            model=model,
                            contents=prompt,
                            config=types.GenerateContentConfig(
                                temperature=0.7,
                                tools=[types.Tool(google_search=types.GoogleSearch())]
                            )
                        ),
                        timeout=60
                    )
                    logger.info(f"Gemini API success with model {model} on attempt {attempt+1}")
                    return response.text
                except asyncio.TimeoutError:
                    logger.warning(f"Timeout on model {model} on attempt {attempt+1}. Retrying...")
                    continue
                except Exception as e:
                    error_str = str(e).lower()
                    if "429" in error_str or "quota" in error_str or "exhausted" in error_str:
                        logger.warning(f"Rate limit hit for {model} with current key.")
                        if self._rotate_key():
                            continue 
                        else:
                            break 
                    
                    wait_time = (2 ** attempt) * 3
                    logger.warning(f"Gemini API error with {model}. Retrying in {wait_time}s...")
                    await asyncio.sleep(wait_time)

        logger.error("All Gemini API models and keys failed.")
        return None

    async def generate_full_content(self, existing_topics=None, custom_topic=None):
        """Query the web for breaking global/regional news or a specific custom topic.
        
        Generates structured carousel slides dynamically.
        """
        history_text = "\n".join([f"- {t}" for t in (existing_topics or [])])
        
        # If no custom topic, rotate search categories to keep content diverse
        default_prompt_focus = (
            "Select one highly important, major breaking news headline from either:\n"
            "a) Tamil Nadu breaking news (major district-level headlines like Chennai, Coimbatore, Madurai, Trichy, Salem: focus on policy, infrastructure, education, or civilization, NOT ordinary crimes or minor news).\n"
            "b) Global Technology/AI breaking news (promotions like Perplexity Pro with Airtel, ChatGPT releases, major tech launches).\n"
            "c) High-profile sports (like cricket championship details, BCCI updates) or educational policy changes."
        )
        
        topic_instruction = (
            default_prompt_focus
            if not custom_topic else
            f"Focus strictly on researching this custom topic/instruction: '{custom_topic}'."
        )
        
        prompt = (
            f"Role: Professional News Editor & Minimalist Editorial Content Creator.\n"
            f"Goal: Research the web for breaking news and construct an informative multi-slide carousel.\n\n"
            f"🔴 PREVIOUS HEADLINES BLACKLIST (DO NOT REPEAT OR DUPLICATE THESE STORIES):\n"
            f"{history_text or 'None'}\n\n"
            f"INSTRUCTIONS:\n"
            f"1. TOPIC RESEARCH: {topic_instruction}\n"
            f"2. CATEGORY: Classify into 'Technology', 'Sports', 'Education', 'Civilization', or 'Tamil Nadu News'.\n"
            f"3. REGION: State the region/district (e.g. 'Global', 'Chennai', 'Salem', 'India').\n"
            f"4. BRAND INVOLVED: Identify if a specific major brand is the key actor (e.g., 'Airtel', 'Perplexity', 'Apple', 'BCCI', 'Government'). If none, return 'None'.\n"
            f"5. NEWS TITLE: Generate a highly premium, benefit-driven headline (max 12 words) for the cover card. "
            f"CRITICAL: Wrap the 3-5 most important high-impact keywords (such as numbers, names of brands, entities, events, actions) in curly braces `{{}}` so the drawing engine can highlight them in vibrant colors (e.g. `{{90,014}} was the {{attendance}} in Ahmedabad for the {{2026 IPL final}} between {{GT}} and {{RCB}}!`, `{{Get 1 Year}} of {{Perplexity Pro}} free via {{Airtel}}`).\n"
            f"6. NEWS SUMMARY: Generate a high-impact, clean 1-2 sentence summary (max 30 words).\n"
            f"7. CAROUSEL SLIDES: By default, generate ONLY 1 slide (the Cover Card itself) for standard news stories. Return an empty array `[]` for \"slides\" if the news story is standard and fits entirely on the cover page.\n"
            f"   - ONLY if the breaking news story is exceptionally complex, highly detailed, major, or lengthy, should you split it into multiple slides (adding 1 or 2 extra slides to the \"slides\" array, making it 2 or 3 slides total).\n"
            f"   - Each extra slide has:\n"
            f"     * \"slide_title\": a short section header (max 4 words).\n"
            f"     * \"slide_headline\": a massive, high-impact editorial sentence/statement (max 12 words) that covers the slide's detail. You MUST wrap the 2-4 most important keywords in curly braces `{{}}` for custom word-by-word highlights just like the main headline!\n"
            f"     * \"visual_query\": a unique 2-3 word English visual keyword query to fetch a context-relevant stock photo specifically for the bottom panel of this slide (e.g. 'court gavel', 'happy classroom students', 'network tower').\n"
            f"8. SEO HASHTAGS: Provide 4-6 highly relevant hashtags.\n"
            f"9. VISUAL QUERY: Provide a highly specific, 2-3 word English visual keyword query (`visual_query`) to search stock photo libraries for a high-resolution contextual photo for the bottom panel of the Cover Card (e.g., 'cricket match stadium', 'metro rail construction', 'telecom tower', 'classroom learning').\n\n"
            f"OUTPUT FORMAT (JSON ONLY - Return strictly valid JSON, no markdown backticks, no wrapping text):\n"
            f"{{\n"
            f"  \"category\": \"...\",\n"
            f"  \"region\": \"...\",\n"
            f"  \"brand_involved\": \"...\",\n"
            f"  \"news_title\": \"...\",\n"
            f"  \"news_summary\": \"...\",\n"
            f"  \"visual_query\": \"...\",\n"
            f"  \"slides\": [\n"
            f"    {{\n"
            f"      \"slide_title\": \"...\",\n"
            f"      \"slide_headline\": \"...\",\n"
            f"      \"visual_query\": \"...\"\n"
            f"    }}\n"
            f"  ],\n"
            f"  \"hashtags\": [\"...\", \"...\", \"...\"]\n"
            f"}}"
        )

        response_text = await self._generate_content(prompt)
        if not response_text:
            return None
            
        try:
            # Extract JSON from potential markdown tags
            text = re.search(r'\{.*\}', response_text, re.DOTALL).group()
            data = json.loads(text)
            
            # Enforce validation checks
            required_keys = ["category", "region", "brand_involved", "news_title", "news_summary", "visual_query", "slides", "hashtags"]
            if not all(k in data for k in required_keys):
                raise ValueError("Missing required keys in news JSON output")
            if not isinstance(data.get("slides"), list):
                raise ValueError("Carousel slides must be a list")
                
            return data
        except Exception as e:
            logger.error(f"Failed to parse news minimal JSON: {e}")
            logger.info(f"Raw Response: {response_text}")
            return None


if __name__ == "__main__":
    # Command line run test
    import asyncio
    from dotenv import load_dotenv
    load_dotenv()
    
    async def test():
        logging.basicConfig(level=logging.INFO)
        engine = NewsMinimalEngine()
        
        # Test standard polling
        print("Testing dynamic polling...")
        res = await engine.generate_full_content()
        print(json.dumps(res, indent=2))
        
        # Test custom brand polling
        print("\nTesting Airtel + Perplexity custom topic...")
        res_custom = await engine.generate_full_content(custom_topic="Perplexity pro free offered by Airtel")
        print(json.dumps(res_custom, indent=2))

    asyncio.run(test())
