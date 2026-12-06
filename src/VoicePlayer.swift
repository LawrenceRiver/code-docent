import Foundation
import AVFAudio
import AppKit

NSApplication.shared.setActivationPolicy(.prohibited)

final class Playback: NSObject, AVAudioPlayerDelegate {
    func audioPlayerDidFinishPlaying(_ player: AVAudioPlayer, successfully flag: Bool) {
        print(flag ? "didFinishPlaying" : "playbackFailed")
        exit(flag ? 0 : 1)
    }
    func audioPlayerDecodeErrorDidOccur(_ player: AVAudioPlayer, error: Error?) { exit(2) }
}

// Use an exact installed Mandarin voice. An unavailable voice must not fall back.
if CommandLine.arguments.count == 4 && CommandLine.arguments[1] == "synthesize" {
    let id = "com.apple.voice.compact.zh-CN.Tingting"
    guard let voice = AVSpeechSynthesisVoice(identifier: id), voice.language == "zh-CN",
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
guard CommandLine.arguments.count == 2 else { exit(4) }

let delegate = Playback()
let player = try AVAudioPlayer(contentsOf: URL(fileURLWithPath: CommandLine.arguments[1]))
player.delegate = delegate
guard player.play() else { exit(3) }
RunLoop.main.run()
