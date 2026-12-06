"""
Native Windows OLE Drag-and-Drop for URLs into OBS Studio.
Provides standard UniformResourceLocator, UniformResourceLocatorW, text/uri-list,
and fallback text formats via COM IDataObject and IDropSource interfaces.
"""

import sys
import ctypes

IS_WINDOWS = sys.platform == "win32"

_DRAG_IN_PROGRESS = False
_OLE_INITIALIZED = False
_ACTIVE_COM_OBJECTS = set()
_PENDING_FREE = []


def is_drag_in_progress():
    """Returns True while a native modal OLE DoDragDrop loop is active."""
    return _DRAG_IN_PROGRESS


def flush_released_com_objects():
    """
    Safely frees COM objects whose COM ref_count has already reached 0.
    Must be called on the UI main thread outside of any COM callback frame.
    """
    if not _PENDING_FREE:
        return
    released = _PENDING_FREE[:]
    _PENDING_FREE.clear()
    for obj in released:
        obj._break_cycles()


if IS_WINDOWS:
    from ctypes import wintypes

    ole32 = ctypes.windll.ole32
    kernel32 = ctypes.windll.kernel32
    user32 = ctypes.windll.user32
    shell32 = ctypes.windll.shell32

    user32.RegisterClipboardFormatW.argtypes = [wintypes.LPCWSTR]
    user32.RegisterClipboardFormatW.restype = wintypes.UINT
    user32.ReleaseCapture.argtypes = []
    user32.ReleaseCapture.restype = wintypes.BOOL
    user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    user32.GetAsyncKeyState.restype = ctypes.c_short

    # Clipboard format identifiers
    CF_TEXT = 1
    CF_UNICODETEXT = 13
    CF_URL = user32.RegisterClipboardFormatW("UniformResourceLocator")
    CF_URL_W = user32.RegisterClipboardFormatW("UniformResourceLocatorW")
    CF_URI_LIST = user32.RegisterClipboardFormatW("text/uri-list")

    DVASPECT_CONTENT = 1
    TYMED_HGLOBAL = 1
    DROPEFFECT_NONE = 0
    DROPEFFECT_COPY = 1
    DROPEFFECT_MOVE = 2
    DROPEFFECT_LINK = 4

    S_OK = 0
    S_FALSE = 1
    DRAGDROP_S_DROP = 0x00040100
    DRAGDROP_S_CANCEL = 0x00040101
    DRAGDROP_S_USEDEFAULTCURSORS = 0x00040102
    E_NOTIMPL = -2147467263              # 0x80004001
    E_NOINTERFACE = -2147467262          # 0x80004002
    E_POINTER = -2147467261              # 0x80004003
    E_FAIL = -2147467259                 # 0x80004005
    RPC_E_CHANGED_MODE = -2147417850     # 0x80010106
    OLE_E_ADVISENOTSUPPORTED = -2147221501  # 0x80040003
    DV_E_FORMATETC = -2147221404         # 0x80040064
    DV_E_LINDEX = -2147221400            # 0x80040068
    DV_E_TYMED = -2147221399             # 0x80040069
    DV_E_DVASPECT = -2147221397          # 0x8004006B

    MK_LBUTTON = 0x0001
    MK_RBUTTON = 0x0002
    VK_LBUTTON = 0x01

    class GUID(ctypes.Structure):
        _fields_ = [
            ("Data1", wintypes.DWORD),
            ("Data2", wintypes.WORD),
            ("Data3", wintypes.WORD),
            ("Data4", ctypes.c_ubyte * 8),
        ]

    IID_IUnknown = GUID(0x00000000, 0x0000, 0x0000, (ctypes.c_ubyte * 8)(0xC0, 0, 0, 0, 0, 0, 0, 0x46))
    IID_IDataObject = GUID(0x0000010E, 0x0000, 0x0000, (ctypes.c_ubyte * 8)(0xC0, 0, 0, 0, 0, 0, 0, 0x46))
    IID_IDropSource = GUID(0x00000121, 0x0000, 0x0000, (ctypes.c_ubyte * 8)(0xC0, 0, 0, 0, 0, 0, 0, 0x46))

    IID_IUnknown_BYTES = bytes(IID_IUnknown)
    IID_IDataObject_BYTES = bytes(IID_IDataObject)
    IID_IDropSource_BYTES = bytes(IID_IDropSource)

    class FORMATETC(ctypes.Structure):
        _fields_ = [
            ("cfFormat", wintypes.WORD),
            ("ptd", ctypes.c_void_p),
            ("dwAspect", wintypes.DWORD),
            ("lindex", wintypes.LONG),
            ("tymed", wintypes.DWORD),
        ]

    class STGMEDIUM(ctypes.Structure):
        _fields_ = [
            ("tymed", wintypes.DWORD),
            ("hGlobal", wintypes.HANDLE),
            ("pUnkForRelease", ctypes.c_void_p),
        ]

    class COMInterfaceInstance(ctypes.Structure):
        _fields_ = [("lpVtbl", ctypes.c_void_p)]

    QueryInterfaceProto = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
    AddRefReleaseProto = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)

    QueryContinueDragProto = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, wintypes.BOOL, wintypes.DWORD)
    GiveFeedbackProto = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, wintypes.DWORD)

    GetDataProto = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(FORMATETC), ctypes.POINTER(STGMEDIUM))
    GetDataHereProto = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(FORMATETC), ctypes.POINTER(STGMEDIUM))
    QueryGetDataProto = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(FORMATETC))
    GetCanonicalFormatEtcProto = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(FORMATETC), ctypes.POINTER(FORMATETC))
    SetDataProto = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(FORMATETC), ctypes.POINTER(STGMEDIUM), wintypes.BOOL)
    EnumFormatEtcProto = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p)
    DAdviseProto = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(FORMATETC), wintypes.DWORD, ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD))
    DUnadviseProto = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, wintypes.DWORD)
    EnumDAdviseProto = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p)

    class DropSourceVtbl(ctypes.Structure):
        _fields_ = [
            ("QueryInterface", QueryInterfaceProto),
            ("AddRef", AddRefReleaseProto),
            ("Release", AddRefReleaseProto),
            ("QueryContinueDrag", QueryContinueDragProto),
            ("GiveFeedback", GiveFeedbackProto),
        ]

    class DataObjectVtbl(ctypes.Structure):
        _fields_ = [
            ("QueryInterface", QueryInterfaceProto),
            ("AddRef", AddRefReleaseProto),
            ("Release", AddRefReleaseProto),
            ("GetData", GetDataProto),
            ("GetDataHere", GetDataHereProto),
            ("QueryGetData", QueryGetDataProto),
            ("GetCanonicalFormatEtc", GetCanonicalFormatEtcProto),
            ("SetData", SetDataProto),
            ("EnumFormatEtc", EnumFormatEtcProto),
            ("DAdvise", DAdviseProto),
            ("DUnadvise", DUnadviseProto),
            ("EnumDAdvise", EnumDAdviseProto),
        ]

    GMEM_MOVEABLE = 0x0002
    GMEM_ZEROINIT = 0x0040

    kernel32.GlobalAlloc.restype = ctypes.c_void_p
    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalUnlock.restype = wintypes.BOOL
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalFree.restype = ctypes.c_void_p
    kernel32.GlobalFree.argtypes = [ctypes.c_void_p]

    shell32.SHCreateStdEnumFmtEtc.restype = ctypes.c_long
    shell32.SHCreateStdEnumFmtEtc.argtypes = [wintypes.UINT, ctypes.c_void_p, ctypes.c_void_p]

    ole32.OleInitialize.restype = ctypes.c_long
    ole32.OleInitialize.argtypes = [ctypes.c_void_p]
    ole32.DoDragDrop.restype = ctypes.c_long
    ole32.DoDragDrop.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]

    def _ensure_ole_initialized():
        """Initializes OLE once on the current STA UI thread and keeps it alive."""
        global _OLE_INITIALIZED
        if _OLE_INITIALIZED:
            return True
        hr = ole32.OleInitialize(None)
        if hr in (S_OK, S_FALSE):
            _OLE_INITIALIZED = True
            return True
        if hr == RPC_E_CHANGED_MODE:
            print("[OLE Drag Error] Thread COM apartment is MTA; OLE drag requires STA.")
        return False

    def alloc_global_bytes(raw_bytes):
        h = None
        try:
            h = kernel32.GlobalAlloc(GMEM_MOVEABLE | GMEM_ZEROINIT, len(raw_bytes))
            if not h:
                return None
            ptr = kernel32.GlobalLock(h)
            if not ptr:
                kernel32.GlobalFree(h)
                return None
            ctypes.memmove(ptr, raw_bytes, len(raw_bytes))
            kernel32.GlobalUnlock(h)
            return h
        except Exception:
            if h:
                try:
                    kernel32.GlobalFree(h)
                except Exception:
                    pass
            return None

    class NativeDropSource:
        def __init__(self):
            self.ref_count = 1
            self._cb_qi = QueryInterfaceProto(self.QueryInterface)
            self._cb_addref = AddRefReleaseProto(self.AddRef)
            self._cb_release = AddRefReleaseProto(self.Release)
            self._cb_qcd = QueryContinueDragProto(self.QueryContinueDrag)
            self._cb_gf = GiveFeedbackProto(self.GiveFeedback)

            self._vtbl = DropSourceVtbl(
                QueryInterface=self._cb_qi,
                AddRef=self._cb_addref,
                Release=self._cb_release,
                QueryContinueDrag=self._cb_qcd,
                GiveFeedback=self._cb_gf
            )
            self._instance = COMInterfaceInstance(ctypes.cast(ctypes.byref(self._vtbl), ctypes.c_void_p))
            self._interface_ptr = ctypes.cast(ctypes.byref(self._instance), ctypes.c_void_p)
            _ACTIVE_COM_OBJECTS.add(self)

        @property
        def interface_ptr(self):
            return self._interface_ptr

        def _break_cycles(self):
            self._cb_qi = None
            self._cb_addref = None
            self._cb_release = None
            self._cb_qcd = None
            self._cb_gf = None
            self._vtbl = None
            self._instance = None
            self._interface_ptr = None

        def QueryInterface(self, this, riid, ppv):
            try:
                if not ppv:
                    return E_POINTER
                if not riid:
                    ctypes.cast(ppv, ctypes.POINTER(ctypes.c_void_p))[0] = None
                    return E_POINTER
                guid_bytes = ctypes.string_at(riid, 16)
                if guid_bytes in (IID_IUnknown_BYTES, IID_IDropSource_BYTES):
                    ctypes.cast(ppv, ctypes.POINTER(ctypes.c_void_p))[0] = this
                    self.AddRef(this)
                    return S_OK
                ctypes.cast(ppv, ctypes.POINTER(ctypes.c_void_p))[0] = None
                return E_NOINTERFACE
            except Exception:
                return E_FAIL

        def AddRef(self, this):
            try:
                self.ref_count += 1
                return self.ref_count
            except Exception:
                return 1

        def Release(self, this):
            try:
                self.ref_count -= 1
                if self.ref_count <= 0:
                    self.ref_count = 0
                    if self in _ACTIVE_COM_OBJECTS:
                        _ACTIVE_COM_OBJECTS.discard(self)
                        _PENDING_FREE.append(self)
                return self.ref_count
            except Exception:
                return 0

        def QueryContinueDrag(self, this, fEscapePressed, grfKeyState):
            try:
                if fEscapePressed or (grfKeyState & MK_RBUTTON):
                    return DRAGDROP_S_CANCEL
                if not (grfKeyState & MK_LBUTTON):
                    return DRAGDROP_S_DROP
                return S_OK
            except Exception:
                return DRAGDROP_S_CANCEL

        def GiveFeedback(self, this, dwEffect):
            return DRAGDROP_S_USEDEFAULTCURSORS

    class NativeUrlDataObject:
        def __init__(self, url):
            self.url = str(url)
            self.ref_count = 1

            self.formats = [
                FORMATETC(CF_URL, None, DVASPECT_CONTENT, -1, TYMED_HGLOBAL),
                FORMATETC(CF_URL_W, None, DVASPECT_CONTENT, -1, TYMED_HGLOBAL),
                FORMATETC(CF_URI_LIST, None, DVASPECT_CONTENT, -1, TYMED_HGLOBAL),
                FORMATETC(CF_UNICODETEXT, None, DVASPECT_CONTENT, -1, TYMED_HGLOBAL),
                FORMATETC(CF_TEXT, None, DVASPECT_CONTENT, -1, TYMED_HGLOBAL),
            ]
            self.format_array = (FORMATETC * len(self.formats))(*self.formats)

            self._cb_qi = QueryInterfaceProto(self.QueryInterface)
            self._cb_addref = AddRefReleaseProto(self.AddRef)
            self._cb_release = AddRefReleaseProto(self.Release)
            self._cb_getdata = GetDataProto(self.GetData)
            self._cb_getdatahere = GetDataHereProto(self.GetDataHere)
            self._cb_querygetdata = QueryGetDataProto(self.QueryGetData)
            self._cb_getcanonical = GetCanonicalFormatEtcProto(self.GetCanonicalFormatEtc)
            self._cb_setdata = SetDataProto(self.SetData)
            self._cb_enumformatetc = EnumFormatEtcProto(self.EnumFormatEtc)
            self._cb_dadvise = DAdviseProto(self.DAdvise)
            self._cb_dunadvise = DUnadviseProto(self.DUnadvise)
            self._cb_enumdadvise = EnumDAdviseProto(self.EnumDAdvise)

            self._vtbl = DataObjectVtbl(
                QueryInterface=self._cb_qi,
                AddRef=self._cb_addref,
                Release=self._cb_release,
                GetData=self._cb_getdata,
                GetDataHere=self._cb_getdatahere,
                QueryGetData=self._cb_querygetdata,
                GetCanonicalFormatEtc=self._cb_getcanonical,
                SetData=self._cb_setdata,
                EnumFormatEtc=self._cb_enumformatetc,
                DAdvise=self._cb_dadvise,
                DUnadvise=self._cb_dunadvise,
                EnumDAdvise=self._cb_enumdadvise
            )
            self._instance = COMInterfaceInstance(ctypes.cast(ctypes.byref(self._vtbl), ctypes.c_void_p))
            self._interface_ptr = ctypes.cast(ctypes.byref(self._instance), ctypes.c_void_p)
            _ACTIVE_COM_OBJECTS.add(self)

        @property
        def interface_ptr(self):
            return self._interface_ptr

        def _break_cycles(self):
            self._cb_qi = None
            self._cb_addref = None
            self._cb_release = None
            self._cb_getdata = None
            self._cb_getdatahere = None
            self._cb_querygetdata = None
            self._cb_getcanonical = None
            self._cb_setdata = None
            self._cb_enumformatetc = None
            self._cb_dadvise = None
            self._cb_dunadvise = None
            self._cb_enumdadvise = None
            self._vtbl = None
            self._instance = None
            self._interface_ptr = None

        def _validate_formatetc(self, pFormatEtc):
            if not pFormatEtc:
                return DV_E_FORMATETC
            fe = pFormatEtc.contents
            if fe.cfFormat not in (CF_URL, CF_URL_W, CF_URI_LIST, CF_UNICODETEXT, CF_TEXT):
                return DV_E_FORMATETC
            if fe.dwAspect != DVASPECT_CONTENT:
                return DV_E_DVASPECT
            if fe.lindex != -1:
                return DV_E_LINDEX
            if not (fe.tymed & TYMED_HGLOBAL):
                return DV_E_TYMED
            return S_OK

        def QueryInterface(self, this, riid, ppv):
            try:
                if not ppv:
                    return E_POINTER
                if not riid:
                    ctypes.cast(ppv, ctypes.POINTER(ctypes.c_void_p))[0] = None
                    return E_POINTER
                guid_bytes = ctypes.string_at(riid, 16)
                if guid_bytes in (IID_IUnknown_BYTES, IID_IDataObject_BYTES):
                    ctypes.cast(ppv, ctypes.POINTER(ctypes.c_void_p))[0] = this
                    self.AddRef(this)
                    return S_OK
                ctypes.cast(ppv, ctypes.POINTER(ctypes.c_void_p))[0] = None
                return E_NOINTERFACE
            except Exception:
                return E_FAIL

        def AddRef(self, this):
            try:
                self.ref_count += 1
                return self.ref_count
            except Exception:
                return 1

        def Release(self, this):
            try:
                self.ref_count -= 1
                if self.ref_count <= 0:
                    self.ref_count = 0
                    if self in _ACTIVE_COM_OBJECTS:
                        _ACTIVE_COM_OBJECTS.discard(self)
                        _PENDING_FREE.append(self)
                return self.ref_count
            except Exception:
                return 0

        def QueryGetData(self, this, pFormatEtc):
            try:
                return self._validate_formatetc(pFormatEtc)
            except Exception:
                return DV_E_FORMATETC

        def GetData(self, this, pFormatEtc, pStgMedium):
            try:
                if not pFormatEtc or not pStgMedium:
                    return E_POINTER
                hr = self._validate_formatetc(pFormatEtc)
                if hr != S_OK:
                    return hr

                cf = pFormatEtc.contents.cfFormat
                if cf == CF_URL:
                    raw = self.url.encode("ascii", errors="ignore") + b"\x00"
                elif cf == CF_URL_W:
                    raw = (self.url + "\x00").encode("utf-16le")
                elif cf == CF_URI_LIST:
                    raw = (self.url + "\r\n\x00").encode("utf-8")
                elif cf == CF_UNICODETEXT:
                    raw = (self.url + "\x00").encode("utf-16le")
                elif cf == CF_TEXT:
                    raw = self.url.encode("ascii", errors="ignore") + b"\x00"
                else:
                    return DV_E_FORMATETC

                h = alloc_global_bytes(raw)
                if not h:
                    return E_FAIL

                pStgMedium.contents.tymed = TYMED_HGLOBAL
                pStgMedium.contents.hGlobal = h
                pStgMedium.contents.pUnkForRelease = None
                return S_OK
            except Exception:
                return E_FAIL

        def GetDataHere(self, this, pFormatEtc, pStgMedium):
            return E_NOTIMPL

        def GetCanonicalFormatEtc(self, this, pFormatEtcIn, pFormatEtcOut):
            if pFormatEtcOut:
                try:
                    pFormatEtcOut.contents.ptd = None
                except Exception:
                    pass
            return E_NOTIMPL

        def SetData(self, this, pFormatEtc, pStgMedium, fRelease):
            return E_NOTIMPL

        def EnumFormatEtc(self, this, dwDirection, ppEnumFormatEtc):
            try:
                if not ppEnumFormatEtc:
                    return E_POINTER
                if dwDirection == 1:  # DATADIR_GET
                    return shell32.SHCreateStdEnumFmtEtc(
                        ctypes.c_uint(len(self.formats)),
                        ctypes.cast(ctypes.byref(self.format_array), ctypes.c_void_p),
                        ppEnumFormatEtc
                    )
                ctypes.cast(ppEnumFormatEtc, ctypes.POINTER(ctypes.c_void_p))[0] = None
                return E_NOTIMPL
            except Exception:
                return E_NOTIMPL

        def DAdvise(self, this, pFormatEtc, advf, pAdvSink, pdwConnection):
            return OLE_E_ADVISENOTSUPPORTED

        def DUnadvise(self, this, dwConnection):
            return OLE_E_ADVISENOTSUPPORTED

        def EnumDAdvise(self, this, ppEnumAdvise):
            return OLE_E_ADVISENOTSUPPORTED

    def perform_ole_url_drag(url):
        """Initiates a native Windows OLE drag-and-drop operation for a URL."""
        flush_released_com_objects()
        if not _ensure_ole_initialized():
            return False, -1

        data_obj = None
        drop_src = None
        try:
            data_obj = NativeUrlDataObject(url)
            drop_src = NativeDropSource()
            dw_effect = wintypes.DWORD(0)

            res = ole32.DoDragDrop(
                data_obj.interface_ptr,
                drop_src.interface_ptr,
                DROPEFFECT_COPY | DROPEFFECT_LINK,
                ctypes.byref(dw_effect)
            )
            is_success = (res in (S_OK, DRAGDROP_S_DROP)) and (dw_effect.value != DROPEFFECT_NONE)
            return is_success, res
        except Exception as e:
            print("[OLE Drag Error]", e)
            return False, -1
        finally:
            # Drop only our own initial reference; if Chrome/OBS/COM still holds
            # an AddRef, the object stays pinned in _ACTIVE_COM_OBJECTS until
            # external Release() brings ref_count to 0.
            if data_obj is not None:
                data_obj.Release(data_obj.interface_ptr)
            if drop_src is not None:
                drop_src.Release(drop_src.interface_ptr)

