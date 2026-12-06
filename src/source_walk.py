"""Source-only walkthrough, independent of screen capture and audio clocks."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import time
import uuid
from xml.sax.saxutils import escape

import docent


def tour(root):
    sources, _, defs, main = docent.index_project(root)
    by_name = {key.split(":")[-1]: key for key in defs}
    edges = {}
    for file in sorted({d["file"] for d in defs.values()}):
        ast = subprocess.check_output(["/usr/bin/clang", "-I", str(root), "-fsyntax-only",
                                       "-Xclang", "-ast-dump=json", str(root / file)])
        def visit(node):
            yield node
            for child in node.get("inner", []):
                yield from visit(child)
        for declaration in json.loads(ast)["inner"]:
            key = file + ":" + declaration.get("name", "")
            if key not in defs or not any(c["kind"] == "CompoundStmt" for c in declaration.get("inner", [])):
                continue
            calls = []
            for node in visit(declaration):
                if node.get("kind") == "CallExpr":
                    ref = next((n["referencedDecl"] for n in visit(node["inner"][0])
                                if n.get("referencedDecl", {}).get("kind") == "FunctionDecl"), {})
                    name = ref.get("name", "")
                    target = file + ":" + name
                    target = target if target in defs else by_name.get(name)
                    if target and target not in calls:
                        calls.append(target)
            edges[key] = calls
    order = []
    def descend(key):
        if key not in order:
            order.append(key)
            for callee in edges.get(key, []):
                descend(callee)
    descend(main)
    return sources, defs, order, edges


def card(rows, start, end, focus, target):
    # Keep context around the declaration and first responsibility.
    first = max(start, focus - 4)
    lines = rows[first-1:min(end, first+18)]
    width = max(len(line.expandtabs(4)) for line in lines)
    size = min(19, 732/max(1,width)/0.61)
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="914" height="914"><rect width="914" height="914" fill="#202124"/>']
    for n, line in enumerate(lines, first):
        y = 150+(n-first)*30
        txt = line.expandtabs(4)
        if n == focus:
            left = 86+(len(txt)-len(txt.lstrip()))*size*.602
            right = 94+len(txt)*size*.602
            svg.append(f'<path d="M{left},{y-21} Q{left-4},{y-22} {left-3},{y+5} L{right},{y+6} Q{right+3},{y+1} {right+1},{y-20} Z" stroke="#eac78d" stroke-width="1.3" fill="none"/>')
        svg.append(f'<text x="86" y="{y}" xml:space="preserve" font-family="Menlo,monospace" font-size="{size}" fill="#e7e5df">{escape(txt)}</text>')
    subprocess.run([shutil.which("rsvg-convert") or "/opt/homebrew/bin/rsvg-convert", "-o", str(target)],
                   input=("".join(svg)+"</svg>").encode(), check=True)


def run(args, inbox, send):
    import fcntl
    root = Path(args["project"]).resolve(strict=True)
    sources, defs, order, edges = tour(root)
    key = args["function"] or order[0]
    if key not in order:
        raise ValueError("Choose a reachable qualified definition")
    def prepare(k, target):
        d = defs[k]
        rows = sources[d["file"]].splitlines()
        focus = d["start"]
        if edges[k]:
            name = edges[k][0].split(":")[-1]
            focus = next((i for i in range(d["start"],d["end"]+1) if name+"(" in rows[i-1]),focus)
        session = inbox/"code-docent-session.json"
        bound = json.loads(session.read_text()) if session.exists() else {}
        if (bound.get("project")==str(root) and k in bound.get("views",{})
                and bound.get("sources",{}).get(d["file"])==sources[d["file"]]):
            scene = dict(function=k,start=focus,end=focus,phase="block")
            docent.render(bound,scene,"",target)
        else:
            card(rows,d["start"],d["end"],focus,target)
        return focus
    with (inbox/"code-docent.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        if (inbox/"speech-queue/queue.json").exists():
            raise ValueError("Stop the active speech queue before changing the scene")
        path = inbox/"lesson.png"
        focus = prepare(key,path)
        ticket = uuid.uuid4().hex
        d = defs[key]
        geometry = dict(bounds=[],ticket=ticket,expires=time.time()+12,target=[str(root),d["file"],focus,focus],
                        sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        (inbox/"pending-speech.json").unlink(missing_ok=True)
        (inbox/"playback-token").unlink(missing_ok=True)
        reply = send("lesson_image",{"geometry":json.dumps(geometry)})["content"][0]["text"]
        index = order.index(key)
        following = order[index+1] if index+1<len(order) else None
        if following:
            prepare(following,inbox/"source-walk-next.png")
        return {"content":[{"type":"text","text":json.dumps(dict(source="repository",function=key,
            line=focus,code=sources[d["file"]].splitlines()[d["start"]-1:d["end"]],calls=edges[key],
            next=following,order=order,unreachable=sorted(defs.keys()-set(order)),
            presented=reply=="presented "+ticket,renderer=reply),ensure_ascii=False)}]}
