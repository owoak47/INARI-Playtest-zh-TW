"""INARI Playtest 繁體中文補丁。僅在玩家本機修改其已安裝的遊戲。"""
import argparse,collections,hashlib,json,os,pathlib,re,shutil,struct,sys,tempfile,threading,zlib
import UnityPy

BASE=pathlib.Path(getattr(sys,'_MEIPASS',pathlib.Path(__file__).parent))
AA=pathlib.Path('Inari_Data/StreamingAssets/aa/StandaloneWindows64')
TEXT=AA/'localization-string-tables-english(en)_assets_all.bundle'
FONTS=AA/'localization-assets-english(en)_assets_all.bundle'
LOCALES=AA/'localization-locales_assets_all.bundle'
MAIN=pathlib.Path('Inari_Data/data.unity3d')
CATALOG=pathlib.Path('Inari_Data/StreamingAssets/aa/catalog.bin')
CATALOG_HASH=pathlib.Path('Inari_Data/StreamingAssets/aa/catalog.hash')
FILES=[TEXT,FONTS,LOCALES,MAIN,CATALOG,CATALOG_HASH]
CRC_FIELDS=[(TEXT,5563),(FONTS,3617),(LOCALES,5225)]
BACKUP='INARI-zh-TW-backup-v1'
def digest(path):
 h=hashlib.sha256()
 with open(path,'rb') as f:
  for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
 return h.hexdigest()
def read_json(name):return json.loads((BASE/name).read_text(encoding='utf-8'))
def running():
 if os.name!='nt':return False
 import ctypes
 from ctypes import wintypes
 class ENTRY(ctypes.Structure):
  _fields_=[('dwSize',wintypes.DWORD),('cntUsage',wintypes.DWORD),('th32ProcessID',wintypes.DWORD),('th32DefaultHeapID',ctypes.c_size_t),('th32ModuleID',wintypes.DWORD),('cntThreads',wintypes.DWORD),('th32ParentProcessID',wintypes.DWORD),('pcPriClassBase',wintypes.LONG),('dwFlags',wintypes.DWORD),('szExeFile',wintypes.WCHAR*260)]
 kernel=ctypes.WinDLL('kernel32',use_last_error=True)
 kernel.CreateToolhelp32Snapshot.restype=wintypes.HANDLE
 kernel.Process32FirstW.argtypes=[wintypes.HANDLE,ctypes.POINTER(ENTRY)]
 kernel.Process32NextW.argtypes=[wintypes.HANDLE,ctypes.POINTER(ENTRY)]
 kernel.CloseHandle.argtypes=[wintypes.HANDLE]
 handle=kernel.CreateToolhelp32Snapshot(2,0);entry=ENTRY();entry.dwSize=ctypes.sizeof(entry)
 try:
  ok=kernel.Process32FirstW(handle,ctypes.byref(entry))
  while ok:
   if entry.szExeFile.lower()=='inari.exe':return True
   ok=kernel.Process32NextW(handle,ctypes.byref(entry))
  return False
 finally:kernel.CloseHandle(handle)
def validate_root(root):
 root=pathlib.Path(root).resolve()
 if not (root/'Inari.exe').is_file():raise ValueError('選取的資料夾中沒有 Inari.exe。')
 return root
def write_bundle(env,target):
 target.parent.mkdir(parents=True,exist_ok=True)
 bundle=next(iter(env.files.values()))
 target.write_bytes(bundle.save(packer='original'))
 # 重新解析實際寫出的資源，避免交付損壞的封裝。
 check=UnityPy.load(target.read_bytes())
 if len(list(check.objects))!=len(list(env.objects)):raise ValueError('封裝驗證失敗：物件數量不符。')
 del check
def bundle_crc(path):
 # Unity 的 AssetBundle CRC 是未壓縮區塊資料的 CRC32，並非檔案本身。
 from UnityPy.streams import EndianBinaryReader
 data=path.read_bytes();env=UnityPy.load(data);bundle=next(iter(env.files.values()))
 reader=EndianBinaryReader(data)
 reader.read_string_to_null();reader.read_u_int();reader.read_string_to_null();reader.read_string_to_null()
 _,uncompressed=bundle.read_fs(reader)
 return zlib.crc32(uncompressed.bytes)&0xffffffff
