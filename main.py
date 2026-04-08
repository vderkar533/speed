import csv
import os
import threading
import time
from collections import deque
from datetime import datetime

import cv2
import numpy as np
import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from ultralytics import YOLO

os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = (
    "rtsp_transport;tcp|"
    "fflags;nobuffer|"
    "flags;low_delay|"
    "max_delay;0|"
    "probesize;32|"
    "analyzeduration;0"
)

cv2.setNumThreads(1)

MODEL_PATH = "best0.pt"
#MODEL_PATH = "high_mast_model_vehicle_detection.pt"
#MODEL_PATH = "yolov8s.pt"
VIDEO_PATH = "rtsp://vivek:Qwert%2312@172.16.13.23:554/stream1"

CONF = 0.4
IOU = 0.5
SPEED_LIMIT_KMH = 15.0
SMOOTHING_WINDOW = 5
JPEG_QUALITY = 80
SNAPSHOT_JPEG_QUALITY = 95
SNAPSHOT_PADDING_PX = 40
RTSP_RESTART_DELAY_SEC = 2.0
RTSP_READ_TIMEOUT_SEC = 10.0

ROI_POINTS = [
    (868, 715),
    (1063, 715),
    (813, 411),
    (735, 413),
]

ROI_WIDTH_M = 8.7
ROI_HEIGHT_M = 86.6

WARP_W = 600
WARP_H = int(WARP_W * ROI_HEIGHT_M / ROI_WIDTH_M)
PIXELS_PER_METER = WARP_W / ROI_WIDTH_M

SNAPSHOT_LINE_Y1 = int(WARP_H * 0.30)
SNAPSHOT_LINE_Y2 = int(WARP_H * 0.70)

LOG_DIR = "logs"
SNAPSHOT_DIR = os.path.join(LOG_DIR, "snapshots")
LOG_CSV_PATH = os.path.join(LOG_DIR, "speed_violations.csv")

os.makedirs(SNAPSHOT_DIR, exist_ok=True)

if not os.path.exists(LOG_CSV_PATH):
    with open(LOG_CSV_PATH, "w", newline="", encoding="utf-8") as csv_file:
        writer = csv.writer(csv_file)
        writer.writerow(["track_id", "speed_kmh", "timestamp", "snapshot_path"])

src = np.array(ROI_POINTS, dtype=np.float32)
dst = np.array(
    [
        [0, 0],
        [WARP_W, 0],
        [WARP_W, WARP_H],
        [0, WARP_H],
    ],
    dtype=np.float32,
)
warp_matrix = cv2.getPerspectiveTransform(src, dst)

