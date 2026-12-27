// The French links between Electroverse units and national points (ev_fr_linked_rules.mjs), for the inventory of another country.
// usage: node ev_abroad_links.mjs <in.json: {rows, sites}> <out.json>
import fs from 'node:fs';
import {link,register} from './ev_fr_linked_rules.mjs';
const [input,out]=process.argv.slice(2),{rows,sites}=JSON.parse(fs.readFileSync(input));
const {links,held,confirmedPairs}=link({reg:register(rows),sites});
fs.writeFileSync(out,JSON.stringify({links,held,confirmedPairs}));
