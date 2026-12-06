import sys
import unittest
import ctypes

import ole_drag

class TestOleDrag(unittest.TestCase):
    def test_windows_com_structures(self):
        """Verify Win32 OLE COM structures match native binary layouts."""
        if sys.platform != "win32":
            self.skipTest("Windows-only module")

        # Standard GUID is 16 bytes
        self.assertEqual(ctypes.sizeof(ole_drag.GUID), 16)

        # Standard COM constants
        self.assertEqual(ole_drag.CF_TEXT, 1)
        self.assertEqual(ole_drag.CF_UNICODETEXT, 13)
        self.assertEqual(ole_drag.DVASPECT_CONTENT, 1)
        self.assertEqual(ole_drag.TYMED_HGLOBAL, 1)
        self.assertEqual(ole_drag.DROPEFFECT_NONE, 0)
        self.assertEqual(ole_drag.DROPEFFECT_COPY, 1)
        self.assertEqual(ole_drag.S_OK, 0)

    def test_registered_clipboard_formats(self):
        """Registered clipboard formats should have valid non-zero UINT IDs."""
        if sys.platform != "win32":
            self.skipTest("Windows-only module")

        self.assertGreater(ole_drag.CF_URL, 0)
        self.assertGreater(ole_drag.CF_URL_W, 0)
        self.assertGreater(ole_drag.CF_URI_LIST, 0)

    def test_setup_native_drag_and_drop_none(self):
        """Calling setup_native_drag_and_drop with None widget should not crash."""
        try:
            ole_drag.setup_native_drag_and_drop(None, "http://localhost:11150/overlay")
        except Exception as e:
            self.fail(f"setup_native_drag_and_drop(None) raised exception: {e}")

    def test_com_object_pinning_and_deferred_free(self):
        """COM objects must stay pinned until ref_count hits 0 and free cleanly on flush."""
        if sys.platform != "win32":
            self.skipTest("Windows-only module")
        import gc
        import weakref

        ole_drag.flush_released_com_objects()
        data_obj = ole_drag.NativeUrlDataObject("http://localhost:11150/overlay")
        weak_ref = weakref.ref(data_obj)
        ptr = data_obj.interface_ptr

        # Simulate external AddRef (Chrome/OBS holding ref after DoDragDrop)
        data_obj.AddRef(ptr)
        # Drop our own initial ref -> ref_count == 1
        self.assertEqual(data_obj.Release(ptr), 1)
        del data_obj
        gc.collect()
        self.assertIsNotNone(weak_ref(), "COM object was prematurely GC'd while ref_count > 0")

        # External Release -> ref_count == 0, queued in _PENDING_FREE
        self.assertEqual(weak_ref().Release(ptr), 0)
        ole_drag.flush_released_com_objects()
        del ptr
        gc.collect()
        self.assertIsNone(weak_ref(), "COM object leaked after flush_released_com_objects()")

if __name__ == "__main__":
    unittest.main()
