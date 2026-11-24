"""Local menu; no network or AI account needed."""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PROJECTS = ROOT / 'projects'


def invoke(command, project=None):
    args = [sys.executable, str(ROOT / 'lab.py'), command]
    if project is not None:
        args.append(str(project))
    return subprocess.call(args, cwd=ROOT) == 0


def main():
    PROJECTS.mkdir(exist_ok=True)
    while True:
        print('\nMagic Svet Lab | 0.1.0\n1. Новый выпуск\n2. Тестовый выпуск\n3. Открыть выпуск\n4. Диагностика\n0. Выход')
        option = input('> ').strip()
        if option == '0': return
        if option == '4': invoke('doctor'); continue
        if option not in ('1', '2', '3'): continue
        name = input('Имя папки выпуска (латиница, цифры, дефис): ').strip()
        if not name or any(c not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-' for c in name):
            print('Недопустимое имя.'); continue
        path = PROJECTS / name
        if option in ('1', '2'):
            if not invoke('init' if option == '1' else 'demo', path): continue
        if not (path / 'project.json').is_file(): print('Выпуск не найден.'); continue
        while True:
            print(f'\n{path.name}\n1. Открыть исходники\n2. Анализ\n3. Предпросмотр\n4. Открыть результаты\n5. Утвердить кадры\n6. Рендер\n7. Открыть настройки\n0. Назад')
            action = input('> ').strip()
            if action == '0': break
            if action in ('1','4','7'):
                target=path/('input' if action=='1' else 'output' if action=='4' else 'project.json')
                if target.exists() and os.name=='nt': os.startfile(target)
                else: print(target)
            elif action == '2': invoke('analyze',path)
            elif action == '3': invoke('preview',path)
            elif action == '5':
                if input('Все три кадра просмотрены и утверждены? (yes/нет): ').strip().lower()=='yes': invoke('approve',path)
            elif action == '6': invoke('render',path)


if __name__=='__main__':
    try: main()
    except (KeyboardInterrupt, EOFError): pass
