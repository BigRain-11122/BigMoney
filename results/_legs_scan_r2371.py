import importlib.util, sys, os
sys.path.insert(0, os.path.abspath('Tools'))
spec = importlib.util.spec_from_file_location('s6', 'Tools/s6_chain_bmc.py')
mod = importlib.util.module_from_spec(spec)
try:
    spec.loader.exec_module(mod)
except SystemExit:
    pass
legs = getattr(mod, 'LEGS', [])
print('legs', len(legs))
want = ['alias_census','harvest_census','alias_stability','era_capacity','closed_axes','width_fit',
        'bets','capital','cash_caliber','causal_rebuild','concentration','cost_tape','derisk',
        'entry_gate','family_coherence','floor_provenance','futures_hedge','gap','leg_split',
        'lookahead','research_arc','sellability','underwater','universe_lock','vol_target_gate',
        'vt_ladder','vt_phases']
names = [l[0] for l in legs]
for w in want:
    hit = [n for n in names if w in n]
    print(w, '->', hit[:6])