def build(root,stage,translations,log=print):
 log('套用六張文字表……')
 env=UnityPy.load((root/TEXT).read_bytes());changed=0
 for obj in env.objects:
  if obj.type.name!='MonoBehaviour':continue
  t=obj.read_typetree();translated=translations[t['m_Name']]
  if set(translated)!={str(e['m_Id']) for e in t['m_TableData']}:raise ValueError('文字表索引不符。')
  for e in t['m_TableData']:
   old=e['m_Localized'];new=translated[str(e['m_Id'])]
   tags=lambda s:collections.Counter(re.findall(r'<[^>]*>|\{[^}]*\}',s))
   if tags(old)!=tags(new):raise ValueError(f'文字標記不符：{e["m_Id"]}')
   e['m_Localized']=new;changed+=1
  obj.save_typetree(t)
 write_bundle(env,stage/TEXT);del env
 log('設定繁體中文語言名稱……')
 env=UnityPy.load((root/LOCALES).read_bytes())
 for obj in env.objects:
  if obj.type.name=='MonoBehaviour':
   t=obj.read_typetree()
   if t.get('m_Identifier',{}).get('m_Code')=='en':
    t['m_LocaleName']='繁體中文';obj.save_typetree(t)
 write_bundle(env,stage/LOCALES);del env
 log('連接遊戲內附的繁體中文字型……這一步可能需要數分鐘。')
 main=UnityPy.load((root/MAIN).read_bytes())
 chinese=next(o for o in main.objects if o.type.name=='Font' and o.assets_file.name=='resources.assets' and o.path_id==118).read()
 font_data=chinese.m_FontData
 env=UnityPy.load((root/FONTS).read_bytes())
 fonts=[o for o in env.objects if o.type.name=='MonoBehaviour']
 node=fonts[0].serialized_type.node
 fallback=-1755711242034834523
 font_obj=next(o for o in env.objects if o.path_id==-8147286540397457337)
 f=font_obj.read();f.m_FontData=font_data;f.save()
 for obj in fonts:
  t=obj.read_typetree()
  if obj.path_id!=fallback:
   t['m_FallbackFontAssetTable']=[{'m_FileID':0,'m_PathID':fallback}]
  obj.save_typetree(t)
 write_bundle(env,stage/FONTS);del env
 script_ids={o.path_id for o in main.objects if o.type.name=='MonoScript' and o.read().m_ClassName=='TMP_FontAsset'}
 patched=0
 for obj in main.objects:
  if obj.type.name!='MonoBehaviour':continue
  raw=obj.get_raw_data()
  if len(raw)<28 or struct.unpack_from('<iq',raw,16)[1] not in script_ids:continue
  t=obj.read_typetree(nodes=node)
  if obj.assets_file.name=='resources.assets':
   if obj.path_id in (1709,1710):continue
   file_id=0
  else:
   refs=obj.assets_file.externals
   candidates=[i+1 for i,r in enumerate(refs) if r.path.lower().replace('\\','/').endswith('/resources.assets') or r.path.lower()=='resources.assets']
   if not candidates:raise ValueError(f'找不到中文字型參照：{obj.assets_file.name}')
   file_id=candidates[0]
  ref={'m_FileID':file_id,'m_PathID':1709}
  t['m_FallbackFontAssetTable']=[ref]+[x for x in t.get('m_FallbackFontAssetTable',[]) if x!=ref]
  obj.save_typetree(t,nodes=node);patched+=1
 log(f'已處理 {changed} 筆文字、{patched} 組字型設定，正在儲存……')
 write_bundle(main,stage/MAIN)
 del main
 log('更新 Addressables 資源索引的 CRC……')
 catalog=bytearray((root/CATALOG).read_bytes())
 for rel,offset in CRC_FIELDS:
  old=bundle_crc(root/rel)
  if struct.unpack_from('<I',catalog,offset)[0]!=old:
   raise ValueError(f'資源索引欄位不符：{rel.name}')
  struct.pack_into('<I',catalog,offset,bundle_crc(stage/rel))
  if struct.unpack_from('<I',catalog,offset+4)[0]!=(root/rel).stat().st_size:
   raise ValueError(f'資源索引大小欄位不符：{rel.name}')
  struct.pack_into('<I',catalog,offset+4,(stage/rel).stat().st_size)
 (stage/CATALOG).write_bytes(catalog)
 # 本遊戲的本機 catalog 沒有 hash dependencies，直接載入 catalog.bin。
 # 保留建置時的 hash 識別檔，避免引入與 Unity Hash128 不同的計算方式。
 (stage/CATALOG_HASH).write_bytes((root/CATALOG_HASH).read_bytes())
 # 驗證寫出的每一筆譯文。
 check=UnityPy.load((stage/TEXT).read_bytes())
 for o in check.objects:
  if o.type.name=='MonoBehaviour':
   t=o.read_typetree()
   assert all(e['m_Localized']==translations[t['m_Name']][str(e['m_Id'])] for e in t['m_TableData'])
 log('譯文與封裝驗證完成。')
