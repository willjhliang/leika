"""Drive content that Python renders from Leika's playback bar; base install only."""

import time

import leika

with leika.Server() as server:
    playback = server.gui.add_playback(duration=10, fps=30, loop=True)
    position = server.gui.add_text("Position", "0.00 s", editable=False)
    # Python owns the clock: advance it from the render loop and render the
    # time it returns, here as text, in an application as a plot or a pose.
    previous = time.monotonic()
    try:
        while True:
            now = time.monotonic()
            position.value = f"{playback.advance(now - previous):.2f} s"
            previous = now
            time.sleep(1 / 30)
    except KeyboardInterrupt:
        pass
