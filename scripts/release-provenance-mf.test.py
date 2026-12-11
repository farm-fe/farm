"""Offline MF frozen-scope contract for the existing release signer and verifier; synthetic data, no signing."""
# cspell:words importlib
import base64
import copy
import importlib.util
import json
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('release_proof_mf_tests', Path(__file__).with_name('release-provenance.test.py'))
base = importlib.util.module_from_spec(spec); spec.loader.exec_module(base)
m, fixture = base.m, base.fixture
SHA = 'a' * 40
NAME = 'mf-one-package-candidate-' + SHA + '-1'


class MfRoleContract(unittest.TestCase):
    def test_mf_role_is_one_bundle_from_its_own_producer_and_other_scopes_are_unchanged(self):
        self.assertEqual(m.CALLERS['mf'], '.github/workflows/mf-bundle-candidate.yaml')
        self.assertEqual(m.cells('mf'), {'bundle': {'producer': 'bundle', 'uploadStep': 'Upload MF one-package candidate',
            'artifactName': 'mf-one-package-candidate-{sourceSHA}-{originAttempt}'}})
        self.assertEqual(set(m.cells('frozen')), {'seal', 'candidates'})
        self.assertEqual(set(m.cells('cargo')), {'cargo'})
        self.assertEqual({scope: path for scope, path in m.CALLERS.items() if scope != 'mf'},
                         {'frozen': m.NPM, 'public': m.NPM, 'registry': m.NPM, 'cargo': m.CARGO,
                          **{'native-' + abi: m.NPM for abi in m.NATIVE_ABIS}})

    def test_signer_prepares_exact_mf_binding_for_a_main_push_of_its_producer(self):
        api, env, outputs, templates, *_ = fixture('mf')
        manifest = json.loads(m.prepare(api, env, 'mf', outputs, templates))
        self.assertEqual(manifest['callerWorkflow'], m.MF)
        self.assertEqual([(row['cell'], row['producer'], row['uploadStep'], row['artifactName']) for row in manifest['bindings']],
                         [('bundle', 'bundle', 'Upload MF one-package candidate', NAME)])

    def test_signer_refuses_mf_outside_push_main_its_own_caller_or_its_exact_upload(self):
        def env_change(key, value):
            return lambda api, env, outputs, run, jobs, artifacts: env.update({key: value})
        def run_change(key, value):
            return lambda api, env, outputs, run, jobs, artifacts: run.update({key: value})
        cases = {
            'dispatch event': env_change('GITHUB_EVENT_NAME', 'workflow_dispatch'),
            'pull request event': env_change('GITHUB_EVENT_NAME', 'pull_request'),
            'non-main ref': env_change('GITHUB_REF', 'refs/heads/topic'),
            'other caller workflow': env_change('GITHUB_WORKFLOW_REF', m.REPOSITORY + '/' + m.NPM + '@refs/heads/main'),
            'dispatch run': run_change('event', 'workflow_dispatch'),
            'non-main run': run_change('head_branch', 'topic'),
            'run of another workflow': run_change('path', m.NPM),
            'failed bundle job': lambda api, env, outputs, run, jobs, artifacts: jobs[0].update(conclusion='failure'),
            'unnamed upload step': lambda api, env, outputs, run, jobs, artifacts: jobs[0]['steps'][0].update(name=None),
            'foreign artifact name': lambda api, env, outputs, run, jobs, artifacts:
                next(iter(artifacts.values())).update(name='mf-one-package-candidate-' + 'f' * 40 + '-1'),
            'extra cell': lambda api, env, outputs, run, jobs, artifacts: outputs.update(extra=copy.deepcopy(outputs['bundle'])),
        }
        for label, arrange in cases.items():
            with self.subTest(label):
                api, env, outputs, templates, run, jobs, artifacts, _ = fixture('mf')
                arrange(api, env, outputs, run, jobs, artifacts)
                with self.assertRaises(ValueError):
                    m.prepare(api, env, 'mf', outputs, templates)


