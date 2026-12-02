import os
import dotenv
import httpx
from dotenv import load_dotenv

load_dotenv()
api_key = os.getenv("NVIDIA_NIM_API_KEY")
response = httpx.post(
    "https://integrate.api.nvidia.com/v1/chat/completions",
    headers={
        "Authorization": f"Bearer {os.environ['NVIDIA_NIM_API_KEY']}",
        "Content-Type": "application/json",
    },
    json={
        "model": "mistralai/mistral-large-4-1t-a52b",
        "messages": [
            {"role": "user", "content": "Hello"}
        ],
        "max_tokens": 100,
    },
    timeout=60,
)

print("Status:", response.status_code)

for key, value in response.headers.items():
    print(f"{key}: {value}")
    if any(x in key.lower() for x in ("limit", "retry", "quota")):
        print(f"{key}: {value}")