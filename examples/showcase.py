"""Replay a recorded robot hand turning a cube to a run of goal orientations.

The episode comes from Isaac Lab's ``Isaac-Repose-Cube-Allegro-Direct-v0``
task: an Allegro hand, driven by a trained policy, reaches 22 goals in 10 s.
``assets/allegro`` holds its three camera clips, rendered from the recorded
poses at four times the recording's 384 px, and the cameras' poses, every
link's recorded pose per frame, and the hand's link meshes and the textured
cube from Isaac Sim 5.0's assets. The 3D scene poses those meshes frame by
frame and follows the clips' playback; nothing is simulated. Viser's scene is
one for every browser, so with several open it follows whichever reported its
playback last.

Install the optional dependencies, with Viser 1.1 or newer, and run from the
repository root::

    python -m pip install -e ".[examples]"
    python examples/showcase.py
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import trimesh
import viser
from PIL import Image
from trimesh.visual import TextureVisuals
from trimesh.visual.material import PBRMaterial

import leika

ASSETS = Path(__file__).resolve().parent / "assets" / "allegro"
FPS = 30
FINGERS = ("index", "middle", "ring", "thumb")
GOAL_POSITION = (0.13, -0.03, 0.62)  # Where the goal cube floats, beside the hand.
VIEWS = {
    "Close": (0.14, -0.34, 0.66),
    "Front": (0.0, -0.5, 0.7),
    "Top": (0.0, -0.16, 0.85),
}
LOOK_AT = (0.0, -0.15, 0.53)
NOTES_MD = """\
# In-hand cube reorientation

The policy turns the cube on the palm until it matches the floating goal cube.
Each time it gets close enough, the task samples a new goal.

- The 3D scene is drawn from the recorded pose of every link. It follows
  the clips, so pause or step them to inspect a frame, and drag to orbit.
- **Axes** marks the cube's and the goal's orientations; fade the hand to see
  the cube through its fingers.
"""


@dataclass
class Episode:
    """One recorded episode: every link's pose per frame, and the task's goals."""

    body_names: list[str]
    body_pose: np.ndarray  # [frames, bodies, 7]: position, then wxyz.
    goal_wxyz: np.ndarray  # [frames, 4]
    joints: np.ndarray  # [frames, 16], ordered by level: index 0, middle 0, ...
    angle_to_goal: np.ndarray = field(init=False)

    def __post_init__(self) -> None:
        dot = np.abs(np.sum(self.track("object")[:, 3:] * self.goal_wxyz, axis=-1))
        self.angle_to_goal = np.degrees(2.0 * np.arccos(np.clip(dot, 0.0, 1.0)))

    @staticmethod
    def load() -> Episode:
        with np.load(ASSETS / "episode.npz") as data:
            return Episode(
                [str(name) for name in data["body_names"]],
                data["body_pose"],
                data["goal_quaternion"],
                data["joint_position"],
            )

    @property
    def frames(self) -> int:
        return len(self.body_pose)

    def track(self, body: str) -> np.ndarray:
        """A body's pose on every frame, [frames, 7]."""
        return self.body_pose[:, self.body_names.index(body)]


class HandScene:
    """The hand, the cube and its goal in a Viser scene, posed frame by frame.

    Each link of the hand is its visual mesh in the link's frame, so the
    recorded link poses place it exactly as in the simulator.
    """

    def __init__(self, server: viser.ViserServer, episode: Episode) -> None:
        self.server, self.episode = server, episode
        scene = server.scene
        with np.load(ASSETS / "models.npz") as models:
            vertices, faces = models["vertices"], models["faces"]
            vertex_start, face_start = models["vertex_start"], models["face_start"]
            self.links = {}
            for link, mesh, color in zip(
                models["links"], models["link_mesh"], models["link_color"]
            ):
                self.links[str(link)] = scene.add_mesh_simple(
                    f"/hand/{link}",
                    vertices[vertex_start[mesh] : vertex_start[mesh + 1]],
                    faces[face_start[mesh] : face_start[mesh + 1]],
                    color=color,
                )
            cube = trimesh.Trimesh(
                models["cube_vertices"],
                models["cube_faces"],
                visual=TextureVisuals(
                    uv=models["cube_uv"],
                    # Unlit by a tint or metal, so the faces keep their colors.
                    material=PBRMaterial(
                        baseColorTexture=Image.open(ASSETS / "cube.png"),
                        metallicFactor=0.0,
                        roughnessFactor=0.8,
                    ),
                ),
                process=False,
            )
        self.cube = scene.add_mesh_trimesh("/cube", cube)
        self.goal = scene.add_mesh_trimesh("/goal", cube, position=GOAL_POSITION)
        # Each cube's axes, as its children, so they turn with it.
        self.axes = [
            scene.add_frame(f"{node}/axes", axes_length=0.06, axes_radius=0.002, visible=False)
            for node in ("/cube", "/goal")
        ]

    def style(self, shading: str, opacity: float, fingertips: tuple[int, int, int]) -> None:
        """Draw the hand Smooth, Toon or Wireframe, at an opacity, with its
        fingertips, the fourth link of each finger, in a color."""
        with self.server.atomic():
            for link, handle in self.links.items():
                handle.material = "toon3" if shading == "Toon" else "standard"
                handle.wireframe = shading == "Wireframe"
                handle.opacity = None if opacity >= 1.0 else opacity  # None is opaque.
                if link.endswith("_link_3"):
                    handle.color = fingertips

    def show(self, frame: int, *, goal: bool) -> None:
        episode = self.episode
        with self.server.atomic():
            for link, handle in self.links.items():
                pose = episode.track(link)[frame]
                handle.position, handle.wxyz = pose[:3], pose[3:]
            cube = episode.track("object")[frame]
            self.cube.position, self.cube.wxyz = cube[:3], cube[3:]
            self.goal.wxyz = episode.goal_wxyz[frame]
            self.goal.visible = goal


