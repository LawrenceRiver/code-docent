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

let delegate = Playback()
let player = try AVAudioPlayer(contentsOf: URL(fileURLWithPath: CommandLine.arguments[1]))
player.delegate = delegate
guard player.play() else { exit(3) }
RunLoop.main.run()
