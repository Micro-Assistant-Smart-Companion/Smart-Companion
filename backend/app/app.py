from pathlib import Path
import os
import time
import asyncio
from dotenv import load_dotenv
from pydantic import BaseModel
import json

load_dotenv(dotenv_path=Path(__file__).resolve().parent.parent / ".env")
 
from fastapi import FastAPI, UploadFile, File, Form, BackgroundTasks, Request
from fastapi.responses import StreamingResponse, Response
from fastapi.middleware.cors import CORSMiddleware
# pyrefly: ignore [missing-import]
from app.models import (
    TextInput,
    TaskRequest,
    TaskResponse,
    TranscribeResponse,
    DetectObjectsResponse,
    CaptionResponse,
    GuidanceResponse,
    CameraConfig, CameraStatusResponse,
    DocumentUploadResponse, DocumentQuestionRequest, DocumentAnswerResponse, NearbyRequest
)
# pyrefly: ignore [missing-import]
from app.llm import decompose_task
from visual.ip_camera import IPCameraStream
from speech_to_text.speech import transcribe_detect


# The heavy libraries (YOLO / torch for objects, the PDF reader, the vision helpers) used to be loaded while the
# server was starting, which is what made the loading screen last so long. They are now loaded the first time a
# feature needs them (and warmed up quietly in the background, see _warm_up below).
def detect_objects_summary(*a, **k):
    from visual.vision import detect_objects_summary as f
    return f(*a, **k)

def answer_about_image(*a, **k):
    from visual.caption import answer_about_image as f
    return f(*a, **k)

def get_guidance(*a, **k):
    from visual.guide import get_guidance as f
    return f(*a, **k)

def extract_pages(*a, **k):
    from visual.pdfqa import extract_pages as f
    return f(*a, **k)

def store_document(*a, **k):
    from visual.pdfqa import store_document as f
    return f(*a, **k)

def answer_question_about_document(*a, **k):
    from visual.pdfqa import answer_question_about_document as f
    return f(*a, **k)

def prefetch_pending_pages(*a, **k):
    from visual.pdfqa import prefetch_pending_pages as f
    return f(*a, **k)

from app.router import classify_intent, build_agent_system_note
from app.nearbydoc import find_nearby_healthcare, INDIA_HEALTH_HELPLINES
from app.doctor_directory import router as directory_router, init_db
from app.triage import check_emergency, check_crisis, EMERGENCY_TEXT, CRISIS_TEXT
from app.prescription import extract_prescription
from app.medical_report import extract_medical_report
from app.medicine_recognition import recognize_medicine_packaging
from app.resources import get_resources
from app.sync import router as sync_router
from app.accounts import router as accounts_router, init_accounts, alert_from_request

app = FastAPI(title="Smart Companion API")

# the page checks /camera/status every few seconds; keep those lines out of the console
import logging
class _HideCameraStatus(logging.Filter):
    def filter(self, record):
        return "/camera/status" not in record.getMessage()
logging.getLogger("uvicorn.access").addFilter(_HideCameraStatus())

init_db()
app.include_router(directory_router)
app.include_router(sync_router)
init_accounts()
app.include_router(accounts_router)

CAMERA_URL = os.getenv("CAMERA_URL", "")   # empty = no camera until the user sets one in the app
camera = IPCameraStream(CAMERA_URL)
camera.start()

@app.on_event("startup")
def _warm_up():
    """Load the slow things in the background, after the server already answers, so the first use is quick."""
    import threading
    def go():
        time.sleep(3)
        for name in ("visual.vision", "visual.pdfqa"):
            try:
                __import__(name)
            except Exception as e:
                print(f"[warm-up] {name} not loaded: {e}")
    threading.Thread(target=go, daemon=True).start()


@app.get("/health")
def health():
    return {"status": "OK"}

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  
    allow_methods=["*"],
    allow_headers=["*"],
)
 