def build(server: leika.Server, viser_server: viser.ViserServer) -> None:
    """Fill the workspace: the scene, the camera clips and the controls."""
    episode = Episode.load()
    with np.load(ASSETS / "cameras.npz") as data:
        rig = {name: data[name] for name in data.files}
    cameras = [str(name) for name in rig["camera_names"]]
    state = {"frame": 0}
    lock = threading.Lock()  # Timeline reports and control callbacks share the state.

    scene = HandScene(viser_server, episode)
    viser_server.scene.set_up_direction("+z")
    floor = viser_server.scene.add_grid(
        "/floor", width=0.5, height=0.5, cell_size=0.05, position=(0.0, -0.15, 0.35)
    )
    frusta = viser_server.scene.add_frame("/cameras", show_axes=False)
    for name, position, wxyz, fov in zip(
        cameras, rig["camera_position"], rig["camera_wxyz"], rig["camera_fov"]
    ):
        viser_server.scene.add_camera_frustum(
            f"/cameras/{name}",
            fov=float(fov),
            aspect=1.0,
            scale=0.05,
            thickness=0.002,
            color=(150, 150, 160),
            wxyz=wxyz,
            position=position,
        )

    @viser_server.on_client_connect
    def _(client: viser.ClientHandle) -> None:
        client.camera.position, client.camera.look_at = VIEWS["Close"], LOOK_AT

    # The scene, and the three cameras beneath it.
    server.panes.add_viser(viser_server, pane_id="scene", title="Hand and cube")
    camera_row = server.panes.add_row(relative_to="scene", placement="bottom")
    for name in cameras:
        camera_row.add_video(
            ASSETS / f"{name}.mp4",
            pane_id=name,
            title=name.replace("_", " "),
            sync_group="episode",
            fps=FPS,
        )

    gui = server.gui
    timeline = gui.add_video_controls(sync_group="episode")
    layers = gui.add_toggle(
        ("Goal", "Cameras", "Floor"),
        label="Show",
        multiple=True,
        initial_value=("Goal", "Cameras", "Floor"),
    )
    axes = gui.add_checkbox("Axes", False, hint="The cube's and the goal's orientations")
    view = gui.add_button(tuple(VIEWS), label="View")
    shading = gui.add_dropdown(
        "Shading", ("Smooth", "Toon", "Wireframe"), hint="How the hand is drawn"
    )
    opacity = gui.add_slider(
        "Hand opacity", 1.0, min=0.2, max=1.0, step=0.1, marks=((0.2, "20%"), (1.0, "100%"))
    )
    fingertips = gui.add_color("Fingertips", scene.links["index_link_3"].color)
    with gui.add_folder("Files", expand_by_default=False):
        gui.add_preview_button(
            "About this demo", NOTES_MD.encode(), filename="notes.md", icon=leika.Icon.BOOK_OPEN
        )

        def episode_csv(_: object) -> bytes:
            names = [f"{finger}_{level}" for level in range(4) for finger in FINGERS]
            rows = np.column_stack(
                [np.arange(episode.frames) / FPS, episode.angle_to_goal, episode.joints]
            )
            lines = [",".join(["seconds", "angle_to_goal_deg", *names])]
            lines += [",".join(f"{value:.4g}" for value in row) for row in rows]
            return "\n".join(lines).encode()

        gui.add_download_button(
            "Download episode CSV", episode_csv, filename="episode.csv", icon=leika.Icon.DOWNLOAD
        )

    def show(frame: int | None = None) -> None:
        with lock:
            frame = min(max(state["frame"] if frame is None else frame, 0), episode.frames - 1)
            state["frame"] = frame
            scene.show(frame, goal="Goal" in layers.value)

    @timeline.on_timeline
    def _(event: leika.VideoTimelineEvent) -> None:
        show(round(event.time * FPS))  # The browser's clips own the clock.

    @layers.on_update
    def _(_) -> None:
        frusta.visible = "Cameras" in layers.value
        floor.visible = "Floor" in layers.value
        show()

    @axes.on_update
    def _(_) -> None:
        for frame in scene.axes:
            frame.visible = axes.value

    @view.on_click
    def _(event: leika.GuiEvent[Any]) -> None:
        for client in viser_server.get_clients().values():
            client.camera.position, client.camera.look_at = VIEWS[event.target.value], LOOK_AT

    def restyle(_: object) -> None:
        scene.style(shading.value, opacity.value, fingertips.value)

    for control in (shading, opacity, fingertips):
        control.on_update(restyle)
    show(0)


def main() -> None:
    # Released Viser does not report the port it picks for port=0, so start at
    # a concrete one; Viser probes upward when it is taken.
    viser_server = viser.ViserServer(host="127.0.0.1", port=8081, verbose=False)
    try:
        with leika.Server(workspace_id="showcase-v3", label="Allegro Cube") as server:
            build(server, viser_server)
            print(f"Open {server.url}")
            server.sleep_forever()
    except KeyboardInterrupt:
        pass
    finally:
        viser_server.stop()


if __name__ == "__main__":
    main()
