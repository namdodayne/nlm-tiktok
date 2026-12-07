import os, stat, sys, json, tempfile
from pathlib import Path

NLM = r'''#!{py}
import json, os, sys
a = sys.argv[1:]
with open(os.environ["FAKE_LOG"], "a") as f:
    f.write(json.dumps(a) + "\n")
if a[0] == "create": print(json.dumps({"notebook": {"id": "nb1"}}))
elif a[:2] == ["source", "add-research"]: print(json.dumps({"task_id": "r1"}))
elif a[:2] == ["research", "wait"]: print(json.dumps({"sources": [{"id": "s1"}]}))
elif a[:2] == ["source", "wait"]: print("{}")
elif a[:2] == ["generate", "video"]:
    if os.environ.get("FAKE_FAIL") == "generate":
        sys.stderr.write("boom"); sys.exit(1)
    print(json.dumps({"artifact_id": "art1"}))
elif a[:2] == ["download", "video"]: open(a[2], "wb").write(b"VIDEO")
elif a[0] == "ask": print(json.dumps({"answer": os.environ.get("FAKE_ANSWER", "")}))
'''
FFPROBE = r'''#!{py}
import json
print(json.dumps({{"streams": [{{"codec_type": "video", "width": 1080, "height": 1920}},
  {{"codec_type": "audio"}}], "format": {{"duration": "30.0"}}}}))
'''.replace("{{", "{").replace("}}", "}")


def make_fakes(d: Path) -> None:
    for name, body in (("notebooklm", NLM), ("ffprobe", FFPROBE)):
        p = d / name
        p.write_text(body.replace("{py}", sys.executable), encoding="utf-8")
        p.chmod(p.stat().st_mode | stat.S_IEXEC)
