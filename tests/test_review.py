import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import review as R


def body(link, release='', usage='Uses Shizuku for X'):
    return (f'### App source link\n\n{link}\n\n### Stable release\n\n{release or "_No response_"}\n\n'
            f'### Shizuku usage\n\n{usage}\n')


class ParseTests(unittest.TestCase):
    def test_sources(self):
        cases = {
            'https://github.com/a/b': ('github', 'a/b'),
            'https://gitlab.com/g/sub/p': ('gitlab', 'g/sub/p'),
            'https://f-droid.org/packages/com.x.app/': ('fdroid', 'com.x.app'),
            'https://f-droid.org/ar/packages/com.x.app/': ('fdroid', 'com.x.app'),
            'https://apt.izzysoft.de/fdroid/index/apk/com.x.app': ('izzy', 'com.x.app'),
            'https://play.google.com/store/apps/details?id=com.x.app': ('play', 'com.x.app'),
        }
        for url, expected in cases.items():
            self.assertEqual(R.parse_source(url), expected, url)
        for bad in ('https://gitlab.com.evil.io/a/b', 'http://gitlab.com/a/b', 'https://github.com/a/../b',
                    'https://f-droid.org/packages/', 'javascript:alert(1)'):
            self.assertIsNone(R.parse_source(bad), bad)

    def test_proposal_needs_release_only_for_github(self):
        self.assertIsNone(R.proposal(body('https://github.com/a/b')))
        self.assertEqual(R.proposal(body('https://github.com/a/b', 'https://github.com/a/b/releases/tag/v1')),
                         ('github', 'a/b', 'v1'))
        self.assertEqual(R.proposal(body('https://gitlab.com/a/b')), ('gitlab', 'a/b', None))
        self.assertEqual(R.proposal(body('https://f-droid.org/packages/com.x.app/')), ('fdroid', 'com.x.app', None))
        self.assertIsNone(R.proposal(body('https://gitlab.com/a/b', usage='')))

    def test_old_issue_label_still_works(self):
        old = '### Official GitHub repository\n\nhttps://github.com/a/b\n\n### Stable release\n\nhttps://github.com/a/b/releases/tag/v1\n\n### Shizuku usage\n\nx'
        self.assertEqual(R.proposal(old), ('github', 'a/b', 'v1'))


class RoleTests(unittest.TestCase):
    def test_owner_role_forms(self):
        c = lambda b, i=1: {'user': {'id': i}, 'body': b}
        self.assertEqual(R.owner_role([c('/approve https://f-droid.org/packages/a.b mandatory')], 1), 'mandatory')
        self.assertEqual(R.owner_role([c('/role Optional')], 1), 'optional')
        self.assertIsNone(R.owner_role([c('/role optional', 2)], 1))
        self.assertIsNone(R.owner_role([c('/approve https://f-droid.org/packages/a.b')], 1))


class FlowTests(unittest.TestCase):
    def run_main(self, issue_body, comments, comment, event_name='issue_comment', qualified=True):
        import json, tempfile
        event = {'issue': {'title': '[App] X', 'number': 5}, 'repository': {'full_name': 'o/c', 'owner': {'id': 1}},
                 'comment': comment}
        with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False) as f:
            json.dump(event, f)
        calls = []

        def fake_api(path, method='GET', payload=None, missing=()):
            if path.endswith('/comments?per_page=100'):
                return comments
            if path == '/repos/o/c/issues/5':
                return {'state': 'open', 'body': issue_body}
            return None
        with patch.dict(os.environ, {'GITHUB_EVENT_PATH': f.name, 'GITHUB_EVENT_NAME': event_name}), \
                patch.object(R, 'api', fake_api), patch.object(R, 'qualify', lambda c: qualified), \
                patch.object(R, 'status', lambda *a: calls.append(a[2])):
            R.main()
        return calls

    def test_gitlab_approval_without_role_is_enough(self):
        comment = {'user': {'id': 1}, 'body': '/approve https://gitlab.com/a/b'}
        self.assertEqual(self.run_main(body('https://gitlab.com/a/b'), [comment], comment), ['catalog-approved'])

    def test_fdroid_needs_role_then_approves_on_late_role(self):
        approve = {'user': {'id': 1}, 'body': '/approve https://f-droid.org/packages/com.x.app/'}
        issue = body('https://f-droid.org/packages/com.x.app/')
        self.assertEqual(self.run_main(issue, [approve], approve), [])
        role = {'user': {'id': 1}, 'body': '/role optional'}
        self.assertEqual(self.run_main(issue, [approve, role], role), ['catalog-approved'])

    def test_other_users_and_other_sources_never_approve(self):
        stranger = {'user': {'id': 2}, 'body': '/approve https://gitlab.com/a/b'}
        self.assertEqual(self.run_main(body('https://gitlab.com/a/b'), [stranger], stranger), [])
        wrong = {'user': {'id': 1}, 'body': '/approve https://gitlab.com/x/y'}
        self.assertEqual(self.run_main(body('https://gitlab.com/a/b'), [wrong], wrong), [])

    def test_new_issue_is_labelled_by_verdict(self):
        self.assertEqual(self.run_main(body('https://gitlab.com/a/b'), [], {}, 'issues', True), ['needs-review'])
        self.assertEqual(self.run_main(body('https://gitlab.com/a/b'), [], {}, 'issues', False), ['needs-info'])
        self.assertEqual(self.run_main(body('https://gitlab.com/a/b'), [], {}, 'issues', None), ['needs-review'])


if __name__ == '__main__':
    unittest.main()
