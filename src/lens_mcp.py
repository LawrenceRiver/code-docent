import json
import os
from pathlib import Path
import subprocess
import sys
import socket
import tempfile
import time
import uuid
import docent

app = Path.home() / "Library/Application Support/TeachingLens/讲解放大镜.app"
inbox = Path.home() / "Library/Application Support/TeachingLens"
number = {"type": "number"}
schemas = {
    "lens_access": ("Request a native user decision to share only fresh lens interior frames with the model, or revoke previously granted read access. Does not grant macOS screen recording permission.",{"action":{"type":"string","enum":["request","revoke"]}}),
    "request_live": ("Ask macOS for screen-recording access from the renderer and enable a lens-region-only video stream after approval.", {}),
    "lens_status": ("Read renderer permission, capture mode and existing frame-arrival counters. Never requests pixels or starts a capture.", {}),
    "space_mode": ("Switch the existing lens in place: 仅当前桌面 = current, 跟随所有桌面 = all.", {"mode":{"type":"string","enum":["current","all"]}}),
    "circle_functions": ("For Code Docent C lessons, first show the entire main function with empty annotations and wait. Subsequently annotate only the individual project-defined function currently being discussed, in sync with speech; skip standard-library calls. Keep only calls whose function has a definition inside the project. Provide project and calling source paths, plus JSON sites [{name,box}].", {k:{"type":"string"} for k in ("project","source","sites")}),
    "annotate": ("Replace capsule outlines on the displayed lens. Supply a JSON string of [x,y,width,height] boxes in points relative to the lens top left, or [] to clear.", {"boxes":{"type":"string"}}),
    "fit_source": ("Fit an entire source rectangle at the supplied uniform zoom, with eight points of inner padding on every side; centered on the source.",dict(x=number,y=number,width=dict(type="number",minimum=64),height=dict(type="number",minimum=48),factor=dict(type="number",minimum=1,maximum=8))),
    "frame": ("Place the uniform inner rectangle (12-point transition outside each side) at x,y from primary screen top left in logical points and set its size.",dict(x=number,y=number,width=dict(type="number",minimum=64),height=dict(type="number",minimum=48))),
    "hide": ("Hide the lens.", {}),
    "close": ("Close the lens and quit its renderer.", {}),
    "show": ("Show the glass lens.", {}),
    "region": ("Lock a screen rectangle and show the lens. Coordinates are logical points from the main screen's top left.", dict(x=number,y=number,width=dict(type="number",minimum=4),height=dict(type="number",minimum=4))),
    "zoom": ("Set live magnification and show the lens.", {"factor":dict(type="number",minimum=1,maximum=8)}),
    "note": ("Compatibility command. The lens displays no annotations.", {"text":{"type":"string"}}),
    "select": ("Ask the user to drag a screen rectangle.", {})
}

schemas["c_source_walk"] = ("Teach from verified repository source. Pass an empty function to start at main, then the returned next qualified function on each handoff. Returns the actual body, direct calls, and separate native presentation status.", {"project":docent.TEXT,"function":docent.TEXT})
schemas["c_voice_lesson"] = ("Prepare the four-cue source sidebar and start the independent local narrator. Control follow-ups through c_voice(question/resume). Returns player state, never advance based on chat text.", {"scenes":docent.TEXT,"markdown":docent.TEXT})
schemas["c_voice"] = ("讲前一条 / 上一条 / 再讲上一条: use speak_previous to rewind and speak immediately, including from pause. Control the independent offline Chinese narrator on the existing source sidebar queue. question pauses and can reference an earlier zero-based index; resume replays it. For set_rate pass index 0.75, 1, 1.25, 1.5 or 2 as a string. Empty index otherwise means current.", {"action":{"type":"string","enum":["start","question","resume","skip","skip_block","skip_page","previous","jump","speak_previous","讲前一条","上一条","再讲上一条","stop","cancel","mute","unmute","set_rate","cycle_rate","status"]},"index":docent.TEXT})
schemas.update(docent.TOOLS)