@app.post("/decompose-task", response_model=TaskResponse)
def decompose(req: TaskRequest, request: Request, background_tasks: BackgroundTasks):
    lang = req.language if req.language in ("en", "hi", "bn") else "en"
    safe_goal = req.goal

    # Thoughts of suicide or self-harm: calm words and helplines, never sent to the AI. (The page checks first
    # as well; this is the safety net.) Looks ONLY at what the user just said.
    if check_crisis(req.goal):
        alert_from_request(request, "self_harm", background_tasks)
        return {
            "steps": [{"step": 1, "text": CRISIS_TEXT[lang]}],
            "is_final": True,
            "is_question": False,
            "is_emergency": False,
            "is_crisis": True,
        }

    # Emergency check looks ONLY at what the user just said, never at the Health Log text.
    if check_emergency(req.goal):
        alert_from_request(request, "emergency", background_tasks)
        return {
            "steps": [{"step": 1, "text": EMERGENCY_TEXT[lang]}],
            "is_final": True,
            "is_question": False,
            "is_emergency": True,
        }

    note = req.session_note
    if req.health_context.strip():
        note += (" The user's own notes follow, for background only. Never diagnose from them or "
                 "explain any medicine in them: " + req.health_context[:600])

    result = decompose_task(
        goal=safe_goal,
        reading_level=req.reading_level,
        max_steps=req.max_steps,
        tone=req.tone,
        completed_steps=req.completed_steps,
        history=[t.model_dump() for t in req.history],
        session_note=note,
        language=lang,
        followup=req.followup,
    )
    return result


@app.post("/transcribe", response_model=TranscribeResponse)
def transcribe(file: UploadFile = File(...), language: str = Form(default="en"), auto: str = Form(default="0"), vocab: str = Form(default="")):
    # plain "def": FastAPI runs it in a worker thread, so a slow Whisper call no longer freezes the rest of the app
    audio_bytes = file.file.read()
    # the language picked in the app is used as it is (send auto=1 to let Whisper detect it instead)
    return transcribe_detect(audio_bytes, filename=file.filename,
                             content_type=file.content_type, hint=language, auto=(auto == "1"), vocab=vocab)


class TTSInput(BaseModel):
    text: str
    lang: str = "en"


@app.post("/tts")
def tts(input: TTSInput):
    # fallback voice for devices with no Hindi/Bengali voice installed
    from app.tts import speak_mp3
    try:
        return Response(content=speak_mp3(input.text, input.lang), media_type="audio/mpeg")
    except Exception as e:
        print(f"[tts] failed: {e}")
        return Response(status_code=503, content="Voice not available")


# plain "def": these calls take 10-30 seconds, so FastAPI runs them in a worker thread and the rest of the app
# (health check, camera stream, voice) keeps answering while a document is being read
@app.post("/extract-prescription")
def extract_prescription_endpoint(file: UploadFile = File(...)):
    return extract_prescription(file.file.read())


@app.post("/extract-medical-report")
def extract_medical_report_endpoint(file: UploadFile = File(...)):
    return extract_medical_report(file.file.read())


@app.post("/recognize-medicine-photo")
def recognize_medicine_photo_endpoint(file: UploadFile = File(...)):
    return recognize_medicine_packaging(file.file.read())


@app.post("/detect-objects", response_model=DetectObjectsResponse)
def detect_objects(file: UploadFile = File(...)):
    image_bytes = file.file.read()
    summary = detect_objects_summary(image_bytes)
    return {"summary": summary}

@app.post("/caption-image", response_model=CaptionResponse)
def caption_image(file: UploadFile = File(...), question: str = Form(...), history: str = Form(default="[]")):
    image_bytes = file.file.read()
    safe_question = question
    try:
        history_list = json.loads(history)
    except (ValueError, TypeError):
        history_list = []
    return answer_about_image(image_bytes, safe_question, history_list)

@app.post("/guide-search", response_model=GuidanceResponse)
def guide_search(file: UploadFile = File(...), target: str = Form(...)):
    image_bytes = file.file.read()
    safe_target = target
    return get_guidance(image_bytes, safe_target)

# --- IP Camera Endpoints integrated with frontend settings ---

