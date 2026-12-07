"""Validate the public queue without a token for the private catalog."""
import json
import os
import re
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from urllib.parse import quote, unquote, urlsplit

REPO = r'[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_.-]{1,100}'
STATUS = {'needs-review': 'BFDADC', 'needs-info': 'FBCA04', 'catalog-approved': '0E8A16'}


def parse_repo(value):
    value = value.strip().rstrip('/')
    m = re.fullmatch(r'https://github\.com/(' + REPO + ')', value, re.I)
    if m and m[1].rsplit('/', 1)[1] not in {'.', '..'}:
        return m[1]
    return None


def sections(body):
    chunks = re.split(r'^### ([^\r\n]+)\r?$', body or '', flags=re.M)
    return {k: v.strip() for k, v in zip(chunks[1::2], chunks[2::2])}


def proposal(body):
    fields = sections(body)
    repo = parse_repo(fields.get('Official GitHub repository', ''))
    try:
        release = urlsplit(fields.get('Stable release', '').strip())
    except ValueError:
        return None
    path = release.path.lstrip('/')
    prefix = (repo or '') + '/releases/tag/'
    tag = unquote(path[len(prefix):])
    if not (repo and fields.get('Shizuku usage', '') not in {'', '_No response_'}
            and release.scheme == 'https' and release.netloc == 'github.com'
            and path.casefold().startswith(prefix.casefold()) and tag and len(tag) <= 200
            and not release.query and not release.fragment):
        return None
    return repo, tag


def api(path, method='GET', payload=None, missing=()):
    if not path.startswith('/') or path.startswith('//'):
        raise ValueError('Unexpected GitHub path')
    headers = {'Accept': 'application/vnd.github+json', 'User-Agent': 'CoreFetch-Community',
               'X-GitHub-Api-Version': '2022-11-28'}
    token = os.environ.get('REVIEW_TOKEN', '')
    if token:
        headers['Authorization'] = 'Bearer ' + token
    if payload is not None:
        headers['Content-Type'] = 'application/json'
    data = json.dumps(payload).encode() if payload is not None else None
    try:
        with urlopen(Request('https://api.github.com' + path, data=data, headers=headers, method=method), timeout=15) as result:
            raw = result.read(4 * 1024 * 1024)
            return json.loads(raw) if raw else None
    except HTTPError as exc:
        if exc.code in missing:
            return None
        raise


def qualify(candidate):
    if not candidate:
        return False
    repo, tag = candidate
    project = api('/repos/' + repo, missing=(404, 451))
    if not project or project.get('private') or project.get('full_name', '').casefold() != repo.casefold():
        return False
    rel = api(f'/repos/{repo}/releases/tags/{quote(tag, safe="")}', missing=(404, 451))
    return bool(rel and not rel['draft'] and not rel['prerelease'] and any(
        a.get('state') == 'uploaded' and a.get('name', '').lower().endswith('.apk')
        and a.get('size', 0) > 0 for a in rel.get('assets', [])))


def status(repo, issue, state):
    path = '/repos/' + repo
    for label, color in STATUS.items():
        if not api(path + '/labels/' + label, missing=(404,)):
            api(path + '/labels', 'POST', {'name': label, 'color': color}, missing=(422,))
    labels = {entry['name'] for entry in api(f'{path}/issues/{issue}/labels')}
    # Add first; do not remove a concurrent owner approval on edits.
    if 'catalog-approved' in labels and state != 'catalog-approved':
        return
    if state not in labels:
        api(f'{path}/issues/{issue}/labels', 'POST', {'labels': [state]})
    for label in (labels & STATUS.keys()) - {state, 'catalog-approved'}:
        api(f'{path}/issues/{issue}/labels/{label}', 'DELETE', missing=(404,))


def main():
    event = json.loads(Path(os.environ['GITHUB_EVENT_PATH']).read_text())
    if 'pull_request' in event['issue'] or not event['issue']['title'].startswith('[App] '):
        return
    name = event['repository']['full_name']
    issue = event['issue']['number']
    current = api(f'/repos/{name}/issues/{issue}')
    if current.get('state') != 'open':
        return
    candidate = proposal(current.get('body'))
    event_name = os.environ['GITHUB_EVENT_NAME']
    if event_name == 'issue_comment':
        comment = event['comment']
        command = re.fullmatch(r'/approve\s+(https://github\.com/[^\s]+)', comment.get('body', '').strip())
        if (not command or not candidate
                or comment['user']['id'] != event['repository']['owner']['id']
                or (parse_repo(command[1]) or '').casefold() != candidate[0].casefold()):
            return
        if qualify(candidate):
            status(name, issue, 'catalog-approved')
        return
    status(name, issue, 'needs-review' if qualify(candidate) else 'needs-info')


if __name__ == '__main__':
    main()
