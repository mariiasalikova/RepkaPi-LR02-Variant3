import csv, statistics, json
from pathlib import Path
root=Path(__file__).resolve().parent/'results'
fields=['system_cpu_pct','process_cpu_pct','ram_pct','rss_mib','fps','temp_c']
with (root/'summary.csv').open('w',newline='') as f:
 w=csv.writer(f); w.writerow(['run','mode','hardware','samples']+[x+'_mean' for x in fields]+['system_cpu_pct_max'])
 for p in sorted(root.glob('*/metrics.csv')):
  rows=list(csv.DictReader(p.open())); env=json.loads((p.parent/'environment.json').read_text()); vals=[[float(r[k]) for r in rows if r[k]!=''] for k in fields]; w.writerow([p.parent.name,env['mode'],env['hardware'],len(rows)]+[round(statistics.mean(v),2) if v else '' for v in vals]+[max(vals[0]) if vals[0] else ''])
print(root/'summary.csv')
