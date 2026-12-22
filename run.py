import os

import uvicorn

if __name__ == "__main__":
    uvicorn.run("gold.api:app", host=os.getenv("GOLD_HOST", "127.0.0.1"),
                port=int(os.getenv("PORT", "8000")), access_log=False)
