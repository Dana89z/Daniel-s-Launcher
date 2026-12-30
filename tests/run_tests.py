import os,sys,tempfile,shutil,threading,time,zipfile,json
app=tempfile.mkdtemp(); os.environ["APPDATA"]=app; os.environ["LOCALAPPDATA"]=app
sys.path.insert(0,os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import backend
from launcher import constants
assert constants.LauncherFolder.startswith(app)
a=backend.LauncherAPI(); J=os.path.join; res=[]
def t(f):
    try: f(); res.append(("OK  ",f.__name__,""))
    except Exception as e: res.append(("FAIL",f.__name__,f"{type(e).__name__}: {e}"[:110]))
def wait(r):
    assert r["ok"],r
    for _ in range(200):
        with a._lock: k=dict(a._tasks[r["task_id"]])
        if k["done"]: return k["error"]
        time.sleep(.05)
    raise TimeoutError
def inst(n):
    d=J(a._instances_dir,n); os.makedirs(J(d,"saves"),exist_ok=True); os.makedirs(J(d,"mods"),exist_ok=True)
    a._write_json(J(d,"config.json"),{"version_id":"1.20.1","mc_version":"1.20.1","loader":"fabric"}); return d
def w(p,s=b"x"):
    os.makedirs(os.path.dirname(p),exist_ok=True); open(p,"wb").write(s)
def rd(p): return open(p,"rb").read()
@t
def json_concurrente():
    p=J(app,"j.json"); a._write_json(p,{"v":0,"pad":"x"*50000}); bad=[];stop=[0]
    def r():
        while not stop[0]:
            if "v" not in a._read_json(p,{}): bad.append(1)
    ts=[threading.Thread(target=r) for _ in range(3)]; [x.start() for x in ts]
    for i in range(150): a._write_json(p,{"v":i,"pad":"x"*50000})
    stop[0]=1; [x.join() for x in ts]; assert not bad,f"{len(bad)} lecturas vacias"
    assert not [f for f in os.listdir(app) if f.endswith(".tmp")]
@t
def json_fallo_no_borra():
    p=J(app,"k.json"); a._write_json(p,{"a":1})
    try: a._write_json(p,{"a":object()})
    except TypeError: pass
    assert a._read_json(p)=={"a":1}
@t
def options_conserva():
    d=inst("o"); w(J(d,"options.txt"),b"fov:0.5\nname:\xf1\nfullscreen:false\n"); a._update_options_fullscreen(d,True)
    assert rd(J(d,"options.txt")).replace(b"\r","\n".encode()[:0])==b"fov:0.5\nname:\xf1\nfullscreen:true\n"
@t
def cache_respeta_sesion():
    c=a._temp_dir; w(J(c,".abc","world","level.dat")); w(J(c,"shared_session.json"),b"{}"); w(J(c,"basura.zip")); w(J(c,"d","x")); a.clear_cache()
    assert os.path.exists(J(c,".abc","world","level.dat")) and os.path.exists(J(c,"shared_session.json"))
    assert not os.path.exists(J(c,"basura.zip")) and not os.path.exists(J(c,"d"))
@t
def mundo_mismo_nombre():
    d=inst("m"); w(J(d,"saves","W","level.dat"),b"viejo"); s=J(app,"src","W"); w(J(s,"level.dat"),b"nuevo")
    assert not wait(a.install_world("m",s)); assert rd(J(d,"saves","W","level.dat"))==b"viejo"; assert rd(J(d,"saves","W (2)","level.dat"))==b"nuevo"
@t
def mundo_sobre_si_mismo():
    d=inst("m2"); p=J(d,"saves","W"); w(J(p,"level.dat"),b"v"); wait(a.install_world("m2",p)); assert rd(J(p,"level.dat"))==b"v"
@t
def mundo_zip():
    d=inst("m3"); w(J(d,"saves","W","level.dat"),b"viejo"); z=J(app,"W.zip")
    with zipfile.ZipFile(z,"w") as f: f.writestr("Descarga/W/level.dat","n"); f.writestr("Descarga/W/region/r.mca","n")
    assert not wait(a.install_world("m3",z)); assert rd(J(d,"saves","W","level.dat"))==b"viejo"; assert os.path.exists(J(d,"saves","W (2)","region","r.mca"))
    z=J(app,"Raiz.zip")
    with zipfile.ZipFile(z,"w") as f: f.writestr("level.dat","n")
    assert not wait(a.install_world("m3",z)); assert os.path.exists(J(d,"saves","Raiz","level.dat"))
@t
def backup_y_restaurar():
    d=inst("b"); w(J(d,"saves","W","level.dat"),b"1"); w(J(d,"mods","a.jar")); os.utime(J(d,"mods","a.jar"),(0,0)); w(J(d,"saves","W","session.lock"))
    import msvcrt; lk=open(J(d,"saves","W","session.lock"),"r+b"); msvcrt.locking(lk.fileno(),msvcrt.LK_NBLCK,1)
    r=a.create_instance_backup("b"); e=wait(r); r2=a.backup_world("b","W"); e2=wait(r2)
    lk.seek(0); msvcrt.locking(lk.fileno(),msvcrt.LK_UNLCK,1); lk.close(); assert not e and not e2,(e,e2)
    w(J(d,"saves","W","level.dat"),b"2"); w(J(d,"mods","b.jar")); assert not wait(a.restore_backup(r["filename"]))
    assert rd(J(d,"saves","W","level.dat"))==b"1" and os.listdir(J(d,"mods"))==["a.jar"]
    w(J(d,"saves","W","level.dat"),b"3"); assert not wait(a.restore_backup(os.path.basename(r2["path"]))); assert rd(J(d,"saves","W","level.dat"))==b"1"
@t
def restaurar_fallida_no_pierde():
    d=inst("f"); w(J(d,"mods","a.jar"),b"orig"); r=a.create_instance_backup("f"); wait(r); w(J(d,"mods","a.jar"),b"actual")
    o=shutil.copytree
    def boom(s,dst,*x,**k): os.makedirs(dst); raise OSError("disco lleno")
    shutil.copytree=boom
    try: assert wait(a.restore_backup(r["filename"]))
    finally: shutil.copytree=o
    assert rd(J(d,"mods","a.jar"))==b"actual"
@t
def emoji_en_servidor():
    import nbt_servers as n
    p=J(app,"servers.dat"); n.write_servers_dat(p,[{"name":"Café 🎮","ip":"a.b"}]); assert "🎮".encode() not in rd(p),"UTF-8 que Java no lee"
    assert n.read_servers_dat(p)[0]["name"]=="Café 🎮"; n.write_servers_dat(p,n.read_servers_dat(p)); assert n.read_servers_dat(p)[0]["name"]=="Café 🎮"
@t
def servers_ilegible_se_guarda():
    d=inst("s"); w(J(d,"servers.dat"),b"\x0aroto"); a.add_instance_server("s","x","1.2.3.4"); assert any(f.endswith(".bak") for f in os.listdir(d))
@t
def doble_play():
    inst("p"); ev=threading.Event(); a._ensure_java_for_mc=lambda *x,**k:(ev.wait(5),(_ for _ in ()).throw(RuntimeError("x")))[1]
    r1=a.launch_instance("p"); r2=a.launch_instance("p"); ev.set(); time.sleep(.5); assert r1["ok"] and not r2["ok"],(r1,r2)
    assert a.launch_instance("p")["ok"]; time.sleep(.3)
@t
def versiones():
    from updater import is_newer_version as n
    assert n("1.1.0-beta.1","1.1.0-alpha.9") and not n("1.1.0-alpha.9","1.1.0-beta.1") and n("1.1.0","1.1.0-rc.3") and n("1.1.0-beta.2","1.1.0-beta.1")
@t
def causa_crash():
    s=a._extract_crash_summary("[x] [main/WARN] [mixin/]: Error loading class: foo\njava.lang.OutOfMemoryError: heap"); assert "OutOfMemory" in s,s
    assert "foo" in a._extract_crash_summary("[x] [main/WARN] [mixin/]: Error loading class: foo")
@t
def renombrar_mayusculas():
    inst("abc"); r=a.update_instance("abc",{"new_name":"Abc"}); assert r["ok"],r; assert "Abc" in os.listdir(a._instances_dir)
@t
def mod_sin_duplicar():
    import launcher.modrinth as m
    d=inst("mm"); w(J(d,"mods","sodium-1.jar")); w(J(d,"mods","otro.jar")); a._record_content_meta(d,"sodium-1.jar",project_id="P"); a._record_content_meta(d,"otro.jar",project_id="Q")
    class R:
        status_code=200; headers={}
        def json(s): return {"id":"v2","project_id":"P","game_versions":["1.20.1"],"loaders":["fabric"],"files":[{"filename":"sodium-2.jar","url":"u","primary":True}],"dependencies":[]}
        def iter_content(s,chunk_size=0): yield b"jar"
    g=m.requests.get; m.requests.get=lambda *x,**k:R()
    try:
        import inspect
        f=next(getattr(a,n) for n in dir(a) if n.startswith("install_") and "modrinth" in n); ps=list(inspect.signature(f).parameters); kw={"project_id":"P","version_id":"v2","project_type":"mod","target_instance":"mm"}
        e=wait(f(**{k:v for k,v in kw.items() if k in ps})); assert not e,e
    finally: m.requests.get=g
    assert sorted(os.listdir(J(d,"mods")))==["otro.jar","sodium-2.jar"],os.listdir(J(d,"mods"))
class Resp:
    def __init__(s,body=b"nuevo",js=None): s.status_code=200; s.headers={"content-length":str(len(body))}; s.body=body; s.js=js
    def json(s): return s.js
    def iter_content(s,chunk_size=0):
        for i in range(0,len(s.body),1000): yield s.body[i:i+1000]
class patched:
    def __init__(s,obj,**kw): s.o=obj; s.kw=kw
    def __enter__(s): s.old={k:getattr(s.o,k) for k in s.kw}; [setattr(s.o,k,v) for k,v in s.kw.items()]
    def __exit__(s,*x): [setattr(s.o,k,v) for k,v in s.old.items()]
def ver(i,fn): return {i:{"id":i,"project_id":"P","files":[{"filename":fn,"url":"u","primary":True}]}}
def actualizar(name,old,vid,fn,get=None):
    import launcher.file_utils as fu
    with patched(a,_modrinth_versions_by_id=lambda ids:ver(vid,fn)), patched(fu.requests,get=get or (lambda *x,**k:Resp())):
        return wait(a.apply_content_updates(name,[{"folder":"mods","filename":old,"version_id":vid}]))
@t
def actualizar_y_deshacer():
    d=inst("u"); m=J(d,"mods"); w(J(m,"s-1.jar"),b"viejo"); a._record_content_meta(d,"s-1.jar",project_id="P",title="S")
    assert not actualizar("u","s-1.jar","v2","s-2.jar"); assert os.listdir(m)==["s-2.jar"] and a.get_update_undo("u")["count"]==1
    r=a.undo_content_updates("u"); assert r["ok"] and r["restored"]==1,r
    assert os.listdir(m)==["s-1.jar"] and rd(J(m,"s-1.jar"))==b"viejo"; assert list(a._read_content_meta(d))==["s-1.jar"]
    assert a.get_update_undo("u")["count"]==0
@t
def deshacer_mismo_nombre_y_desactivado():
    d=inst("u2"); m=J(d,"mods"); w(J(m,"s.jar.disabled"),b"viejo")
    assert not actualizar("u2","s.jar.disabled","v2","s.jar"); assert rd(J(m,"s.jar.disabled"))==b"nuevo"
    os.rename(J(m,"s.jar.disabled"),J(m,"s.jar")); assert a.undo_content_updates("u2")["restored"]==1
    assert os.listdir(m)==["s.jar.disabled"] and rd(J(m,"s.jar.disabled"))==b"viejo"
@t
def deshacer_no_duplica():
    d=inst("u3"); m=J(d,"mods"); w(J(m,"s-1.jar")); assert not actualizar("u3","s-1.jar","v2","s-2.jar")
    os.remove(J(m,"s-2.jar")); w(J(m,"s-3.jar")); r=a.undo_content_updates("u3"); assert r["restored"]==0 and r["skipped"]==["s-2.jar"]; assert os.listdir(m)==["s-3.jar"]
@t
def actualizar_fallida_conserva():
    d=inst("u4"); m=J(d,"mods"); w(J(m,"s-1.jar"),b"viejo"); assert not actualizar("u4","s-1.jar","v2","s-2.jar")
    def falla(*x,**k): raise OSError("sin red")
    assert actualizar("u4","s-2.jar","v3","s-3.jar",falla); assert os.listdir(m)==["s-2.jar"]; assert a.get_update_undo("u4")["count"]==1
@t
def copia_automatica():
    d=inst("ab"); t0=time.time()-5; w(J(d,"saves","W","level.dat")); w(J(d,"saves","Viejo","level.dat")); os.utime(J(d,"saves","Viejo","level.dat"),(1,1))
    a.backup_world("ab","W"); real=time.time; n=[0]
    for i in range(5):
        with patched(time,time=lambda i=i:real()+60*(i+1),strftime=lambda *x,i=i:f"2026_{i}"): a._auto_backup_worlds("ab",t0)
    for _ in range(100):
        b=a.list_backups("ab")
        if len(b)==4: break
        time.sleep(.05)
    assert sorted((x["world"],x["auto"]) for x in b)==[("W",False)]+[("W",True)]*3,b
    assert sorted(x["filename"][-10:-9] for x in b if x["auto"])==["2","3","4"],b
@t
def copia_automatica_si_reabre():
    d=inst("ab2"); w(J(d,"saves","W","level.dat")); a._launching.add("ab2")
    try: a._auto_backup_worlds("ab2",0)
    finally: a._launching.discard("ab2")
    assert not a.list_backups("ab2") and not [f for f in os.listdir(a._backups_dir) if f.startswith("ab2_")]
def mrpack(p):
    with zipfile.ZipFile(p,"w") as z:
        z.writestr("modrinth.index.json",json.dumps({"name":"P","dependencies":{"minecraft":"1.20.1"},"files":[{"path":"mods/a.jar","downloads":["http://x/a.jar"],"hashes":{}},{"path":"mods/b.jar","downloads":["http://x/b.jar"],"hashes":{}}]}))
    return p
@t
def importar_avisa_de_mods():
    import launcher.file_utils as fu
    def get(u,**k):
        if "b.jar" in u: raise OSError("404")
        return Resp()
    with patched(fu.requests,get=get), patched(a,_install_loader_core=lambda *x,**k:("1.20.1","")):
        r=a.import_modpack_archive({"archive_path":mrpack(J(app,"p.mrpack")),"instance_name":"imp"}); assert not wait(r)
        k=a._tasks[r["task_id"]]; assert k["missing"]==[{"name":"b.jar","url":"http://x/b.jar"}] and k["instance"]=="imp",k
@t
def cancelar_importacion():
    import launcher.file_utils as fu
    r={}; ev=threading.Event()
    def get(u,**k): ev.wait(5); return Resp()
    with patched(fu.requests,get=get), patched(a,_install_loader_core=lambda *x,**k:("1.20.1","")):
        r=a.import_modpack_archive({"archive_path":mrpack(J(app,"q.mrpack")),"instance_name":"can"}); time.sleep(.3)
        assert a.cancel_task(r["task_id"])["ok"]; ev.set(); assert wait(r)=="Cancelled"
    assert not os.path.exists(a._instance_path("can")); assert not a.cancel_task(r["task_id"])["ok"]
@t
def cancelar_a_media_descarga():
    import launcher.file_utils as fu
    tid=a._create_task("x",cancellable=True); n=[0]
    def get(*x,**k): n[0]+=1; return Resp(b"x"*5000)
    def prog(d,tot,dt):
        if d==2000: a.cancel_task(tid)
        a._update_task(tid,progress=1)
    out=J(app,"dl.bin")
    with patched(fu.requests,get=get):
        try: a._download_url_with_retries("u",out,progress_cb=prog); raise AssertionError("no cancelo")
        except fu.TaskCancelled: pass
    assert n[0]==1 and not os.path.exists(out) and not os.path.exists(out+".part")
@t
def tarea_con_error_inesperado_termina():
    def boom(tid): raise OSError("red")
    assert wait(a._pack_task("zz","p",boom))=="red"; assert wait(a._shared._task("s",boom))=="red"
@t
def updater_instala_y_revierte():
    import updater as u, hashlib
    d=J(app,"exe"); exe=J(d,"L.exe"); body=b"MZ"+b"n"*5000
    up={"version":"9.0.0","url":"u","sha256":hashlib.sha256(body).hexdigest(),"size":len(body)}; pcts=[]
    w(exe,b"viejo")
    with patched(u.requests,get=lambda *x,**k:Resp(body[:-1]+b"X")): assert not u.install_update(up,exe)
    assert os.listdir(d)==["L.exe"] and rd(exe)==b"viejo"
    with patched(u.requests,get=lambda *x,**k:Resp(body)): assert u.install_update(up,exe,pcts.append)
    assert rd(exe)==body and rd(J(d,"Launcher.old"))==b"viejo" and pcts[-1]==100
@t
def updater_rechaza_manifest():
    import updater as u
    ok={"version":"9.0.0","url":u.ALLOWED_DOWNLOAD_PREFIX+"x","sha256":"a"*64,"size":5000000}
    def f(p,firma=True):
        with patched(u.requests,get=lambda *x,**k:Resp(js=p)), patched(u,verify_manifest=lambda *x:firma): return u.find_update()
    assert f(ok)==ok and not f(ok,False) and not f({**ok,"url":"https://mal.com/x"}) and not f({**ok,"size":5}) and not f({**ok,"version":"1.0.0"}) and not f({**ok,"sha256":""})
@t
def updater_relanza():
    import updater as u
    for args,ok,want in [([],True,[]),([],False,["--skip-update"]),(["--skip-update"],True,None),(["--tray"],True,["--tray"]),(["--tray"],False,None)]:
        got=[]
        with patched(u,is_compiled_binary=lambda:True,get_real_executable_path=lambda:J(app,"L.exe"),find_update=lambda:{"version":"9"},install_update=lambda *x:ok,relaunch=lambda e,x:got.append(x)), patched(sys,argv=["L.exe"]+args):
            u.check_and_apply_update(lambda v,job:job(None))
        assert (got[0] if got else None)==want,(args,ok,got)
@t
def log4shell_parcheado():
    f=a._log4shell_args
    assert f("1.6.4")==[] and f("1.18.1")==[] and f("26.4")==[] and "NoLookups" in f("1.17.1")[0] and "NoLookups" in f("1.18")[0]
    for v,nl in [("1.7.10",False),("1.8.9",False),("1.12.2",True),("1.16.5",True)]:
        x=rd(f(v)[0].split("=",1)[1]).decode(); assert ("nolookups" in x)==nl and "{MSG}" not in x and r"\$\{[^}]*\}" in x
@t
def forge_viejo_en_la_lista():
    class ML: get_minecraft_versions=staticmethod(lambda **k:["1.5.2","1.7.2","1.7.10","1.12.2","1.20.1"])
    a._cache["mc_vers_False"]=["1.20.1","1.12.2","1.7.10","1.7.2","1.5.2"]; a._cache.pop("sup_mc_forge_False",None)
    with patched(__import__("minecraft_launcher_lib").mod_loader,get_mod_loader=lambda l:ML): assert a.get_supported_mc_versions("forge")==["1.20.1","1.12.2","1.7.10"]
for r in res: print(*r)
bad=sum(r[0]=="FAIL" for r in res); print(f"{len(res)-bad}/{len(res)} OK")
sys.stdout.flush(); shutil.rmtree(app,ignore_errors=True); os._exit(1 if bad else 0)
