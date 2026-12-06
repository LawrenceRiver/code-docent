"""Read-only C project discovery and durable, source-linked teaching sessions."""
import base64
import fcntl
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import uuid
from urllib.parse import unquote, urlsplit
import tempfile
import time
from xml.sax.saxutils import escape

TEXT = {"type": "string"}
TOOLS = {
    "c_open": ("Start C mode. Read C sources, headers and example data, resolve main and project definitions. Show all of main. Use returned evidence to author a short Chinese opening (purpose, inputs, result and one verified example), semantic blocks, a project-function recap and individual definitions via c_plan.", {"project": TEXT}),
    "c_bind": ("Bind real editor captures to indexed functions. views is JSON keyed by file:function. Each entry has image (local PNG crop before magnification), anchor (absolute line number), center (that row center y), x (column zero), advance and pitch; coordinates in logical points of the 914-square source crop. Show main after binding.", {"views": TEXT}),
    "c_plan": ("Install project-specific narration, leaving the overview visible. JSON array of scenes {phase, function, start, end, speech, symbol?}. Phases in order: overview, block(s), recap, definition(s). Lines are absolute and inclusive. Use file:function for ambiguous names. Describe business outcomes and distinguish typedefs, enum values, project functions and library calls.", {"scenes": TEXT}),
    "c_neighbors": ("Show three real C definitions simultaneously without advancing. Supply names as a JSON array of three names, one anchor name, or [] for the current function. Adjacent definitions use file order (main file first, remaining paths sorted), then declaration line. Edges backfill. Return via c_view(context).", {"names":TEXT}),
    "c_view": ("Only for an explicit detail request: focus zooms into this scene; context restores the full-function view at the same lesson index.",{"mode":{"type":"string","enum":["focus","context"]}}),
    "lens_read": ("Read only the currently displayed lens interior as an MCP image. Pass the fresh scene ticket for live verification before speaking, or an empty ticket to inspect the visible lens without speech. Inspect image and metadata before c_release.", {"ticket":TEXT}),
    "c_release": ("Only immediately before speech: consume the one-use ticket after verifying the foreground editor document and actual rendered scene again. Speak only the returned speech. A failure or expired ticket requires presenting the scene again.",{"ticket":TEXT}),
    "c_queue_jump": ("Present a chosen semantic block at its first cue, including a currently active block. Pass the current token and a zero-based cue index.",{"token":TEXT,"index":TEXT}),
    "c_queue_question": ("Pause for a question and point back to its zero-based scene index in this queue. Pass the live token; a fresh token invalidates prior playback events. Resume repeats this scene. Do not synthesize an ended event from text, timing or the aside ending.", {"token":TEXT,"index":TEXT}),
    "c_word_cue": ("On an actual host word-boundary or explicit spoken handoff, append one symbol outline in the active source-sidebar scene. Ordinals start at 1 after the initial mark. Send the current scene token and the exact source identifier.", {"token":TEXT,"ordinal":TEXT,"symbol":TEXT}),
    "c_queue_sidebar": ("Prepare a source-based queue, export its current four entries to a local Markdown path and automatically apply only its first native ink mark. Send c_playback ended/skip/stop to update it. An ink receipt does not verify visibility or audio.", {"scenes":TEXT,"markdown":TEXT}),
    "c_queue_prepare": ("Prepare a sentence-level queue on the current project. JSON scenes carry a bound function, phase, inclusive start/end, speech and optional symbol or marks. Clears old ink and returns an opaque ready token.", {"scenes":TEXT}),
    "c_playback": ("Prepare four scene packets with start. Only begin with the ready token presents the first packet. Verify its ticket via lens_read and c_release. On actual playback completion send ended with playback_token; the next packet stays dark until begin. Skip or stop invalidates the old token.", {"event":{"type":"string","enum":["start","begin","ended","resume","skip","skip_block","skip_page","previous","stop"]},"token":TEXT}),
    "c_step": ("Move one scene for next/skip/我懂了, return to first, or repeat. Do not speak. Inspect lens_read, then call c_release immediately before speech. In a continuous tour use c_playback for automatic handoffs.", {"action": TEXT}),
    "c_aside": ("Answer a follow-up, example or format question on the same scene. Provide speech and a short system-font note for the reserved blank margin. No cursor advancement.", {"speech": TEXT, "note": TEXT}),
}

def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()

