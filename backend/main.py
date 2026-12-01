from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.coach_service import CoachService
from backend.config import settings
from backend.minimap_capture import auto_fit_minimap_region, list_monitors
from backend.models import AskCoachRequest, CalloutMessage, MarkSpellRequest, PublicConfig, RuntimeConfigPatch

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)

coach_service = CoachService(settings)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    await coach_service.start()
    yield
    await coach_service.stop()


app = FastAPI(
    title="RiftComms — Real-time AI LoL Macro Shotcaller",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
async def health() -> dict[str, object]:
    return {
        "status": "ok",
        "connected": coach_service.latest_snapshot.connected,
        "source": coach_service.settings.data_source,
        "ai_provider": f"gemini:{coach_service.settings.gemini_model}"
        if coach_service.shotcaller.is_live_ai_enabled
        else "offline-macro-engine",
    }


@app.get("/api/state")
async def get_state():
    return coach_service.latest_snapshot


@app.get("/api/config", response_model=PublicConfig)
async def get_config():
    return coach_service.get_public_config()


@app.get("/api/models")
async def list_models() -> list[dict[str, str]]:
    return await coach_service.shotcaller.list_models()


@app.get("/api/monitors")
async def get_monitors() -> list[dict[str, object]]:
    return list_monitors()


@app.post("/api/minimap/auto-fit")
async def auto_fit_minimap() -> dict[str, object]:
    result = auto_fit_minimap_region(
        coach_service.settings.league_install_path,
        coach_service.settings.minimap_monitor_index,
    )
    await coach_service.update_config(
        RuntimeConfigPatch(
            minimap_region_left=float(result["minimap_region_left"]),
            minimap_region_top=float(result["minimap_region_top"]),
            minimap_region_right=float(result["minimap_region_right"]),
            minimap_region_bottom=float(result["minimap_region_bottom"]),
        )
    )
    return result


@app.post("/api/test-ai")
async def test_ai_connection() -> dict[str, object]:
    return await coach_service.shotcaller.test_connection()


@app.patch("/api/config", response_model=PublicConfig)
async def patch_config(patch: RuntimeConfigPatch):
    return await coach_service.update_config(patch)


@app.get("/api/callouts", response_model=list[CalloutMessage])
async def get_callouts():
    return list(coach_service.callouts)


@app.post("/api/ask", response_model=CalloutMessage)
async def ask_coach(req: AskCoachRequest):
    return await coach_service.ask_coach(req.question)


@app.post("/api/macro-check", response_model=CalloutMessage)
async def manual_macro_check():
    result = await coach_service.trigger_manual_check()
    if result is None:
        raise HTTPException(status_code=400, detail="No active match or simulator running.")
    return result


@app.post("/api/spells/mark")
async def mark_spell(req: MarkSpellRequest):
    result = await coach_service.mark_enemy_spell(req.champion, req.spell)
    if result is None:
        raise HTTPException(status_code=400, detail="No active match or unknown champion.")
    return result


@app.get("/api/lcu-status")
async def lcu_status() -> dict[str, object]:
    return {"status": coach_service.lcu.status, "prep": coach_service.prep.model_dump()}


@app.post("/api/simulator/reset")
async def reset_simulator(start_time: float = 245.0):
    await coach_service.reset_simulator(start_time=start_time)
    return {"ok": True, "start_time": start_time}


@app.post("/api/simulator/jump")
async def jump_simulator(game_time: float):
    await coach_service.jump_simulator(game_time=game_time)
    return {"ok": True, "game_time": game_time}


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await coach_service.register_socket(ws)
    try:
        while True:
            msg = await ws.receive_json()
            if msg.get("type") == "ask" and msg.get("question"):
                await coach_service.ask_coach(str(msg["question"]))
            elif msg.get("type") == "macro_check":
                await coach_service.trigger_manual_check()
    except WebSocketDisconnect:
        coach_service.unregister_socket(ws)
    except Exception:
        coach_service.unregister_socket(ws)


# Serve compiled frontend if present
FRONTEND_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"
if FRONTEND_DIST.exists():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    async def serve_spa(full_path: str):
        candidate = FRONTEND_DIST / full_path
        if full_path and candidate.is_file():
            return FileResponse(str(candidate))
        return FileResponse(str(FRONTEND_DIST / "index.html"))


def run() -> None:
    uvicorn.run(
        "backend.main:app",
        host=settings.host,
        port=settings.port,
        reload=False,
    )


if __name__ == "__main__":
    run()
