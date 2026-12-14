% The README's <picture> picks its screenshot by the system's scheme; here it
% follows the site's theme switch.
```{include} ../README.md
:parser: myst
:end-before: <picture>
```

<img class="only-light" src="_static/showcase-light.png" alt="Leika's showcase: a 3D scene of a robot hand turning a cube, its three camera clips and the control panel">
<img class="only-dark" src="_static/showcase-dark.png" alt="Leika's showcase: a 3D scene of a robot hand turning a cube, its three camera clips and the control panel">

```{include} ../README.md
:parser: myst
:start-after: </picture>
```

% The root owns both toctrees, so no page is referenced twice.
```{toctree}
:maxdepth: 2
:caption: Guides
:hidden:

Home <self>
panes
gallery
remote-access
architecture
development
changelog
```

```{toctree}
:maxdepth: 1
:caption: Reference
:hidden:

Overview <api/index>
api/server
api/pages
api/panes
api/gui
api/gui_handles
api/icons
```
