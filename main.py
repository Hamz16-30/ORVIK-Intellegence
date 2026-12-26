"""Local Uvicorn entrypoint for ORVIK Intelligence."""

import uvicorn

if __name__ == "__main__":
    uvicorn.run("orvik.api.app:app", host="127.0.0.1", port=8000, reload=False)
