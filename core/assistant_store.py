"""桌宠对话数据。Windows 用户级加密密钥，角色资料只存于项目私有目录。"""
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile
import time

from core import settings


class _Blob(ctypes.Structure):
    _fields_ = [('size', wintypes.DWORD), ('data', ctypes.c_void_p)]


def _protect(data, encrypt):
    if sys.platform != 'win32':
        raise OSError('仅 Windows 支持本机密钥保存')
    buf = ctypes.create_string_buffer(data)
    source = _Blob(len(data), ctypes.addressof(buf))
    result = _Blob()
    library = ctypes.WinDLL('crypt32', use_last_error=True)
    fn = library.CryptProtectData if encrypt else library.CryptUnprotectData
    if not fn(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(result)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(result.data))


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = NamedTemporaryFile(dir=path.parent, delete=False, suffix='.tmp')
    try:
        with tmp:
            tmp.write(data)
        for attempt in range(5):
            try:
                os.replace(tmp.name, path)
                return
            except PermissionError:
                if attempt == 4:
                    raise
                time.sleep(.02)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


class AssistantStore:
    def __init__(self, role):
        if role not in ('yier', 'bubu'):
            raise ValueError('暂不支持此角色')
        base = Path(sys.executable).parent if getattr(sys, 'frozen', False) else Path(settings.BASEDIR)
        folder = base / 'data' / 'assistant'
        self.key_file = folder / 'deepseek.dpapi'
        self.profile = folder / (role + '.json')

    def key(self):
        if self.key_file.exists():
            return _protect(self.key_file.read_bytes(), False).decode('ascii')
        return os.environ.get('DEEPSEEK_API_KEY', '').strip()

    def set_key(self, key):
        if key:
            _write(self.key_file, _protect(key.encode('ascii'), True))
        else:
            self.key_file.unlink(missing_ok=True)

    def load(self):
        if not self.profile.exists():
            return {}
        data = json.loads(self.profile.read_text('utf8'))
        if not isinstance(data, dict) or data.get('schema') != 1:
            raise ValueError
        for field in ('persona', 'memory'):
            if not isinstance(data.get(field), str):
                raise ValueError
        history = data.get('history')
        if not isinstance(history, list) or len(history) % 2:
            raise ValueError
        for i, message in enumerate(history):
            if (not isinstance(message, dict) or message.get('role') != ('user', 'assistant')[i % 2]
                    or not isinstance(message.get('content'), str)):
                raise ValueError
        return data

    def save(self, data):
        _write(self.profile, json.dumps(data, ensure_ascii=False, indent=2).encode('utf8'))
