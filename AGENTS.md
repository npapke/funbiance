# AGENTS.md

Guidance for coding agents working in the `funbiance` repository.

## Project Overview

Funbiance samples colors from the primary monitor.  It drives Philips Hue
entertainment lights and non-primary monitors in real time.
It is a Linux desktop application built with
PySide6/Qt (Widgets + QML), uses the XDG Desktop Portal and PipeWire/GStreamer
for screen capture, and streams colors to a Hue bridge over DTLS via
`hue-entertainment-pykit`.

Target platform: Linux desktop with XDG Desktop Portal support (developed and
tested on KDE Plasma Wayland). A display server/GUI session is required for
normal operation.

## Environment and Dependencies

- Python 3.x; the project is normally run in the `py312` conda environment.
  `run.sh` invokes `conda run -n py312 python -m funbiance`.
- Dependencies are listed in `requirements.txt` and installed via `setup.py`
  (the requirements file is parsed directly by `setup.py`).
- Key runtime dependencies: `PySide6`, `PySide6_Addons`, `hue-entertainment-pykit`,
  `python-mbedtls`, `PyGObject` + GStreamer, `dbus-python`, `opencv-python`,
  `numpy`, `scikit-learn`, `rgbxy`, `requests`.
- System dependencies for screen capture: XDG Desktop Portal, PipeWire,
  GStreamer (with `pipewiresrc`, `appsink`, etc.), Qt Wayland/X11.
- `hue-entertainment-pykit==0.9.5` is installed as the `hue_entertainment_pykit`
  package in site-packages, not vendored in this repo. It requires Python
  `>=3.10,<3.13`, `requests>=2.32.5`, and `zeroconf>=0.148.0`.

## Running

Normal run (opens Qt config window and ambiance windows; requires user
interaction in the GUI):

```bash
./run.sh
# or directly:
conda run -n py312 python -m funbiance
# or:
/home/npapke/.conda/envs/py312/bin/python -m funbiance
```

The app logs to both stdout and `funbiance.log` in the repo root.

Note for coding agents: the GUI requires user input to start capture (portal
source selection) and cannot be fully exercised headlessly. Before launching the
interactive app, check whether a GUI session is available (`DISPLAY`,
`WAYLAND_DISPLAY`). Do not assume a background launch succeeded just because the
process started.

### Configuration

Runtime settings are stored in:

```text
~/.local/share/Funbiance/funbiance.json
```

Relevant fields: `hue_bridge_address`, `hue_bridge_username`,
`hue_bridge_clientkey`, `hue_entertainment_area` (index into the bridge's
entertainment configuration list), `hue_min_brightness`,
`hue_max_brightness`, `hue_saturation`, `blur_factor`, `brightness`.

Hue bridge enrollment and entertainment-area selection by name are not
implemented yet; enrollment must be done manually (see
`doc/streaming_experiment.ipynb`). The entertainment area is selected by list
index via `ConfigValues.hue_entertainment_area`.

## Architecture / Key Files

- `funbiance/__main__.py`: entry point; sets up logging (`SpamFilter` hides
  per-color Hue library log spam), creates `QApplication`, `ConfigValues`,
  `ConfigWindow`, and `Ambiance`; wires start/stop signals.
- `funbiance/ambiance.py`: orchestrates capture and output. `on_start` creates
  `CapturePipeline`; `on_capture_active` creates one `AmbianceWindow` per
  non-primary screen and `AmbianceHue`; connects color and frame signals to them.
- `funbiance/capture_pipeline.py`: XDG portal DBus handshake (CreateSession,
  SelectSources, Start, OpenPipeWireRemote) and GStreamer launch string; emits
  `color_sample(int,int,int)`, `frame_sample(QPixmap)`, and `pipeline_active`.
- `funbiance/ambiance_hue.py`: Hue bridge HTTP setup, entertainment configuration
  fetch, `Streaming` start/stop, RGB→XYB conversion, brightness/saturation
  scaling, and DTLS cipher override. Also contains RGB↔HSV helpers using OpenCV.
