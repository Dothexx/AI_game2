"""通过网页提交处理器和本地 HTTP 接口验证教会章存档与排序。"""
from http.server import ThreadingHTTPServer
from pathlib import Path
import json
import subprocess
from threading import Thread
import unittest
from unittest.mock import patch

from fate_server import Handler, REPORT_HEAD

ROOT = Path(__file__).resolve().parent


def scripted_completion(prompt, payload, **kwargs):
    text = json.loads(payload)["player"]
    chat = "你好" in text
    beats = [{"kind": "action", "who": "旁白", "text": "她停下脚步。"},
             {"kind": "dialogue", "who": "saber", "text": "我陪你。"},
             {"kind": "decision", "who": "旁白", "text": "她等你回答。"}]
    if not chat:
        beats[0]["people"] = {"saber": {"emotion": "安心"}}
    if "画画" in text:
        beats[-1]["who"] = "rin"
    response = {"mode": "chat" if chat else "director", "beats": beats}
    if "把这段录音交给教务处" in text:
        return json.dumps({"mode":"director", "schoolAction":"report"})
    if "快门托付" in text:
        return json.dumps({"mode": "director", "personAction": "request"})
    if "揣进口袋" in text:
        response["itemAction"] = {"action": "pickup", "item": "street-purse"}
    return json.dumps(response)


class ChurchSubmissionTests(unittest.TestCase):
    @patch("fate_server.client")
    def test_chapter_submissions(self, client):
        client.complete.side_effect = scripted_completion
        self.assertIsNotNone(REPORT_HEAD)
        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                result = subprocess.run(
                    ["node", "tools/test_church_submission.cjs", str(server.server_port)],
                    cwd=ROOT, capture_output=True, encoding="utf8", timeout=30)
                self.assertEqual(result.returncode, 0, result.stderr or result.stdout)
            finally:
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    unittest.main()
