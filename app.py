"""Offline Windows desktop frontend; standard-library Tk, no pip or cloud dependencies."""
from __future__ import annotations
import json, os, queue, shutil, signal, subprocess, sys, threading, time
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
import lab

ROOT=Path(__file__).resolve().parent
PROJECTS=ROOT/'projects'
SLOTS={'candle':'Свеча (9:16)','bg_1':'Фон 1 · начало','bg_2':'Фон 2 · пик','bg_3':'Фон 3 · финал','music_1':'Музыка 1','music_2':'Музыка 2','music_3':'Музыка 3','nature_1':'Природа 1 (опц.)','nature_2':'Природа 2 (опц.)','nature_3':'Природа 3 (опц.)','fire':'Треск огня (опц.)','heartbeat':'Готовый пульс (опц.)','logo_herb':'Фирменный герб PNG'}
COLORS={'bg':'#15171a','panel':'#202328','text':'#ede7df','muted':'#aaa7a0','gold':'#d5b77c','entry':'#30343a'}
FIELDS=[('duration','Длительность, с',int),('outro','Финал, с',int),('fps','FPS',int),('transition','Переход, с',float),('cut1','Начало перехода 1, с',float),('cut2','Начало перехода 2, с',float),('candle_width','Ширина свечи, %',float),('candle_x','Центр свечи X, %',float),('candle_y','Низ свечи Y, %',float),('peak','Пик зума, % времени',float),('zoom','Приближение, %',float),('glow','Рефлекс, %',float),('nature_volume','Природа, %',float),('fire_volume','Огонь, %',float),('heartbeat_volume','Пульс, %',float),('protocol','Номер протокола',str),('rune','Руна',str),('botanicals','Ботанический состав',str),('wb_article','Артикул WB',str)]
PERCENT={'candle_width','candle_x','candle_y','peak','zoom','glow','nature_volume','fire_volume','heartbeat_volume'}

