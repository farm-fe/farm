"""Verify the archived signature, then revalidate the exact public Docs pair."""
import json
from pathlib import Path
import urllib.parse

from importlib.util import module_from_spec, spec_from_file_location


def load(name):
    spec = spec_from_file_location(name, Path(__file__).with_name(name + ".py"))
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def verify(root):
    signed = load("docs-retained-reader").verify_archived_proof(root)
    registry = load("release-registry-selection").Registry()

    def latest(name):
        url = "https://registry.npmjs.org/-/package/" + urllib.parse.quote(name, safe="@") + "/dist-tags"
        result = registry.reader.json(url)
        return result.get("latest") if isinstance(result, dict) else None

    return load("docs-pair-registry-proof").verify_promoted_pair(signed, lookup=registry.lookup, latest=latest)


if __name__ == "__main__":
    print(json.dumps(verify(Path(__file__).resolve().parent.parent), separators=(",", ":")))
