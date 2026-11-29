"""Windows file change timestamps for validated commit caches."""

import os

if os.name == 'nt':
    import ctypes
    from ctypes import wintypes
    import msvcrt

    class FileBasicInfo(ctypes.Structure):
        _fields_ = [
            ('creation_time', ctypes.c_int64),
            ('last_access_time', ctypes.c_int64),
            ('last_write_time', ctypes.c_int64),
            ('change_time', ctypes.c_int64),
            ('attributes', wintypes.DWORD),
        ]

    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    file_information = kernel32.GetFileInformationByHandleEx
    file_information.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
    file_information.restype = wintypes.BOOL
    volume_information = kernel32.GetVolumeInformationByHandleW
    volume_information.argtypes = (
        wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, ctypes.c_void_p,
        ctypes.c_void_p, ctypes.c_void_p, wintypes.LPWSTR, wintypes.DWORD,
    )
    volume_information.restype = wintypes.BOOL
    drive_type = kernel32.GetDriveTypeW
    drive_type.argtypes = (wintypes.LPCWSTR,)
    drive_type.restype = wintypes.UINT


def use_native_change_time(path):
    """Use change times only on local NTFS or ReFS. Other drives verify bytes."""
    if os.name != 'nt' or drive_type(path.anchor) != 3:  # DRIVE_FIXED
        return False
    try:
        with path.open('rb') as stream:
            name = ctypes.create_unicode_buffer(32)
            handle = msvcrt.get_osfhandle(stream.fileno())
            return bool(volume_information(handle, None, 0, None, None, None, name, len(name))
                        and name.value in {'NTFS', 'ReFS'})
    except OSError:
        return False


def native_change_time(stream):
    info = FileBasicInfo()
    if file_information(msvcrt.get_osfhandle(stream.fileno()), 0, ctypes.byref(info), ctypes.sizeof(info)):
        return info.change_time or None
    return None
