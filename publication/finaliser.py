"""Publish the qualified Android/iPhone files from the existing Claim draft."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
from urllib.request import Request, urlopen


REPO = "AlamoEditions/claim-android"
API = f"repos/{REPO}"
TAG = "v0.2.59"
HEAD = "d9c6834af3e5b1fbac911561f68ee6a9682da5f1"
IPA = "Claim-0.2.59-79.ipa"
HASHES = {
    "Claim-Android.apk": "c1555c497ab98368981c978a81163817e9ea11926b947fa4e4919c3632101266",
    "latest.json": "e0e04518c005c235df953ea8c6b4ce539da8c0651e60ffc49e136aaa6c8820cd",
    "NOTES.txt": "cbaa48cf7cdd2cd9260531fe0efc385fdbcdf5520dce570eb968be7ebf06b1f7",
    "README.txt": "c2962042ae31e099d3e454af2c024644057330f439eabe45a09c147b16d226a2",
    "SHA256SUMS.txt": "63f19af21a5deee559f8733ef5d9db18a188a01585438cbf084cd3ce626bfed3",
    IPA: "5b6e0efeaad4eb8c7454773fac70f237db62c1500fd3b6112e028e48a27fc180",
}


def api(path, body=None):
    command = ["gh", "api", f"{API}/{path}"]
    if body is not None:
        command.extend(["--method", "PATCH", "--input", "-"])
    result = subprocess.run(command, input=json.dumps(body).encode() if body else None, stdout=subprocess.PIPE, check=True)
    return json.loads(result.stdout)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def assets(release_id):
    items = api(f"releases/{release_id}/assets?per_page=100")
    assert len(items) == len({asset["name"] for asset in items}), "Repeated asset name"
    return {asset["name"]: asset for asset in items}


def matching(items, expected):
    return all(name in items and items[name]["state"] == "uploaded"
               and items[name].get("digest") == "sha256:" + HASHES[name] for name in expected)


def verify_bytes(items, work):
    assert set(items) == set(HASHES) and matching(items, HASHES)
    for name, item in items.items():
        path = work / name
        with path.open("wb") as target:
            subprocess.run(["gh", "api", "-H", "Accept: application/octet-stream",
                            f"{API}/releases/assets/{item['id']}"], check=True, stdout=target)
        assert path.stat().st_size == item["size"] and digest(path) == HASHES[name], name
        print(f"Verified {name}: {item['size']} bytes, {HASHES[name]}", flush=True)


def retire_own_draft(published_id):
    former = {name: sha for name, sha in HASHES.items() if name != IPA}
    former.update({"latest.json": "2c83b775e9d57314076bada92c3244a448d67685c0a3cb23dbee8d65b9a35acf",
                   "SHA256SUMS.txt": "a12601f73bab97e56ee48e22c4f8d97dae3a37c20cebb8fe7a5c42a7c9eb58a5"})
    marker = "https://github.com/AlamoEditions/claim-android/releases/tag/untagged-5451512f842a5bb62d38"
    for candidate in api("releases?per_page=100"):
        if candidate["id"] != 469406433 or candidate["id"] == published_id or not candidate["draft"]:
            continue
        fresh = api(f"releases/{candidate['id']}")
        state = assets(candidate["id"])
        if (fresh["draft"] and fresh["tag_name"] == TAG and fresh["html_url"] == marker and set(state) == set(former)
                and all(a["digest"] == "sha256:" + former[n] for n,a in state.items())):
            subprocess.run(["gh", "api", "--method", "DELETE", f"{API}/releases/{candidate['id']}"], check=True)
            print("Retired own intermediate unpublished draft", candidate["id"], flush=True)


def publish():
    repo = os.environ["GITHUB_REPOSITORY"]
    assert repo == REPO and os.environ["GITHUB_REF"] == "refs/heads/publier-0.2.59-79"
    releases = api("releases?per_page=100")
    previous = api("releases/tags/v0.2.58")
    assert not previous["draft"] and previous["tag_name"] == "v0.2.58"
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        for release in releases:
            if not release["draft"] and release["tag_name"] == TAG:
                verify_bytes(assets(release["id"]), work)
                print("Release already published and verified", release["html_url"])
                retire_own_draft(release["id"])
                return
        assert api("git/ref/heads/main")["object"]["sha"] == HEAD
        assert all(tag["ref"] != "refs/tags/" + TAG for tag in api(f"git/matching-refs/tags/{TAG}"))
        android = set(HASHES) - {IPA}
        candidates = []
        for release in releases:
            if release["draft"]:
                items = {asset["name"]: asset for asset in release["assets"]}
                if set(items) in (android, set(HASHES)) and matching(items, android):
                    candidates.append(release["id"])
        if len(candidates) != 1:
            raise RuntimeError(f"Expected exactly one existing verified draft; found {len(candidates)}")
        release_id, = candidates
        print("Selected draft", release_id, flush=True)
        items = assets(release_id)
        if IPA not in items:
            parts = sorted(Path("ipa-0259").glob("*.chunk"))
            assert parts and [int(p.stem) for p in parts] == list(range(len(parts)))
            path = work / IPA
            with path.open("wb") as output:
                for part in parts:
                    output.write(part.read_bytes())
            assert path.stat().st_size == 55558005 and digest(path) == HASHES[IPA]
            upload = Request(f"https://uploads.github.com/repos/{REPO}/releases/{release_id}/assets?name={IPA}",
                             headers={"Authorization": "Bearer " + os.environ["GH_TOKEN"],
                                      "Accept": "application/vnd.github+json",
                                      "Content-Type": "application/octet-stream"},
                             data=path.read_bytes(), method="POST")
            with urlopen(upload, timeout=180) as result:
                uploaded = json.load(result)
            assert uploaded["name"] == IPA and uploaded["state"] == "uploaded"
            items = assets(release_id)
        verify_bytes(items, work)
        published = api(f"releases/{release_id}", {
            "tag_name": TAG, "target_commitish": HEAD, "name": "Claim 0.2.59 · Le fil à plomb",
            "body": (work / "NOTES.txt").read_text(encoding="utf-8"), "draft": False,
            "prerelease": False, "make_latest": "true",
        })
        assert not published["draft"] and published["tag_name"] == TAG
        assert api(f"releases/tags/{TAG}")["id"] == release_id
        print("Published", published["html_url"], flush=True)
        retire_own_draft(release_id)


if __name__ == "__main__":
    publish()
