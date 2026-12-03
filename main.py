"""
Numi ICP Engine - entry point.

Run with:
  uvicorn main:app --reload
"""

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from src.api.routes import router

app = FastAPI(
    title="Numi Synthetic ICP Engine",
    description=(
        "Multidimensional persona simulation engine. "
        "Given marketing copy and an ICP profile, returns a Probability of Action (PoA) "
        "score with per-dimension breakdown and actionable feedback."
    ),
    version="0.4.0",
)

app.include_router(router)
app.mount("/static", StaticFiles(directory="static"), name="static")

@app.get("/", include_in_schema=False)
def ui():
    return FileResponse("static/index.html")

@app.get("/icp-research", include_in_schema=False)
def icp_research():
    return FileResponse("static/icp.html")


@app.get("/icp-setup", include_in_schema=False)
def icp_setup():
    return FileResponse("static/icp-setup.html")

@app.get("/campaign", include_in_schema=False)
def campaign():
    return FileResponse("static/campaign.html")

@app.get("/calibration", include_in_schema=False)
def calibration_dashboard():
    return FileResponse("static/secondary/calibration.html")

@app.get("/pitch", include_in_schema=False)
def pitch():
    return FileResponse("static/pitch.html")

@app.get("/funnel", include_in_schema=False)
def funnel():
    return FileResponse("static/secondary/funnel.html")

@app.get("/library", include_in_schema=False)
def library():
    return FileResponse("static/secondary/library.html")

@app.get("/portfolio", include_in_schema=False)
def portfolio():
    return FileResponse("static/secondary/portfolio.html")

@app.get("/digest", include_in_schema=False)
def digest():
    return FileResponse("static/secondary/digest.html")

@app.get("/experiments", include_in_schema=False)
def experiments():
    return FileResponse("static/secondary/experiments.html")

@app.get("/integrations", include_in_schema=False)
def integrations():
    return FileResponse("static/secondary/integrations.html")

@app.get("/plan", include_in_schema=False)
def content_plan():
    return FileResponse("static/secondary/plan.html")
