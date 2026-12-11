```{include} ../README.md
:parser: myst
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
