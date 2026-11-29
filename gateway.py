"""Windows launcher for a supported Anthropic Messages gateway; no third-party packages."""
from __future__ import annotations
import argparse, ctypes, getpass, json, os, shutil, subprocess, sys
import urllib.error, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BASE = 'https://api.proxyapi.ru'
TEST_MODEL = 'anthropic/claude-haiku-4-5'

def data_dir() -> Path:
    if os.name != 'nt' or not os.environ.get('LOCALAPPDATA'):
        raise RuntimeError('Credential storage requires Windows and LOCALAPPDATA.')
    return Path(os.environ['LOCALAPPDATA']) / 'MagicSvetLab'

class Blob(ctypes.Structure):
    _fields_ = [('cbData', ctypes.c_ulong), ('pbData', ctypes.POINTER(ctypes.c_ubyte))]

def dpapi(value: bytes, decrypt: bool = False) -> bytes:
    if os.name != 'nt':
        raise RuntimeError('DPAPI is available only on Windows.')
    from ctypes import wintypes
    crypt = ctypes.WinDLL('crypt32', use_last_error=True)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    fn = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    fn.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
    fn.restype = wintypes.BOOL
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    buf = (ctypes.c_ubyte * len(value)).from_buffer_copy(value)
    source = Blob(len(value), ctypes.cast(buf, ctypes.POINTER(ctypes.c_ubyte)))
    result = Blob()
    if not fn(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(result)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(result.pbData, result.cbData)
    finally:
        kernel.LocalFree(result.pbData)

def key_path(): return data_dir() / 'gateway.dpapi'

def validate_key(key):
    if not key or len(key) > 1024 or any(ord(c) < 33 or ord(c) > 126 for c in key):
        raise ValueError('Ключ пуст или содержит недопустимые символы.')
    return key

def configure():
    print('Провайдер: ProxyAPI. Вводится ключ провайдера, не Anthropic.')
    print('Ключ будет зашифрован для текущего пользователя Windows.')
    key = validate_key(getpass.getpass('API-ключ (символы не отображаются): ').strip())
    p = key_path(); p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix('.tmp')
    try:
        tmp.write_bytes(dpapi(key.encode('utf-8')))
        os.replace(tmp, p)
    finally:
        tmp.unlink(missing_ok=True)
    print('Ключ сохранён. Проверка соединения выполняется отдельно, платный запрос не отправлен.')

def load_key():
    p = key_path()
    if not p.is_file(): raise RuntimeError('Сначала запустите Configure.bat.')
    return validate_key(dpapi(p.read_bytes(), decrypt=True).decode('utf-8'))

def child_env(key, config_dir, inherited=None):
    env = dict(os.environ if inherited is None else inherited)
    # Avoid inheriting another provider's credentials or alternate routing.
    for name in list(env):
        n = name.upper()
        if n.startswith('ANTHROPIC_') or n.startswith('CLAUDE_CODE_USE_') or n in {'CLAUDE_CONFIG_DIR','CLAUDE_CODE_OAUTH_TOKEN','CLAUDE_CODE_SUBAGENT_MODEL','CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY','CLAUDE_CODE_SKIP_BEDROCK_AUTH','CLAUDE_CODE_SKIP_VERTEX_AUTH','CLAUDE_CODE_SKIP_FOUNDRY_AUTH'}:
            env.pop(name)
    env.update(ANTHROPIC_BASE_URL=BASE, ANTHROPIC_AUTH_TOKEN=validate_key(key), CLAUDE_CONFIG_DIR=str(config_dir), CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC='1', DISABLE_AUTOUPDATER='1', PYTHONUTF8='1')
    return env

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def request_test(key, opener=None):
    body = json.dumps({'model': TEST_MODEL, 'max_tokens': 16, 'messages': [{'role':'user','content':'Reply only: OK'}]}).encode()
    req = urllib.request.Request(BASE+'/v1/messages', data=body, headers={'Content-Type':'application/json','Authorization':'Bearer '+validate_key(key),'anthropic-version':'2023-06-01'}, method='POST')
    opener = opener or urllib.request.build_opener(NoRedirect())
    try:
        with opener.open(req, timeout=30) as resp:
            data = json.loads(resp.read(65536))
    except urllib.error.HTTPError as e:
        messages = {400:'Запрос или модель не поддерживается.',401:'Ключ не принят.',402:'Проверьте баланс.',403:'Нет доступа к ресурсу.',404:'Эндпоинт или модель недоступны.',429:'Лимит запросов или баланса.'}
        raise RuntimeError(f'HTTP {e.code}: '+messages.get(e.code,'Ошибка провайдера.')) from None
    except (urllib.error.URLError, TimeoutError, ValueError, OSError):
        raise RuntimeError('Не удалось получить корректный ответ API. Проверьте сеть и состояние шлюза.') from None
    if not isinstance(data, dict) or not any(isinstance(c,dict) and c.get('type')=='text' and str(c.get('text','')).strip() for c in data.get('content', [])):
        raise RuntimeError('API ответил, но не вернул текст модели.')
    print('API: текстовый ответ получен. Ключ и запрос работают.')
    usage=data.get('usage',{})
    if isinstance(usage,dict): print('Токены:', {k:v for k,v in usage.items() if k in ('input_tokens','output_tokens') and isinstance(v,int)})

def claude_exe():
    for name in ('claude.exe','claude.cmd','claude'):
        path=shutil.which(name)
        if path:return path
    raise RuntimeError('Claude Code не найден. Запустите Setup.bat.')

def run_claude(test=False):
    exe=claude_exe(); key=load_key(); config=data_dir()/'claude';config.mkdir(parents=True,exist_ok=True)
    env=child_env(key,config)
    args=[exe,'--model','haiku' if test else 'sonnet']
    if test: args += ['-p','Reply only: OK','--tools','']
    print('Шлюз:', BASE, '| Модель:', 'haiku' if test else 'sonnet',flush=True)
    print('Если появляется вход в Anthropic, остановите запуск и проверьте настройки.',flush=True)
    try:
        return subprocess.call(args,cwd=ROOT,env=env)
    except OSError:
        raise RuntimeError('Не удалось запустить Claude Code.') from None

def main():
    p=argparse.ArgumentParser();p.add_argument('action',choices=['configure','doctor','test','start','forget']);args=p.parse_args()
    if args.action=='configure': configure();return 0
    if args.action=='forget':
        if input('Удалить сохранённый ключ? (yes): ').strip()=='yes':key_path().unlink(missing_ok=True)
        return 0
    if args.action=='doctor':
        failed=False
        for name in ('ffmpeg','ffprobe','claude'):
            try: path=claude_exe() if name=='claude' else shutil.which(name)
            except RuntimeError:path=None
            print(f'{name}: {path or "НЕ НАЙДЕН"}');failed |= not bool(path)
        print('Шлюз:',BASE)
        try:load_key();print('Ключ: сохранён и доступен текущему пользователю.')
        except (RuntimeError, ValueError, OSError):print('Ключ: отсутствует или недоступен. Запустите Configure.bat.');failed=True
        print('Сеть не проверялась; токены не расходуются.')
        return int(failed)
    if args.action=='test':
        if input('Будут отправлены два небольших платных тестовых запроса. Продолжить? (yes): ').strip().lower()!='yes':return 0
        request_test(load_key());return run_claude(True)
    return run_claude()

if __name__=='__main__':
    try: sys.exit(main())
    except (RuntimeError, ValueError, OSError, KeyboardInterrupt, EOFError) as e:
        print('Ошибка:', str(e) if not isinstance(e,(KeyboardInterrupt,EOFError)) else 'Отменено.',file=sys.stderr);sys.exit(1)
