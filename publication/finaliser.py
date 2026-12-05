"""Publish the verified APK and IPA to the Claim tester download page."""
import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen

from apkdelta import unpack

REPO = "AlamoEditions/claim-android"
TAG = "v0.2.62"
BRANCH = "publier-0.2.62-82"
PREVIOUS = "v0.2.61"
HEAD = "96308aebdba5f95d877d93f48168c73030b72a5a"
IPA = "Claim-0.2.62-82.ipa"
APK = "Claim-Android.apk"
TOKEN = os.environ["GH_TOKEN"]
BASE = Path(__file__).resolve().parent
EXPECTED = json.loads((BASE / "assets.json").read_bytes())


def api(route, method="GET", body=None):
    cmd = ["gh", "api", f"repos/{REPO}/{route}", "--method", method]
    if body is not None:
        cmd.extend(["--input", "-"])
    result = subprocess.run(cmd, check=True, stdout=subprocess.PIPE,
                            input=json.dumps(body).encode() if body is not None else None)
    return json.loads(result.stdout)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def assemble(folder):
    parts = sorted(Path(folder).glob("*.chunk"))
    assert parts and [int(p.stem) for p in parts] == list(range(len(parts))), folder
    return b"".join(p.read_bytes() for p in parts)


def check(name, data):
    item = EXPECTED[name]
    assert len(data) == item["size"] and sha(data) == item["sha256"], name


def verified_assets(release_id, directory):
    items = api(f"releases/{release_id}/assets?per_page=100")
    assert len(items) == len(EXPECTED) and {i["name"] for i in items} == set(EXPECTED)
    for item in items:
        name = item["name"]
        assert item["state"] == "uploaded" and item["digest"] == "sha256:"+EXPECTED[name]["sha256"], name
        path = directory / name
        with path.open("wb") as target:
            subprocess.run(["gh", "api", "-H", "Accept: application/octet-stream",
                            f"repos/{REPO}/releases/assets/{item['id']}"], check=True, stdout=target)
        check(name, path.read_bytes())
        print("Verified", name, EXPECTED[name]["sha256"], flush=True)


def publish():
    assert os.environ["GITHUB_REPOSITORY"] == REPO and os.environ["GITHUB_REF"] == "refs/heads/" + BRANCH
    event=json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_bytes())
    assert event["repository"]["private"] is False and os.environ["RUNNER_OS"] == "Linux"
    releases = api("releases?per_page=100")
    print("Preflight:", json.dumps([{"id": r["id"], "draft": r["draft"], "tag": r["tag_name"]} for r in releases if r["tag_name"] in (TAG, PREVIOUS)]), flush=True)
    previous = api("releases/tags/" + PREVIOUS)
    assert not previous["draft"] and previous["tag_name"] == PREVIOUS
    with tempfile.TemporaryDirectory() as work:
        directory = Path(work)
        visible = [r for r in releases if r["tag_name"] == TAG and not r["draft"]]
        if visible:
            assert len(visible) == 1
            verified_assets(visible[0]["id"], directory)
            return
        assert api("git/ref/heads/main")["object"]["sha"] == HEAD
        assert not api("git/matching-refs/tags/" + TAG)
        url = f"https://github.com/{REPO}/releases/download/{PREVIOUS}/{APK}"
        with urlopen(Request(url, headers={"User-Agent":"Claim-release"}), timeout=120) as stream:
            old_apk = stream.read()
        material = {APK: unpack(old_apk, assemble("apk-0262"), json.loads((BASE/"apk.json").read_bytes())),
                    IPA: assemble("ipa-0262")}
        for name in set(EXPECTED) - {APK, IPA}:
            material[name] = (BASE/"assets"/name).read_bytes()
        for name, data in material.items():
            check(name, data)
        title = "Claim 0.2.62 · La photo change avec la lumière"
        notes = material["NOTES.txt"].decode("utf-8")
        candidates = [r for r in releases if r["draft"] and r["tag_name"] == TAG]
        if candidates:
            assert len(candidates) == 1 and candidates[0]["target_commitish"] == HEAD
            assert candidates[0]["name"] == title and candidates[0]["body"] == notes
            draft = candidates[0]
        else:
            draft = api("releases", "POST", {"tag_name": TAG, "target_commitish": HEAD,
                        "name": title, "body": notes, "draft": True, "prerelease": False})
        assert draft["draft"] and draft["tag_name"] == TAG
        release_id = draft["id"]
        existing = {a["name"]:a for a in api(f"releases/{release_id}/assets?per_page=100")}
        assert set(existing) <= set(EXPECTED)
        for name, data in material.items():
            if name in existing:
                assert existing[name]["state"] == "uploaded" and existing[name]["digest"] == "sha256:"+EXPECTED[name]["sha256"]
                continue
            url = f"https://uploads.github.com/repos/{REPO}/releases/{release_id}/assets?name={quote(name)}"
            req = Request(url, method="POST", data=data, headers={"Authorization":"Bearer "+TOKEN,
                          "Content-Type":"application/octet-stream", "Accept":"application/vnd.github+json"})
            with urlopen(req, timeout=180) as stream:
                item = json.load(stream)
            assert item["state"] == "uploaded" and item["digest"] == "sha256:"+EXPECTED[name]["sha256"], name
        verified_assets(release_id, directory)
        assert api("git/ref/heads/main")["object"]["sha"] == HEAD
        result = api(f"releases/{release_id}", "PATCH", {"draft": False, "make_latest": "true"})
        assert not result["draft"] and result["tag_name"] == TAG
        assert api("releases/tags/" + TAG)["id"] == release_id
        assert api("releases/tags/" + PREVIOUS)["id"] == previous["id"]
        print("Published", result["html_url"], flush=True)


if __name__ == "__main__":
    publish()
