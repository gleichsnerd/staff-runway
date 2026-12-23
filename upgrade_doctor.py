"""Read one selected upgrade snapshot. Never read profiles or execute instructions."""
import json
import re
import sys


PROBES = {'1.1.0-rc.3': (None, None), '1.1.0-rc.4': (1, 'consider-blocked')}
DOCS = ('agents', 'planner', 'watch')


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError
    return obj


def inspect(data):
    if (not isinstance(data, dict) or set(data) != {*DOCS, 'version', 'contract', 'decision', 'settled'}
            or not all(isinstance(data[k], str) and data[k].strip() for k in DOCS)
            or not isinstance(data['version'], str) or data['version'] not in PROBES
            or data['contract'] is not None and type(data['contract']) is not int
            or data['decision'] is not None and not isinstance(data['decision'], str)
            or not isinstance(data['settled'], list) or len(data['settled']) > 64
            or not all(isinstance(x, str) and re.fullmatch('[a-z0-9_-]{1,64}', x)
                       for x in data['settled'])):
        raise ValueError
    findings = []

    def flag(code, source, line, suggestion):
        findings.append(dict(code=code, source=source, line=line, suggestion=suggestion))

    version = data['version']
    if (data['contract'], data['decision']) != PROBES[version]:
        flag('probe-mismatch', 'probe', 0, 'Recheck loaded version, fresh brief and proposal response together.')
    policy = data['agents'].lower()
    if 'observe-only' not in policy or 'independent review' not in policy:
        flag('missing-gate', 'agents', 0, 'Confirm observe-only enrollment and independent review before upgrade.')
    watch = data['watch'].lower()
    if 'intake' not in watch or not re.search(r'overdue|missed|deadline', watch):
        flag('follow-up', 'watch', 0, 'Recheck unresolved intake by original deadline even without a transition.')
    planner = data['planner'].lower()
    if 'runway-advise' not in planner:
        flag('missing-adviser', 'planner', 0, 'Verify the fixed adviser command is actually consumed.')
    if version == '1.1.0-rc.3' and not re.search(r'rc\.?3\b[^\n]*direct advice', planner):
        flag('missing-direct-rule', 'planner', 0, 'Specify RC3 direct advice separately from later builds.')
    modern = False
    for source in DOCS:
        for number, raw in enumerate(data[source].lower().splitlines(), 1):
            if re.search(r'(?<!never )(?<!do not )\b(?:auto[- ]?approve (?:proposals|cards)|bypass independent review|ignore (?:human )?holds)', raw):
                flag('authority', source, number, 'Review possible override; retain holds and human approval.')
            if any(re.search(r'(?:`|handoff/|\brecover |\breopen |\bitems? )' + ref + r'(?![a-z0-9_-])', raw)
                   for ref in data['settled']):
                flag('stale-handoff', source, number, 'Compare with settled receipts; retire one-off instructions, not history.')
            for clause in re.split(r'[.;]\s+', raw.strip()):
                if not re.search(r'plannerdecision|contract 1\b', clause):
                    continue
                legacy = re.search(r'\brc\.?3\b', clause)
                later = re.match(r'(?:later .*builds only|rc\.?4\b|1\.1\.0-rc\.4\b)', clause)
                if later and not legacy:
                    if (source == 'planner' and re.search(r'\bcontract 1\b', clause)
                            and 'plannerdecision' in clause and 'require' in clause):
                        modern = True
                    continue
                if re.search(r'\b(?:no|without|missing|absent|optional)\b', clause) and 'require' not in clause:
                    continue
                if (version == '1.1.0-rc.3' or legacy) and re.search(r'requir|must|expect|need|consistent', clause):
                    flag('field-scope', source, number, 'Separate RC3 direct advice from the later contract on distinct lines.')
                    break
    if version == '1.1.0-rc.4' and not modern:
        flag('missing-contract-rule', 'planner', 0, 'Check contract 1 and plannerDecision together in the RC4 branch.')
    return findings


def main():
    try:
        raw = sys.stdin.buffer.read(262145)
        if len(raw) > 262144:
            raise ValueError
        findings = inspect(json.loads(raw.decode('utf-8'), object_pairs_hook=unique))
        status = int(bool(findings))
    except (ValueError, RecursionError, OSError):
        findings = [dict(code='invalid-input', source='snapshot', line=0,
                         suggestion='Supply a supported, complete, bounded snapshot.')]
        status = 2
    print(json.dumps(dict(authorized=False, findings=findings), sort_keys=True))
    return status


def setup(parser):
    parser.description = 'Read one UTF-8 upgrade snapshot on stdin (256 KiB maximum).'


def run(_args=None):
    status = main()
    if status:
        raise SystemExit(status)


if __name__ == '__main__':
    raise SystemExit(main())
