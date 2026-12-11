from __future__ import annotations

from typing import Any

import msgspec.msgpack
import numpy as np
import pytest

from leika import _messages as m


def _decode(mapping: object) -> m.Message:
    return m.decode_message(msgspec.msgpack.encode(mapping))


def _checkbox(**overrides: Any) -> dict[str, Any]:
    props = {"order": 1.0, "label": "Label", "hint": None, "visible": True, "disabled": False}
    fields = {"uuid": "checkbox", "value": False, "container_uuid": "root", "props": props}
    return {"type": "GuiCheckboxMessage", **fields, **overrides}


def _part(index: object) -> dict[str, Any]:
    fields = {"source_component_uuid": "upload", "transfer_uuid": "t", "content": b""}
    return {"type": "FileTransferPart", "part_index": index, **fields}


def _ping(sent_ms: object) -> dict[str, Any]:
    return {"type": "ClientPingMessage", "sent_ms": sent_ms}


def _theme(control_layout: object, theme: object) -> dict[str, Any]:
    fields = {"control_layout": control_layout, "theme": theme}
    return {"type": "ThemeConfigurationMessage", **fields}


def _update(updates: object) -> dict[str, Any]:
    return {"type": "GuiUpdateMessage", "uuid": "x", "updates": updates}


def test_registry_holds_every_public_message_and_round_trips_them() -> None:
    assert m.MESSAGE_TYPES["GuiCheckboxMessage"] is m.GuiCheckboxMessage
    assert m.MESSAGE_TYPES["ViewportPaneMessage"] is m.ViewportPaneMessage
    assert not any(name.startswith("_") for name in m.MESSAGE_TYPES)

    props = m.GuiCheckboxProps(order=1, label=None, hint="help", visible=True, disabled=False)
    message = m.GuiCheckboxMessage("checkbox", True, "root", props)
    decoded = m.decode_message(message.encode())
    assert decoded == message and isinstance(decoded, m.GuiCheckboxMessage)
    assert type(decoded.props.order) is float

    # The strict decoder rebuilds nested dataclasses and tuples.
    list_props = {**_checkbox()["props"], "order": 1, "mark": "check", "frozen": False}
    decoded = _decode(_checkbox(type="GuiListMessage", value=[["one", True]], props=list_props))
    assert isinstance(decoded, m.GuiListMessage)
    assert (decoded.value, decoded.props.order) == ((("one", True),), 1.0)
    assert type(decoded.props.order) is float


def test_encoding_carries_numpy_scalars_and_tuples_as_plain_values() -> None:
    props = m.GuiMultiSliderProps(
        order=np.int64(2),
        label="Range",
        hint=None,
        visible=True,
        disabled=False,
        min=0.0,
        max=1.0,
        step=0.1,
        min_range=None,
        precision=1,
        fixed_endpoints=False,
        marks=(m.GuiSliderMark(0.0, "low"),),
    )
    message = m.GuiMultiSliderMessage("slider", (np.float32(0.5), 1), "root", props)
    encoded = msgspec.msgpack.decode(message.encode())
    assert (encoded["type"], encoded["value"]) == ("GuiMultiSliderMessage", [0.5, 1])
    assert encoded["props"]["order"] == 2
    assert encoded["props"]["marks"] == [{"value": 0.0, "label": "low"}]


_TAB = m.GuiTabMessage("tab", "group", m.GuiTabProps("Label", None))


@pytest.mark.parametrize(
    ("message", "match"),
    [
        (m.FileTransferPart(None, "transfer", 1.5, b""), "part_index"),  # type: ignore[arg-type]
        (m.FileTransferPart(None, "transfer", True, b""), "part_index"),
        (m.GuiVectorMessage("vector", (1.0,), "root", None), "props"),  # type: ignore[arg-type]
        (m.ThemeConfigurationMessage("bottom", "light"), "control_layout"),  # type: ignore[arg-type]
        (m.GuiFolderMessage("folder", "root", _TAB.props), "props"),  # type: ignore[arg-type]
        (m.GuiUpdateMessage("component", {"value": object()}), "unsupported"),
    ],
)
def test_outbound_fields_must_match_their_annotations(message: m.Message, match: str) -> None:
    with pytest.raises(TypeError, match=match):
        message.encode()