else:
    def perform_ole_url_drag(url):
        return False, -1


def setup_native_drag_and_drop(widget, get_url_func, on_drag_success_callback=None, on_click_callback=None):
    """
    Binds native Windows OLE drag-and-drop to any Tkinter / CustomTkinter widget.
    - Click (< 6px movement): triggers on_click_callback
    - Drag (>= 6px movement): releases Tk capture and defers OLE DoDragDrop via after_idle
    """
    if not widget:
        return
    if getattr(widget, "_ole_drag_installed", False):
        return
    widget._ole_drag_installed = True

    state = {
        "start_x": 0,
        "start_y": 0,
        "pressed": False,
        "is_dragging": False,
    }

    def _resolve_url():
        try:
            return get_url_func() if callable(get_url_func) else str(get_url_func)
        except Exception:
            return ""

    def on_press(event):
        if _DRAG_IN_PROGRESS:
            return "break"
        state["start_x"] = event.x_root
        state["start_y"] = event.y_root
        state["pressed"] = True
        state["is_dragging"] = False

    def _run_deferred_drag():
        global _DRAG_IN_PROGRESS
        try:
            # Skip if the user already released the left mouse button before idle ran
            if IS_WINDOWS and not (user32.GetAsyncKeyState(VK_LBUTTON) & 0x8000):
                return
            url = _resolve_url()
            if not url:
                return
            success, _code = perform_ole_url_drag(url)
            if success and on_drag_success_callback:
                try:
                    on_drag_success_callback()
                except Exception:
                    pass
        finally:
            _DRAG_IN_PROGRESS = False
            state["is_dragging"] = False
            state["pressed"] = False

    def on_motion(event):
        global _DRAG_IN_PROGRESS
        if _DRAG_IN_PROGRESS or not state["pressed"] or state["is_dragging"]:
            return

        dx = abs(event.x_root - state["start_x"])
        dy = abs(event.y_root - state["start_y"])
        if dx > 6 or dy > 6:
            state["is_dragging"] = True
            state["pressed"] = False
            _DRAG_IN_PROGRESS = True
            if IS_WINDOWS:
                try:
                    user32.ReleaseCapture()
                except Exception:
                    pass
            try:
                widget.after_idle(_run_deferred_drag)
            except Exception:
                _DRAG_IN_PROGRESS = False
                state["is_dragging"] = False
            return "break"

    def on_release(event):
        was_pressed = state["pressed"]
        was_dragging = state["is_dragging"]
        state["pressed"] = False
        if _DRAG_IN_PROGRESS:
            return "break"
        if was_pressed and not was_dragging and on_click_callback:
            url = _resolve_url()
            try:
                on_click_callback(url)
            except Exception:
                pass
        state["is_dragging"] = False

    targets = [widget]
    for attr in ("_entry", "_label", "_canvas", "_text"):
        if hasattr(widget, attr):
            inner = getattr(widget, attr)
            if inner and hasattr(inner, "bind"):
                targets.append(inner)

    for w in targets:
        try:
            w.bind("<ButtonPress-1>", on_press, add="+")
            w.bind("<B1-Motion>", on_motion, add="+")
            w.bind("<ButtonRelease-1>", on_release, add="+")
        except Exception:
            pass