def check_original(root,manifest):
 for rel in FILES:
  if not (root/rel).is_file() or digest(root/rel)!=manifest['files'][rel.as_posix()]:
   raise ValueError(f'遊戲版本不符或檔案已修改：{rel}\n請先用 Steam 驗證遊戲檔案完整性；本補丁只支援 README 所列版本。')
def verify(root,log=print):
 backup=root/BACKUP;state=backup/'installed.json'
 if not state.exists():raise ValueError('找不到已安裝補丁的紀錄。')
 data=json.loads(state.read_text(encoding='utf-8'))
 for rel,sha in data['patched'].items():
  if digest(root/rel)!=sha:raise ValueError(f'補丁檔案已變更：{rel}')
 check_original(backup,read_json('manifest.json'))
 log('已確認補丁檔案與原始備份完整。')
def install(root,log=print):
 root=validate_root(root)
 if running():raise ValueError('請先關閉 INARI 遊戲，再安裝補丁。')
 backup=root/BACKUP
 if (backup/'installed.json').exists():
  verify(root,log);log('此版本補丁已安裝。');return
 manifest=read_json('manifest.json');check_original(root,manifest)
 if backup.exists():
  # 接受未完成安裝留下、內容仍相符的備份；絕不覆寫不同內容的備份。
  for rel in FILES:
   if (backup/rel).exists() and digest(backup/rel)!=manifest['files'][rel.as_posix()]:raise ValueError('備份內容不符，已停止以保護原始檔案。')
 with tempfile.TemporaryDirectory(prefix='inari-zh-tw-',dir=root) as td:
  stage=pathlib.Path(td);build(root,stage,read_json('translations.json'),log)
  for rel in FILES:
   target=backup/rel;target.parent.mkdir(parents=True,exist_ok=True)
   if not target.exists():shutil.copy2(root/rel,target)
  check_original(backup,manifest)
  hashes={r.as_posix():digest(stage/r) for r in FILES}
  replaced=[]
  try:
   # 保留既有遊戲檔案的 Windows ACL。不可將管理員暫存目錄中的
   # 檔案直接 move/replace 過來，否則一般使用者啟動的遊戲會無法讀取。
   for rel in FILES:
    replaced.append(rel);shutil.copyfile(stage/rel,root/rel)
   (backup/'installed.json').write_text(json.dumps({'version':'0.1.0','patched':hashes},indent=2),encoding='utf-8')
  except Exception:
   for rel in replaced:shutil.copy2(backup/rel,root/rel)
   raise
 verify(root,log)
 log('安裝完成！請在遊戲語言選單選擇「繁體中文」（原 English 欄位）。')
def restore(root,log=print):
 root=validate_root(root)
 if running():raise ValueError('請先關閉 INARI 遊戲，再還原。')
 backup=root/BACKUP
 manifest=read_json('manifest.json');check_original(backup,manifest)
 state=backup/'installed.json'
 if not state.exists():raise ValueError('找不到已安裝補丁的紀錄。')
 installed=json.loads(state.read_text(encoding='utf-8'))
 # 允許中斷後重試還原；只接受已知原版或此補丁的內容。
 for rel in FILES:
  current=digest(root/rel);key=rel.as_posix()
  if current not in (installed['patched'][key],manifest['files'][key]):
   raise ValueError(f'遊戲檔案已更新或被其他模組修改，停止還原：{rel}')
 for rel in FILES:shutil.copy2(backup/rel,root/rel)
 check_original(root,read_json('manifest.json'))
 (backup/'installed.json').unlink()
 log('已還原原始英文與字型。備份仍保留於遊戲資料夾。')