@app.post("/upload-document", response_model=DocumentUploadResponse)
def upload_document(background_tasks: BackgroundTasks, file: UploadFile = File(...)):
    file_bytes = file.file.read()
    page_texts, page_count = extract_pages(file_bytes)
    result = store_document(file.filename, file_bytes, page_texts)
    result["page_count"] = page_count

    if result["pages_pending_vision"] > 0:
        # Start reading scanned pages now, in the background, instead of
        # waiting for a question to trigger it - by the time the user
        # finishes typing, some or all pages may already be read.
        background_tasks.add_task(prefetch_pending_pages, result["document_id"])

    return result

@app.post("/ask-document", response_model=DocumentAnswerResponse)
def ask_document(req: DocumentQuestionRequest):
    safe_question = req.question
    return answer_question_about_document(req.document_id, safe_question)

@app.get("/camera/status", response_model=CameraStatusResponse)
def camera_status():
    return camera.get_status()

@app.post("/camera/set-url", response_model=CameraStatusResponse)
def camera_set_url(config: CameraConfig):
    camera.set_url(config.url)
    # Give the background thread a brief moment to attempt connection
    time.sleep(0.3)
    return camera.get_status()

@app.get("/camera/stream")
async def camera_stream():
    async def generate():
        try:
            while True:
                frame_bytes = camera.get_latest_jpeg()
                if frame_bytes:
                    yield (
                        b"--frame\r\n"
                        b"Content-Type: image/jpeg\r\n\r\n" + frame_bytes + b"\r\n"
                    )
                    await asyncio.sleep(0.04)  # ~25 FPS
                else:
                    await asyncio.sleep(0.2)  # Reduce CPU usage when camera is offline
        except (GeneratorExit, asyncio.CancelledError):
            pass

    return StreamingResponse(generate(), media_type="multipart/x-mixed-replace; boundary=frame")

@app.get("/camera/frame")
def camera_frame():
    frame_bytes = camera.get_latest_jpeg()
    if not frame_bytes:
        return Response(status_code=503, content="Camera frame not available")
    return Response(
        content=frame_bytes,
        media_type="image/jpeg",
        headers={"Cache-Control": "no-cache, no-store, must-revalidate", "Pragma": "no-cache"},
    )

@app.post("/camera/ask")
def ask_ip_camera(question: str = Form(...), history: str = Form(default="[]")):
    frame_bytes = camera.get_latest_jpeg()
    if not frame_bytes:
        return {"error": "Camera frame not available. Please check that your IP Webcam stream is active."}
 
    safe_question = question
    try:
        history_list = json.loads(history)
    except (ValueError, TypeError):
        history_list = []
    return answer_about_image(frame_bytes, safe_question, history_list)

@app.get("/camera/detect-objects", response_model=DetectObjectsResponse)
def detect_objects_ip_camera():
    frame_bytes = camera.get_latest_jpeg()
    if not frame_bytes:
        return {"summary": "Camera frame not available. Please check that your IP Webcam stream is active."}
    return {"summary": detect_objects_summary(frame_bytes)}

@app.post("/camera/guide-search", response_model=GuidanceResponse)
def guide_search_ip_camera(target: str = Form(...)):
    frame_bytes = camera.get_latest_jpeg()
    if not frame_bytes:
        return {"found": False, "guidance": "Camera frame not available. Check your IP stream."}
    safe_target = target
    return get_guidance(frame_bytes, safe_target)

@app.post("/classify-session")
def classify_session(input: TextInput):
    label = classify_intent(input.text)
    return {"label": label, "note": build_agent_system_note(label)}

@app.post("/nearby-healthcare")
def nearby_healthcare(req: NearbyRequest):
    results = find_nearby_healthcare(req.lat, req.lng)
    return {"results": results, "helplines": INDIA_HEALTH_HELPLINES}

@app.post("/resources")
def resources(input: TextInput):
    return get_resources(input.text)

# serves both the page and the backend. Set SITE_DIR to the folder that holds index.html. Keep this at the very end.
SITE_DIR = os.getenv("SITE_DIR")
if SITE_DIR and os.path.isdir(SITE_DIR):
    from fastapi.staticfiles import StaticFiles
    app.mount("/", StaticFiles(directory=SITE_DIR, html=True), name="site")