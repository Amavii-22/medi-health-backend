import os
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

client = OpenAI(api_key=os.getenv('OPENAI_API_KEY'))

print("🤖 Testing OpenAI connection...")

try:
    response = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[
            {"role": "user", "content": "Say 'API working!' in one sentence."}
        ],
        max_tokens=50
    )
    print(f"✅ SUCCESS!")
    print(f"   Response: {response.choices[0].message.content}")
    print(f"   Tokens used: {response.usage.total_tokens}")
except Exception as e:
    print(f"❌ FAILED: {e}")
    print(f"   Check your API key in .env file")