class MfFrozenVerifier(unittest.TestCase):
    def setUp(self):
        self.api, env, outputs, templates, self.run, jobs, artifacts, _ = fixture('mf')
        self.source = {'sha': SHA, 'tree': 'b' * 40}
        self.row = json.loads(m.prepare(self.api, env, 'mf', outputs, templates))['bindings'][0]
        self.proofs = 1
        original = self.api.get
        def get(route):
            if '/artifacts?' in route:
                rows = [{'id': 400, 'name': 'farm-release-bindings-mf-42-1'}] * self.proofs
                return {'total_count': len(rows), 'artifacts': rows}
            return original(route)
        self.api.get = get

    def provider(self, transport, run, source, scope):
        # Offline seam in place of verified_run's pinned-CLI signature check (covered in release-provenance.test.py).
        self.assertEqual(scope, 'mf')
        return m.expected_policy(run, source, scope), {'bundle': copy.deepcopy(self.row)}

    def test_verifier_returns_the_signed_mf_bundle_by_exact_artifact_id(self):
        artifact, origin, job = m.find_frozen_binding(self.api, self.source, 'mf', 42, 1, self.row['artifactId'], 'bundle',
                                                      proof_provider=self.provider)
        self.assertEqual((artifact['id'], artifact['name'], origin['run_attempt'], job['name']),
                         (self.row['artifactId'], NAME, 1, 'bundle'))

    def test_verifier_refuses_wrong_role_substitute_bytes_missing_proof_and_non_push_producer(self):
        with self.subTest('other role'), self.assertRaisesRegex(ValueError, 'Unsupported frozen proof role'):
            m.find_frozen_binding(self.api, self.source, 'mf', 42, 1, self.row['artifactId'], 'seal', proof_provider=self.provider)
        with self.subTest('substitute artifact'), self.assertRaisesRegex(ValueError, 'cannot choose replacement bytes'):
            m.find_frozen_binding(self.api, self.source, 'mf', 42, 1, self.row['artifactId'] + 1, 'bundle', proof_provider=self.provider)
        self.proofs = 0
        with self.subTest('no signed proof'), self.assertRaisesRegex(ValueError, 'no trusted signed producer'):
            m.find_frozen_binding(self.api, self.source, 'mf', 42, 1, self.row['artifactId'], 'bundle', proof_provider=self.provider)
        self.proofs = 1
        for key, value in [('event', 'workflow_dispatch'), ('head_branch', 'topic'), ('path', m.NPM)]:
            self.run[key] = value
            with self.subTest(key), self.assertRaises(ValueError):
                m.find_frozen_binding(self.api, self.source, 'mf', 42, 1, self.row['artifactId'], 'bundle', proof_provider=self.provider)
            self.setUp()


REPO = Path(__file__).resolve().parent.parent
TEMPLATES = REPO / 'scripts' / 'release-provenance-templates' / 'mf'
LIVE = ['.github/workflows/mf-bundle-candidate.yaml', '.github/workflows/release-proof-call.yaml']


def reviewed_templates():
    # Same loading rules as release-provenance.py main(): strict index, fixed paths, no symlinks.
    index = m.policy.strict_json((TEMPLATES / 'index.json').read_bytes())
    files = {}
    for path in index:
        file = TEMPLATES / path
        assert file.is_file() and not file.is_symlink(), path
        files[path] = file.read_bytes()
    return index, files


class MfReviewedTemplates(unittest.TestCase):
    """The signer fetches the live caller sources at the source SHA and requires these exact bytes."""

    def prepare_against(self, live, templates):
        api, env, outputs, _, *_ = fixture('mf')
        original = api.get
        def get(route):
            if route.startswith('/contents/'):
                path = route.removeprefix('/contents/').split('?ref=')[0]
                data = live[path] if path in live else (REPO / path).read_bytes()
                return {'type': 'file', 'path': path, 'encoding': 'base64', 'size': len(data),
                        'content': base64.b64encode(data).decode()}
            return original(route)
        api.get = get
        return m.prepare(api, env, 'mf', outputs, templates)

    def live(self):
        return {path: (REPO / path).read_bytes() for path in LIVE}

    def test_index_names_exactly_the_mf_caller_and_the_existing_proof_call(self):
        index, templates = reviewed_templates()
        self.assertEqual(index, LIVE)
        self.assertIn(m.CALLERS['mf'], index)
        for path, body in templates.items():
            self.assertNotIn(b'__REVIEWED_SIGNER_REVISION__', body)
            self.assertEqual(body, (REPO / path).read_bytes(), path)

    def test_signer_prepares_mf_with_the_reviewed_templates_and_live_sources(self):
        _, templates = reviewed_templates()
        manifest = json.loads(self.prepare_against(self.live(), templates))
        self.assertEqual((manifest['callerWorkflow'], [row['cell'] for row in manifest['bindings']]), (m.MF, ['bundle']))

    def test_signer_refuses_any_workflow_or_template_mismatch(self):
        _, templates = reviewed_templates()
        caller, proof = LIVE
        cases = {
            'caller widened permissions': ({caller: lambda b: b.replace(b'attestations: write', b'attestations: write\n      packages: write')}, None),
            'caller dropped main-push condition': ({caller: lambda b: b.replace(b" && github.event_name == 'push'", b'')}, None),
            'caller renamed upload step': ({caller: lambda b: b.replace(b'Upload MF one-package candidate', b'Upload candidate')}, None),
            'proof call changed': ({proof: lambda b: b + b'# changed\n'}, None),
            'template index omits the MF caller': ({}, {proof: templates[proof]}),
            'template index names another caller': ({}, {**templates, m.CARGO: templates[caller]}),
            'template differs from reviewed bytes': ({}, {**templates, caller: templates[caller] + b'\n'}),
            'template carries a signer placeholder': ({}, {**templates, proof: templates[proof] + b'#__REVIEWED_SIGNER_REVISION__\n'}),
        }
        for label, (edits, override) in cases.items():
            with self.subTest(label):
                live = self.live()
                for path, edit in edits.items():
                    changed = edit(live[path]); self.assertNotEqual(changed, live[path]); live[path] = changed
                with self.assertRaises(ValueError):
                    self.prepare_against(live, override if override is not None else templates)


if __name__ == '__main__':
    unittest.main(verbosity=2)
