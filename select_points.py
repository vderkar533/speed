import cv2

# =========================
# CCTV RTSP SETTINGS
# =========================
CCTV_URL = "rtsp://vivek:Qwert%2312@172.16.13.23:554/stream1"
#CCTV_URL ="plant_vid_1.mp4"
DISPLAY_WIDTH = 1280
DISPLAY_HEIGHT = 720

points = []
scale_x = 1
scale_y = 1

def click_event(event, x, y, flags, param):
    global points
    if event == cv2.EVENT_LBUTTONDOWN and len(points) < 4:
        # Convert display coordinates back to original frame coordinates
        orig_x = int(x * scale_x)
        orig_y = int(y * scale_y)
        points.append((orig_x, orig_y))
        print(f"Point selected (original): {orig_x}, {orig_y}")

# =========================
# Open CCTV stream
# =========================
cap = cv2.VideoCapture(CCTV_URL, cv2.CAP_FFMPEG)
if not cap.isOpened():
    print("Error connecting to CCTV stream")
    exit()

ret, frame = cap.read()
if not ret:
    print("Error reading first frame")
    exit()

h, w = frame.shape[:2]
scale_x = w / DISPLAY_WIDTH
scale_y = h / DISPLAY_HEIGHT

frame_resized = cv2.resize(frame, (DISPLAY_WIDTH, DISPLAY_HEIGHT))

cv2.namedWindow("Select 4 Road Points", cv2.WINDOW_NORMAL)
cv2.resizeWindow("Select 4 Road Points", DISPLAY_WIDTH, DISPLAY_HEIGHT)
cv2.setMouseCallback("Select 4 Road Points", click_event)

print("Click in order: Bottom-Left, Bottom-Right, Top-Right, Top-Left")

while True:
    ret, frame = cap.read()
    if not ret:
        continue  # skip if frame lost

    display = cv2.resize(frame, (DISPLAY_WIDTH, DISPLAY_HEIGHT))

    # Draw selected points
    for p in points:
        x_disp = int(p[0] / scale_x)
        y_disp = int(p[1] / scale_y)
        cv2.circle(display, (x_disp, y_disp), 6, (0, 0, 255), -1)

    cv2.imshow("Select 4 Road Points", display)

    if cv2.waitKey(1) & 0xFF == ord('q') or len(points) == 4:
        break

cap.release()
cv2.destroyAllWindows()

print("\nFinal selected points for your speed code:")
print(points)
