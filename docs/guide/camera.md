# Camera (Beta)

With **Camera** on (Settings → Beta, or `--camera`), OpenSkydive can look through your webcam when that helps:

- "What am I holding up?"
- "Read the code on this card and type it in."
- "Is the plant by the window looking dry?"

The agent asks for a picture with `{"a":"camera"}`. The pill says *Looking through the camera*, and the picture goes
to the model next to the screen at its next look. The camera opens only when the agent asks for a picture, and closes
again about 20 seconds later, so its light isn't on all the time. Pictures are never saved.

**Which camera** (Settings → Beta) picks the device: leave it empty for the first camera, or type `1`, `2` … for
another. From the terminal: `--camera-device 1`. A video file works too, which is handy for testing:
`--camera-device card.mp4`.

Camera mode needs OpenCV. It's included in the downloaded app; from source, install it with
`pip install "openskydive[camera]"`.