def detect_game():
 candidates=[pathlib.Path.cwd()]
 if os.name=='nt':
  import winreg
  try:
   key=winreg.OpenKey(winreg.HKEY_CURRENT_USER,r'Software\Valve\Steam');steam=pathlib.Path(winreg.QueryValueEx(key,'SteamPath')[0]);winreg.CloseKey(key)
   libraries=[steam];vdf=steam/'steamapps/libraryfolders.vdf'
   if vdf.exists():libraries += [pathlib.Path(p.replace('\\\\','\\')) for p in re.findall(r'"path"\s+"([^"]+)"',vdf.read_text(encoding='utf-8'))]
   candidates += [lib/'steamapps/common/INARI Playtest' for lib in libraries]
  except OSError:pass
 return next((str(p.resolve()) for p in candidates if (p/'Inari.exe').exists()),'')
def gui():
 import tkinter as tk
 from tkinter import ttk,filedialog,messagebox
 app=tk.Tk();app.title('INARI Playtest 繁體中文補丁 0.1.0');app.geometry('700x440')
 path=tk.StringVar(value=detect_game());busy=False
 ttk.Label(app,text='選擇含有 Inari.exe 的遊戲資料夾',padding=12).pack(anchor='w')
 row=ttk.Frame(app,padding=12);row.pack(fill='x');ttk.Entry(row,textvariable=path).pack(side='left',fill='x',expand=True)
 ttk.Button(row,text='瀏覽',command=lambda:path.set(filedialog.askdirectory() or path.get())).pack(side='left')
 ttk.Label(app,text='非官方翻譯初版。使用原 English 欄位；韓文仍可使用。\n安裝時自動保留原始檔案。請先關閉遊戲。',padding=12).pack(anchor='w')
 buttons=ttk.Frame(app,padding=12);buttons.pack(fill='x');box=tk.Text(app,height=12,wrap='word');box.pack(fill='both',expand=True,padx=12,pady=8)
 def log(msg):app.after(0,lambda:(box.insert('end',msg+'\n'),box.see('end')))
 def act(fn):
  nonlocal busy
  if busy:return
  selected=path.get()
  if not selected:messagebox.showerror('尚未選擇遊戲','請先選擇遊戲資料夾。');return
  busy=True
  for b in buttons.winfo_children():b.config(state='disabled')
  def done(ok,msg):
   nonlocal busy
   busy=False
   for b in buttons.winfo_children():b.config(state='normal')
   (messagebox.showinfo if ok else messagebox.showerror)('INARI 繁體中文補丁',msg)
  def task():
   try:fn(pathlib.Path(selected),log);app.after(0,lambda:done(True,'作業完成，請查看紀錄。'))
   except Exception as exc:
    msg=str(exc);log('錯誤：'+msg);app.after(0,lambda m=msg:done(False,m))
  threading.Thread(target=task,daemon=False).start()
 for title,fn in [('安裝繁體中文',install),('檢查安裝',verify),('還原原始語言',restore)]:ttk.Button(buttons,text=title,command=lambda f=fn:act(f)).pack(side='left',padx=5)
 def close():
  if busy:messagebox.showinfo('正在處理','請等候作業完成後再關閉。')
  else:app.destroy()
 app.protocol('WM_DELETE_WINDOW',close);app.mainloop()
def main():
 if sys.stdout is not None:sys.stdout.reconfigure(encoding='utf-8')
 if sys.stderr is not None:sys.stderr.reconfigure(encoding='utf-8')
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--game-dir',type=pathlib.Path)
 action=parser.add_mutually_exclusive_group();action.add_argument('--install',action='store_true');action.add_argument('--restore',action='store_true');action.add_argument('--verify',action='store_true')
 args=parser.parse_args()
 if not any((args.install,args.restore,args.verify)):gui();return
 if not args.game_dir:parser.error('請指定 --game-dir')
 try:(install if args.install else restore if args.restore else verify)(args.game_dir)
 except Exception as exc:print('錯誤：',exc,file=sys.stderr);sys.exit(1)
if __name__=='__main__':main()
