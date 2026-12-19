set -euo pipefail
test "$(cut -f1 tip)" = 81c47255000ec7006da233e3153a8f64f2859377
mkdir -p live/previous live/modules live/inputs/data/platforms/{electra,electroverse}
git -C old init -q
git -C old remote add origin https://github.com/yass3705/tesla-charge-companion-data-lab.git
git -C old config remote.origin.promisor true
git -C old fetch -q --depth=1 --filter=blob:none origin 045283b7c074255485138cb9960a678acfffa85b
git -C old checkout -q FETCH_HEAD -- data/national/france-irve-static-v9/{all.json.gz,manifest.json}
cp old/data/national/france-irve-static-v9/{all.json.gz,manifest.json} live/previous/
ln -s "$PWD/live/snapshot-inputs/FR/platforms/electra" live/inputs/data/platforms/electra/france
ln -s "$PWD/live/snapshot-inputs/FR/platforms/electroverse" live/inputs/data/platforms/electroverse/france-evse
cp runtime-owned/assets/v9/offer-engine.js runtime-overrides/assets/v9/{pricing-engine,session-engine}.js live/modules
python scripts/replay_g5.py live
python scripts/g5_fixture.py
node --max-old-space-size=5000 tests/g5-replay.cjs live
cp live/candidate.gz proof/
