"""UI Automation: klickbare Elemente finden und auslösen (COM, läuft im Worker-Thread)."""

from __future__ import annotations

import logging

from .uia_types import Element

log = logging.getLogger(__name__)
_CLSID = "{e22ad333-b25f-460c-83d0-0581107395c9}"  # CUIAutomation8
MAX_ELEMENTS = 300

_automation = None


def _load():
    global _automation
    import comtypes.client

    module = comtypes.client.GetModule("UIAutomationCore.dll")
    if _automation is None:
        _automation = comtypes.client.CreateObject(_CLSID, interface=module.IUIAutomation2)
        # Hängende Programme dürfen voicectl nicht mitreißen.
        _automation.ConnectionTimeout = 2000
        _automation.TransactionTimeout = 4000
    return _automation, module


def clickable_elements(handle: int, bounds: tuple[int, int, int, int]) -> list[Element]:
    ui, m = _load()
    types = [
        m.UIA_ButtonControlTypeId, m.UIA_CheckBoxControlTypeId, m.UIA_ComboBoxControlTypeId,
        m.UIA_EditControlTypeId, m.UIA_HyperlinkControlTypeId, m.UIA_ListItemControlTypeId,
        m.UIA_MenuItemControlTypeId, m.UIA_RadioButtonControlTypeId, m.UIA_SplitButtonControlTypeId,
        m.UIA_TabItemControlTypeId, m.UIA_TreeItemControlTypeId, m.UIA_DocumentControlTypeId,
        m.UIA_DataItemControlTypeId, m.UIA_SliderControlTypeId,
    ]
    kind = ui.CreatePropertyCondition(m.UIA_ControlTypePropertyId, types[0])
    for t in types[1:]:
        kind = ui.CreateOrCondition(kind, ui.CreatePropertyCondition(m.UIA_ControlTypePropertyId, t))
    usable = ui.CreateAndCondition(
        ui.CreatePropertyCondition(m.UIA_IsEnabledPropertyId, True),
        ui.CreatePropertyCondition(m.UIA_IsOffscreenPropertyId, False),
    )
    # Alle Eigenschaften in einem Aufruf holen, sonst dauert das in Browsern Sekunden.
    cache = ui.CreateCacheRequest()
    for prop in (m.UIA_NamePropertyId, m.UIA_BoundingRectanglePropertyId):
        cache.AddProperty(prop)
    found = ui.ElementFromHandle(handle).FindAllBuildCache(
        m.TreeScope_Descendants, ui.CreateAndCondition(kind, usable), cache
    )
    left, top, right, bottom = bounds
    out: list[Element] = []
    seen: set[tuple[int, int]] = set()
    for i in range(found.Length):
        raw = found.GetElement(i)
        r = raw.CachedBoundingRectangle
        rect = (max(r.left, left), max(r.top, top), min(r.right, right), min(r.bottom, bottom))
        if rect[2] - rect[0] < 6 or rect[3] - rect[1] < 6:
            continue
        element = Element((raw.CachedName or "").strip(), rect, raw)
        # Verschachtelte Elemente an derselben Stelle nur einmal nummerieren
        spot = (element.center[0] // 8, element.center[1] // 8)
        if spot in seen:
            continue
        seen.add(spot)
        out.append(element)
        if len(out) >= MAX_ELEMENTS:
            break
    return sorted(out, key=lambda e: (e.rect[1] // 12, e.rect[0]))


def invoke(element: Element) -> bool:
    """Per Invoke-Muster auslösen. False, wenn stattdessen geklickt werden muss."""
    _, m = _load()
    pattern = element.raw.GetCurrentPattern(m.UIA_InvokePatternId)
    if not pattern:
        return False
    pattern.QueryInterface(m.IUIAutomationInvokePattern).Invoke()
    return True


def is_still_there(element: Element) -> bool:
    """Schützt vor Klicks auf etwas anderes, wenn die Seite inzwischen gescrollt wurde."""
    try:
        r = element.raw.CurrentBoundingRectangle
        name = (element.raw.CurrentName or "").strip()
    except Exception:  # Element existiert nicht mehr
        return False
    x, y = element.center
    return name == element.name and r.left <= x <= r.right and r.top <= y <= r.bottom


def name_at(x: int, y: int) -> str:
    """Beschriftung unter einem Punkt, leer wenn das Programm keine liefert."""
    from ctypes.wintypes import POINT

    try:
        ui, m = _load()
        point = m.tagPOINT(x, y) if hasattr(m, "tagPOINT") else POINT(x, y)
        return (ui.ElementFromPoint(point).CurrentName or "").strip()
    except Exception:
        log.debug("Kein UIA-Element an %s,%s", x, y, exc_info=True)
        return ""
