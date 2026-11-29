import os, json
ctx = json.loads(os.environ.get('SHAC_UPSTREAM_CONTEXT', '{}'))
print('Merged upstream results:', json.dumps(ctx, indent=2))