app = FastAPI(title="Speed System API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

state_lock = threading.Lock()
latest_frame_jpeg = None
_detection_thread_started = False
latest_live_data = {
    "status": "starting",
    "timestamp": None,
    "speed_limit_kmh": SPEED_LIMIT_KMH,
    "active_tracks": [],
    "active_count": 0,
    "violating_count": 0,
    "last_violation": None,
}


def point_inside_roi(point, roi):
    return cv2.pointPolygonTest(np.array(roi), point, False) >= 0


def point_to_warp(point):
    pt = np.array([[[point[0], point[1]]]], dtype=np.float32)
    warp_pt = cv2.perspectiveTransform(pt, warp_matrix)[0][0]
    return int(warp_pt[0]), int(warp_pt[1])


def point_between_snapshot_lines(warp_y):
    low = min(SNAPSHOT_LINE_Y1, SNAPSHOT_LINE_Y2)
    high = max(SNAPSHOT_LINE_Y1, SNAPSHOT_LINE_Y2)
    return low <= warp_y <= high


def normalize_snapshot_path(snapshot_path):
    normalized = snapshot_path.replace("\\", "/")
    prefix = f"{LOG_DIR}/snapshots/"
    if normalized.startswith(prefix):
        return f"/snapshots/{normalized[len(prefix):]}"
    return None


def draw_snapshot_lines(warped_frame):
    line_color = (0, 255, 255)
    cv2.line(warped_frame, (0, SNAPSHOT_LINE_Y1), (WARP_W, SNAPSHOT_LINE_Y1), line_color, 2)
    cv2.line(warped_frame, (0, SNAPSHOT_LINE_Y2), (WARP_W, SNAPSHOT_LINE_Y2), line_color, 2)
    cv2.putText(
        warped_frame,
        "Capture Zone",
        (10, min(SNAPSHOT_LINE_Y1, SNAPSHOT_LINE_Y2) - 10),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.7,
        line_color,
        2,
    )


def save_violation(track_id, speed_kmh, frame, box):
    x1, y1, x2, y2 = box
    h, w = frame.shape[:2]
    x1 = max(0, x1 - SNAPSHOT_PADDING_PX)
    y1 = max(0, y1 - SNAPSHOT_PADDING_PX)
    x2 = min(w, x2 + SNAPSHOT_PADDING_PX)
    y2 = min(h, y2 + SNAPSHOT_PADDING_PX)

    vehicle_crop = frame[y1:y2, x1:x2]
    if vehicle_crop.size == 0:
        return None

    timestamp = datetime.now()
    timestamp_text = timestamp.strftime("%Y-%m-%d %H:%M:%S")
    filename = f"id_{track_id}_{timestamp.strftime('%Y%m%d_%H%M%S')}.jpg"
    snapshot_path = os.path.join(SNAPSHOT_DIR, filename)
    cv2.imwrite(
        snapshot_path,
        vehicle_crop,
        [int(cv2.IMWRITE_JPEG_QUALITY), SNAPSHOT_JPEG_QUALITY],
    )

    with open(LOG_CSV_PATH, "a", newline="", encoding="utf-8") as csv_file:
        writer = csv.writer(csv_file)
        writer.writerow([track_id, f"{speed_kmh:.2f}", timestamp_text, snapshot_path])

    violation = {
        "track_id": track_id,
        "speed_kmh": round(float(speed_kmh), 2),
        "timestamp": timestamp_text,
        "snapshot_path": snapshot_path,
        "snapshot_url": normalize_snapshot_path(snapshot_path),
    }

    with state_lock:
        latest_live_data["last_violation"] = violation

    return snapshot_path


def read_violations():
    violations = []
    if not os.path.exists(LOG_CSV_PATH):
        return violations

    with open(LOG_CSV_PATH, "r", newline="", encoding="utf-8") as csv_file:
        reader = csv.DictReader(csv_file)
        for row in reader:
            snapshot_path = row.get("snapshot_path", "")
            violations.append(
                {
                    "track_id": int(row["track_id"]),
                    "speed_kmh": float(row["speed_kmh"]),
                    "timestamp": row["timestamp"],
                    "snapshot_path": snapshot_path,
                    "snapshot_url": normalize_snapshot_path(snapshot_path),
                }
            )

    violations.sort(key=lambda item: item["timestamp"], reverse=True)
    return violations


def encode_frame(frame):
    ok, buffer = cv2.imencode(
        ".jpg",
        frame,
        [int(cv2.IMWRITE_JPEG_QUALITY), JPEG_QUALITY],
    )
    return buffer.tobytes() if ok else None


def update_live_state(frame_jpeg, active_tracks, status):
    with state_lock:
        global latest_frame_jpeg
        latest_frame_jpeg = frame_jpeg
        latest_live_data["status"] = status
        latest_live_data["timestamp"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        latest_live_data["active_tracks"] = active_tracks
        latest_live_data["active_count"] = len(active_tracks)
        latest_live_data["violating_count"] = sum(
            1 for track in active_tracks if track["is_violating"]
        )


def open_video_capture():
    cap = cv2.VideoCapture(VIDEO_PATH, cv2.CAP_FFMPEG)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    return cap


def detection_loop():
    model = YOLO(MODEL_PATH)
    tracks = {}
    cap = None
    last_frame_time = 0.0

    while True:
        try:
            if cap is None or not cap.isOpened():
                if cap is not None:
                    cap.release()
                update_live_state(None, [], "reconnecting")
                cap = open_video_capture()
                if not cap.isOpened():
                    update_live_state(None, [], "camera_error")
                    time.sleep(RTSP_RESTART_DELAY_SEC)
                    continue
                last_frame_time = time.time()

            for _ in range(2):
                cap.grab()

            ret, frame = cap.read()
            if not ret:
                update_live_state(None, [], "reconnecting")
                if time.time() - last_frame_time >= RTSP_READ_TIMEOUT_SEC:
                    cap.release()
                    cap = None
                    tracks.clear()
                    time.sleep(RTSP_RESTART_DELAY_SEC)
                else:
                    time.sleep(0.1)
                continue

            now = time.time()
            last_frame_time = now
            results = model.track(
                frame,
                conf=CONF,
                iou=IOU,
                persist=True,
                tracker="bytetrack.yaml",
                verbose=False,
            )

            cv2.polylines(frame, [np.array(ROI_POINTS)], True, (255, 0, 0), 2)
            warped = cv2.warpPerspective(frame, warp_matrix, (WARP_W, WARP_H))
            draw_snapshot_lines(warped)

            active_tracks = []

            for result in results:
                if result.boxes is None or result.boxes.id is None:
                    continue

                for box, track_id in zip(result.boxes.xyxy, result.boxes.id):
                    x1, y1, x2, y2 = map(int, box)
                    tid = int(track_id)

                    cx = int((x1 + x2) / 2)
                    cy = int(y2)
                    cam_point = (cx, cy)
                    inside = point_inside_roi(cam_point, ROI_POINTS)

                    wx, wy = point_to_warp(cam_point)
                    warp_point = (wx, wy)
                    in_snapshot_zone = inside and point_between_snapshot_lines(wy)

                    if tid not in tracks:
                        tracks[tid] = {
                            "inside": False,
                            "last_point": None,
                            "last_time": None,
                            "speed_kmh": 0.0,
                            "speed_history": deque(maxlen=SMOOTHING_WINDOW),
                            "violation_logged": False,
                            "snapshot_taken": False,
                            "snapshot_path": None,
                        }

                    track = tracks[tid]

                    if inside and not track["inside"]:
                        track["inside"] = True
                        track["last_point"] = warp_point
                        track["last_time"] = now
                        track["speed_history"].clear()
                        track["speed_kmh"] = 0.0
                        track["violation_logged"] = False
                        track["snapshot_taken"] = False
                        track["snapshot_path"] = None
                    elif inside and track["inside"]:
                        px, py = track["last_point"]
                        dt = now - track["last_time"]

                        if dt > 0:
                            pixel_dist = np.hypot(wx - px, wy - py)
                            meters = pixel_dist / PIXELS_PER_METER
                            speed_kmh = (meters / dt) * 3.6
                            track["speed_history"].append(speed_kmh)
                            track["speed_kmh"] = float(np.mean(track["speed_history"]))

                        track["last_point"] = warp_point
                        track["last_time"] = now
                    elif not inside and track["inside"]:
                        track["inside"] = False

                    is_violating = inside and track["speed_kmh"] > SPEED_LIMIT_KMH

                    if in_snapshot_zone and not track["snapshot_taken"]:
                        track["snapshot_taken"] = True

                    if is_violating and in_snapshot_zone and not track["violation_logged"]:
                        track["snapshot_path"] = save_violation(
                            tid, track["speed_kmh"], frame, (x1, y1, x2, y2)
                        )
                        track["violation_logged"] = track["snapshot_path"] is not None

                    color = (
                        (0, 0, 255)
                        if is_violating
                        else ((0, 255, 0) if inside else (0, 180, 255))
                    )
                    cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
                    cv2.circle(frame, cam_point, 4, (0, 0, 255), -1)

                    if 0 <= wx < WARP_W and 0 <= wy < WARP_H:
                        warp_color = (0, 0, 255) if is_violating else (0, 255, 0)
                        cv2.circle(warped, (wx, wy), 4, warp_color, -1)

                    if inside:
                        active_tracks.append(
                            {
                                "track_id": tid,
                                "speed_kmh": round(track["speed_kmh"], 2),
                                "is_violating": is_violating,
                                "in_snapshot_zone": in_snapshot_zone,
                                "snapshot_url": normalize_snapshot_path(track["snapshot_path"])
                                if track["snapshot_path"]
                                else None,
                            }
                        )

            frame_jpeg = encode_frame(frame)
            update_live_state(frame_jpeg, active_tracks, "running")
        except Exception:
            update_live_state(None, [], "error")
            if cap is not None:
                cap.release()
                cap = None
            tracks.clear()
            time.sleep(RTSP_RESTART_DELAY_SEC)


def generate_mjpeg():
    while True:
        with state_lock:
            frame_jpeg = latest_frame_jpeg

        if frame_jpeg is None:
            time.sleep(0.1)
            continue

        yield (
            b"--frame\r\n"
            b"Content-Type: image/jpeg\r\n\r\n" + frame_jpeg + b"\r\n"
        )
        time.sleep(0.03)


@app.get("/api/violations")
def api_violations():
    violations = read_violations()
    return JSONResponse(
        {
            "count": len(violations),
            "violations": violations,
        }
    )


@app.get("/api/live")
def api_live():
    with state_lock:
        return JSONResponse(latest_live_data.copy())


@app.get("/video_feed")
def video_feed():
    return StreamingResponse(
        generate_mjpeg(),
        media_type="multipart/x-mixed-replace; boundary=frame",
    )


@app.get("/snapshots/{filename:path}")
def snapshots(filename: str):
    snapshot_path = os.path.join(SNAPSHOT_DIR, filename)
    if not os.path.isfile(snapshot_path):
        raise HTTPException(status_code=404, detail="Snapshot not found")
    return FileResponse(snapshot_path)


@app.get("/assets/{filename:path}")
def assets(filename: str):
    asset_path = os.path.join(".", filename)
    if not os.path.isfile(asset_path):
        raise HTTPException(status_code=404, detail="Asset not found")
    return FileResponse(asset_path)


def start_detection_thread():
    global _detection_thread_started
    if _detection_thread_started:
        return
    detection_thread = threading.Thread(target=detection_loop, daemon=True)
    detection_thread.start()
    _detection_thread_started = True


@app.on_event("startup")
def on_startup():
    start_detection_thread()


if __name__ == "__main__":
    start_detection_thread()
    uvicorn.run(app, host="0.0.0.0", port=8000)
