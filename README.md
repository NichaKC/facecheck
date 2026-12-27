# FaceCheck

A classroom attendance web app that uses face recognition. The teacher scans the whole room with one photo or a live camera. Students the camera can't recognise check themselves in from their phone with a selfie, their location and their seat.

Face recognition runs on the computer hosting the app, and photos are not sent to any outside service. The interface is in Thai.

> **Status: prototype.** It has only been tested with AI-generated faces and a synthetic classroom image. Read [Limitations](#limitations) before using it with real students.

## Features

**Teacher**
- Open a class session with a room location, a late cutoff and a seating grid
- Scan the room from an uploaded photo or a live camera
- Review uncertain matches side by side and correct any status by hand
- See a seat map that combines students' chosen seats with positions estimated from the photo
- Enrol students one at a time, or in bulk from files named `66010001_Full Name.jpg`
- Browse past sessions and export them to CSV

**Student**
- See whether they have been checked in
- Check in with location, seat and a front-facing selfie
- Send the check-in to the teacher when the automatic check fails
- See their attendance history

## Quick start (Windows)

You need Python 3.10 or newer, with the `py` launcher.

```bat
git clone https://github.com/NichaKC/facecheck.git
cd facecheck
start.bat
```

Open <http://localhost:8000>. The first run creates a virtual environment in `%USERPROFILE%\.facecheck-venv` and installs the dependencies. The models are included in the repository.

| Command | Use |
|---|---|
| `start.bat` | Demo on this computer only |
| `start-phone.bat` | Demo over HTTPS for phones on the same Wi-Fi |
| `start.bat --real` | Empty database, no demo controls, and you set the teacher password |
| `start.bat --real --phone` | The same, open to phones on the same Wi-Fi |

With `--real`, set the teacher password in a browser on the host computer.

Phone browsers need HTTPS for camera and location access. The app creates its own certificate, so phones show a warning the first time. Allow the app through Windows Firewall on private networks only.

<details>
<summary>Run without the batch files</summary>

```sh
python -m venv .venv
# Activate the environment, then:
pip install -r requirements.txt
python serve.py
```

The app has only been run on Windows.
</details>

## Add demo images

Face images are not included in this repository. Without them the demo starts with an empty student list, and you can enrol people yourself on the **นักศึกษา** (students) page.

To get the full sample class:

1. Find 12 front-facing portraits of different people that you have the right to use.
2. Save them as `demo/faces/01.jpg` to `demo/faces/12.jpg`. The first 11 become sample students, and number 12 is the stranger who isn't enrolled.
3. Run `start.bat` once to install the dependencies, then stop it.
4. Build the classroom image and selfies:

   ```bat
   "%USERPROFILE%\.facecheck-venv\Scripts\python.exe" demo\make_demo.py
   ```

5. If `data/demo` exists, delete it, then run `start.bat` again. This erases anything you added in demo mode.

Git ignores these images, so they won't be committed.

## Try the demo

These steps need the demo images. The teacher password works without them.

| Role | Sign-in |
|---|---|
| Teacher | Password `demo1234` |
| Student | ID `66010001` to `66010011`, PIN `1234` |

These public credentials exist only in demo mode. Don't store real student data there.

1. As the teacher, open a session. Any coordinates work, such as `13.7367, 100.5231`.
2. Choose **ใช้ภาพตัวอย่าง** (use sample image). With the original test images, eight students were recognised and two faces stayed unknown. Your results depend on your images. The two unknown faces were one person who isn't enrolled, and one student blurred on purpose.
3. As student `66010010`, the blurred one, try the simulated wrong location and wrong face. The check-in is refused.
4. Switch to the correct location and face, pick seat 3-3 and check in. The teacher's page updates by itself.

To reset the demo, stop the app and delete `data/demo`.

## How it works

1. [YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet) finds faces at several image scales.
2. [SFace](https://github.com/opencv/opencv_zoo/tree/main/models/face_recognition_sface) turns each face into an embedding, which is compared with the enrolled photos by cosine similarity. Adding a student needs no training.
3. In a room scan, each face is matched to at most one student. Clear matches are recorded, uncertain ones go to the teacher, and the rest are marked unknown.
4. A self check-in compares the selfie with that student's enrolled photos and checks the distance to the room.
5. If the room has been scanned, the selfie is also compared with the faces seen near the chosen seat. A selfie that passes helps the camera recognise that student for the rest of the session.

The backend is FastAPI with SQLite, and the frontend is plain HTML, CSS and JavaScript.

```text
app/      API, database and face recognition
static/   Teacher and student pages
models/   YuNet and SFace ONNX models
demo/     Script that builds the demo images from faces you supply
tests/    End-to-end test and recognition report
data/     Local database, photos and certificate (not committed)
```

## Tests

Both scripts need the [demo images](#add-demo-images), and some checks in the end-to-end test assume the original set. With the environment active:

```sh
pip install httpx
python tests/test_flow.py   # end-to-end test on a temporary database
python tests/evaluate.py    # similarity scores for the demo images
```

Matching thresholds are at the top of `app/face.py`.

## Limitations

- **Accuracy in a real classroom is unknown.** The demo images are altered copies of the enrolment photos, so the results are better than you should expect in practice. Test in your own room and tune the thresholds.
- **There is no liveness detection.** A printed photo or a photo on a screen may pass the selfie check.
- **Phone location can be faked.**
- **Seat checking covers left and right only.** The row is estimated from the height of the face in the photo.
- **There is one student list.** Sessions are not grouped by course.
- Live camera scanning, real GPS and physical phones have not been tested yet.

## Privacy

Face data is sensitive personal data under Thailand's PDPA and similar laws. Get explicit consent, offer another way to check in, and limit how long you keep the data. Deleting a student in the app removes their photos, face embeddings and attendance records.

The `data/` folder holds photos and attendance records, and is excluded from Git. The app does not encrypt it.

## Credits

- Face detection and recognition models: [OpenCV Zoo](https://github.com/opencv/opencv_zoo). See each model's page for its licence.
