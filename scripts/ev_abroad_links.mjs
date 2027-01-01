// The French links between Electroverse units and national points (ev_fr_linked_rules.mjs), for the inventory of another country,
// completed by the rules of the same place (ev_abroad_place.mjs).
// usage: node ev_abroad_links.mjs <in.json: {rows, sites}> <out.json>
import fs from 'node:fs';
import {link,register} from './ev_fr_linked_rules.mjs';
import {complete} from './ev_abroad_place.mjs';
const [input,out]=process.argv.slice(2),{rows,sites}=JSON.parse(fs.readFileSync(input));
const reg=register(rows),{links:french,held,confirmedPairs}=link({reg,sites}),{links,counts}=complete({reg,sites,links:french});
fs.writeFileSync(out,JSON.stringify({links,held,confirmedPairs,completed:counts}));
