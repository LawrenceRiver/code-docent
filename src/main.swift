import Cocoa
import ScreenCaptureKit

let app = NSApplication.shared
let control = Notification.Name("local.lawrence.teachinglens.control")
if CommandLine.arguments.count > 1 {
    let a = Array(CommandLine.arguments.dropFirst())
    let valid: Bool
    switch a.first {
    case "note": valid = a.count >= 2
    case "zoom": valid = a.count == 2 && (Double(a[1]).map { (1...8).contains($0) } ?? false)
    case "region": valid = a.count == 5 && a.dropFirst().allSatisfy { Double($0)?.isFinite == true } && Double(a[3])! >= 4 && Double(a[4])! >= 4
    case "select": valid = a.count == 1
    default: valid = false
    }
    guard valid else { print("note TEXT | zoom 1…8 | region X Y WIDTH HEIGHT (主屏左上角为原点，单位为点) | select"); exit(2) }
    DistributedNotificationCenter.default().postNotificationName(control, object:nil,userInfo:["args":a],deliverImmediately:true)
    exit(0)
}
class Picker: NSView {
    var start = CGPoint.zero, box = CGRect.zero
    var finish: ((CGRect?) -> Void)?
    override var acceptsFirstResponder: Bool { true }
    override func mouseDown(with e:NSEvent){ start=convert(e.locationInWindow,from:nil) }
    override func mouseDragged(with e:NSEvent){let p=convert(e.locationInWindow,from:nil);box=CGRect(x:min(p.x,start.x),y:min(p.y,start.y),width:abs(p.x-start.x),height:abs(p.y-start.y));needsDisplay=true}
    override func mouseUp(with e:NSEvent){mouseDragged(with:e);finish?(box.width>=4 && box.height>=4 ? box:nil)}
    override func keyDown(with e:NSEvent){if e.keyCode==53 {finish?(nil)}}
    override func draw(_ dirtyRect:NSRect){NSColor.black.withAlphaComponent(0.19).setFill();bounds.fill();NSColor.white.setStroke();NSBezierPath(rect:box).stroke()}
}
class InkView:NSView {
    override var isFlipped:Bool {true}
    var boxes=[[CGFloat]](){didSet{needsDisplay=true}}
    override func draw(_ dirty:NSRect){
        NSColor(calibratedRed:1,green:0.76,blue:0.39,alpha:0.96).setStroke()
        for (index,b) in boxes.enumerated() where b.count==4 {
            let phase=Double(index)*1.7
            var last=CGPoint.zero
            for j in 0...180 {
                let progress=Double(j)/180
                let t=progress*2*Double.pi*1.015 + 3.9 + 0.26*sin(phase)
                func curve(_ v:Double)->Double{(v<0 ? -1:1)*pow(abs(v),0.52)}
                let x=b[0]+b[2]/2+(b[2]/2+2.5)*curve(cos(t))+0.85*sin(t*3+phase)
                let y=b[1]+b[3]/2+(b[3]/2+0.1)*curve(sin(t))+0.68*sin(t*3+phase)+0.42*cos(t*5+phase)
                let point=CGPoint(x:x,y:y)
                if j>0 {
                    let path=NSBezierPath();path.move(to:last);path.line(to:point);path.lineCapStyle = .round
                    path.lineWidth=(1.28+0.28*sin(t+phase)+0.17*cos(3*t))*max(0.18,min(1,progress*22,(1-progress)*15))
                    path.stroke()
                }
                last=point
            }
        }
    }
}
class DragStrip:NSView {
    var togglePin:(()->Void)?
    var pinned=true, overPin=false, pinClick=false
    var arcCenter:CGPoint {CGPoint(x:bounds.maxX-24,y:bounds.maxY-24)}
    var pinBox:CGRect{
        let delta=23.5/sqrt(2.0)
        return CGRect(x:arcCenter.x+delta-6,y:arcCenter.y+delta-6,width:12,height:12)
    }
    func hitsArc(_ p:CGPoint)->Bool {
        let dx=p.x-arcCenter.x,dy=p.y-arcCenter.y
        let angle=atan2(dy,dx)*180/Double.pi
        return bounds.contains(p) && (25...65).contains(angle) && abs(hypot(dx,dy)-23.5)<=3.5
    }
    func updatePin(){
        guard togglePin != nil,let window else{return}
        let hover=hitsArc(convert(window.mouseLocationOutsideOfEventStream,from:nil))
        if hover != overPin {overPin=hover;needsDisplay=true}
    }
    override func draw(_ dirtyRect:NSRect){
        guard togglePin != nil else{return}
        let box=pinBox
        if !overPin {
            if pinned {
                NSColor(calibratedRed:1,green:0.77,blue:0.35,alpha:0.92).setFill()
                NSBezierPath(ovalIn:CGRect(x:box.midX-2,y:box.midY-2,width:4,height:4)).fill()
            }
            return
        }
        let shadow=NSShadow();shadow.shadowBlurRadius=1.5;shadow.shadowColor=NSColor.black;shadow.shadowOffset = .zero;shadow.set()
        let icon=NSImage(systemSymbolName:pinned ? "pin.fill":"pin",accessibilityDescription:nil)
        let config=NSImage.SymbolConfiguration(paletteColors:[.white])
        icon?.withSymbolConfiguration(config)?.draw(in:box)
    }
    weak var lens:NSWindow?
    var offset=CGPoint.zero
    var original=CGRect.zero
    var horizontal=0, vertical=0
    var resize:((CGRect)->Void)?
    override func acceptsFirstMouse(for event:NSEvent?) -> Bool {true}
    override func mouseDown(with event:NSEvent){
        pinClick=togglePin != nil && hitsArc(convert(event.locationInWindow,from:nil))
        if pinClick {togglePin?();return}
        guard let lens else{return}
        let mouse=NSEvent.mouseLocation
        original=lens.frame
        horizontal=mouse.x-original.minX < 24 ? -1 : (original.maxX-mouse.x < 24 ? 1 : 0)
        vertical=mouse.y-original.minY < 24 ? -1 : (original.maxY-mouse.y < 24 ? 1 : 0)
        offset=CGPoint(x:mouse.x-lens.frame.minX,y:mouse.y-lens.frame.minY)
    }
    override func mouseDragged(with event:NSEvent){
        guard !pinClick else{return}
        let mouse=NSEvent.mouseLocation
        if horizontal != 0 && vertical != 0 {
            let dx=mouse.x-original.minX-offset.x,dy=mouse.y-original.minY-offset.y
            let width=max(160,original.width+CGFloat(horizontal)*dx)
            let height=max(144,original.height+CGFloat(vertical)*dy)
            resize?(CGRect(x:horizontal<0 ? original.maxX-width : original.minX,y:vertical<0 ? original.maxY-height : original.minY,width:width,height:height))
            return
        }
        lens?.setFrameOrigin(CGPoint(x:mouse.x-offset.x,y:mouse.y-offset.y))
    }
}
class KeyPanel:NSPanel {override var canBecomeKey:Bool {true}}
@MainActor class Lens:NSObject,NSApplicationDelegate {
    lazy var panel=KeyPanel(contentRect:NSRect(x:100,y:120,width:520,height:310),styleMask:[.borderless,.nonactivatingPanel],backing:.buffered,defer:false)
    let img=NSImageView()
    let ink=InkView()
    let rim=CAShapeLayer()
    var strips=[NSPanel]()
    var pinned=true
    func togglePin(){
        pinned.toggle()
        for w in [panel]+strips {w.level=pinned ? .floating : .normal}
        for w in strips {if let h=w.contentView as? DragStrip {h.pinned=pinned;h.needsDisplay=true}}
    }
    func edges(_ w:CGFloat,_ h:CGFloat)->[CGRect]{
        [CGRect(x:0,y:0,width:w,height:16),CGRect(x:0,y:h-16,width:w,height:16),CGRect(x:0,y:16,width:16,height:h-32),CGRect(x:w-16,y:16,width:16,height:h-32)]
    }
    func setFrame(_ r:CGRect){
        panel.setFrame(r,display:true)
        img.frame=CGRect(origin:.zero,size:r.size)
        rim.path=CGPath(roundedRect:img.frame.insetBy(dx:2,dy:2),cornerWidth:22,cornerHeight:22,transform:nil)
        for (strip,edge) in zip(strips,edges(r.width,r.height)){
            strip.setFrame(edge.offsetBy(dx:r.minX,dy:r.minY),display:true)
        }
        ink.boxes=[]
        revision += 1
    }
    let optics=Optics()
    let band:CGFloat=12
    var frozen:CIImage?
    var frozenFrame=CGRect.zero
    var lastRenderZoom:CGFloat=0
    var animation:Timer?
    var currentZoom:CGFloat=2
    var lessonTimer:Timer?
    var overviewOrigin:CGPoint?
    var lessonBusy=false
    let lessonSnapshot="last-teaching-frame.plist"
    struct SavedScene:Codable {let frame:CGRect;let raw:Data;let zoom:CGFloat}
    func restoreScene(){
        guard let bytes=try? Data(contentsOf:inbox.appendingPathComponent(lessonSnapshot)),
              let saved=try? PropertyListDecoder().decode(SavedScene.self,from:bytes),
              saved.frame.equalTo(panel.frame),saved.zoom==zoom,
              let source=CIImage(data:saved.raw) else{return}
        showScene(source,frame:saved.frame)
    }
    func showScene(_ source:CIImage,frame:CGRect){
        let density=source.extent.width/frame.width
        guard let pixels=optics.render(source,outer:source.extent,band:band*density,zoom:zoom) else{return}
        frozen=source;frozenFrame=frame;currentZoom=zoom;lastRenderZoom=zoom
        img.imageScaling = .scaleNone;img.image=NSImage(cgImage:pixels,size:frame.size)
    }
    var comparison:NSStackView?
    var contextZoom:CGFloat {
        let saved=(try? Data(contentsOf:inbox.appendingPathComponent("context-zoom.json"))).flatMap{try? JSONDecoder().decode(CGFloat.self,from:$0)}
        return saved ?? zoom
    }
    func clearComparison(){
        comparison?.removeFromSuperview();comparison=nil
        panel.ignoresMouseEvents=true
    }
    func showNeighbors(_ payload:String){
        guard let data=payload.data(using:.utf8),let panes=try? JSONDecoder().decode([[String:String]].self,from:data),panes.count==3,let glass=panel.contentView else{return}
        clearComparison()
        let origin=overviewOrigin ?? ((try? Data(contentsOf:inbox.appendingPathComponent("teaching-origin.json"))).flatMap{try? JSONDecoder().decode(CGPoint.self,from:$0)}) ?? panel.frame.origin
        setFrame(CGRect(origin:origin,size:CGSize(width:914,height:914)))
        let stack=NSStackView(frame:glass.bounds.insetBy(dx:16,dy:16))
        stack.orientation = .vertical;stack.spacing=7;stack.distribution = .fillEqually
        stack.autoresizingMask=[.width,.height]
        for pane in panes {
            let group=NSStackView();group.orientation = .vertical;group.alignment = .leading;group.spacing=3
            let label=NSTextField(labelWithString:pane["title"] ?? "");label.font = .boldSystemFont(ofSize:13)
            label.textColor = .white;label.drawsBackground=true;label.backgroundColor = .darkGray
            let scroll=NSScrollView();scroll.hasVerticalScroller=true;scroll.autohidesScrollers=true
            let text=NSTextView(frame:CGRect(x:0,y:0,width:stack.bounds.width,height:0))
            text.font = .monospacedSystemFont(ofSize:14,weight:.regular);text.textColor = .white
            text.backgroundColor=NSColor(calibratedWhite:0.12,alpha:1)
            text.isEditable=false;text.isVerticallyResizable=true;text.autoresizingMask=[.width]
            text.textContainer?.widthTracksTextView=true;text.string=pane["code"] ?? ""
            scroll.documentView=text;group.addArrangedSubview(label);group.addArrangedSubview(scroll)
            stack.addArrangedSubview(group)
            group.widthAnchor.constraint(equalTo:stack.widthAnchor).isActive=true
            scroll.widthAnchor.constraint(equalTo:group.widthAnchor).isActive=true
            text.scrollRangeToVisible(NSRange(location:0,length:0))
        }
        glass.addSubview(stack);comparison=stack;panel.ignoresMouseEvents=false
        if !panel.isVisible{panel.orderFrontRegardless()}
        glass.layoutSubtreeIfNeeded();panel.displayIfNeeded();status="three definitions visible"
    }
    func commitScene(_ options:String,reply:URL){
        func finish(_ text:String){try? Data(text.utf8).write(to:reply,options:.atomic);lessonBusy=false}
        guard let d=options.data(using:.utf8),let geometry=try? JSONSerialization.jsonObject(with:d) as? [String:[CGFloat]],
              let bounds=geometry["bounds"],let data=try? Data(contentsOf:inbox.appendingPathComponent("lesson.png")),
              let source=CIImage(data:data) else{finish("Invalid teaching frame");return}
        clearComparison()
        let baseURL=inbox.appendingPathComponent("teaching-origin.json")
        let saved=(try? Data(contentsOf:baseURL)).flatMap{try? JSONDecoder().decode(CGPoint.self,from:$0)}
        var origin=overviewOrigin ?? saved ?? panel.frame.origin
        if let loc=geometry["origin"],loc.count==2,let main=NSScreen.screens.first {
            origin=CGPoint(x:loc[0],y:main.frame.maxY-loc[1]-914)
        }
        overviewOrigin=origin
        try? JSONEncoder().encode(origin).write(to:baseURL,options:.atomic)
        let base=CGRect(origin:origin,size:CGSize(width:914,height:914))
        let initialZoom=zoom
        let normalZoom=contextZoom
        let targetZoom=bounds.count==4 ? min(8,normalZoom*1.25) : normalZoom
        try? JSONEncoder().encode(normalZoom).write(to:inbox.appendingPathComponent("context-zoom.json"),options:.atomic)
        var target=base
        if bounds.count==4 {
            let mid=CGPoint(x:base.minX+bounds[0]+bounds[2]/2,y:base.maxY-bounds[1]-bounds[3]/2)
            let w=ceil(bounds[2]*targetZoom+16+2*band),h=ceil(bounds[3]*targetZoom+16+2*band)
            target=CGRect(x:round(mid.x-w/2),y:round(mid.y-h/2),width:w,height:h)
        }
        let start=panel.frame,begin=ProcessInfo.processInfo.systemUptime
        lessonBusy=true
        animation?.invalidate()
        func display(_ frame:CGRect){
            if !panel.frame.equalTo(frame){setFrame(frame)}
            let scale=source.extent.width/914
            let crop=frame.offsetBy(dx:-base.minX,dy:-base.minY).applying(CGAffineTransform(scaleX:scale,y:scale))
            let area=source.clampedToExtent().cropped(to:crop)
            showScene(area,frame:frame)
        }
        if !panel.isVisible{panel.orderFrontRegardless()}
        func complete(){
            zoom=targetZoom;display(target);panel.displayIfNeeded()
            let density=source.extent.width/914
            let crop=target.offsetBy(dx:-base.minX,dy:-base.minY).applying(CGAffineTransform(scaleX:density,y:density))
            if let raw=optics.context.pngRepresentation(of:source.clampedToExtent().cropped(to:crop),format:.RGBA8,colorSpace:CGColorSpace(name:CGColorSpace.sRGB)!) {
                try? PropertyListEncoder().encode(SavedScene(frame:target,raw:raw,zoom:zoom)).write(to:inbox.appendingPathComponent(lessonSnapshot),options:.atomic)
            }
            try? JSONEncoder().encode([target.minX,target.minY,target.width,target.height,zoom]).write(to:inbox.appendingPathComponent("placement.json"),options:.atomic)
            finish("讲解画面已提交")
        }
        if start.equalTo(target){complete();return}
        lessonTimer=Timer.scheduledTimer(withTimeInterval:1/60,repeats:true){timer in MainActor.assumeIsolated{
            let t=min(1,(ProcessInfo.processInfo.systemUptime-begin)/0.32)
            if t>=1 {timer.invalidate();complete();return}
            let a=t*t*(3-2*t)
            func mix(_ x:CGFloat,_ y:CGFloat)->CGFloat{x+(y-x)*a}
            self.zoom=mix(initialZoom,targetZoom)
            display(CGRect(x:mix(start.minX,target.minX),y:mix(start.minY,target.minY),width:mix(start.width,target.width),height:mix(start.height,target.height)))
        }}
    }
    func transition(to frame:CGRect){
        animation?.invalidate()
        let start=panel.frame, time=ProcessInfo.processInfo.systemUptime
        animation=Timer.scheduledTimer(withTimeInterval:1/60,repeats:true){[weak self] timer in
            MainActor.assumeIsolated{
                guard let self else{timer.invalidate();return}
                let t=min(1,(ProcessInfo.processInfo.systemUptime-time)/0.32)
                let a=t*t*(3-2*t)
                func mix(_ x:CGFloat,_ y:CGFloat)->CGFloat{x+(y-x)*a}
                self.setFrame(CGRect(x:mix(start.minX,frame.minX),y:mix(start.minY,frame.minY),width:mix(start.width,frame.width),height:mix(start.height,frame.height)))
                if t==1 {timer.invalidate()}
            }
        }
    }
    var status="", zoom=2.0
    var picks=[NSWindow](), region=CGRect.zero, display:CGDirectDisplayID=0, busy=false
    var filter:SCContentFilter?, revision=0
    // WindowServer space IDs survive renderer restarts within a login session.
    // Defer ordering windows until the designated desktop is actually active.
    func onDesktopTwo()->Bool {
        guard let lib=dlopen("/System/Library/PrivateFrameworks/SkyLight.framework/SkyLight",RTLD_LAZY) else{return false}
        defer{dlclose(lib)}
        guard let conn=dlsym(lib,"SLSMainConnectionID"),let list=dlsym(lib,"SLSCopyManagedDisplaySpaces") else{return false}
        let cid=unsafeBitCast(conn,to:(@convention(c)()->Int32).self)()
        let displays=unsafeBitCast(list,to:(@convention(c)(Int32)->Unmanaged<CFArray>).self)(cid).takeRetainedValue() as NSArray
        guard let display=displays.firstObject as? NSDictionary,let spaces=display["Spaces"] as? [NSDictionary] else{return false}
        let desktops=spaces.filter{($0["type"] as? Int)==0}
        guard desktops.count>=2,let target=desktops[1]["ManagedSpaceID"] as? NSNumber else{return false}
        return target==(display["Current Space"] as? NSDictionary)?["ManagedSpaceID"] as? NSNumber
    }
    func applicationDidFinishLaunching(_ n:Notification){
        if onDesktopTwo(){installWindows();return}
        Timer.scheduledTimer(withTimeInterval:0.15,repeats:true){[weak self] timer in MainActor.assumeIsolated{
            guard let self,self.onDesktopTwo() else{return}
            timer.invalidate();self.installWindows()
        }}
    }
    var geometrySave:DispatchWorkItem?
    @objc func rememberPlacement(){
        geometrySave?.cancel()
        let item=DispatchWorkItem { [weak self] in
            guard let self else{return}
            let r=self.panel.frame
            let value=[r.minX,r.minY,r.width,r.height,self.zoom]
            try? FileManager.default.createDirectory(at:self.inbox,withIntermediateDirectories:true)
            try? JSONEncoder().encode(value).write(to:self.inbox.appendingPathComponent("placement.json"),options:.atomic)
        }
        geometrySave=item
        DispatchQueue.main.asyncAfter(deadline:.now()+0.5,execute:item)
    }
    func installWindows(){
        panel.isOpaque=false;panel.backgroundColor = .clear;panel.hasShadow=true;panel.hidesOnDeactivate=false;panel.ignoresMouseEvents=true;panel.level = .floating;panel.isMovableByWindowBackground=true;panel.collectionBehavior=[.managed,.fullScreenNone];panel.isReleasedWhenClosed=false
        let glass=NSView(frame:NSRect(x:0,y:0,width:520,height:310));glass.wantsLayer=true
        glass.layer?.cornerRadius=24;glass.layer?.masksToBounds=true;glass.layer?.borderColor=NSColor.white.withAlphaComponent(0.56).cgColor;glass.layer?.borderWidth=1;panel.contentView=glass
        img.frame=glass.bounds
        img.imageScaling = .scaleNone
        img.imageFrameStyle = .none
        glass.addSubview(img)
        ink.frame=glass.bounds
        ink.autoresizingMask=[.width,.height]
        glass.addSubview(ink,positioned:.above,relativeTo:img)
        rim.path=CGPath(roundedRect:glass.bounds.insetBy(dx:2,dy:2),cornerWidth:22,cornerHeight:22,transform:nil)
        rim.fillColor=nil
        rim.strokeColor=NSColor.white.withAlphaComponent(0.16).cgColor
        rim.lineWidth=2
        glass.layer?.addSublayer(rim)
        let placement=inbox.appendingPathComponent("placement.json")
        if let data=try? Data(contentsOf:placement),let v=try? JSONDecoder().decode([CGFloat].self,from:data),v.count==5 {
            let saved=CGRect(x:v[0],y:v[1],width:v[2],height:v[3])
            if saved.width>=64,saved.height>=48,NSScreen.screens.contains(where:{$0.frame.intersects(saved)}) {
                setFrame(saved)
                zoom=min(8,max(1,v[4]));currentZoom=zoom
            }
        } else if let s=NSScreen.main {
            panel.setFrameOrigin(CGPoint(x:s.frame.midX-panel.frame.width/2,y:s.frame.midY-panel.frame.height/2))
        }
        for name in [NSWindow.didMoveNotification,NSWindow.didResizeNotification] {
            NotificationCenter.default.addObserver(self,selector:#selector(rememberPlacement),name:name,object:panel)
        }
        for rect in edges(panel.frame.width,panel.frame.height) {
            let strip=NSPanel(contentRect:rect.offsetBy(dx:panel.frame.minX,dy:panel.frame.minY),styleMask:[.borderless,.nonactivatingPanel],backing:.buffered,defer:false)
            strip.isOpaque=false
            strip.backgroundColor=NSColor.white.withAlphaComponent(0.012)
            strip.hasShadow=false
            strip.hidesOnDeactivate=false
            strip.collectionBehavior=panel.collectionBehavior
            strip.level=panel.level
            let handle=DragStrip(frame:NSRect(origin:.zero,size:rect.size))
            handle.resize={ [weak self] r in self?.setFrame(r) };strips.append(strip)
            if rect.minY>0 && rect.height==16 {handle.togglePin={ [weak self] in self?.togglePin() }}
            handle.lens=panel
            strip.contentView=handle
            panel.addChildWindow(strip,ordered:.above)
            strip.collectionBehavior=panel.collectionBehavior
            strip.orderFrontRegardless()
        }
        restoreScene()
        panel.orderFrontRegardless()
        DistributedNotificationCenter.default().addObserver(self,selector:#selector(command(_:)),name:control,object:nil)
        Timer.scheduledTimer(withTimeInterval:1/30,repeats:true){[weak self] _ in Task { @MainActor in await self?.refresh() }}
        Timer.scheduledTimer(withTimeInterval:0.15,repeats:true){[weak self] _ in MainActor.assumeIsolated{self?.receive()}}
        if !CGPreflightScreenCaptureAccess(){status="框选时需授权屏幕录制"}
    }
    let inbox=FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Application Support/TeachingLens")
    func receive(){
        for w in strips {(w.contentView as? DragStrip)?.updatePin()}
        guard !lessonBusy else{return}
        let fm=FileManager.default
        guard let files=try? fm.contentsOfDirectory(at:inbox,includingPropertiesForKeys:nil) else{return}
        for file in files.filter({$0.pathExtension=="request"}).sorted(by:{$0.path<$1.path}) {
            guard let data=try? Data(contentsOf:file),let args=try? JSONDecoder().decode([String].self,from:data) else{continue}

            if args.first=="lesson_image",args.count==2 {
                try? fm.removeItem(at:file)
                commitScene(args[1],reply:file.deletingPathExtension().appendingPathExtension("reply"))
                return
            }
            command(Notification(name:control,userInfo:["args":args]))
            var result=status
            if args.first=="region" && !CGPreflightScreenCaptureAccess(){result += " · 需要屏幕录制权限";status=result}
            if args.first=="probe",let view=panel.contentView,let rep=view.bitmapImageRepForCachingDisplay(in:view.bounds){
                view.cacheDisplay(in:view.bounds,to:rep)
                let buttons:[NSWindow.ButtonType]=[.closeButton,.miniaturizeButton,.zoomButton]
                let center=NSPoint(x:panel.frame.midX,y:panel.frame.midY)
                let hit=NSWindow.windowNumber(at:center,belowWindowWithWindowNumber:0)
                let rimHit=NSWindow.windowNumber(at:NSPoint(x:center.x,y:panel.frame.maxY-6),belowWindowWithWindowNumber:0)
                let strips=(panel.childWindows ?? []).map{$0.windowNumber}
                result="zoom=\(zoom) comparison=\(comparison?.arrangedSubviews.count ?? 0) pinHover=\(self.strips.contains{($0.contentView as? DragStrip)?.overPin==true}) stripLevels=\(self.strips.map{$0.level.rawValue}) collection=\(panel.collectionBehavior.rawValue) stripFlags=\(self.strips.map{$0.collectionBehavior.rawValue}) stripsMatch=\(self.strips.allSatisfy{$0.collectionBehavior==panel.collectionBehavior}) allSpaces=\(panel.collectionBehavior.contains(.canJoinAllSpaces)) moveToActive=\(panel.collectionBehavior.contains(.moveToActiveSpace)) fullScreenAux=\(panel.collectionBehavior.contains(.fullScreenAuxiliary)) centerHitsLens=\(hit==panel.windowNumber || strips.contains(hit)) rimHitsStrip=\(strips.contains(rimHit)) screen=\(panel.screen?.frame ?? .zero) frame=\(panel.frame) activeSpace=\(panel.isOnActiveSpace) occlusionVisible=\(panel.occlusionState.contains(.visible)) layer=\(panel.level.rawValue) clickThrough=\(panel.ignoresMouseEvents) captureAllowed=\(CGPreflightScreenCaptureAccess()) systemButtons=\(buttons.compactMap {panel.standardWindowButton($0)}.count) visible=\(panel.isVisible) children=\(view.subviews.map { String(describing:type(of:$0)) }) center alpha " + String(Double(rep.colorAt(x:rep.pixelsWide/2,y:rep.pixelsHigh/2)?.alphaComponent ?? -1))
            }
            try? Data(result.utf8).write(to:file.deletingPathExtension().appendingPathExtension("reply"),options:.atomic)
            try? fm.removeItem(at:file)
        }
    }
    @objc func changed(){revision += 1;rememberPlacement();status=String(format:"%.2f×",zoom)}
    @objc func command(_ n:Notification){guard let a=n.userInfo?["args"] as? [String],let op=a.first else{return}
        switch op {
        case "lesson_neighbors":if a.count==2 {showNeighbors(a[1])}
        case "annotate":
            guard a.count==2,let data=a[1].data(using:.utf8),let boxes=try? JSONDecoder().decode([[CGFloat]].self,from:data) else{return}
            ink.boxes=boxes
            status="已标注 "+String(boxes.count)+" 处"
        case "space_mode":
            guard a.count==2,["current","all"].contains(a[1]) else{return}
            let behavior:NSWindow.CollectionBehavior = a[1]=="all" ? [.canJoinAllSpaces,.fullScreenAuxiliary] : [.managed,.fullScreenNone]
            for w in [panel]+strips+picks {w.collectionBehavior=behavior}
            status="mode="+a[1]+" flags="+String(panel.collectionBehavior.rawValue)+" components="+String(([panel]+strips+picks).filter{$0.collectionBehavior==behavior}.count)
        case "snapshot":
            img.imageScaling = .scaleNone
            ink.boxes=[]
            let path=inbox.appendingPathComponent("snapshot.png")
            if let data=try? Data(contentsOf:path),let source=CIImage(data:data) {
                frozen=source;frozenFrame=panel.frame;lastRenderZoom=0
                try? FileManager.default.removeItem(at:path)
                status="已显示静态局部"
            }
        case "hide","close":
            clearComparison()
            frozen=nil;img.image=nil;ink.boxes=[]
            picks.forEach{$0.orderOut(nil)}
            picks=[]
            panel.orderOut(nil)
            status="已隐藏"
            if op=="close" {status="已关闭";DispatchQueue.main.async {app.terminate(nil)}}
        case "show":
            if !panel.isVisible {panel.orderFrontRegardless()}
            let pulse=CABasicAnimation(keyPath:"borderWidth")
            pulse.fromValue=5
            pulse.toValue=1
            pulse.duration=1.8
            panel.contentView?.layer?.add(pulse,forKey:"locate")
            status="已显示"
        case "note":status="镜片文字显示已关闭"
        case "zoom":if a.count==2,let v=Double(a[1]),(1...8).contains(v){zoom=v;try? JSONEncoder().encode(v).write(to:inbox.appendingPathComponent("context-zoom.json"),options:.atomic);changed()}
        case "select":pick()
        case "frame","region":
            let v=a.dropFirst().compactMap(Double.init);guard v.count==4,v.allSatisfy({$0.isFinite}),let primary=NSScreen.screens.first else{return}
            let r=CGRect(x:v[0],y:primary.frame.maxY-v[1]-v[3],width:v[2],height:v[3])
            status="区域超出单个显示器范围"
            if let s=NSScreen.screens.first(where:{$0.frame.contains(r)}),r.width>=4,r.height>=4 {if op=="frame" {guard r.width>=64,r.height>=48 else{return};transition(to:r.insetBy(dx:-band,dy:-band));status="内框已定位";return};lock(r.offsetBy(dx:-s.frame.minX,dy:-s.frame.minY),s)}
        default:break
        }
    }
    @objc func pick(){
        guard picks.isEmpty else{return}
        guard CGPreflightScreenCaptureAccess() else {
            status="授权后退出并重开";return
        }
        panel.orderOut(nil)
        for s in NSScreen.screens {
            let w=KeyPanel(contentRect:s.frame,styleMask:.borderless,backing:.buffered,defer:false);w.isReleasedWhenClosed=false;w.isOpaque=false;w.backgroundColor = .clear;w.level = .screenSaver;w.collectionBehavior=[.managed,.fullScreenNone]
            let p=Picker(frame:NSRect(origin:.zero,size:s.frame.size));p.finish={ [weak self] r in guard let self else{return};self.picks.forEach{$0.orderOut(nil)};self.picks=[];if let r{self.lock(r,s)};self.panel.orderFrontRegardless()}
            w.contentView=p;picks.append(w);w.makeKeyAndOrderFront(nil);w.makeFirstResponder(p)
        }

    }
    func lock(_ r:CGRect,_ s:NSScreen){guard let id=s.deviceDescription[NSDeviceDescriptionKey("NSScreenNumber")] as? NSNumber else{return};display=id.uint32Value;region=r;filter=nil;revision += 1;transition(to:r.offsetBy(dx:s.frame.minX,dy:s.frame.minY).insetBy(dx:-band,dy:-band));status="已锁定区域"}

    func refresh() async {
        if lessonBusy || comparison != nil{return}
        if let source=frozen {
            if panel.frame != frozenFrame {frozen=nil;img.image=nil;ink.boxes=[]}
            else {
                currentZoom += (zoom-currentZoom)*0.26
                if abs(zoom-currentZoom)<0.001 {currentZoom=zoom}
                if lastRenderZoom != currentZoom, let pixels=optics.render(source,outer:source.extent,band:band*source.extent.width/panel.frame.width,zoom:currentZoom){
                    img.image=NSImage(cgImage:pixels,size:panel.frame.size)
                    lastRenderZoom=currentZoom
                }
                return
            }
        }
        guard CGPreflightScreenCaptureAccess() else{img.image=nil;return};guard panel.isVisible,!busy,picks.isEmpty else{return};busy=true;defer{busy=false};guard let screen=panel.screen,let id=screen.deviceDescription[NSDeviceDescriptionKey("NSScreenNumber")] as? NSNumber else{return};if display != id.uint32Value {display=id.uint32Value;filter=nil};let displayID=display
        do{
            if filter==nil {
                let c=try await SCShareableContent.excludingDesktopWindows(false,onScreenWindowsOnly:true)
                guard displayID==display,let d=c.displays.first(where:{$0.displayID==display}),let own=c.applications.first(where:{$0.processID==ProcessInfo.processInfo.processIdentifier}) else{return}
                filter=SCContentFilter(display:d,excludingApplications:[own],exceptingWindows:[])
            }
            guard let filter else{return}
            let config=SCStreamConfiguration()
            let density=screen.backingScaleFactor
            config.width=Int(screen.frame.width*density)
            config.height=Int(screen.frame.height*density)
            config.showsCursor=false
            let cg=try await SCScreenshotManager.captureImage(contentFilter:filter,configuration:config)
            guard panel.screen==screen,panel.isVisible else{return}
            let outer=panel.frame.offsetBy(dx:-screen.frame.minX,dy:-screen.frame.minY).applying(CGAffineTransform(scaleX:density,y:density))
            currentZoom += (zoom-currentZoom)*0.26
            if abs(zoom-currentZoom)<0.001 {currentZoom=zoom}
            if let pixels=optics.render(CIImage(cgImage:cg),outer:outer,band:band*density,zoom:currentZoom){
                img.image=NSImage(cgImage:pixels,size:panel.frame.size)
            }
        }catch{img.image=nil;status="捕获失败，请重新框选或检查权限";filter=nil}
    }
}
MainActor.assumeIsolated {
let delegate=Lens()
app.setActivationPolicy(.accessory);app.delegate=delegate;app.run()
withExtendedLifetime(delegate) {} }