def index_project(root):
    sources, data, definitions = {}, {}, {}
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root)
        if any(p.startswith(".") or p in {"build","node_modules"} for p in rel.parts) or path.is_symlink() or not path.is_file():
            continue
        if path.suffix.lower() not in {".c",".h",".txt",".csv"} or path.stat().st_size > 512_000:
            continue
        if any(term in path.stem.lower() for term in ("password","credential","secret","token")):
            continue
        text = path.read_text(encoding="utf-8-sig",errors="replace")
        (sources if path.suffix in {".c",".h"} else data)[str(rel)] = text
    for file,text in sources.items():
        if not file.endswith(".c"):
            continue
        unit = root / file
        cmd = ["/usr/bin/clang","-I",str(root),"-fsyntax-only","-Xclang","-ast-dump=json",str(unit)]
        ast = subprocess.run(cmd,cwd=root,capture_output=True)
        if ast.returncode:
            raise ValueError(ast.stderr.decode(errors="replace")[:2000])
        origin = unit
        for decl in json.loads(ast.stdout).get("inner",[]):
            loc = decl.get("loc",{})
            if loc.get("file"):
                origin = (root / loc["file"]).resolve()
            if decl.get("kind") != "FunctionDecl" or not origin.is_relative_to(root):
                continue
            body = next((n for n in decl.get("inner",[]) if n.get("kind")=="CompoundStmt"),None)
            name = str(origin.relative_to(root))
            if body is None or name not in sources:
                continue
            raw = sources[name].encode()
            bounds = decl["range"]
            def line(edge):
                return raw[:bounds[edge]["offset"]].count(b"\n")+1
            definitions[name+":"+decl["name"]] = dict(file=name,start=line("begin"),end=line("end"))
    mains = [k for k in definitions if k.endswith(":main")]
    if len(mains)!=1:
        raise ValueError("Select a C project containing exactly one main definition")
    return sources,data,definitions,mains[0]

def resolve(name, defs):
    candidates=[k for k in defs if k==name or k.split(":")[-1]==name]
    if len(candidates)!=1:
        raise ValueError("Unknown or ambiguous function: "+name)
    return candidates[0]

def validate(scenes, state):
    phases=[s["phase"] for s in scenes]
    if phases.count("overview")!=1 or phases.count("recap")!=1 or phases[0]!="overview" or "block" not in phases:
        raise ValueError("Provide an overview, semantic blocks and one recap")
    order=["overview","block","recap","definition"]
    if phases!=sorted(phases,key=order.index):
        raise ValueError("Order scenes by overview, blocks, recap, definitions")
    for s in scenes:
        key=resolve(s["function"],state["defs"])
        d=state["defs"][key]
        if s["phase"]!="definition" and key!=state["main"]:
            raise ValueError("Opening and recap must use main")
        if not d["start"]<=s["start"]<=s["end"]<=d["end"] or not s["speech"].strip():
            raise ValueError("Invalid source range or missing narration")
        if s["phase"]=="overview" and (s["start"],s["end"])!=(d["start"],d["end"]):
            raise ValueError("Overview must show the entire main definition")
        s["function"]=key
        if s.get("symbol"):
            lines=state["sources"][d["file"]].splitlines()
            if not any(s["symbol"] in x for x in lines[s["start"]-1:s["end"]]):
                raise ValueError("Symbol does not occur in block")

def scene_bounds(state,scene,note=""):
    """Source ink bounds in the original editor crop, before the lens optics."""
    if scene["phase"] in {"overview","recap"}:
        return []
    definition=state["defs"][scene["function"]]
    rows=state["sources"][definition["file"]].splitlines()
    view=state["views"][scene["function"]]
    start,end=scene["start"],scene["end"]
    selected=[row.expandtabs(4).rstrip() for row in rows[start-1:end]]
    visible=[row for row in selected if row.strip()]
    left=view["x"]+min((len(row)-len(row.lstrip()) for row in visible),default=0)*view["advance"]
    right=view["x"]+max(map(len,selected),default=1)*view["advance"]
    top=view["center"]+(start-view["anchor"]-0.5)*view["pitch"]
    bottom=top+(end-start+1)*view["pitch"]
    return [left,top,max(1,right-left),bottom-top]

