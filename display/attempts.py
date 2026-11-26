import hashlib
import json

from display.history import load_emission


class AttemptConflict(Exception):
    pass


def delivery_signature(envelope):
    identity = {'dispatch', 'card', 'session', 'version'}
    if not isinstance(envelope, dict) or envelope.keys() != identity | {'attempt', 'members'}:
        raise ValueError('invalid delivery fields')
    if any(not isinstance(envelope[key], str) or not envelope[key] for key in identity):
        raise ValueError('invalid delivery identity')
    attempt = envelope['attempt']
    if type(attempt) is not int or not 1 <= attempt <= 2**63 - 1:
        raise ValueError('invalid attempt')
    members = envelope['members']
    if not isinstance(members, list) or not members:
        raise ValueError('expected nonempty members')
    requests, words, positions = set(), {}, {}
    for member in members:
        if not isinstance(member, dict) or member.keys() != {'request', 'word', 'text', 'position'}:
            raise ValueError('invalid member')
        request, word, text, position = (member[key] for key in ('request', 'word', 'text', 'position'))
        if any(not isinstance(value, str) or not value for value in (request, word, text)):
            raise ValueError('invalid member text or identity')
        if type(position) is not int or not 1 <= position <= 2**63 - 1:
            raise ValueError('invalid word position')
        if request in requests:
            raise ValueError('duplicate member')
        if words.setdefault(word, (text, position)) != (text, position):
            raise ValueError('inconsistent word definition')
        if positions.setdefault(position, word) != word:
            raise ValueError('duplicate word position')
        requests.add(request)
    encoded = json.dumps(envelope, sort_keys=True, separators=(',', ':')).encode('ascii')
    return hashlib.sha256(encoded).hexdigest()


def settled_attempt(connection, envelope, signature):
    row = connection.execute(
        'SELECT * FROM screen_deliveries WHERE attempt = ?', (envelope['attempt'],)
    ).fetchone()
    if row is not None:
        if row['signature'] != signature:
            raise AttemptConflict('attempt already binds a different delivery')
        return 'lit', row
    row = connection.execute(
        'SELECT * FROM screen_unlit_attempts WHERE attempt = ?', (envelope['attempt'],)
    ).fetchone()
    if row is not None:
        if row['signature'] != signature:
            raise AttemptConflict('attempt already binds a different delivery')
        return 'not_lit', row
    return None


def attempt_outcome(connection, envelope, settled):
    kind, row = settled
    if kind == 'not_lit':
        return {'status': 'not_lit', 'attempt': envelope['attempt']}
    return {
        'status': 'lit', 'attempt': row['attempt'],
        'emission': load_emission(connection, row['sequence']).as_dict(),
    }


def record_lit_attempt(connection, envelope, signature, emission):
    connection.execute(
        'INSERT INTO screen_deliveries (attempt, dispatch, card, signature, sequence) VALUES (?, ?, ?, ?, ?)',
        (envelope['attempt'], envelope['dispatch'], envelope['card'], signature, emission.sequence),
    )


def record_unlit_attempt(connection, envelope, signature):
    connection.execute(
        '''INSERT OR IGNORE INTO screen_unlit_attempts (attempt, dispatch, card, signature)
           VALUES (?, ?, ?, ?)''',
        (envelope['attempt'], envelope['dispatch'], envelope['card'], signature),
    )


def settle_attempt(store, envelope):
    signature = delivery_signature(envelope)
    with store.write() as connection:
        settled = settled_attempt(connection, envelope, signature)
        if settled is None:
            record_unlit_attempt(connection, envelope, signature)
            return {'status': 'not_lit', 'attempt': envelope['attempt']}
        return attempt_outcome(connection, envelope, settled)
