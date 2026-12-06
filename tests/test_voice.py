"""Control tests with a file-free fake player; the macOS smoke test uses AVAudioPlayer."""
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from voice_service import Narrator, spoken_text, utterances


class VoiceTests(unittest.TestCase):
    def setUp(self):
        lens=Mock()
        directory=tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        lens.inbox=Path(directory.name)
        (lens.inbox/"voice").mkdir()
        self.n=Narrator(lens)
        self.n.token="current"
        self.n.phase="playing"
        self.n.queue=Mock(return_value={"token":"current","phase":"active"})
        self.n.event=Mock(return_value={"finished":True})
        self.n.child=Mock(returncode=0)
        self.n.child.poll.return_value=0
        self.n.child.stdout=io.BytesIO(b"didFinishPlaying\n")

    def test_spoken_semantics_do_not_rewrite_display(self):
        scene=dict(speech="Counter 保存计数。",readings={"Counter":"计数器"})
        self.assertEqual(spoken_text(scene),"Counter，计数器 保存计数。")
        self.assertEqual(scene["speech"],"Counter 保存计数。")
        self.assertEqual(utterances(spoken_text(scene))[0],("en-US","Counter"))
        with self.assertRaises(ValueError):
            spoken_text(dict(speech="计数器。",locale="en-US"))

    def test_default_bilingual_sentence_is_one_native_male_inference(self):
        text="database，就是校园问答的题库。"
        with patch("voice_service.subprocess.Popen") as launch:
            temp,audio,engine,_=self.n.synthesize(dict(speech=text,symbol="database"))
        self.addCleanup(temp.cleanup)
        launch.assert_called_once()
        argv=launch.call_args.args[0]
        self.assertEqual(argv[-1],text)
        self.assertIn("--sid=68",argv)
        self.assertEqual(engine,"Kokoro v1.1-zh bilingual male 68")
        self.assertIn("lexicon-us-en.txt",next(a for a in argv if a.startswith("--kokoro-lexicon")))
        self.assertEqual(audio.suffix,".wav")

    def test_mute_keeps_player_and_pause_state(self):
        for phase in ["paused","playing"]:
            self.n.phase=phase
            child=self.n.child
            self.assertTrue(self.n.control("mute","")["muted"])
            self.assertEqual(self.n.phase,phase)
            self.assertIs(self.n.child,child)
            self.assertFalse(self.n.control("unmute","")["muted"])
            self.assertEqual(self.n.phase,phase)
            self.n.event.assert_not_called()

    def test_delegate_advances_once(self):
        self.n.tick()
        self.n.tick()
        self.n.event.assert_called_once_with("ended","current")

    def test_completion_needs_no_foreground_or_space_query(self):
        self.n.lens.call.side_effect=AssertionError("Background narration requested UI")
        self.n.tick()
        self.assertEqual(self.n.finished,1)
        self.n.event.assert_called_once_with("ended","current")
        self.n.lens.call.assert_not_called()

    def test_process_exit_alone_cannot_advance(self):
        self.n.child.stdout=io.BytesIO(b"")
        with self.assertRaises(ValueError):
            self.n.tick()
        self.n.event.assert_not_called()

    def test_cancelled_cue_discards_late_completion(self):
        self.n.queue.return_value["token"]="replacement"
        self.n.tick()
        self.n.event.assert_not_called()

    def test_synthesis_completion_cannot_advance(self):
        self.n.phase="synthesizing"
        self.n.confirm=Mock(side_effect=ValueError("draw changed"))
        with self.assertRaises(ValueError):
            self.n.tick()
        self.n.event.assert_not_called()


if __name__=="__main__":
    unittest.main()