- `funbiance/ambiance_window.py`: `QOpenGLWindow` rendering captured frames
  full-screen on a given screen with a debug clock.
- `funbiance/config_values.py`: Qt `QObject` properties with signals, JSON
  persistence, validation/range checks.
- `funbiance/config_window.py` + `funbiance/config_window.qml`: QML config UI
  exposing `ConfigValues` to QML.
- `doc/capture_pipeline.md`: sequence/flow diagrams for the capture pipeline.
- `doc/*.ipynb`: experiments for bridge enrollment/streaming and color
  clustering/neural-net work. Treat notebooks as experimental; they can contain
  outdated approaches.

### Data Flow

`CapturePipeline` receives frames from PipeWire via GStreamer → computes mean
RGB and color sample → emits Qt signals → `AmbianceHue.set_color` converts to
Hue XYB and pushes per-channel input to `Streaming` (DTLS to bridge), while
`AmbianceWindow` displays the blurred/downscaled frame.

## DTLS / Hue Bridge Notes

Hue bridge DTLS uses PSK authentication: PSK identity is the Hue application ID
(from `/auth/v1` response header `hue-application-id`) and PSK key is the
`clientkey` hex decoded into bytes; port is UDP 2100.

Important quirk: older `hue-entertainment-pykit` releases (e.g. 0.9.2)
hardcoded only `TLS-PSK-WITH-AES-256-GCM-SHA384`, which newer Hue bridge
firmware rejects with a fatal alert (mbedtls error `0x7780`). Version 0.9.5
already offers both supported suites:

```python
["TLS-PSK-WITH-AES-128-GCM-SHA256", "TLS-PSK-WITH-AES-256-GCM-SHA384"]
```

Keep AES-128 first for current bridge firmware and AES-256 for older bridges.
The app relies on the library's default cipher list and no longer overrides
`streaming._dtls_service._ciphers`.

The bridge only listens on UDP 2100 after the entertainment
configuration `action: start` PUT has been sent; a handshake attempted before
that can fail with `ConnectionRefusedError`.

If debugging DTLS directly: avoid leaving the entertainment area active; send
`{"action": "stop"}` to
`/clip/v2/resource/entertainment_configuration/<id>` when finished. HTTPS
certificates on the bridge are self-signed; `urllib3` warnings are disabled in
`make_bridge_params`.

## Tests

There is a test directory (`funbiance/tests/`) but it is currently stale/not
wired up cleanly:

- `funbiance/tests/config_values_tests.py` imports `config_values` as a
  top-level module and references removed fields such as `num_windows`; the
  file name does not match pytest's default `test_*.py` pattern.
- `funbiance/tests/conftest.py` adds `../src`, which does not exist in this
  layout.
- `funbiance/tests/.env` and `pyrightconfig.json` are present.

Do not treat the existing tests as a reliable green check. If adding tests,
prefer proper package imports (`from funbiance.config_values import ConfigValues`),
mock filesystem paths safely, avoid requiring a Hue bridge or GUI, and verify
with `conda run -n py312 pytest ...` from the repo root. Config validation logic
in `ConfigValues` is a good candidate for headless tests.

## Coding Conventions

- Follow existing style: PySide6 imports, module-level `logger = logging.getLogger(__name__)`,
  Qt signals/slots for cross-component updates, relative imports within the
  package.
- Keep Qt UI work on the main thread; long-running/streaming work currently runs
  in library threads or callbacks.
- Preserve existing user-facing behavior and config JSON compatibility; new
  config fields should use `data.get(...)` defaults in `ConfigValues.load`.
- Generated/runtime artifacts such as `funbiance.log`, `__pycache__/`, and
  `doc/data` are gitignored; do not commit them.
- Be careful with changes to `requirements.txt`: `setup.py` uses it verbatim as
  install requirements, and it currently contains a VCS `-e git+ssh...` line.
