import json, glob, os, sys
here = sys.argv[1]
for path in sorted(glob.glob(os.path.join(here, 'results', '*.json'))):
    d = json.load(open(path, encoding='utf-8'))
    counts = {}
    fails = []
    for f in d['files']:
        for r in f['reports']:
            if r['phase'] == 'call' or r['outcome'] != 'passed':
                counts[r['outcome']] = counts.get(r['outcome'], 0) + 1
                if r['outcome'] == 'failed':
                    fails.append(r['node'])
        if 'STOPPED' in f.get('output_tail', ''):
            fails.append('STOPPED')
    print(os.path.basename(path), d['exitstatus'], counts, fails[:6])