def stop_process(p):
    if p.poll() is not None: return
    if os.name=='nt': subprocess.run(['taskkill','/PID',str(p.pid),'/T','/F'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
    else:
        try: os.killpg(p.pid,signal.SIGTERM)
        except ProcessLookupError: pass

class App:
    def __init__(self,root):
        self.root=root; self.project=None;self.busy=False;self.proc=None;self.events=queue.Queue();self.images=[];self.cancel_requested=False
        root.title('Magic Svet® Lab 0.3.0 — локальная студия');root.geometry('1150x800');root.minsize(900,680);root.configure(bg=COLORS['bg']);root.protocol('WM_DELETE_WINDOW',self.close)
        s=ttk.Style();s.theme_use('clam');s.configure('.',background=COLORS['bg'],foreground=COLORS['text'],fieldbackground=COLORS['entry'],font=('Segoe UI',10));s.configure('TButton',background=COLORS['panel'],padding=8);s.map('TButton',background=[('active','#44403a'),('disabled','#22252a')]);s.configure('Accent.TButton',background=COLORS['gold'],foreground='#171717');s.configure('Treeview',background=COLORS['panel'],fieldbackground=COLORS['panel'],rowheight=27);s.configure('Treeview.Heading',background=COLORS['entry']);s.map('Treeview',background=[('selected','#555047')]);s.configure('TNotebook',background=COLORS['bg'],bordercolor='#34373d',lightcolor='#34373d',darkcolor='#34373d');s.configure('TNotebook.Tab',padding=(18,9),background=COLORS['panel'],foreground=COLORS['muted'],bordercolor='#34373d',lightcolor='#34373d',darkcolor='#34373d');s.map('TNotebook.Tab',background=[('selected','#39352e'),('active','#302f2d')],foreground=[('selected',COLORS['gold'])]);s.configure('TButton',bordercolor='#44464b',lightcolor='#44464b',darkcolor='#44464b');s.map('TButton',foreground=[('disabled','#777a80')]);s.configure('TEntry',insertcolor=COLORS['text']);s.configure('TCombobox',fieldbackground=COLORS['entry']);s.map('TCombobox',fieldbackground=[('readonly',COLORS['entry'])],foreground=[('readonly',COLORS['text'])]);s.configure('TProgressbar',background=COLORS['gold'])
        head=ttk.Frame(root,padding=(18,14));head.pack(fill='x');ttk.Label(head,text='MAGIC SVET®  /  LAB',font=('Segoe UI',19,'bold'),foreground=COLORS['gold']).pack(side='left');ttk.Label(head,text='ЛОКАЛЬНАЯ СТУДИЯ • БЕЗ АККАУНТА',foreground=COLORS['muted']).pack(side='right')
        top=ttk.Frame(root,padding=(18,0,18,8));top.pack(fill='x');self.buttons=[]
        for title,fn in [('Новый выпуск',self.new),('Открыть',self.open),('Тестовый выпуск',lambda:self.new(True)),('Диагностика',lambda:self.run('doctor'))]: self.button(top,title,fn).pack(side='left',padx=(0,6))
        self.project_label=tk.StringVar(value='Выпуск не открыт');ttk.Label(top,textvariable=self.project_label).pack(side='right')
        self.tabs=ttk.Notebook(root);self.tabs.pack(fill='both',expand=True,padx=18,pady=4)
        src=ttk.Frame(self.tabs,padding=10);self.tabs.add(src,text='01  Исходники');settings=ttk.Frame(self.tabs,padding=10);self.tabs.add(settings,text='02  Монтаж');preview=ttk.Frame(self.tabs,padding=10);self.tabs.add(preview,text='03  Предпросмотр');log=ttk.Frame(self.tabs,padding=10);self.tabs.add(log,text='Журнал')
        self.tree=ttk.Treeview(src,columns=('slot','file'),show='headings',selectmode='browse');self.tree.heading('slot',text='Материал');self.tree.heading('file',text='Файл в выпуске');self.tree.column('slot',width=250);self.tree.column('file',width=550);self.tree.pack(fill='both',expand=True);self.tree.bind('<Double-1>',lambda e:self.import_file());self.tree.bind('<Return>',lambda e:self.import_file())
        bar=ttk.Frame(src);bar.pack(fill='x',pady=8);self.button(bar,'Выбрать файл…',self.import_file,'Accent.TButton').pack(side='left');self.button(bar,'Открыть папку исходников',lambda:self.folder('input')).pack(side='left',padx=8);self.button(bar,'Анализ материалов',lambda:self.action('analyze')).pack(side='right');ttk.Label(src,text='Выберите строку и файл. Оригиналы копируются, не изменяются. Для природы нужны все три дорожки или ни одной.',wraplength=950,foreground=COLORS['muted']).pack(anchor='w')
        self.vars={};self.res=tk.StringVar();self.blend=tk.StringVar();self.encoder=tk.StringVar();self.pulse=tk.BooleanVar()
        for i,(key,title,typ) in enumerate(FIELDS):
            c=(i//10)*2;r=i%10;ttk.Label(settings,text=title).grid(row=r,column=c,sticky='w',padx=(0,8),pady=5);v=tk.StringVar();self.vars[key]=v;ttk.Entry(settings,textvariable=v).grid(row=r,column=c+1,sticky='ew',padx=(0,20),pady=5)
        for i,(title,v,opts) in enumerate([('Разрешение',self.res,['1920x1080','3840x2160','640x360']),('Наложение',self.blend,['screen','lighten']),('Кодировщик',self.encoder,['auto','h264_nvenc','libx264'])],10):
            ttk.Label(settings,text=title).grid(row=i,column=0,sticky='w',pady=4);ttk.Combobox(settings,textvariable=v,values=opts,state='readonly').grid(row=i,column=1,sticky='ew',padx=(0,20))
        ttk.Checkbutton(settings,text='Синтезировать пульс 78 → 49 BPM',variable=self.pulse).grid(row=10,column=2,columnspan=2,sticky='w');self.button(settings,'Сохранить настройки',self.save,'Accent.TButton').grid(row=12,column=2,columnspan=2,sticky='e');settings.columnconfigure(1,weight=1);settings.columnconfigure(3,weight=1)
        self.preview_labels=[];frames=ttk.Frame(preview);frames.pack(fill='both',expand=True)
        for i,n in enumerate(['Начало','Пик','Финал']):
            f=ttk.Frame(frames,padding=5);f.grid(row=0,column=i,sticky='nsew');frames.columnconfigure(i,weight=1);ttk.Label(f,text=n,font=('Segoe UI',12,'bold')).pack(pady=5);lbl=ttk.Label(f,text='Нет кадра',anchor='center');lbl.pack(fill='both',expand=True);lbl.bind('<Button-1>',lambda e,i=i:self.open_preview(i));self.preview_labels.append(lbl)
        ttk.Label(preview,text='Нажмите на кадр, чтобы открыть его в полном размере. После любого изменения исходников или настроек требуется повторное утверждение.',wraplength=960,foreground=COLORS['muted']).pack(anchor='w',pady=8)
        pbar=ttk.Frame(preview);pbar.pack(fill='x');self.button(pbar,'Создать 3 кадра',lambda:self.action('preview'),'Accent.TButton').pack(side='left');self.button(pbar,'Утвердить кадры',self.approve).pack(side='left',padx=8);self.button(pbar,'Рендер видео',self.render,'Accent.TButton').pack(side='right');self.button(pbar,'Результаты',lambda:self.folder('output')).pack(side='right',padx=8)
        self.log=self.text_widget(log);self.log.pack(fill='both',expand=True)
        bottom=ttk.Frame(root,padding=(18,8,18,12));bottom.pack(fill='x');self.status=tk.StringVar(value='Готово');ttk.Label(bottom,textvariable=self.status).pack(side='left');self.progress=ttk.Progressbar(bottom,mode='indeterminate',length=180);self.progress.pack(side='right',padx=8);self.cancel=ttk.Button(bottom,text='Остановить',command=self.stop,state='disabled');self.cancel.pack(side='right');self.root.after(70,self.poll);self.refresh()
    def button(self,parent,text,fn,style='TButton'):
        b=ttk.Button(parent,text=text,command=fn,style=style);self.buttons.append(b);return b
    def text_widget(self,parent): return tk.Text(parent,bg=COLORS['panel'],fg=COLORS['text'],insertbackground=COLORS['text'],wrap='word',relief='flat',font=('Segoe UI',10),state='disabled')
    def append(self,w,text): w.configure(state='normal');w.insert('end',text+'\n');w.see('end');w.configure(state='disabled')
    def guard(self):
        if self.busy: return False
        if not self.project: messagebox.showinfo('Выпуск','Сначала создайте или откройте выпуск.');return False
        return True
    def new(self,demo=False):
        if self.busy: return
        name=simpledialog.askstring('Новый выпуск','Название папки:',initialvalue='test' if demo else 'protocol_01')
        if not name: return
        if not all(c.isalnum() or c in '-_' for c in name) or len(name)>70: messagebox.showerror('Название','Используйте буквы, цифры, дефис или подчёркивание.');return
        PROJECTS.mkdir(exist_ok=True);p=PROJECTS/name
        if p.exists(): messagebox.showerror('Выпуск','Папка уже существует.');return
        self.run('demo' if demo else 'init',p,lambda:self.set_project(p))
    def open(self):
        p=filedialog.askdirectory(initialdir=str(PROJECTS if PROJECTS.exists() else ROOT),title='Выберите папку выпуска')
        if p: self.set_project(Path(p))
    def set_project(self,p):
        try: cfg=lab.DEFAULTS|json.loads((p/'project.json').read_text(encoding='utf-8-sig'))
        except Exception as e: messagebox.showerror('Не удалось открыть',str(e));return
        self.project=p.resolve();self.project_label.set(p.name);self.fill(cfg);self.refresh();self.tabs.select(0)
    def cfg(self): return lab.DEFAULTS|json.loads((self.project/'project.json').read_text(encoding='utf-8-sig'))
    def fill(self,cfg):
        for key,_,typ in FIELDS:
            val=cfg['phase_cuts'][0 if key=='cut1' else 1] if key in ('cut1','cut2') else cfg[key];self.vars[key].set(f'{val*100:g}' if key in PERCENT else str(val))
        self.res.set(f'{cfg["width"]}x{cfg["height"]}');self.blend.set(cfg['blend']);self.encoder.set(cfg['encoder']);self.pulse.set(cfg.get('heartbeat_auto',False))
    def collect(self):
        cfg=self.cfg();new={k:typ(self.vars[k].get()) for k,_,typ in FIELDS};new['phase_cuts']=[new.pop('cut1'),new.pop('cut2')]
        for k in PERCENT: new[k]/=100
        new['width'],new['height']=map(int,self.res.get().split('x'));new.update(blend=self.blend.get(),encoder=self.encoder.get(),heartbeat_auto=self.pulse.get());cfg.update(new);lab.validate_config(cfg);return cfg
    def save(self,quiet=False):
        if not self.guard(): return False
        try:
            old=self.cfg();cfg=self.collect()
            if cfg!=old: lab.write_json(self.project/'project.json',cfg);self.invalidate();self.refresh()
            if not quiet: self.status.set('Настройки сохранены')
            return True
        except Exception as e: messagebox.showerror('Настройки',str(e));return False
    def invalidate(self):
        out=self.project/'output'
        for n in ('approved.json','preview.json'): (out/n).unlink(missing_ok=True)
    def refresh(self):
        self.tree.delete(*self.tree.get_children());self.images=[]
        for key,title in SLOTS.items():
            files=sorted(p.name for p in (self.project/'input').glob(key+'.*')) if self.project else [];self.tree.insert('','end',iid=key,values=(title,', '.join(files) or '—'))
        for i,n in enumerate(('start','peak','end')):
            label=self.preview_labels[i];label.configure(image='',text='Нет кадра')
            if not self.project: continue
            out=self.project/'output';p=out/f'preview_{n}.png'
            if not (out/'preview.json').exists(): label.configure(text='Требуется предпросмотр');continue
            if p.exists():
                try: im=tk.PhotoImage(file=p);self.images.append(im);label.configure(image=im,text='')
                except tk.TclError: label.configure(text='Открыть JPG')
            elif (out/f'preview_{n}.jpg').exists(): label.configure(text='Открыть JPG')
    def import_file(self):
        if not self.guard():return
        sel=self.tree.selection()
        if not sel: return
        key=sel[0];exts={'.png'} if key=='logo_herb' else lab.VIDEO_EXT if key=='candle' or key.startswith('bg_') else lab.AUDIO_EXT
        f=filedialog.askopenfilename(filetypes=[('Поддерживаемые файлы',' '.join('*'+e for e in sorted(exts)))])
        if not f:return
        src=Path(f);dest=self.project/'input'/(key+src.suffix.lower());old=list((self.project/'input').glob(key+'.*'))
        if src.suffix.lower() not in exts: messagebox.showerror('Файл','Неподдерживаемый формат');return
        if src.resolve()==dest.resolve():return
        if old and not messagebox.askyesno('Замена','Заменить копию исходника в выпуске? Старые копии будут сохранены в archive.'):return
        try:
            tmp=dest.with_name(dest.name+'.importing');shutil.copy2(src,tmp)
            if old:
                archive=self.project/'archive'/str(time.time_ns());archive.mkdir(parents=True)
                for p in old: shutil.move(str(p),archive/p.name)
            os.replace(tmp,dest);self.invalidate();self.refresh()
        except OSError as e:messagebox.showerror('Копирование',str(e))
    def folder(self,name):
        if not self.guard():return
        p=self.project/name;p.mkdir(exist_ok=True);self.launch_file(p)
    def launch_file(self,p):
        if os.name=='nt':os.startfile(str(p))
        else: subprocess.Popen(['xdg-open',str(p)])
    def open_preview(self,i):
        if self.project:
            p=self.project/'output'/('preview_'+('start','peak','end')[i]+'.jpg')
            if p.exists():self.launch_file(p)
    def action(self,cmd):
        if self.save(True):self.run(cmd,self.project)
    def approve(self):
        if self.save(True) and messagebox.askyesno('Утверждение','Вы просмотрели все три актуальных кадра и утверждаете композицию?'):self.run('approve',self.project)
    def render(self):
        if not self.save(True):return
        if not (self.project/'output'/'approved.json').exists():messagebox.showwarning('Рендер','Сначала утвердите актуальные кадры.');return
        if messagebox.askyesno('Рендер','Запустить финальный рендер? Он может занять значительное время.'):self.run('render',self.project)
    def lock(self,value):
        self.busy=value
        for b in self.buttons:b.configure(state='disabled' if value else 'normal')
        self.cancel.configure(state='normal' if value else 'disabled')
        if value:self.progress.start(12)
        else:self.progress.stop()
    def run(self,cmd,p=None,callback=None):
        if self.busy:return
        self.lock(True);self.cancel_requested=False;self.status.set('Выполняется: '+cmd);self.append(self.log,'\n>>> '+cmd)
        def worker():
            rc=1
            try:
                args=[sys.executable,'-u',str(ROOT/'lab.py'),cmd]+([str(p)] if p else [])
                kw={'creationflags':subprocess.CREATE_NEW_PROCESS_GROUP|subprocess.CREATE_NO_WINDOW} if os.name=='nt' else {'start_new_session':True}
                self.proc=subprocess.Popen(args,cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace',env={**os.environ,'PYTHONUTF8':'1'},**kw)
                if self.cancel_requested:stop_process(self.proc)
                logpath=(p/'output'/'engine.log') if p and p.is_dir() else ROOT/'engine.log';logpath.parent.mkdir(exist_ok=True)
                with logpath.open('a',encoding='utf-8') as log:
                    for line in self.proc.stdout:
                        log.write(line);self.events.put(('log',line.rstrip()))
                rc=self.proc.wait()
            except Exception as e:self.events.put(('log',str(e)))
            finally:self.proc=None;self.events.put(('done',(cmd,rc,callback)))
        threading.Thread(target=worker,daemon=True).start()
    def stop(self):
        self.cancel_requested=True;p=self.proc
        if p:threading.Thread(target=stop_process,args=(p,),daemon=True).start()
    def poll(self):
        for _ in range(150):
            try:kind,data=self.events.get_nowait()
            except queue.Empty:break
            if kind=='log':self.append(self.log,data)
            elif kind=='done':
                cmd,rc,callback=data;self.lock(False);self.status.set('Остановлено' if self.cancel_requested else 'Готово: '+cmd if rc==0 else 'Ошибка: '+cmd+' — см. журнал');self.refresh()
                if rc==0:
                    if callback:callback()
                    if cmd=='preview':self.tabs.select(2)
                    if cmd=='render':messagebox.showinfo('Рендер завершён','Готовое видео находится в output/final.mp4.')
                elif not self.cancel_requested:self.tabs.select(3)
        self.root.after(70,self.poll)
    def close(self):
        if self.busy:
            if not messagebox.askyesno('Выход','Остановить текущую обработку?'):return
            self.stop();return
        self.root.destroy()

if __name__=='__main__':
    root=tk.Tk();App(root);root.mainloop()
