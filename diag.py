import os
import time

from google import genai
from google.genai import types

client = genai.Client(api_key=os.environ["GEMINI_API_KEY"], http_options=types.HttpOptions(timeout=60_000, retry_options=types.HttpRetryOptions(attempts=1)))
schema = {"type": "array", "items": {"type": "object", "properties": {"id": {"type": "integer"}, "score": {"type": "integer"}}, "required": ["id", "score"]}}
for model in ["gemini-3.5-flash-lite", "gemini-3.5-flash", "gemini-3.8-flash", "gemini-3.7-flash", "gemini-3.6-flash"]:
    t0 = time.time()
    try:
        r = client.models.generate_content(
            model=model,
            contents='Score item id 1 from 0 to 100 for a CS graduate: "junior python developer". Return JSON.',
            config=types.GenerateContentConfig(temperature=0.2, response_mime_type="application/json", response_json_schema=schema),
        )
        print(model, "OK", f"{time.time()-t0:.1f}s", (r.text or "")[:80])
    except Exception as e:
        print(model, "FAIL", f"{time.time()-t0:.1f}s", type(e).__name__, str(e)[:300])
    time.sleep(2)
