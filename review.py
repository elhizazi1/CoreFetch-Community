"""Validate the public queue without a token for the private catalog."""
import json
import os
import re
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from urllib.parse import quote, unquote, urlsplit

REPO = r'[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_.-]{1,100}'
PACKAGE = r'[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)+'
STATUS = {'needs-review': 'BFDADC', 'needs-info': 'FBCA04', 'catalog-approved': '0E8A16'}
ROLE_WORDS = r'(?:mandatory|required|optional|secondary)'
SOURCE_URL = (
    r'https://(?:github\.com/(' + REPO + r')'
    r'|gitlab\.com/([A-Za-z0-9_.-]{1,100}(?:/[A-Za-z0-9_.-]{1,100}){1,4})'
    r'|(?:www\.)?f-droid\.org/(?:[a-z]{2,3}(?:-[A-Za-z]{2,4})?/)?packages/(' + PACKAGE + ')'
    r'|apt\.izzysoft\.de/fdroid/index/apk/(' + PACKAGE + ')'
    r'|play\.google\.com/store/apps/details\?id=(' + PACKAGE + r')(?:&[a-z]{2,3}=[A-Za-z0-9_-]+)*)'
)
KINDS = ('github', 'gitlab', 'fdroid', 'izzy', 'play')
# The owner must state the dependency type for sources whose APK the bot cannot analyse itself.
ROLE_REQUIRED = {'fdroid', 'izzy', 'play'}
SOURCE_LABELS = ('App source link', 'Official GitHub repository')


def parse_source(value):
    """(kind, reference) for a supported public link, otherwise None."""
    match = re.fullmatch(SOURCE_URL + r'/?', (value or '').strip(), re.I)
    if not match:
        return None
    for kind, ref in zip(KINDS, match.groups()):
        if ref:
            if any(part in {'.', '..'} for part in ref.split('/')):
                return None
            return kind, ref
    return None


def parse_repo(value):
    found = parse_source(value)
    return found[1] if found and found[0] == 'github' else None


def sections(body):
    chunks = re.split(r'^### ([^\r\n]+)\r?$', body or '', flags=re.M)
    return {k: v.strip() for k, v in zip(chunks[1::2], chunks[2::2])}


def proposal(body):
    """(kind, reference, release tag or None) for a well-formed suggestion."""
    fields = sections(body)
    link = next((fields[k] for k in SOURCE_LABELS if fields.get(k)), '')
    source = parse_source(link)
    if not source or fields.get('Shizuku usage', '') in {'', '_No response_'}:
        return None
    kind, ref = source
    if kind != 'github':
        return kind, ref, None
    try:
        release = urlsplit(fields.get('Stable release', '').strip())
    except ValueError:
        return None
    path = release.path.lstrip('/')
    prefix = ref + '/releases/tag/'
    tag = unquote(path[len(prefix):])
    if not (release.scheme == 'https' and release.netloc == 'github.com'
            and path.casefold().startswith(prefix.casefold()) and tag and len(tag) <= 200
            and not release.query and not release.fragment):
        return None
    return kind, ref, tag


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


def page_exists(url):
    """True/False when the site answers 200 or 404/410; None when it cannot be checked."""
    try:
        with urlopen(Request(url, headers={'User-Agent': 'CoreFetch-Community'}), timeout=15) as result:
            result.read(1024)
            return result.status == 200
    except HTTPError as exc:
        return False if exc.code in (404, 410) else None
    except OSError:
        return None


def qualify(candidate):
    """True when the suggestion looks valid, False when it is definitely not, None when it needs a person."""
    if not candidate:
        return False
    kind, ref, tag = candidate
    if kind == 'github':
        project = api('/repos/' + ref, missing=(404, 451))
        if not project or project.get('private') or project.get('full_name', '').casefold() != ref.casefold():
            return False
        rel = api(f'/repos/{ref}/releases/tags/{quote(tag, safe="")}', missing=(404, 451))
        return bool(rel and not rel['draft'] and not rel['prerelease'] and any(
            a.get('state') == 'uploaded' and a.get('name', '').lower().endswith('.apk')
            and a.get('size', 0) > 0 for a in rel.get('assets', [])))
    if kind == 'gitlab':
        found = page_exists('https://gitlab.com/api/v4/projects/' + quote(ref, safe=''))
    elif kind == 'fdroid':
        found = page_exists(f'https://f-droid.org/packages/{ref}/')
    elif kind == 'izzy':
        found = page_exists(f'https://apt.izzysoft.de/fdroid/index/apk/{ref}')
    else:
        # Google Play does not answer reliably to scripts: a person decides.
        return None
    return found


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


def owner_role(comments, owner_id):
    """Dependency type the owner wrote as `/role X` or at the end of `/approve URL X`."""
    for comment in reversed(comments or []):
        if comment.get('user', {}).get('id') != owner_id:
            continue
        body = (comment.get('body') or '').strip()
        found = re.fullmatch(r'/role[ \t]+(' + ROLE_WORDS + ')', body, re.I) or re.fullmatch(
            r'/approve[ \t]+\S+[ \t]+(?:/?role[ \t]+)?(' + ROLE_WORDS + ')', body, re.I)
        if found:
            return found[1].lower()
    return None


def approves(comment, owner_id, candidate):
    """True when the repository owner approved exactly the source this issue proposes."""
    if comment.get('user', {}).get('id') != owner_id:
        return False
    command = re.fullmatch(r'/approve[ \t]+(https://\S+?)(?:[ \t]+(?:/?role[ \t]+)?' + ROLE_WORDS + ')?',
                           (comment.get('body') or '').strip(), re.I)
    found = parse_source(command[1]) if command else None
    return bool(found and (found[0], found[1].casefold()) == (candidate[0], candidate[1].casefold()))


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
        owner_id = event['repository']['owner']['id']
        if not candidate or comment['user']['id'] != owner_id:
            return
        body = comment.get('body', '').strip()
        command = re.fullmatch(r'/approve[ \t]+(https://\S+?)(?:[ \t]+(?:/?role[ \t]+)?' + ROLE_WORDS + ')?', body, re.I)
        late_role = re.fullmatch(r'/role[ \t]+' + ROLE_WORDS, body, re.I)
        if not command and not (late_role and candidate[0] in ROLE_REQUIRED):
            return
        comments = api(f'/repos/{name}/issues/{issue}/comments?per_page=100') or []
        if not any(approves(c, owner_id, candidate) for c in comments + [comment]):
            return
        if candidate[0] in ROLE_REQUIRED and not owner_role(comments + [comment], owner_id):
            return  # the bot cannot analyse this source: the owner must state the dependency type
        if qualify(candidate) is not False:
            status(name, issue, 'catalog-approved')
        return
    verdict = qualify(candidate)
    status(name, issue, 'needs-info' if verdict is False else 'needs-review')


if __name__ == '__main__':
    main()