def render(state,scene,note,target):
    d=state["defs"][scene["function"]]
    lines=state["sources"][d["file"]].splitlines()
    view=state["views"][scene["function"]]
    path=Path(view["image"])
    png=path.read_bytes()
    if png[:8]!=bytes.fromhex("89504e470d0a1a0a"):raise ValueError("Expected PNG editor capture")
    width=int.from_bytes(png[16:20],"big")
    height=int.from_bytes(png[20:24],"big")
    if width!=height:raise ValueError("Capture must match the square lens frame")
    if scene["phase"]=="overview" and not note and not scene.get("members"):
        target.write_bytes(png)
        return
    image=base64.b64encode(png).decode("ascii")
    svg=[f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="{width}" height="{height}" viewBox="0 0 914 914"><image width="914" height="914" xlink:href="data:image/png;base64,{image}"/>']
    pitch=view["pitch"];advance=view["advance"];x0=view["x"]
    def row_y(line):return view["center"]+(line-view["anchor"])*pitch
    first,last=scene["start"],scene["end"]
    if scene["phase"] in {"block","definition"} and scene.get("outline",True):
        top=row_y(first)-pitch/2
        bottom=row_y(last)+pitch/2
        if top<66 or bottom>848:raise ValueError("Semantic block outside the clear capture area; bind a better view or shorten the semantic range")
        left,_,width,_=scene_bounds(state,scene)
        right=left+width+4
        svg.append(f'<rect x="{left-4}" y="{top}" width="{right-left+4}" height="{bottom-top}" rx="5" fill="#ffd87a" fill-opacity=".055" stroke="#eec57b" stroke-width="1.2"/>')
    marks=scene.get("marks",[]) or ([{"kind":"box","symbol":scene["symbol"]}] if scene.get("symbol") else [])
    for mark in marks:
        sym=mark["symbol"]
        match=next((i for i in range(first,last+1) if mark.get("line",i)==i and sym in lines[i-1]),None)
        if match is None:raise ValueError("Symbol outside bound scene")
        x=x0+lines[match-1].expandtabs(4).index(sym)*advance-2
        y=row_y(match);w=len(sym)*advance+4
        if mark["kind"]=="arrow":
            svg.append(f'<path d="M{x-22},{y-7} Q{x-12},{y-8} {x-2},{y} l-5,-6 m5,6 l-7,1" fill="none" stroke="#8de1cf" stroke-width="1.4"/>')
        elif mark["kind"]=="circle":
            svg.append(f'<path d="M{x+7},{y+7} Q{x-7},{y+8} {x},{y-5} Q{x+1},{y-10} {x+w*.6},{y-8} Q{x+w+7},{y-10} {x+w+1},{y+3} Q{x+w},{y+10} {x+5},{y+7}" fill="none" stroke="#ffd28a" stroke-linecap="round"/>')
        else:
            svg.append(f'<rect x="{x}" y="{y-pitch*.43}" width="{w}" height="{pitch*.86}" rx="4" fill="none" stroke="#83dacf"/>')
    note=note or scene.get("note","")
    if note:
        if len(note)>32 or "\n" in note:raise ValueError("Margin note must fit on one line")
        need=len(note)*13+16
        spot=None
        limits=scene_bounds(state,scene)
        margin_left,margin_right=(limits[0],limits[0]+limits[2]) if limits else (460,838)
        candidates=range(first,last+1) if limits else range(1,len(lines)+1)
        for line in sorted(candidates,key=lambda i:abs(i-first)):
            cy=row_y(line)
            left=max(margin_left,x0+len(lines[line-1].expandtabs(4))*advance+8)
            if 72<cy<842 and left+need<=margin_right:
                spot=(left,cy+4);break
        if not spot:raise ValueError("No blank margin fits the note; shorten it")
        svg.append(f'<text x="{spot[0]}" y="{spot[1]}" font-family="PingFang SC,-apple-system,BlinkMacSystemFont,sans-serif" font-weight="400" font-size="13" fill="#8de1cf">{escape(note)}</text>')
    members=scene.get("members",[])
    if members:
        if not isinstance(members,list) or any(not isinstance(v,str) or not v.strip() for v in members):
            raise ValueError("Expected concrete collection member names")
        label="、".join(members)
        need=16*sum(1 if ord(c)>127 else .65 for c in label)+18
        for line in range(d["start"],d["end"]+1):
            y=row_y(line)
            left=max(405,x0+len(lines[line-1].expandtabs(4))*advance+20)
            if 78<y<832 and left+need<840:
                svg.append(f'<text x="{left}" y="{y+4}" font-family="PingFang SC,sans-serif" font-size="15" fill="#8de1cf">{escape(label)}</text>')
                break
        else:raise ValueError("No empty source margin for these collection members")
    svg.append("</svg>")
    renderer=shutil.which("rsvg-convert") or "/opt/homebrew/bin/rsvg-convert"
    subprocess.run([renderer,"-o",str(target)],input="".join(svg).encode(),check=True)

def verify_editor(project,file,expected_source,background=False):
    root=Path(project).resolve(strict=True)
    target=(root/file).resolve(strict=True)
    if not target.is_relative_to(root) or target.read_text(encoding="utf-8-sig",errors="replace")!=expected_source:
        raise ValueError("Source changed or project mismatch; reopen and rebind")
    script = """
tell application "System Events"
    set editor to first application process whose frontmost is true
    if bundle identifier of editor is not "com.microsoft.VSCode" then return ""
    return value of attribute "AXDocument" of front window of editor
end tell"""
    if background:
        script=script.replace("first application process whose frontmost is true", 'first application process whose bundle identifier is "com.microsoft.VSCode"')
    raw=subprocess.run(["/usr/bin/osascript","-e",script],capture_output=True,text=True,check=True,timeout=2).stdout.strip()
    url=urlsplit(raw)
    if url.scheme!="file" or url.netloc not in ("","localhost") or Path(unquote(url.path)).resolve()!=target:
        raise ValueError("Foreground editor does not show the requested project file")

def check_receipt(reply,ticket,phase,deadline):
    expected=phase+" "+ticket
    if time.time()>deadline or reply.get("isError") or reply.get("content",[{}])[0].get("text")!=expected:
        raise ValueError("Visual verification failed or expired; present the scene again")

def scene_boundary(scene):
    return (scene["function"],scene.get("page",scene["function"]),scene.get("block",(scene["start"],scene["end"])))


def previous_block(queue):
    scenes=queue["playlist"];i=queue["items"][0]["index"]
    current=scene_boundary(scenes[i])
    while i>=0 and scene_boundary(scenes[i])==current:i-=1
    if i<0:return None
    previous=scene_boundary(scenes[i])
    while i>0 and scene_boundary(scenes[i-1])==previous:i-=1
    return i


def run(name,args,inbox,send,*,player_callback=False):
    inbox.mkdir(parents=True,exist_ok=True)
    path=inbox/"code-docent-session.json"
    with (inbox/"code-docent.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        state=json.loads(path.read_text()) if path.exists() else {}
        permit=inbox/"pending-speech.json"
        pending=json.loads(permit.read_text()) if permit.exists() else {}
        playback=inbox/"playback-token"
        queue_dir=inbox/"speech-queue"
        manifest=queue_dir/"queue.json"
        queued=None
        if manifest.exists() and name not in {"c_playback","c_queue_prepare","c_queue_sidebar","c_word_cue","c_queue_question","c_queue_jump","lens_read","c_release"}:
            raise ValueError("Stop the active speech queue before changing the scene")
        if name in {"c_playback","c_queue_prepare","c_queue_sidebar","c_word_cue","c_queue_question","c_queue_jump"}:
            custom=json.loads(args["scenes"]) if name in {"c_queue_prepare","c_queue_sidebar"} else None
            event="start" if custom is not None else ({"c_queue_question":"question","c_queue_jump":"jump","c_word_cue":"word"}.get(name) or args["event"])
            queue=json.loads(manifest.read_text()) if manifest.exists() else {}
            playlist=custom if custom is not None else (state.get("scenes",[]) if event=="start" else queue.get("playlist",[]))
            sidebar=args.get("markdown") if event=="start" else queue.get("markdown")
            if sidebar:
                out=Path(sidebar).expanduser()
                if not out.is_absolute() or out.suffix.lower()!=".md" or not out.parent.is_dir():
                    raise ValueError("Choose an absolute local Markdown file")
            def publish(status):
                if not sidebar:return
                points=[];last=None;active=queue["items"][0]["index"]
                for i,scene in enumerate(playlist):
                    boundary=scene_boundary(scene)
                    if boundary!=last:
                        points.append(dict(index=i,title=scene.get("title") or f'{scene["function"]} · {scene["start"]}–{scene["end"]}'))
                        last=boundary
                    if i==active:selected=points[-1]["index"]
                card=queue["items"][0]["scene"].get("visual",{})
                record=inbox/"teaching-points.json";tmp=record.with_suffix(".tmp")
                tmp.write_text(json.dumps(dict(points=points,selected=selected,visual=card,token=queue["token"])))
                os.replace(tmp,record)
                rows=["# 讲解队列",""]
                for j,entry in enumerate(queue["items"]):
                    cue=entry["scene"]
                    label=status if j==0 else "已预备"
                    rows+= [f'**{label}** · `{cue["function"].rsplit(":",1)[0]}:{cue["start"]}–{cue["end"]}`',"",cue.get("spoken_text",cue["speech"]),""]
                    for label,field in (("代码","code"),("数据与字段","data"),("例子","example"),("结果","result")):
                        value=cue.get("details",{}).get(field)
                        if value:rows.extend([f"- {label}：{value}"])
                    if cue.get("members"):rows.append("- 成员："+"、".join(cue["members"]))
                    rows.append("")
                fd,tmp=tempfile.mkstemp(dir=out.parent)
                with os.fdopen(fd,"w") as stream:stream.write("\n".join(rows))
                os.replace(tmp,out)
            if custom is not None:
                if not isinstance(custom,list) or not custom:raise ValueError("Expected a nonempty scene list")
                for item in custom:
                    if name=="c_queue_sidebar":
                        from voice_service import spoken_text
                        item["spoken_text"]=spoken_text(item);item.pop("readings",None)
                    key=resolve(item["function"],state["defs"]);item["function"]=key
                    d=state["defs"][key]
                    if not (key in state["views"] and d["start"]<=item["start"]<=item["end"]<=d["end"] and item["speech"].strip()):
                        raise ValueError("Invalid queued target or speech")
            def response(**values):
                return {"content":[{"type":"text","text":json.dumps(values)}]}
            def save_queue():
                tmp=manifest.with_suffix(".tmp");tmp.write_text(json.dumps(queue));os.replace(tmp,manifest)
            surface_path=inbox/"source-surface.json"
            surface={}
            def cache_marks(boxes):
                if not surface:surface.update(json.loads(surface_path.read_text()))
                surface.update(boxes=boxes,revision=uuid.uuid4().hex)
                tmp=surface_path.with_suffix(".tmp");tmp.write_text(json.dumps(surface));os.replace(tmp,surface_path)
                for old in inbox.glob("source-cache-*.png"):
                    if old.name!="source-cache-"+surface["sha256"]+".png":old.unlink(missing_ok=True)
            geometry_ticket=[]
            def neutral(key,members=None):
                view=state["views"][key]
                image=Path(view["image"]).read_bytes()
                raster=inbox/"lesson.png"
                if members:
                    d=state["defs"][key]
                    render(state,dict(function=key,start=d["start"],end=d["end"],phase="overview",members=members),"",raster)
                    image=raster.read_bytes()
                else:raster.write_bytes(image)
                definition=state["defs"][key]
                geometry=dict(bounds=[],ticket=uuid.uuid4().hex,expires=time.time()+12,
                              target=[state["project"],definition["file"],definition["start"],definition["end"]],
                              reference=view["image"],sha256=hashlib.sha256(image).hexdigest())
                if "screenOrigin" in view:geometry["origin"]=view["screenOrigin"]
                geometry_ticket[:]=[geometry["ticket"]]
                if sidebar:
                    cache=inbox/("source-cache-"+geometry["sha256"]+".png")
                    if not cache.exists():
                        tmp=cache.with_suffix(".tmp");tmp.write_bytes(image);os.replace(tmp,cache)
                    surface.clear();surface.update(geometry)
                    return "source prepared"
                ack=send("lesson_image",{"geometry":json.dumps(geometry)})
                return ack["content"][0]["text"]
            def source_box(item,symbol):
                view=state["views"][item["function"]]
                file=state["defs"][item["function"]]["file"]
                left,top,width,height=scene_bounds(state,dict(item,phase="block"))
                if symbol:
                    rows=state["sources"][file].splitlines()[item["start"]-1:item["end"]]
                    offset=next(i for i,row in enumerate(rows) if re.search(r"(?<!\w)"+re.escape(symbol)+r"(?!\w)",row))
                    row=rows[offset].expandtabs(4)
                    top+=offset*view["pitch"];height=view["pitch"]
                    left=view["x"]+re.search(r"(?<!\w)"+re.escape(symbol)+r"(?!\w)",row).start()*view["advance"]
                    width=len(symbol)*view["advance"]
                _,_,w,h,z=json.loads((inbox/"placement.json").read_text())
                return [(left-w/2)*z+w/2,(top-h/2)*z+h/2,width*z,height*z]
            if event=="stop" and not queue:return response(stopped=True)
            if event!="start" and not queue:
                raise ValueError("No prepared queue")
            if event not in {"start","stop"} and (not args["token"] or args["token"]!=queue.get("token")):
                raise ValueError("Stale queue event")
            if event=="word":
                if not sidebar or queue["phase"]!="active":raise ValueError("No active source scene")
                if int(args["ordinal"])!=queue.get("word",0)+1:raise ValueError("Out-of-order word event")
                item=queue["items"][0]["scene"]
                file=state["defs"][item["function"]]["file"]
                if (Path(state["project"])/file).read_text(encoding="utf-8-sig")!=state["sources"][file]:raise ValueError("Source changed")
                if not re.fullmatch(r"[A-Za-z_]\w*",args["symbol"]):raise ValueError("Expected source identifier")
                box=source_box(item,args["symbol"])
                boxes=queue["boxes"]+[box] if box not in queue["boxes"] else queue["boxes"]
                cache_marks(boxes)
                queue.update(word=int(args["ordinal"]),boxes=boxes);save_queue()
                return response(index=queue["items"][0]["index"],word=queue["word"],marks=len(boxes))
            if event in {"question","resume"} and not sidebar:
                raise ValueError("Source sidebar required for question handoff")
            if event=="resume" and queue["phase"]!="question":
                raise ValueError("No paused question")
            if event=="begin":
                if queue["phase"]!="ready":raise ValueError("Scene already begun")
                queued=queue["items"][0]
                state["continuous"]=True
                queue.update(phase="active",token=uuid.uuid4().hex)
                save_queue()
                name="queued_begin"
            else:
                owner=inbox/"voice-owner"
                if event=="ended" and not player_callback and owner.exists() and owner.read_text()==args["token"]:
                    raise ValueError("Only the local player may finish this cue")
                if event=="ended" and (queue["phase"]!="active" or not playback.exists() or playback.read_text()!=args["token"]):
                    raise ValueError("Playback was not released")
                if event not in {"start","stop","ended","resume","question","jump","skip","skip_block","skip_page","previous"}:raise ValueError("Unknown queue event")
                cursor=0 if event=="start" else queue["items"][0]["index"]+1
                hold_after_skip=event in {"skip_block","skip_page","previous"} and queue["phase"]=="question"
                if event=="previous":
                    cursor=previous_block(queue)
                    if cursor is None:return response(boundary="first_block",token=queue["token"])
                elif event in {"skip_block","skip_page"}:
                    def boundary(scene):
                        page=(scene["function"],scene.get("page",scene["function"]))
                        if event=="skip_page":return page
                        return page+(scene.get("block",(scene["start"],scene["end"])),)
                    current=boundary(playlist[cursor-1])
                    while cursor<len(playlist) and boundary(playlist[cursor])==current:cursor+=1
                if event=="jump":
                    cursor=int(args["index"])
                    if not 0<=cursor<len(playlist):raise ValueError("Unknown block")
                    while cursor and scene_boundary(playlist[cursor-1])==scene_boundary(playlist[cursor]):cursor-=1
                if event=="resume":cursor-=1
                if event=="question":
                    cursor=int(args["index"])
                    if not 0<=cursor<=queue["items"][0]["index"]:raise ValueError("Question must refer to an existing or earlier scene")
                permit.unlink(missing_ok=True);playback.unlink(missing_ok=True)
                if event=="question" and cursor==queue["items"][0]["index"] and queue["phase"] in {"ready","active","question"}:
                    queue.update(phase="question",token=uuid.uuid4().hex)
                    save_queue();publish("追问中 · 保留原句")
                    return response(index=cursor,ready=len(queue["items"]),token=queue["token"],paused=True)
                key=queue["items"][0]["scene"]["function"] if queue and queue["phase"]=="active" else None
                if event=="start" and not key:key=state["main"]
                cleared=neutral(key) if key and not (sidebar and event=="ended" and cursor>=len(playlist)) else None
                if sidebar and event!="stop" and cursor>=len(playlist):
                    queue.update(phase="finished",token=uuid.uuid4().hex)
                    save_queue();publish("已结束")
                    return response(finished=True,clear_receipt=cleared)
                if event=="start" or event=="stop" or cursor>=len(playlist):
                    shutil.rmtree(queue_dir,ignore_errors=True)
                    if sidebar and (event=="stop" or cursor>=len(playlist)):
                        if event=="stop":cache_marks([])
                        publish("已停止" if event=="stop" else "已结束")
                    if event=="stop":return response(stopped=True,clear_receipt=cleared)
                    if cursor>=len(playlist):return response(finished=True,clear_receipt=cleared)
                queue_dir.mkdir(exist_ok=True)
                items=[]
                for i in range(cursor,min(cursor+4,len(playlist))):
                    item=playlist[i]
                    frame=queue_dir/f"{i}.png"
                    if not frame.exists():render(state,item,"",frame)
                    items.append(dict(index=i,scene=item))
                for frame in queue_dir.glob("*.png"):
                    if int(frame.stem)<cursor:frame.unlink()
                queue=dict(playlist=playlist,items=items,phase="ready",token=uuid.uuid4().hex)
                if sidebar:queue["markdown"]=sidebar
                save_queue()
                if sidebar:
                    publish("已预备")
                    item=items[0]["scene"];key=item["function"];view=state["views"][key]
                    file=state["defs"][key]["file"]
                    # Source-sidebar mode presents a bound local view, independently of the user's front app.
                    target=(Path(state["project"])/file).resolve(strict=True)
                    if target.read_text(encoding="utf-8-sig",errors="replace")!=state["sources"][file]:
                        raise ValueError("Bound source has changed")
                    neutral(key,item.get("members"))
                    queue["drawing_ticket"]=geometry_ticket[0]
                    box=source_box(item,item.get("symbol"))
                    surface["target"]=[state["project"],file,item["start"],item["end"]]
                    cache_marks([box])
                    if event=="question" or hold_after_skip:
                        queue.update(phase="question",word=0,boxes=[box]);save_queue()
                        publish("已暂停" if hold_after_skip else "追问中 · 保留原句")
                        return response(index=cursor,ready=len(items),token=queue["token"],paused=True,ink=True)
                    queue.update(phase="active",word=0,boxes=[box]);save_queue()
                    playback.write_text(queue["token"]);publish("当前 · 后台已处理")
                    following=cursor+len(items)
                    if following<len(playlist):
                        render(state,playlist[following],"",queue_dir/f"{following}.png")
                    return response(ready=len(items),index=cursor,token=queue["token"],speech=item["speech"],ink=True,surface="cached",visibility_verified=False,audio_verified=False)
                return response(ready=len(items),index=cursor,token=queue["token"],clear_receipt=cleared)
        elif name not in {"lens_read","c_release"}:
            shutil.rmtree(queue_dir,ignore_errors=True)
            state["continuous"]=False
        if name not in {"lens_read","c_release"}:
            playback.unlink(missing_ok=True)
        if name=="lens_read":
            token=args["ticket"]
            if token and (token!=pending.get("ticket") or pending["generation"]!=state.get("generation") or time.time()>pending["deadline"]):
                raise ValueError("Stale frame ticket")
            if token:verify_editor(state["project"],pending["file"],state["sources"][pending["file"]])
            response=send("lesson_read",{"ticket":token})
            frame=json.loads(response["content"][0]["text"])
            pixels=frame.pop("image",None)
            if not pixels or frame.get("source")!="live":
                if token:permit.unlink(missing_ok=True)
                return {"content":[{"type":"text","text":json.dumps(frame,ensure_ascii=False)}]}
            if token and frame.get("matched") and frame.get("ticket")==token and frame["source"]=="live":
                pending["read_at"]=time.time()
                temp=permit.with_suffix(".tmp");temp.write_text(json.dumps(pending));os.replace(temp,permit)
            elif token:
                permit.unlink(missing_ok=True)
            return {"content":[{"type":"text","text":json.dumps(frame,ensure_ascii=False)},{"type":"image","mimeType":"image/png","data":pixels}]}
        permit.unlink(missing_ok=True)
        if name=="c_release":
            token=args["ticket"]
            if not pending or token!=pending["ticket"] or pending["generation"]!=state.get("generation") or time.time()>pending["deadline"]:
                raise ValueError("No fresh matching presentation; no speech released")
            if "read_at" not in pending or not 0<=time.time()-pending["read_at"]<=3:raise ValueError("Fresh verified lens image required")
            file=pending["file"]
            verify_editor(state["project"],file,state["sources"][file])
            receipt=send("lesson_verify",{"ticket":token})
            check_receipt(receipt,token,"visible",pending["deadline"])
            verify_editor(state["project"],file,state["sources"][file])
            check_receipt(receipt,token,"visible",pending["deadline"])
            handoff={}
            if state.get("continuous"):
                if not manifest.exists():raise ValueError("Queue invalidated")
                queue=json.loads(manifest.read_text())
                if queue["phase"]!="active" or queue["token"]!=token:raise ValueError("Stale queue release")
                playback.write_text(token)
                handoff["playback_token"]=token
            return {"content":[{"type":"text","text":json.dumps({**handoff,"speech":pending["speech"],"file":file,"lines":pending["lines"],"released":True},ensure_ascii=False)}]}
        evidence=None
        old_generation=state.get("generation","")
        mode="synchronous"
        if name=="c_open":
            root=Path(args["project"]).expanduser().resolve(strict=True)
            sources,data,defs,main=index_project(root)
            d=defs[main]
            library=inbox/"lessons";library.mkdir(exist_ok=True)
            saved=library/(digest(str(root))+".json")
            if saved.exists():state=json.loads(saved.read_text())
            same=state.get("project")==str(root) and state.get("sources")==sources and state.get("data")==data and all(Path(v["image"]).is_file() for v in state.get("views",{}).values())
            scenes=state["scenes"] if same else [dict(phase="overview",function=main,start=d["start"],end=d["end"],speech="")]
            state=dict(project=str(root),sources=sources,data=data,defs=defs,main=main,scenes=scenes,index=0,views=state.get("views",{}) if same else {})
            evidence=dict(sources=sources,example_data=data,definitions=defs)
        elif not state:
            raise ValueError("Open a C project first")
        elif name=="c_neighbors":
            names=json.loads(args["names"])
            if not isinstance(names,list) or len(names) not in (0,1,3):
                raise ValueError("Choose one anchor or three distinct definitions")
            defs=state["defs"]; mainfile=defs[state["main"]]["file"]
            ordered=sorted(defs,key=lambda k:(defs[k]["file"]!=mainfile,defs[k]["file"],defs[k]["start"]))
            if len(ordered)<3:raise ValueError("This project contains fewer than three definitions")
            if len(names)==3:
                keys=[resolve(n,defs) for n in names]
                if len(set(keys))!=3:raise ValueError("Choose three distinct definitions")
            else:
                anchor=resolve(names[0],defs) if names else state["scenes"][state["index"]]["function"]
                start=max(0,min(ordered.index(anchor)-1,len(ordered)-3))
                keys=ordered[start:start+3]
            panes=[]
            for key in keys:
                d=defs[key]
                rows=state["sources"][d["file"]].splitlines()[d["start"]-1:d["end"]]
                panes.append({"title":f'{key}  ·  {d["start"]}–{d["end"]}',"code":"\n".join(rows)})
            # Snapshot all three definitions at once; preparing further scenes never touches these views.
            result=send("lesson_neighbors",{"panes":json.dumps(panes,ensure_ascii=False)})
            if result["content"][0]["text"]!="three definitions visible":raise RuntimeError(result)
            return {"content":[{"type":"text","text":json.dumps({"functions":keys,"index":state["index"],"visual":"three definitions visible"})}]}
        elif name=="c_view":
            if args["mode"] not in ("focus","context"):raise ValueError("Unknown view mode")
            state["focus"]=args["mode"]=="focus"
        elif name=="c_bind":
            views=json.loads(args["views"])
            for key,view in views.items():
                resolve(key,state["defs"])
                if not Path(view["image"]).is_file():raise ValueError("Missing local capture")
            state["views"]=views
        elif name=="c_plan":
            scenes=json.loads(args["scenes"]);validate(scenes,state)
            state.update(scenes=scenes,index=0)
        elif name=="c_step":
            action=args["action"]
            if action in {"next","skip","我懂了"}:
                if state["index"]+1==len(state["scenes"]):
                    raise ValueError("End of prepared walkthrough")
                state["index"]+=1
            elif action=="first": state["index"]=0
            elif action!="repeat": raise ValueError("Unknown action")
        if name not in {"c_view","c_aside"}:state["focus"]=False
        scene=queued["scene"] if queued is not None else state["scenes"][state["index"]]
        note=args["note"] if name=="c_aside" else ""
        speech=args["speech"] if name=="c_aside" else scene["speech"]
        target=inbox/"lesson.png"
        if scene["function"] not in state.get("views",{}):
            if name!="c_open":raise ValueError("Bind a real editor capture for this function first")
            state["generation"]=uuid.uuid4().hex
            temp=path.with_suffix(".tmp");temp.write_text(json.dumps(state));os.replace(temp,path)
            response=dict(visual="awaiting_editor_capture",evidence=evidence,function=state["main"])
            return {"content":[{"type":"text","text":json.dumps(response,ensure_ascii=False)}]}
        cache=inbox/"lookahead"
        cache.mkdir(exist_ok=True)
        prepared=cache/(old_generation+".png")
        if queued is not None:
            shutil.copyfile(queue_dir/f"{queued['index']}.png",target)
            mode="queued"
        elif name=="c_step" and args["action"] in {"next","我懂了"} and prepared.exists():
            os.replace(prepared,target)
            mode="prefetch-hit"
        else:
            render(state,scene,note,target)
            if old_generation: mode="fallback" if name=="c_step" and args["action"]=="next" else "invalidated"
        geometry={"bounds":scene_bounds(state,scene,note) if state.get("focus") else []}
        view=state["views"][scene["function"]]
        if "screenOrigin" in view:geometry["origin"]=view["screenOrigin"]
        file=state["defs"][scene["function"]]["file"]
        verify_editor(state["project"],file,state["sources"][file])
        ticket=queue["token"] if queued is not None else uuid.uuid4().hex
        deadline=time.time()+12
        geometry.update(ticket=ticket,sha256=hashlib.sha256(target.read_bytes()).hexdigest(),
                        target=[state["project"],file,scene["start"],scene["end"]],expires=time.time()+12,reference=view["image"])
        ack=send("lesson_image",{"geometry":json.dumps(geometry)})
        if queued is not None and ack["content"][0]["text"]!="presented "+ticket:
            return {"content":[{"type":"text","text":json.dumps(dict(presented=False,renderer=ack["content"][0]["text"],lines=[scene["start"],scene["end"]],token=ticket))}]}
        check_receipt(ack,ticket,"presented",deadline)
        state["generation"]=uuid.uuid4().hex
        temp=path.with_suffix(".tmp")
        temp.write_text(json.dumps(state,ensure_ascii=False));os.replace(temp,path)
        library=inbox/"lessons";library.mkdir(exist_ok=True)
        saved=library/(digest(state["project"])+".json")
        draft=saved.with_suffix(".tmp");draft.write_text(json.dumps(state,ensure_ascii=False));os.replace(draft,saved)
        for cached in cache.glob("*.png"):
            cached.unlink(missing_ok=True)
        if queued is None and state["index"]+1<len(state["scenes"]):
            subprocess.Popen([sys.executable,"-B",__file__,"prepare",str(path),state["generation"]],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
        pending=dict(ticket=ticket,generation=state["generation"],deadline=deadline,file=file,lines=[scene["start"],scene["end"]],speech=speech)
        temp=permit.with_suffix(".tmp");temp.write_text(json.dumps(pending));os.replace(temp,permit)
        reply=dict(ticket=ticket,preparation=mode,generation=state["generation"],index=queued["index"] if queued is not None else state["index"],phase=scene["phase"],function=scene["function"],lines=[scene["start"],scene["end"]],visual="presented")
        if evidence: reply["evidence"]=evidence
        return {"content":[{"type":"text","text":json.dumps(reply,ensure_ascii=False)}]}

def prepare(path,generation):
    state=json.loads(path.read_text())
    if state["generation"]!=generation:return
    cache=path.parent/"lookahead"
    fd,filename=tempfile.mkstemp(dir=cache,suffix=".pending")
    os.close(fd)
    temp=Path(filename)
    try:
        render(state,state["scenes"][state["index"]+1],"",temp)
        with (path.parent/"code-docent.lock").open("a") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            if json.loads(path.read_text())["generation"]==generation:
                os.replace(temp,cache/(generation+".png"))
    finally:
        temp.unlink(missing_ok=True)

if __name__=="__main__" and sys.argv[1]=="prepare":
    prepare(Path(sys.argv[2]),sys.argv[3])
