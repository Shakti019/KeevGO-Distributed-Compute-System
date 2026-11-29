import json, statistics
sample = [12, 18, 25, 31, 44, 53]
summary = {'count': len(sample), 'mean': round(statistics.mean(sample), 2), 'max': max(sample)}
with open('analysis_summary.json', 'w', encoding='utf-8') as f: json.dump(summary, f)
print(json.dumps(summary))
