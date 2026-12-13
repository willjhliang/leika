<h1 align="center">
  <img
    src="https://raw.githubusercontent.com/willjhliang/leika/main/docs/_static/leika.svg"
    alt=""
    width="44"
    align="absmiddle"
  />
  leika
</h1>

Leika is a lightweight canvas for interactive Python visualizations. A Python
program lays out pages of panes (NumPy images, Matplotlib and Plotly figures,
videos and Viser 3D scenes) beside a panel of controls, and every browser that
connects to it shows them live. Leika displays the visualizations you make; it
does not replace libraries such as Matplotlib or Plotly.

<picture>
  <source
    media="(prefers-color-scheme: dark)"
    srcset="https://raw.githubusercontent.com/willjhliang/leika/main/docs/_static/showcase-dark.png"
  />
  <img
    src="https://raw.githubusercontent.com/willjhliang/leika/main/docs/_static/showcase-light.png"
    alt="Leika's showcase: a 3D scene of a robot hand turning a cube, its three camera clips and the control panel"
  />
</picture>

## Quickstart

```bash
pip install leika              # Core functionality
pip install "leika[examples]"  # Example demo dependencies
```

```python
import time

import numpy as np
import leika

with leika.Server(workspace_id="quickstart", label="Leika quickstart") as server:
    image = server.panes.add_image(
        np.zeros((360, 640, 3), dtype=np.uint8),
        pane_id="camera",
        title="Live image",
        fit="fill",
    )
    gain = server.gui.add_slider("Gain", min=0.0, max=2.0, step=0.01, initial_value=1.0)

    phase = 0.0
    try:
        while True:
            x = np.linspace(0.0, 8.0, 640, dtype=np.float32)
            signal = 127.5 + 127.5 * np.sin(x + phase) * gain.value
            frame = np.broadcast_to(signal[None, :, None], (360, 640, 3))
            image.update(np.clip(frame, 0, 255).astype(np.uint8))
            phase += 0.08
            time.sleep(1 / 30)
    except KeyboardInterrupt:
        pass
```

Run the script and open the URL it prints, `http://localhost:8080` unless that
port is taken. For a server on another machine, forward the port
(`ssh -L 8080:localhost:8080 your_server`) and open the same URL.

Three more [examples](https://github.com/willjhliang/leika/tree/main/examples)
run the same way. `showcase.py` replays a recorded simulation of a robot hand
turning a cube, with a 3D scene and camera clips on one timeline, and needs
`leika[examples]` with Viser 1.1 or newer (`pip install "viser>=1.1"`).
`all_features.py` uses every pane type, control and feature, with a Stress page
of worst-case data, and needs the same. `custom_playback.py` uses a playback
bar to drive content that Python renders.

## Documentation

- [Pages and panes](https://willjhliang.github.io/leika/panes.html),
  [Controls](https://willjhliang.github.io/leika/gallery.html) and
  [Remote access](https://willjhliang.github.io/leika/remote-access.html)
  guides, and the [API reference](https://willjhliang.github.io/leika/api/index.html).
- [Architecture](https://willjhliang.github.io/leika/architecture.html) and
  [Development](https://willjhliang.github.io/leika/development.html), for
  contributors.
- [Changelog](https://github.com/willjhliang/leika/blob/main/CHANGELOG.md),
  with migration notes.

## Acknowledgments

Leika is inspired by [Viser](https://github.com/viser-project/viser)
(Apache-2.0) and built on its GUI surface and websocket transport. Thanks to
the Viser authors and contributors.
