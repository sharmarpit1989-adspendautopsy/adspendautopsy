import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import swarm


def idle(id_, reason):
    return NS(id=id_, type="session.status_idle", stop_reason=NS(type=reason))


class Stream(list):
    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


class SwarmTest(unittest.TestCase):
    def setUp(self):
        self.client = mock.MagicMock()
        self.events = self.client.beta.sessions.events
        patcher = mock.patch.object(swarm.time, "sleep")
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_denies_uncertain_calls_once_and_survives_a_dropped_stream(self):
        ask = NS(id="t1", type="agent.tool_use", name="bash", evaluated_permission="ask")
        self.events.stream.side_effect = [Stream([ask, idle("i1", "requires_action")]),
                                          Stream([idle("i2", "end_turn")])]
        self.events.list.side_effect = [[], [ask, idle("i1", "requires_action")]]
        self.assertEqual(swarm.follow(self.client, "s"), "end_turn")
        self.events.send.assert_called_once()
        self.assertEqual(self.events.send.call_args.kwargs["events"][0]["result"], "deny")

    def test_download_ignores_unexpected_names(self):
        self.client.beta.files.list.return_value = [
            NS(id="a", filename="../../evil", downloadable=True),
            NS(id="b", filename="kit.md", downloadable=True)]
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(swarm.download(self.client, "s", Path(tmp), ["kit.md"]), {"kit.md"})
        self.client.beta.files.download.assert_called_once_with("b")

    def test_grow_starts_an_empty_sales_log(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(swarm, "ROOT", Path(tmp)), \
                mock.patch.object(swarm, "run") as run:
            (Path(tmp) / "pipeline.example.csv").write_text("date,source\n")
            swarm.grow(self.client, NS(focus=None, budget="1"))
            self.assertEqual((Path(tmp) / "private/pipeline.csv").read_text(), "date,source\n")
            run.assert_called_once()

    def test_teardown_needs_client_agreement(self):
        with self.assertRaisesRegex(SystemExit, "agreement"):
            swarm.teardown(self.client, NS(client_agreed=False))
        self.client.files.upload.assert_not_called()

    def test_full_teardown_run(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(swarm, "ROOT", Path(tmp)):
            root = Path(tmp)
            (root / "rubrics").mkdir()
            (root / "rubrics/teardown.md").write_text("rubric")
            (root / "claude-lock.json").write_text(json.dumps({"resources": {
                "./agents/teardown.md": {"id": "agent_1"}, "./environments/teardown.yaml": {"id": "env_1"}}}))
            (root / "my terms.csv").write_text("Cost\n1")
            self.client.files.upload.return_value = NS(id="file_1")
            self.client.beta.sessions.create.return_value = NS(id="sesn_1")
            self.events.list.return_value = []
            self.events.stream.return_value = Stream([idle("i", "end_turn")])
            self.client.beta.files.list.return_value = [
                NS(id=n, filename=n, downloadable=True) for n in ("report.md", "video-script.md")]
            self.client.beta.sessions.retrieve.return_value = NS(outcome_evaluations=[NS(result="satisfied")])
            args = NS(client_agreed=True, exports=[root / "my terms.csv"], context=None, budget="500")
            self.assertEqual(swarm.teardown(self.client, args), 0)
        sent = self.client.beta.sessions.create.call_args.kwargs
        self.assertEqual(sent["resources"][0]["mount_path"], "/data/1-my-terms.csv")
        self.assertEqual(sent["budget"]["max_list_cost"]["amount"], "500")
        self.client.files.delete.assert_called_once_with("file_1")


if __name__ == "__main__":
    unittest.main()