def call(name, args):
    if name=="lesson_read":return deliver(name,[args["ticket"]])
    if name=="lesson_verify":return deliver(name,[args["ticket"]])
    if name=="lesson_neighbors":return deliver(name,[args["panes"]])
    if name=="lesson_image":
        return deliver(name,[args["geometry"]])
    if name not in schemas or set(args) != set(schemas[name][1]):
        raise ValueError("Invalid tool or arguments")
    values = []
    for key, spec in schemas[name][1].items():
        v = args[key]
        if spec["type"] == "number":
            import math
            if type(v) not in (int,float) or not math.isfinite(v) or not spec.get("minimum",-math.inf) <= v <= spec.get("maximum",math.inf):
                raise ValueError(key)
        elif not isinstance(v,str):
            raise ValueError(key)
        values.append(str(v))
    if name=="c_voice_lesson":
        prepared=json.loads(call("c_queue_sidebar",args)["content"][0]["text"])
        import voice_service
        return voice_service.request(inbox,dict(action="start",index="",expected=prepared["token"]))
    if name=="c_voice":
        import voice_service
        return voice_service.request(inbox,args)
    if name=="c_source_walk":
        import source_walk
        return source_walk.run(args,inbox,call)
    if name in docent.TOOLS:
        return docent.run(name,args,inbox,call)
    if name == "circle_functions":
        root=Path(args["project"]).resolve()
        caller=(root / args["source"]).resolve()
        if not caller.is_relative_to(root) or not caller.is_file():
            raise ValueError("Calling source must belong to the project")
        sites=json.loads(args["sites"])
        wanted={site["name"] for site in sites}
        definitions={}
        for unit in sorted(root.rglob("*.c")):
            ast=subprocess.run(["/usr/bin/clang","-I",str(root),"-fsyntax-only","-Xclang","-ast-dump=json",str(unit)],capture_output=True,check=True,cwd=root)
            origin=unit
            for decl in json.loads(ast.stdout).get("inner",[]):
                loc=decl.get("loc",{})
                if loc.get("file"):
                    origin=(root / loc["file"]).resolve()
                symbol=decl.get("name")
                if decl.get("kind")!="FunctionDecl" or symbol not in wanted or not origin.is_relative_to(root):
                    continue
                if decl.get("storageClass")=="static" and unit!=caller:
                    continue
                if any(node.get("kind")=="CompoundStmt" for node in decl.get("inner",[])):
                    definitions[symbol]=str(origin.relative_to(root))+":"+str(loc.get("line","?"))
        keep=[site["box"] for site in sites if site["name"] in definitions]
        result=call("annotate",{"boxes":json.dumps(keep)})
        result["content"].append({"type":"text","text":json.dumps(definitions,ensure_ascii=False)})
        return result
    if name == "fit_source":
        width = args["width"] * args["factor"] + 16
        height = args["height"] * args["factor"] + 16
        frame = dict(x=args["x"]+(args["width"]-width)/2,y=args["y"]+(args["height"]-height)/2,width=width,height=height)
        result=call("frame",frame)
        if not result["isError"]:
            call("zoom",dict(factor=args["factor"]))
        return result
    return deliver(name,values)

def deliver(name,values):
    running = subprocess.run(["/usr/bin/pgrep","-f","^" + __import__("re").escape(str(app / "Contents/MacOS/Lens")) + "$"],stdout=subprocess.DEVNULL).returncode == 0
    if name=="lens_status" and not running:
        return {"content":[{"type":"text","text":json.dumps(dict(renderer_running=False,permission=None,capture_sequence=0,model_subscription=False))}]}
    if not running and (name.startswith("lesson_") or name=="confirm_ink"):
        return {"content":[{"type":"text","text":"Renderer is not running"}],"isError":True}
    if name in ("hide","close") and not running:
        return {"content":[{"type":"text","text":"镜片未运行"}]}
    if not running:
        subprocess.run(["/usr/bin/open","-g",str(app)],check=True)
    inbox.mkdir(mode=0o700, parents=True,exist_ok=True)
    stem = inbox / f"{time.time_ns()}-{uuid.uuid4()}"
    tmp, req, reply = (stem.with_suffix(s) for s in (".tmp",".request",".reply"))
    try:
        if name=="lesson_read":
            # Return private pixels over a local stream. No image bytes enter the filesystem inbox.
            with tempfile.TemporaryDirectory(dir="/tmp",prefix="docent-frame-") as directory, socket.socket(socket.AF_UNIX) as listener:
                address=str(Path(directory)/"read.sock")
                listener.bind(address);listener.listen(1);listener.settimeout(8)
                tmp.write_text(json.dumps([name,*values,address]))
                os.replace(tmp,req)
                conn,_=listener.accept()
                with conn:
                    conn.settimeout(8)
                    with conn.makefile("rb") as stream: response=stream.read(32*1024*1024+1)
                if len(response)>32*1024*1024:raise ValueError("Lens frame too large")
                return {"content":[{"type":"text","text":response.decode()}]}
        tmp.write_text(json.dumps([name,*values]))
        os.replace(tmp,req)
        for _ in range(250):
            if reply.exists():
                message=reply.read_text()
                return {"content":[{"type":"text","text":message or "已清除批注"}],"isError":message.startswith("区域超出")}
            time.sleep(.1)
        raise TimeoutError("Renderer did not acknowledge the command")
    finally:
        for f in (tmp,req,reply):
            f.unlink(missing_ok=True)

for line in sys.stdin:
    request = {}
    try:
        request=json.loads(line)
        if "id" not in request:
            continue
        method=request["method"]
        params=request.get("params",{})
        if method=="initialize":
            supported=("2024-11-05","2025-03-26","2025-06-18","2025-11-25")
            version=params.get("protocolVersion")
            result=dict(protocolVersion=version if version in supported else supported[-1],capabilities={"tools":{}},serverInfo={"name":"teaching-lens","version":"1.1"})
        elif method=="tools/list":
            result={"tools":[dict(name=k,description=d,inputSchema=dict(type="object",properties=p,required=list(p),additionalProperties=False)) for k,(d,p) in schemas.items()]}
        elif method=="tools/call":
            result=call(params["name"],params.get("arguments",{}))
        elif method=="ping":
            result={}
        else:
            raise KeyError(method)
        out={"result":result}
    except Exception as e:
        out={"error":{"code":-32602,"message":str(e)}}
    print(json.dumps(dict(jsonrpc="2.0",id=request.get("id"),**out)),flush=True)
