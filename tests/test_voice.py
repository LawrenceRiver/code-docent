"""Control tests with a file-free fake player; the macOS smoke test uses AVAudioPlayer."""
import io
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from voice_service import Narrator


class VoiceTests(unittest.TestCase):
    def setUp(self):
        lens=Mock()
        lens.inbox=Path("/unused")
        self.n=Narrator(lens)
        self.n.token="current"
        self.n.phase="playing"
        self.n.queue=Mock(return_value={"token":"current","phase":"active"})
        self.n.event=Mock(return_value={"finished":True})
        self.n.child=Mock(returncode=0)
        self.n.child.poll.return_value=0
        self.n.child.stdout=io.BytesIO(b"didFinishPlaying\n")

    def test_delegate_advances_once(self):
        self.n.tick()
        self.n.tick()
        self.n.event.assert_called_once_with("ended","current")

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
