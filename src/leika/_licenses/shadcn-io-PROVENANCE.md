# shadcn.io provenance

`src/leika/client/src/components/ui/status.tsx` came from the shadcn.io
component collection, which is a separate project from the shadcn/ui registry
that produced the rest of `components/ui/` (see `shadcn-ui-PROVENANCE.md`).

- Upstream: <https://www.shadcn.io/components/status>
- Organization: <https://github.com/shadcnio>
- License: MIT; the complete upstream text and copyright notice from
  `shadcnio/react-shadcn-components` commit
  `2dc66e0e7b159fa92e761c84f3c5325c9700c415` are preserved in
  `shadcn-io-LICENSE.txt`. The component page distributes source through an
  authenticated registry rather than a public file, so no license header was
  present in the copied source itself.

The vendored copy drops the page's `Demo` export, its `props as any` casts,
the unused `maintenance` status and StatusLabel's default labels, and inlines
shadcn/ui's secondary Badge.

Unlike the shadcn/ui components, this file has no `shadcn add` path to
regenerate it: refreshing it means copying from the source above again.
