import Foundation
import AVFAudio

final class Playback: NSObject, AVAudioPlayerDelegate {
    func audioPlayerDidFinishPlaying(_ player: AVAudioPlayer, successfully flag: Bool) {
        print(flag ? "didFinishPlaying" : "playbackFailed")
        exit(flag ? 0 : 1)
    }
    func audioPlayerDecodeErrorDidOccur(_ player: AVAudioPlayer, error: Error?) { exit(2) }
}

// Use an exact installed Mandarin voice. An unavailable voice must not fall back.
if [4,5].contains(CommandLine.arguments.count) && CommandLine.arguments[1] == "synthesize" {
    let language = CommandLine.arguments.count==5 ? CommandLine.arguments[4] : "zh-CN"
    guard ["zh-CN","en-US"].contains(language) else {exit(4)}
    let id = language=="zh-CN" ? "com.apple.voice.compact.zh-CN.Tingting" : "com.apple.voice.compact.en-US.Samantha"
    guard let voice = AVSpeechSynthesisVoice(identifier: id), voice.language == language,
          let pace = Float(CommandLine.arguments[3]), (0.6...1.2).contains(pace),
          let text = String(data: FileHandle.standardInput.readDataToEndOfFile(), encoding: .utf8),
          !text.isEmpty else { exit(4) }
    let utterance = AVSpeechUtterance(string: text)
    utterance.voice = voice
    // Tingting quantizes rate. A 0.70 native factor measured about 0.84x on the reference phrase.
    let nativeRate = pace < 1 ? max(0.4, 1 - 2 * (1 - pace)) : pace
    utterance.rate = AVSpeechUtteranceDefaultSpeechRate * nativeRate
    let synth = AVSpeechSynthesizer()
    let destination = URL(fileURLWithPath: CommandLine.arguments[2])
    var output: AVAudioFile?
    synth.write(utterance) { buffer in
        guard let pcm = buffer as? AVAudioPCMBuffer else { exit(5) }
        if pcm.frameLength == 0 {
            let success = (output?.length ?? 0) > 0
            output = nil
            exit(success ? 0 : 6)
        }
        do {
            if output == nil {
                output = try AVAudioFile(forWriting: destination, settings: pcm.format.settings)
            }
            try output?.write(from: pcm)
        } catch { exit(7) }
    }
    RunLoop.main.run()
}
guard [2,3,4,5].contains(CommandLine.arguments.count) else { exit(4) }

let delegate = Playback()
let player = try AVAudioPlayer(contentsOf: URL(fileURLWithPath: CommandLine.arguments[1]))
player.delegate = delegate
if CommandLine.arguments.count>=3 {
    let flag=CommandLine.arguments[2]
    func syncVolume(){player.volume=FileManager.default.fileExists(atPath:flag) ? 0 : 1}
    syncVolume()
    Timer.scheduledTimer(withTimeInterval:0.04,repeats:true){_ in syncVolume()}
}
if CommandLine.arguments.count == 5 {
    let setting = URL(fileURLWithPath: CommandLine.arguments[4])
    let applied = URL(fileURLWithPath: CommandLine.arguments[3]).deletingLastPathComponent().appendingPathComponent("applied-rate")
    player.enableRate = true
    var lastRate: Float?
    func syncRate() {
        let rate = (try? String(contentsOf: setting, encoding: .utf8)).flatMap(Float.init) ?? 1
        guard [0.75, 1, 1.25, 1.5, 2].contains(rate), rate != lastRate else { return }
        player.rate = rate
        lastRate = rate
        try? Data("\(player.rate) \(player.currentTime)".utf8).write(to: applied, options: .atomic)
    }
    syncRate()
    Timer.scheduledTimer(withTimeInterval: 0.04, repeats: true) { _ in syncRate() }
}
guard player.play() else { exit(3) }
if CommandLine.arguments.count>=4 {
    try Data("started".utf8).write(to:URL(fileURLWithPath:CommandLine.arguments[3]),options:.atomic)
}
RunLoop.main.run()
