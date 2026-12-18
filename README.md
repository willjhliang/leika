<h1 align="center">
  <img
    src="https://raw.githubusercontent.com/willjhliang/leika/main/docs/_static/leika.svg"
    alt=""
    width="44"
    align="absmiddle"
  />
  leika
</h1>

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

Leika is a simple tool for building customizable views of your data. Our canvas
shows figures, images, videos, and 3D scenes in the browser, and works on both
local and remote systems. Other features include password-protected sharing,
notifications, and file previews.

## Quickstart

```bash
pip install leika
```

```python
import numpy as np
import leika

server = leika.Server()
x, y = np.meshgrid(np.linspace(0, 1, 320), np.linspace(0, 1, 240))
colors = np.stack([x, y, 1 - x], axis=-1)  # A 240x320 RGB gradient.
image = server.panes.add_image(colors, title="Gradient")
gain = server.gui.add_slider("Gain", 1.0, min=0.0, max=2.0, step=0.1)


@gain.on_update
def brighten(event):
    image.update(np.clip(colors * gain.value, 0, 1))


server.sleep_forever()
```

Run it, open the URL it prints and drag the slider: the image follows in
every browser that has the page open. The
[examples](https://github.com/willjhliang/leika/tree/main/examples) go
further, including the robot hand above.

## Learn more

[Pages and panes](https://willjhliang.github.io/leika/panes.html) covers what
each pane shows, how layouts and playback work, and how content changes.
[Controls](https://willjhliang.github.io/leika/gallery.html) shows every
control, and [Remote access](https://willjhliang.github.io/leika/remote-access.html)
explains how to reach a server on another machine. The
[API reference](https://willjhliang.github.io/leika/api/index.html) documents
every call, and the [changelog](https://willjhliang.github.io/leika/changelog.html)
lists each release's changes with migration notes. To work on Leika itself,
read [Architecture](https://willjhliang.github.io/leika/architecture.html) and
[Development](https://willjhliang.github.io/leika/development.html).

## For agents

Leika comes with a skill that teaches coding agents to build viewers with it.
Add it to Claude Code, Codex, Cursor and most other agents with:

```bash
npx skills add willjhliang/leika
```

Or save [SKILL.md](https://github.com/willjhliang/leika/blob/main/skills/leika/SKILL.md)
as leika/SKILL.md in your agent's skills folder. Every page of the
documentation is also plain Markdown at the same URL ending in .md.
[llms.txt](https://willjhliang.github.io/leika/llms.txt) lists every page
with a one-line summary, and
[llms-full.txt](https://willjhliang.github.io/leika/llms-full.txt) holds the
whole documentation in one file.

## Acknowledgments

Leika is inspired by [Viser](https://github.com/viser-project/viser)
(Apache-2.0) and built on its GUI surface and websocket transport. Thanks to
the Viser authors and contributors.
