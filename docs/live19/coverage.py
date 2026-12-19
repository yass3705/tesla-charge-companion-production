"""Reproduce the volume-only guard tests from the Production root."""
from scripts.source_inventory_drift import compare_inventory
base={str(i):[str(i)] for i in range(1000)}
for count in (1,100,999,1001,2500):
 candidate={str(i):[str(i)] for i in range(count)}
 assert compare_inventory(base,candidate)['decision']=='accept_with_warning'
assert compare_inventory(base,{})['decision']=='preserve_last_good'
assert compare_inventory(base,base)['decision']=='unchanged'
assert compare_inventory(base,{k:[v[0]+'x'] for k,v in base.items()})['decision']=='accept_with_warning'
print('8 volume decisions OK')
