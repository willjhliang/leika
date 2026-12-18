---
title: Icons
description: Lucide icon names for every icon argument, through leika.Icon.
---

Anywhere Leika takes an icon, it takes a [Lucide](https://lucide.dev/icons/)
name as an attribute of `leika.Icon`: the name uppercased, with hyphens as
underscores, so `arrow-down` is `leika.Icon.ARROW_DOWN`.

```python
server.gui.add_button("Capture", icon=leika.Icon.CAMERA)
```

Leika bundles the icons of `lucide-static` 1.26.0, so icons Lucide added later
are unavailable. `leika.Icon` converts any attribute name without checking it:
a misspelled or unavailable name fails only when used as an icon, with a
`ValueError` naming it.

::: leika.Icon

::: leika.IconName
