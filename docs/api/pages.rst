Pages
=====

.. currentmodule:: leika

Pages partition a workspace's panes, browser-managed pane layouts, and
control-panel contents. A page's controls and commands show while a viewer has
that page selected; modals, notifications, and the theme are workspace-wide.

Every :class:`Server` creates a default page. ``Server(label=...)`` names that
page, or it is named ``Main`` when no label is supplied. ``server.panes`` is
``server.pages.default.panes``, and ``server.gui`` is
``server.pages.default.gui``.

Create another page with ``server.pages.add(name, page_id=...)`` and add panes
and controls through the returned page's ``panes`` and ``gui`` APIs. Give persistent applications an
explicit page ID: page names are display text and may change, while the stable
ID keeps the browser layout attached to the same page.

Page collection
---------------

.. autoclass:: Pages
   :members:

Page
----

.. autoclass:: Page
   :members:

Types
-----

.. autodata:: PageId
