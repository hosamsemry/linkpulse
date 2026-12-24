from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.templating import Jinja2Templates

from app.config import Settings

router = APIRouter(include_in_schema=False)
BASE_DIR = Path(__file__).resolve().parent.parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
LOGO_SVG_PATH = BASE_DIR / "static" / "logo.svg"


@router.get("/", response_class=HTMLResponse)
async def index(request: Request) -> HTMLResponse:
    settings: Settings = request.app.state.settings
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "app_name": settings.app_name,
            "app_version": settings.app_version,
            "app_env": settings.app_env,
        },
    )


@router.get("/favicon.svg")
@router.get("/logo.svg")
async def brand_logo() -> FileResponse:
    return FileResponse(
        path=LOGO_SVG_PATH,
        media_type="image/svg+xml",
        headers={"Cache-Control": "public, max-age=86400"},
    )