@pytest.mark.parametrize(
    ("first", "second", "same"),
    [
        # Lifecycle messages coalesce per entity, and updates also per key set.
        (_TAB, m.GuiRemoveMessage("tab"), True),
        (
            m.GuiUpdateMessage("g", {"b": 1, "a": 2}),
            m.GuiUpdateMessage("g", {"a": 3, "b": 4}),
            True,
        ),
        (m.GuiUpdateMessage("g", {"b": 1, "a": 2}), m.GuiUpdateMessage("g", {"a": 5}), False),
        (m.GuiFormSubmitMessage("form"), m.GuiFormSubmitMessage("form"), True),
        # Singleton state keeps only the latest.
        (
            m.ThemeConfigurationMessage("left", "dark"),
            m.ThemeConfigurationMessage("right", "auto"),
            True,
        ),
        (m.PageCatalogMessage(("a",)), m.PageCatalogMessage(("a", "b")), True),
        # Pongs coalesce in the outgoing buffer; pings never replace one another.
        (m.ServerPongMessage(1.0), m.ServerPongMessage(2.0), True),
    ],
)
def test_coalescing_keys(first: m.Message, second: m.Message, same: bool) -> None:
    assert first.redundancy_key() is not None
    assert (first.redundancy_key() == second.redundancy_key()) is same


def test_lifecycle_purges_and_entities_and_other_messages_never_coalesce() -> None:
    assert m.GuiRemoveMessage("tab").purge_entities() == (("gui", "tab"),)
    assert _TAB.purge_entities() == ()
    pane = m.ViewportPaneUpdateMessage("page", "pane", {"title": "x"})
    assert pane.lifecycle_entity() == ("viewport-content", ("page", "pane"))
    others = (
        m.RunJavascriptMessage("source"),
        m.ClientPingMessage(1.0),
        m.GuiPreviewCancelMessage("b"),
    )
    assert [message.redundancy_key() for message in others] == [None, None, None]


@pytest.mark.parametrize(
    ("mapping", "error", "match"),
    [
        ([], TypeError, None),
        ({"type": 4}, TypeError, None),
        ({"type": "NoSuchMessage"}, TypeError, None),
        ({**_ping(1.0), "extra": "field"}, TypeError, None),
        ({"type": "ClientPingMessage"}, TypeError, None),
        (_update([]), TypeError, None),
        (_checkbox(uuid=1), TypeError, None),
        (_checkbox(value="false"), TypeError, None),
        (_checkbox(container_uuid=b"root"), TypeError, None),
        (_checkbox(props={**_checkbox()["props"], "extra": True}), TypeError, None),
        (_theme("bottom", "light"), TypeError, None),
        (_theme("left", True), TypeError, None),
        (_theme("left", None), TypeError, None),
        # Integer fields take exactly an int.
        *((_part(index), TypeError, None) for index in (True, "1", 1.0, None)),
        # Numbers are finite and JavaScript-safe.
        (_ping(float("nan")), ValueError, "finite"),
        (_ping(float("inf")), ValueError, "finite"),
        (_ping(1 << 53), ValueError, "JavaScript-safe"),
        (_ping(-(1 << 53)), ValueError, "JavaScript-safe"),
        # Dynamic values carry no extensions and only string keys.
        (_update({"v": msgspec.msgpack.Ext(1, b"x")}), TypeError, "unsupported decoded protocol"),
        (_update({"v": {1: "bad"}}), TypeError, "mapping keys must be strings"),
    ],
)
def test_malformed_messages_are_rejected(
    mapping: object, error: type[Exception], match: str | None
) -> None:
    with pytest.raises(error, match=match):
        _decode(mapping)


@pytest.mark.parametrize(
    ("limit", "value", "updates", "match"),
    [
        ("_DECODED_NODE_LIMIT", 4, [None, None], "too many values"),
        ("_DECODED_CONTAINER_ITEMS_LIMIT", 2, [1, 2, 3], "too many items"),
        ("_DECODED_DEPTH_LIMIT", 2, [[[None]]], "nested too deeply"),
        ("_DECODED_PAYLOAD_BYTES_LIMIT", 8, {"x": "12345678"}, "payload is too large"),
    ],
)
def test_decoded_shape_is_bounded(
    monkeypatch: pytest.MonkeyPatch, limit: str, value: int, updates: object, match: str
) -> None:
    monkeypatch.setattr(m, limit, value)
    with pytest.raises(ValueError, match=match):
        _decode(_update(updates))


def test_valid_one_mi_utf16_text_round_trips_within_four_mib_payload_budget() -> None:
    # U+0800 costs three UTF-8 bytes but one UTF-16 code unit. This is the
    # worst ordinary GuiText round-trip under the browser's one-Mi-unit cap.
    value = "ࠀ" * (1024 * 1024)
    encoded = m.GuiUpdateMessage("text", {"value": value}).encode()
    assert 2 * 1024 * 1024 < len(encoded) < 4 * 1024 * 1024
    decoded = m.decode_message(encoded)
    assert isinstance(decoded, m.GuiUpdateMessage) and decoded.updates == {"value": value}
