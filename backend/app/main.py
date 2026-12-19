from fastapi import FastAPI

app = FastAPI(
    title="Orthyn Engine",
    version="0.1.0",
    description="Local-first Architecture Intelligence Platform",
)


@app.get("/health")
def health_check() -> dict[str, str]:
    return {"status": "ok", "service": "orthyn-engine", "version": "0.1.0"}
