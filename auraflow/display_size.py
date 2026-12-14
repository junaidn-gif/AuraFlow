"""Physical dimensions of the active Windows primary display, in millimetres."""
import ctypes
import sys


def edid_size(data):
    if (len(data)<128 or data[:8]!=b'\x00\xff\xff\xff\xff\xff\xff\x00'
            or sum(data[:128])%256):
        return None
    sizes=[]
    for start in (54,72,90,108):
        d=data[start:start+18]
        if d[0] or d[1]:
            sizes.append((d[12]+((d[14]>>4)<<8),d[13]+((d[14]&15)<<8)))
    sizes.append((data[21]*10,data[22]*10))
    for w,h in sizes:
        if min(w,h)>=50 and max(w,h)<=4000 and .2<=w/h<=5:
            return w,h
    return None


def primary_size():
    if sys.platform!='win32':
        return None
    import winreg
    from ctypes import wintypes as wt

    class Display(ctypes.Structure):
        _fields_=[('cb',wt.DWORD),('name',wt.WCHAR*32),('description',wt.WCHAR*128),
                  ('flags',wt.DWORD),('identifier',wt.WCHAR*128),('key',wt.WCHAR*128)]

    enum=ctypes.WinDLL('user32').EnumDisplayDevicesW
    enum.argtypes=[wt.LPCWSTR,wt.DWORD,ctypes.POINTER(Display),wt.DWORD]
    enum.restype=wt.BOOL
    def devices(parent=None):
        for i in range(64):
            d=Display()
            d.cb=ctypes.sizeof(d)
            if not enum(parent,i,ctypes.byref(d),int(parent is not None)):
                break
            if d.flags&1:
                yield d

    try:
        adapter=next(d for d in devices() if d.flags&4)
        ids=[d.identifier.split('#') for d in devices(adapter.name)]
        if len(ids)!=1 or len(ids[0])!=4:
            return None
        _,model,instance,_=ids[0]
        path=rf'SYSTEM\CurrentControlSet\Enum\DISPLAY\{model}\{instance}\Device Parameters'
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,path) as key:
            size=edid_size(winreg.QueryValueEx(key,'EDID')[0])
        if not size:
            return None
        # Use the desktop aspect only to orient and validate the physical data.
        metrics=ctypes.WinDLL('user32').GetSystemMetrics
        x,y=metrics(0),metrics(1)
        if min(x,y)<=0:
            return None
        w,h=size
        if (x<y)!=(w<h):
            w,h=h,w
        return (w,h) if abs((w/h)/(x/y)-1)<.15 else None
    except (OSError,ValueError,StopIteration,TypeError):
        return None


# Fixed ergonomic baseline: approximately a 17.3-inch 16:9 laptop display.
REFERENCE_MM=(382,215)

def sensitivity_scale(size):
    """Normalized displacement for constant physical travel; resolution cancels."""
    if size is None: return None
    w,h=size
    if not (50<=w<=4000 and 50<=h<=4000): return None
    return tuple(max(.1,min(5.,ref/actual)) for ref,actual in zip(REFERENCE_MM,(w,h)))
