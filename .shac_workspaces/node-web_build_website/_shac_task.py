import os, json
prompt = "Build a website and run Kaggle dataset analysis, then combine them."
html = f'<!doctype html><html><head><meta charset="utf-8"><title>KeevGO App</title></head><body><h1>KeevGO Generated Site</h1><p>{prompt}</p></body></html>'
with open('index.html', 'w', encoding='utf-8') as f: f.write(html)
print(json.dumps({'artifact': os.path.abspath('index.html'), 'port': os.environ.get('SHAC_PORT')}))
